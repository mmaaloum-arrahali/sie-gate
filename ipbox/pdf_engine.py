from __future__ import annotations
import re,sys,hashlib,threading
from pathlib import Path
VENDOR=Path(__file__).resolve().parents[1]/'vendor'
if str(VENDOR) not in sys.path: sys.path.insert(0,str(VENDOR))
from pypdf import PdfReader
from .ocr_runtime import (find_tesseract, get_rapid_ocr, rapidocr_text, tesseract_text, quality_score)

CATEGORY_RULES={
"Originalité / droit d'auteur":[r"originalit[ée]",r"droit d['’]auteur",r"empreinte personnelle",r"choix personnels?",r"architecture de programmation",r"structure du logiciel",r"apport intellectuel",r"effort personnalis[ée]"],
"Nature des revenus / concession":[r"redevance",r"concession",r"licen[cs]e",r"droit d['’]utilisation",r"abonnement",r"saas",r"revenus? éligibles?"],
"Ventilation des revenus":[r"ventilation",r"cl[ée] de r[ée]partition",r"co[uû]t de revient",r"co[uû]t\s*\+\s*marge",r"forfait",r"revenus? mixtes?"],
"R&D éligible":[r"recherche et d[ée]veloppement",r"\br\s*&\s*d\b",r"d[ée]veloppement exp[ée]rimental",r"verrou[x]? technique",r"incertitude",r"[ée]tat de l['’]art",r"\bcir\b|\bcii\b"],
"Nexus / lien dépenses-actif":[r"nexus",r"d[ée]penses? qualifi",r"lien direct",r"\bratio\b",r"d[ée]penses? de r&d",r"actif incorporel"],
"Justificatifs / traçabilité":[r"justificatif",r"pi[eè]ces?",r"annexes?",r"pointage",r"planning",r"temps de travail",r"contrat",r"factures?",r"tra[cç]abilit[ée]"],
"Calculs / cohérence chiffrée":[r"ebitda",r"marge",r"erreur de calcul",r"incoh[ée]ren",r"recalcul",r"charges? d['’]exploitation",r"co[uû]ts?"],
"Formel / procédure":[r"option",r"2468",r"liasse",r"r[ée]clamation",r"d[ée]lai",r"recevabilit",r"prescription",r"d[ée]ch[ée]ance"]}
NEG=["non démontr","n'a pas démontr","ne permet pas","insuffisant","non justifi","absence de","rejette","rejet","rectification","conteste","écarte","incohérence"]
def sha256_bytes(b): return hashlib.sha256(b).hexdigest()
def _try_ocr(path:Path,native_pages=None,progress_cb=None):
    """OCR local robuste et adaptatif.

    Stratégie V7.2 :
    1) conserve le texte natif lorsqu'il est riche ;
    2) rend les pages pauvres avec PyMuPDF ;
    3) préfère Tesseract 5 lorsqu'il est réellement exécutable (français + anglais) ;
    4) utilise RapidOCR 3.x / ONNX Runtime comme moteur complémentaire ou fallback ;
    5) ne relance une passe plus coûteuse (PSM 11 / ~300 dpi) que si la qualité est faible.

    L'OCR tourne hors requête HTTP : un gros scan ne bloque donc pas la navigation.
    """
    native_pages=native_pages or []
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore

        doc=fitz.open(str(path)); out=[]; errors=[]
        rapid_kind,rapid_engine=get_rapid_ocr()
        tess_cmd=find_tesseract()
        total_pages=max(1,len(doc))

        # Tesseract is especially reliable for French administrative prose when the
        # FRA language pack is present. RapidOCR remains an excellent local fallback.
        have_tess=bool(tess_cmd)
        have_rapid=bool(rapid_engine)
        if not have_tess and not have_rapid:
            return native_pages or [],'needs_ocr','Aucun moteur OCR exécutable. Lance ACTIVER_OCR.bat.'

        for i,page in enumerate(doc,1):
            if progress_cb:
                try: progress_cb(35+int(50*(i-1)/total_pages),'ocr',f'OCR page {i}/{total_pages}')
                except Exception: pass
            native=(native_pages[i-1].get('text','') if i-1<len(native_pages) else '') or ''
            # OCR only pages where it can materially add information. First/last pages
            # are structurally important (service, signatory, decision, signatures).
            need=(len(native.strip())<650 or native.count('\ufffd')>max(2,len(native)//100) or ((i<=2 or i>=len(doc)-1) and quality_score(native)<1600))
            if not need:
                out.append({'page':i,'text':native,'mode':'native','ocr_engine':'native'});continue

            candidates=[('native',native,None)] if native else []
            # 252 dpi first pass: faster than 300 dpi while preserving good OCR quality.
            pix=page.get_pixmap(matrix=fitz.Matrix(3.5,3.5),alpha=False)
            png=pix.tobytes('png')

            # Preferred deterministic engine on Windows when Tesseract is installed.
            if have_tess:
                try:
                    txt,_conf,_desc=tesseract_text(png,psm=6,want_confidence=True)
                    if txt.strip(): candidates.append(('tesseract',txt,_conf/100 if _conf is not None else None))
                except Exception as e:
                    errors.append(f'Tesseract p{i}: {e}')

            # Modern RapidOCR PP-OCRv6 is multilingual and complements Tesseract,
            # particularly on boxes, labels and imperfect scans.
            # Un OCR de bonne qualité ne doit pas payer systématiquement le coût
            # d'un second moteur. On le conserve pour textes faibles / tableaux.
            best_first=max((quality_score(x) for _,x,_ in candidates),default=0)
            enough_first=(best_first>=2600 and any(len(re.findall(r'[A-Za-zÀ-ÿ]{3,}',x))>=90 and (confidence is None or confidence>=.80) for _,x,confidence in candidates))
            if have_rapid and not enough_first:
                try:
                    txt,_conf=rapidocr_text(png)
                    if txt.strip(): candidates.append((rapid_kind or 'rapidocr',txt,_conf))
                except Exception as e:
                    errors.append(f'RapidOCR p{i}: {e}')

            # Pick the best first-pass candidate using a domain-aware quality score.
            def candidate_score(candidate):
                kind,text,confidence=candidate
                return quality_score(text)*(1 if confidence is None else max(.15,min(1,confidence)))
            best_kind,best,best_conf=max(candidates,key=candidate_score) if candidates else ('none','',None)
            best_q=quality_score(best)

            # Adaptive second pass: only on genuinely weak pages. Tesseract's own docs
            # recommend ~300 dpi and alternate page-segmentation modes for sparse text.
            weak=(best_q<700 or len(re.findall(r'[A-Za-zÀ-ÿ0-9€%]{2,}',best))<30 or best_conf is not None and best_conf<.70)
            if have_tess and weak:
                try:
                    pix2=page.get_pixmap(matrix=fitz.Matrix(4.15,4.15),alpha=False)  # ~299 dpi
                    png2=pix2.tobytes('png')
                    txt2,_conf,_desc=tesseract_text(png2,psm=11,want_confidence=True)
                    candidate=('tesseract_psm11',txt2,_conf/100 if _conf is not None else None)
                    if candidate_score(candidate)>candidate_score((best_kind,best,best_conf)):
                        best_kind,best,best_conf=candidate;best_q=quality_score(best)
                except Exception as e:
                    errors.append(f'Tesseract PSM11 p{i}: {e}')

            if not best and native:
                best_kind,best='native',native
            mode='native' if best_kind=='native' else ('ocr_hybrid' if native else 'ocr')
            out.append({'page':i,'text':(best or '').strip(),'mode':mode,'ocr_engine':best_kind,'ocr_confidence':best_conf})

        if progress_cb:
            try: progress_cb(88,'ocr','OCR terminé')
            except Exception: pass
        chars=sum(len(x.get('text','') or '') for x in out)
        if chars<=0:
            return out,'needs_ocr',' ; '.join(errors[-4:]) or 'OCR sans texte reconnu'
        return out,'hybrid_ocr',' ; '.join(errors[-4:])
    except Exception as e:
        return native_pages or [],'needs_ocr',str(e)

def extract_pdf(path:Path, allow_ocr:bool=True, progress_cb=None):
    if progress_cb:
        try: progress_cb(8,'reading','Lecture du PDF')
        except Exception: pass
    try: reader=PdfReader(str(path))
    except Exception as e: return [],'unreadable',str(e)
    native=[]; total=0
    total_pages=max(1,len(reader.pages))
    for i,p in enumerate(reader.pages,1):
        if progress_cb:
            try: progress_cb(10+int(22*(i-1)/total_pages),'extracting',f'Extraction texte page {i}/{total_pages}')
            except Exception: pass
        try: txt=(p.extract_text() or '').strip()
        except Exception: txt=''
        total+=len(txt); native.append({'page':i,'text':txt,'mode':'native' if txt else 'none'})
    avg=total/max(1,len(native))
    # For rich born-digital PDFs, native text remains authoritative. We still use
    # hybrid OCR when first/last pages are sparse, because names/boxes are often images.
    edge_sparse=bool(native) and (len(native[0]['text'])<350 or len(native[-1]['text'])<150)
    incomplete_page=any(len(p['text'].strip())<650 or p['text'].count('\ufffd')>max(2,len(p['text'])//100) for p in native)
    if avg>=900 and not edge_sparse and not incomplete_page:
        if progress_cb:
            try: progress_cb(88,'structuring','Texte natif suffisant · OCR évité')
            except Exception: pass
        return native,'native',''
    if not allow_ocr:
        if total>0:return native,'native_partial','OCR différé'
        return native,'needs_ocr','OCR différé'
    if progress_cb:
        try: progress_cb(35,'ocr','PDF scanné ou texte pauvre · OCR local')
        except Exception: pass
    hybrid,mode,err=_try_ocr(path,native,progress_cb=progress_cb)
    hybrid_by_page={p.get('page'):p for p in hybrid}
    preserves_pages=all(p.get('page') in hybrid_by_page and (not p.get('text','').strip() or hybrid_by_page[p.get('page')].get('text','').strip()) for p in native)
    if hybrid and preserves_pages and any(x.get('text','').strip() for x in hybrid):
        return hybrid,mode,err
    if total>0:return native,'native_partial',err
    return native,'needs_ocr',err

SUBMOTIVE_RULES={
 "Originalité / droit d'auteur":[
   (r"(?:non|pas)\s+(?:d[ée]montr|[ée]tabli).{0,100}(?:original|choix|personnel)|originalit[ée].{0,120}(?:n['’]?est pas d[ée]montr|non d[ée]montr|insuffis)","Originalité / choix libres et créatifs insuffisamment démontrés"),
   (r"(?:architecture|structure).{0,120}(?:impos|fonctionnel|contrainte)","Choix de conception considérés comme imposés par les contraintes"),
 ],
 "R&D éligible":[
   (r"(?:absence|insuffis).{0,120}(?:verrou|incertitude|[ée]tat de l['’]art)","Verrous / incertitudes techniques insuffisamment caractérisés"),
   (r"\bcir\b|\bcii\b","Articulation CIR/CII – IP BOX à justifier"),
 ],
 "Nexus / lien dépenses-actif":[
   (r"(?:nexus|ratio).{0,120}(?:non|insuffis|justifi|tra[cç])","Ratio Nexus / traçabilité des dépenses qualifiées"),
   (r"(?:d[ée]penses?).{0,120}(?:actif|logiciel).{0,80}(?:lien|rattach)","Lien dépenses R&D – actif incorporel à démontrer"),
 ],
 "Nature des revenus / concession":[
   (r"(?:revenus?|redevance|licen[cs]e|abonnement|saas).{0,120}(?:[ée]ligib|concession|droit d['’]utilisation)","Nature des revenus éligibles / concession à sécuriser"),
 ],
 "Ventilation des revenus":[
   (r"(?:ventilation|cl[ée] de r[ée]partition).{0,140}(?:non|insuffis|arbitra|justifi)","Clé de ventilation jugée insuffisamment justifiée"),
   (r"(?:co[uû]t de revient|co[uû]t\s*\+\s*marge|forfait)","Méthode de valorisation / ventilation économique contestée"),
 ],
 "Justificatifs / traçabilité":[
   (r"(?:absence|insuffis|non four|non produ).{0,120}(?:pi[eè]ce|justific|annexe|facture|contrat)|(?:pi[eè]ce|justific|annexe|facture|contrat).{0,120}(?:insuffis|manqu|non produ|absence)","Pièces justificatives insuffisantes ou manquantes"),
   (r"(?:pointage|temps de travail|planning).{0,100}(?:non|insuffis|justifi|tra[cç])","Traçabilité des temps / travaux insuffisante"),
 ],
 "Calculs / cohérence chiffrée":[
   (r"(?:erreur|incoh[ée]ren|recalcul).{0,120}(?:montant|marge|co[uû]t|r[ée]sultat)","Incohérence / recalcul de la valorisation"),
   (r"(?:marge|co[uû]ts?).{0,120}(?:non|insuffis|justifi|retenu)","Hypothèse de marge / coûts contestée"),
 ],
 "Formel / procédure":[
   (r"(?:d[ée]lai|recevabilit|prescription|d[ée]ch[ée]ance)","Recevabilité / délai de procédure"),
   (r"(?:option|2468|liasse).{0,100}(?:absence|non|omission|irr[ée]g)","Formalisme déclaratif / option IP BOX"),
 ],
}

def _infer_submotive(category,excerpt):
    for pat,label in SUBMOTIVE_RULES.get(category,[]):
        if re.search(pat,excerpt,re.I|re.S):return label
    return 'À qualifier'


def propose_evidence(pages,analysis=None):
    """Generate human-review proposals from *applied* adverse grounds.

    R9.1 rule: a rejection / rectification ground must be backed by a precise
    passage of the document. Neutral doctrine, tables and conditional boilerplate
    are not promoted merely because the document is globally adverse.
    """
    analysis=analysis or {}
    overall=(analysis.get('overall_outcome') or '').strip()
    if overall=='favorable':
        return []

    strict=[x for x in (analysis.get('rejection_motifs') or []) if x.get('decision_role','principal_candidat') in {'principal_candidat','secondaire_candidat'}]
    # Analyzed documents exposing an empty/weak finding must NOT fall back to
    # generic keyword matches (otherwise one letter proposes every motif).
    if 'rejection_motifs' in analysis and not strict:return []
    if strict:
        out=[]
        seen=set()
        for m in strict:
            cat=(m.get('category') or 'Autre motif').strip()
            excerpt=re.sub(r'\s+',' ',str(m.get('passage') or '')).strip()
            page=int(m.get('page') or 0)
            if not excerpt or page<=0:
                continue
            sub=_infer_submotive(cat,excerpt)
            key=(cat.lower(),page,excerpt.casefold())
            if key in seen: continue
            seen.add(key)
            out.append({
                'page':page,
                'category':cat,
                'submotive':sub,
                'excerpt':excerpt,
                'confidence':float(m.get('confidence') or .75),
                'evidence_required':True,
                'basis':m.get('basis') or 'motif défavorable sourcé'
            })
        return out

    # Conservative fallback for legacy documents that do not yet expose
    # rejection_motifs. A local adverse marker is mandatory.
    out=[];seen=set()
    for p in pages:
        txt=p.get('text') or ''
        for cat,rules in CATEGORY_RULES.items():
            hits=[]
            for rr in rules:
                for m in re.finditer(rr,txt,re.I):
                    a=max(0,m.start()-260); b=min(len(txt),m.end()+380)
                    ex=re.sub(r'\s+',' ',txt[a:b]).strip()
                    low=ex.lower()
                    neg=sum(x in low for x in NEG)
                    neg+=sum(1 for x in [
                        'ne saurait','n’est pas établi',"n'est pas établi",
                        'n’est pas démontré',"n'est pas démontré",
                        'n’est pas justifié',"n'est pas justifié",
                        'non éligible','rectifié','maintenu'
                    ] if x in low)
                    if neg>0:
                        hits.append((neg,ex))
            if not hits: continue
            neg,best=max(hits,key=lambda t:(t[0],len(t[1])))
            sub=_infer_submotive(cat,best)
            key=(p.get('page'),cat,sub,best[:120])
            if key in seen: continue
            seen.add(key)
            out.append({
                'page':int(p.get('page') or 0),
                'category':cat,
                'submotive':sub,
                'excerpt':best[:1200],
                'confidence':round(min(.88,.55+.08*min(3,neg)),2),
                'evidence_required':True,
                'basis':'fallback prudent avec marqueur défavorable local'
            })
    out.sort(key=lambda x:(-x['confidence'],x['page'],x['category']))
    compact=[]; per_cat={}
    for x in out:
        if per_cat.get(x['category'],0)>=1: continue
        per_cat[x['category']]=1
        compact.append(x)
    return compact[:12]

def guess_metadata(pages,filename):
    text='\n'.join((p['text'] or '') for p in pages[:6]); clean=re.sub(r'[ \t]+',' ',text)
    years=sorted(set(re.findall(r'\b20(?:1\d|2\d)\b',text)))
    inspectors=[]
    for pat in [r"Inspecteur(?: divisionnaire)? des Finances publiques\s*[:\-]?\s*([A-ZÉÈÀÂÎÔÛÇ][A-Za-zÀ-ÿ' -]{4,60})",r"Affaire suivie par\s*[:\-]?\s*([A-ZÉÈÀÂÎÔÛÇ][A-Za-zÀ-ÿ' -]{4,60})"]:
        inspectors += [x.strip() for x in re.findall(pat,text,re.I)]
    # Administrative metadata is intentionally conservative: it is proposed for review,
    # never treated as a validated geographic fact until the case is validated by a user.
    service=''
    for pat in [r'((?:DIRECTION|Direction)\s+(?:RÉGIONALE|régionale)[^\n]{0,150})',r'((?:DRFIP|DDFIP|DIRCOFI)[^\n]{0,150})']:
        m=re.search(pat,text,re.I)
        if m: service=re.sub(r'\s+',' ',m.group(1)).strip();break
    sie=''
    m=re.search(r'\b(SIE\s+[A-ZÀ-Ý0-9][A-Za-zÀ-ÿ0-9 .\-\']{2,55})',text,re.I)
    if m:sie=re.sub(r'\s+',' ',m.group(1)).strip()
    low=text.lower();region=''
    region_rules=[
        ('Île-de-France',['île-de-france','ile-de-france','paris']),('Pays de la Loire',['pays de la loire','loire-atlantique','nantes']),
        ('Nouvelle-Aquitaine',['nouvelle-aquitaine','nouvelle aquitaine','bordeaux','gironde','arcachon']),('Grand Est',['grand est','meurthe-et-moselle','nancy','vandoeuvre','vandœuvre']),
        ('Hauts-de-France',['hauts-de-france','hauts de france','lille','nord']),('Auvergne-Rhône-Alpes',['auvergne-rhône-alpes','auvergne rhone alpes','drôme','drome','valence','lyon']),
        ('Provence-Alpes-Côte d’Azur',['provence-alpes','marseille','sud-est']),('Occitanie',['occitanie','toulouse','montpellier']),
        ('Bourgogne-Franche-Comté',['bourgogne-franche','dijon','besançon']),('Centre-Val de Loire',['centre-val de loire','orléans','orleans','tours']),
        ('Normandie',['normandie','rouen','caen']),('Bretagne',['bretagne','rennes']),('Corse',['corse','ajaccio','bastia'])]
    for name,keys in region_rules:
        if any(k in low for k in keys):region=name;break
    return {'company':Path(filename).stem[:90],'fiscal_years':' ; '.join(years),'inspector':inspectors[0] if inspectors else '','service':service,'sie':sie,'region':region,'document_type':'PDF importé'}

