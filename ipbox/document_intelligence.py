from __future__ import annotations
import json,re,unicodedata
from collections import defaultdict,Counter
from pathlib import Path
from .journey_engine import PROCESS_DEFS, STAGE_LABELS
from .document_scope import analyze_year_scope

MONTHS={'janvier':1,'fevrier':2,'février':2,'mars':3,'avril':4,'mai':5,'juin':6,'juillet':7,'aout':8,'août':8,'septembre':9,'octobre':10,'novembre':11,'decembre':12,'décembre':12}

ISSUES={
 'IP_BOX':['ip box','ipbox','article 238','régime prévu à l’article 238','regime prevu a l article 238','taux réduit de 10','taux reduit de 10'],
 'CIR':['crédit impôt recherche','credit impot recherche','\bcir\b'],
 'CII':['crédit impôt innovation','credit impot innovation','\bcii\b','\bcll\b'],
}

STAGES=[
 ('cf_collection_notice',["mise en demeure de payer","cerfa 3748-sd"]),
 ('cf_collection',["avis de mise en recouvrement","mise en recouvrement","\bamr\b"]),
 ('cf_rh2',["\brh2\b","recours hiérarchique de second niveau","recours hierarchique de second niveau"]),
 ('cf_rh1',["\brh1\b","recours hiérarchique de premier niveau","recours hierarchique de premier niveau"]),
 ('cf_admin_response',["\broc\b","réponse aux observations du contribuable","reponse aux observations du contribuable"]),
 ('cf_observations',["observations du contribuable","\boc\b"]),
 ('cf_proposal',["proposition de rectification","3924-sd","3924v"]),
 ('cf_start',["avis de verification de comptabilite","avis de vérification de comptabilité","vous allez faire l'objet d'un contrôle fiscal"]),
 ('dic_project_response',["réponse au projet de rejet","reponse au projet de rejet"]),
 ('dic_project_rejection',["projet de rejet"]),
 ('dic_response',["réponse à la demande d'information","réponse dic","reponse dic"]),
 ('dic_request',["demande de justificatifs","demande d'information","demande d’informations","demande de renseignements"]),
 ('rpc_decision',["rejet de votre réclamation","rejet de votre reclamation","admission de votre réclamation","admission de votre reclamation","décision sur réclamation","decision sur reclamation"]),
 ('rpc_filed',["réclamation contentieuse","reclamation contentieuse","date de réclamation","date de reclamation"]),
 ('ta_closure_order',["ordonnance de clôture","ordonnance de cloture","report de clôture","report de cloture"]),
 ('caa_decision',["arrêt de la cour administrative d'appel","arret de la cour administrative d'appel"]),
 ('caa_filing',["cour administrative d'appel","requête d'appel","requete d'appel","ria"]),
 ('ta_judgment',["jugement du tribunal administratif","d é c i d e","decide:","rendu public"]),
 ('ta_hearing',["audience publique","audience au tribunal administratif"]),
 ('ta_memoir',["mémoire en défense","memoire en defense","mémoire en réplique","memoire en replique","mémoire en réponse","memoire en reponse"]),
 ('ta_filing',["soumettre d'office au jugement du tribunal administratif","saisine d'office","requête introductive","requete introductive","saisine du tribunal administratif"]),
 ('rescrit_decision',["réponse au rescrit","decision de rescrit","décision de rescrit"]),
 ('rescrit_filed',["demande de rescrit","rescrit fiscal"]),
 ('execution',["remboursement","dégrèvement","degrevement"]),
]

STAGE_OPTIONS=[{'value':'non_qualifie','label':'À qualifier','process':'Autre'}]+[
    {'value':code,'label':label,'process':definition.get('label') or ptype}
    for ptype,definition in PROCESS_DEFS.items()
    for code,label,_repeatable in definition.get('stages',[])
]


OUTCOME_POS=['acceptée','acceptee','admis','admise','admission','accorde','accordée','accordee','retenus','retenu','déchargée','dechargee','suite favorable','rembours','dégrèvement','degrevement','fait droit']
OUTCOME_NEG=['rejetée','rejetee','rejet','refusée','refusee','refus','ne peut donner une suite favorable','non éligible','non eligible','rectification maintenue','maintien de la rectification']
OUTCOME_PARTIAL=['partiellement','partielle','satisfaction partielle','en partie']


def _ascii(s:str)->str:
    s=unicodedata.normalize('NFKD',s or '')
    return ''.join(c for c in s if not unicodedata.combining(c)).lower()

def _clean(s):return re.sub(r'\s+',' ',str(s or '')).strip()

_CONTACT_STOPWORDS={
    'administration','administrateur','adminisitrateur','affaire','cedex','direction',
    'desaccord','desaccords','divergences','et','finances','inspecteur','inspectrice',
    'interlocuteur','internationales','nationales','personnellement','poste','publique',
    'publiques','recourir','service','solliciter','suivie','supérieur','superieur',
    'verifications','vérifications','adjoint','centre','controle','contrôle','dossier',
    'specialisee','spécialisée','villers','nancy','nantes','rue','bp','les','le','la',
    'du','de','est','ouest','sud','nord','normale','informat','telecom','design',
    'sep','ile','rmon','felix','informa','molnar','lt','qremqne','wa','dosSIER',
    'dircofi','ddfip','drfip','dscf','dicofi','dvni','dgfip',
}

def clean_contact_name(raw:str)->str:
    """Keep only a plausible person name from a labeled OCR line."""
    text=_clean(raw).replace('\u2019',"'")
    if not text or any(ch in text for ch in ('�','\ufffd','\uFFFD')) or re.search(r'[@$]',text):
        return ''
    pattern=re.compile(
        r"\b([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’-]{2,}"
        r"(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’-]{1,}){1,3})"
    )
    for m in pattern.finditer(text):
        candidate=_clean(m.group(1)).rstrip(',:;.')
        tokens=re.findall(r"[A-Za-zÀ-ÿ]+",candidate)
        low=[_ascii(t) for t in tokens]
        if len(tokens)<2 or len(candidate)>70:
            continue
        if any(len(re.findall(r"[A-Za-zÀ-ÿ]",t))<3 for t in tokens):
            continue
        if any(t in _CONTACT_STOPWORDS for t in low):
            continue
        if any(t in {'france','republique','république','dgfip'} for t in low):
            continue
        return candidate
    return ''

def _money(s):
    if s is None:return None
    t=re.sub(r'\s',' ',str(s)).replace('€','').strip()
    t=re.sub(r'(?<=\d)[ .](?=\d{3}\b)','',t)
    t=t.replace(',','.')
    m=re.search(r'-?\d+(?:\.\d+)?',t)
    if not m:return None
    try:return float(m.group(0))
    except:return None

def _date_iso(text):
    from datetime import date
    t=_ascii(text)
    m=re.search(r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})(?!\d)',t)
    if m:
        d,mo,y=map(int,m.groups());y=y+2000 if y<100 else y
        try:return date(y,mo,d).isoformat()
        except ValueError:return ''
    m=re.search(r'(?<!\d)(\d{1,2})\s+(janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\s+(20\d{2})',t)
    if m:
        d=int(m.group(1));mo=MONTHS[m.group(2)];y=int(m.group(3))
        try:return date(y,mo,d).isoformat()
        except ValueError:return ''
    return ''

def _find_page(pages,needle):
    n=_ascii(needle)
    for p in pages:
        if n in _ascii(p.get('text','')):return p.get('page') or 0
    return 0

def extract_contacts(pages):
    contacts=[]; seen=set()
    label_patterns=[
        ('Correspondant',r'(?:Votre correspondant|Vos correspondants)\s*[:\-]\s*([^\n]{3,90})'),
        ('Affaire suivie par',r'(?:Affaire suivie par|suivie par)\s*[:\-]\s*([^\n]{3,90})'),
        ('Supérieur hiérarchique',r'(?:supérieur hiérarchique|superieur hierarchique)\s*[:\-]?\s*([^\n]{3,120})'),
        ('Interlocuteur',r'\binterlocuteur\s*:\s*([^\n]{3,90})'),
    ]
    title_pat=re.compile(r'((?:Inspecteur(?: principal| divisionnaire)?|Administrateur(?: des Finances Publiques)?(?: Adjoint)?|Inspectrice(?: principale| divisionnaire)?)[^\n]{0,60})\n\s*([A-ZÉÈÀÂÎÔÛÇ][A-ZÉÈÀÂÎÔÛÇa-zà-ÿ\-\' ]{3,70})',re.I)
    # De nombreux courriers utilisent une forme compacte sur une seule ligne
    # (ex. "Inspecteur Jean DUPONT").  Elle doit être captée sans confondre
    # "Inspecteur des finances publiques" avec un nom de personne.
    inline_title_pat=re.compile(r'\b(Inspecteur(?: principal| divisionnaire)?|Inspectrice(?: principale| divisionnaire)?|Administrateur(?: des Finances Publiques)?(?: Adjoint)?)\s*[:\-]?\s+([A-ZÉÈÀÂÎÔÛÇ][A-Za-zÀ-ÿÉÈÀÂÎÔÛÇ\'\-]+(?:\s+[A-ZÉÈÀÂÎÔÛÇ][A-Za-zÀ-ÿÉÈÀÂÎÔÛÇ\'\-]+){1,4})\b')
    for p in pages:
        txt=p.get('text','') or ''; pg=int(p.get('page') or 0)
        lines=txt.splitlines()
        for role,pat in label_patterns:
            for m in re.finditer(pat,txt,re.I):
                raw=_clean(m.group(1));raw=re.split(r'\s+(?:Téléphone|Tél\.?|Mel\s*:|Mél\s*:|Fax)\b',raw,1,flags=re.I)[0]
                name=clean_contact_name(raw)
                if not name:continue
                key=(name.lower(),role.lower(),pg)
                if key in seen:continue
                seen.add(key)
                # inspect a local window for email/phone
                a=max(0,m.start()-40);b=min(len(txt),m.end()+250);win=txt[a:b]
                em=re.search(r'[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}',win,re.I)
                ph=re.search(r'(?:(?:\+33|0)[ .]?\d(?:[ .]?\d{2}){4})',win)
                contacts.append({'name':name,'role':role,'email':em.group(0) if em else '','phone':_clean(ph.group(0)) if ph else '','page':pg,'confidence':.93})
        for m in title_pat.finditer(txt):
            role=_clean(m.group(1));name=_clean(m.group(2));
            # Si la ligne du titre contient déjà le nom ("Inspecteur Jean DUPONT"),
            # la règle inline ci-dessous est plus fiable ; ne pas prendre la ligne
            # suivante pour un nom de personne.
            if inline_title_pat.fullmatch(role):continue
            # Avoid boilerplate phrases falsely captured as names.
            name=clean_contact_name(name)
            if not name:continue
            key=(name.lower(),role.lower(),pg)
            if key in seen:continue
            seen.add(key);contacts.append({'name':name,'role':role,'email':'','phone':'','page':pg,'confidence':.78})
        for m in inline_title_pat.finditer(txt):
            role=_clean(m.group(1));name=_clean(m.group(2))
            name=clean_contact_name(name)
            if not name:continue
            # Un nom plausible doit contenir au moins deux tokens alphabétiques et
            # ne pas ressembler à une phrase verbale issue de l'OCR.
            toks=[t for t in re.split(r'\s+',name) if t]
            if len(toks)<2 or len(name)>70:continue
            key=(name.lower(),role.lower(),pg)
            if key in seen:continue
            seen.add(key);contacts.append({'name':name,'role':role,'email':'','phone':'','page':pg,'confidence':.86})
    # Collapse exact repeated person/role across pages and expose repeat count.
    agg={}
    for c in contacts:
        k=(_ascii(c['name']),_ascii(c['role']))
        if k not in agg:agg[k]={**c,'pages':[c['page']],'occurrences':1}
        else:
            agg[k]['occurrences']+=1
            if c['page'] not in agg[k]['pages']:agg[k]['pages'].append(c['page'])
            if not agg[k]['email'] and c['email']:agg[k]['email']=c['email']
            if not agg[k]['phone'] and c['phone']:agg[k]['phone']=c['phone']
            agg[k]['confidence']=max(agg[k]['confidence'],c['confidence'])
    return list(agg.values())

def _stage_key_hits(text:str,key:str)->int:
    low=_ascii(text); k=_ascii(key)
    # Preserve simple boundary intent for compact acronyms written in the catalog.
    if key.startswith('\b') and key.endswith('\b'):
        token=_ascii(key[2:-2])
        return len(re.findall(rf'(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])',low,re.I))
    return low.count(k)



def extract_stage(pages):
    joined='\n'.join(p.get('text','') or '' for p in pages)
    page1=(pages[0].get('text','') or '')[:3600] if pages else ''
    first='\n'.join((p.get('text','') or '')[:3200] for p in pages[:2])

    # Explicit object/title on the first page beats later legal boilerplate describing
    # appeal routes, collection rules or hypothetical future acts.
    priority_first=[
        ('rpc_decision',[r'objet\s*:\s*[^\n]{0,80}rejet\s+de\s+votre\s+r[ée]clamation',r'\bd[ée]cision\s+sur\s+r[ée]clamation\b']),
        ('cf_collection_notice',[r'\bmise\s+en\s+demeure\s+de\s+payer\b',r'\b3748[- ]sd\b']),
        ('cf_collection',[r'\bavis\s+de\s+mise\s+en\s+recouvrement\b']),
        ('cf_proposal',[r'\bproposition\s+de\s+rectification\b']),
        ('cf_admin_response',[r'\br[ée]ponse\s+aux\s+observations\s+du\s+contribuable\b']),
        ('dic_project_rejection',[r'\bprojet\s+de\s+rejet\b']),
        ('dic_request',[r'\bdemande\s+(?:de\s+)?(?:justificatifs?|informations?|renseignements?)\b']),
        ('ta_judgment',[r'\bjugement\s+du\s+tribunal\s+administratif\b']),
        ('caa_decision',[r'\barr[êe]t\s+de\s+la\s+cour\s+administrative\s+d[’\']appel\b']),
    ]
    for code,rules in priority_first:
        if any(re.search(rr,page1,re.I) for rr in rules):
            return {'code':code,'confidence':.98,'basis':'objet / titre première page'}

    # Then inspect the first page with the ordered catalog.
    for code,keys in STAGES:
        hits=sum(_stage_key_hits(page1,k) for k in keys)
        if hits:
            return {'code':code,'confidence':min(.96,.88+.02*min(4,hits)),'basis':'première page'}

    # Only after that inspect the whole document. Later mentions have lower confidence
    # because they often describe remedies or legal background rather than the act itself.
    scored=[]
    for rank,(code,keys) in enumerate(STAGES):
        hits=sum(_stage_key_hits(joined,k) for k in keys)
        if hits:
            scored.append((hits,-rank,code))
    if not scored:
        return {'code':'non_qualifie','confidence':.2,'basis':''}
    scored.sort(reverse=True)
    hits,_,code=scored[0]
    return {'code':code,'confidence':min(.80,.48+.06*hits),'basis':'occurrences document à confirmer'}

def _extract_decision_date(first:str)->str:
    patterns=[
        r'(?im)^[^\n,]{2,60},\s*le\s+([0-3]?\d[./-][01]?\d[./-]20\d{2})\b',
        r'(?im)^\s*le\s+([0-3]?\d[./-][01]?\d[./-]20\d{2})\b',
        r'(?im)\b(?:date de la d[ée]cision|date du courrier|date de notification)\s*[:\-]\s*([^\n]{4,35})',
        r'(?im)\blecture du\s+([^\n]{4,35})',
    ]
    for pat in patterns:
        m=re.search(pat,first,re.I|re.M)
        if m:
            d=_date_iso(m.group(1))
            if d:return d
    return ''

def _extract_fiscal_years(joined:str,filename:str,decision_date:str='')->list[str]:
    """Only documentary scope with explicit fiscal-year support, not bare dates.

    Prefer ``analyze_year_scope`` for the full evidence / dispositif breakdown.
    """
    return analyze_year_scope([{'page':1,'text':joined}],filename,decision_date)['concerned_years_candidates']


_GENERIC_DGFIP=re.compile(r'^\s*direction\s+g[ée]n[ée]rale\s+des\s+finances\s+publiques\b',re.I)

def _extract_operational_service(pages)->str:
    candidates=[]
    for p in pages[:3]:
        lines=[_clean(x) for x in (p.get('text','') or '').splitlines() if _clean(x)]
        for i,line in enumerate(lines):
            if _GENERIC_DGFIP.search(line): continue
            if re.search(r'\b(?:DDFIP|DRFIP|DIRCOFI|DVNI|DNVSF|DNEF|DSCF|DCF)\b',line,re.I): score=100
            elif re.search(r'\bdirection\s+(?:d[ée]partementale|r[ée]gionale|sp[ée]cialis[ée]e)\s+des\s+finances\s+publiques\b',line,re.I): score=95
            elif re.search(r'\b(?:p[oô]le\s+de\s+contr[oô]le|brigade\s+de\s+v[ée]rification|service\s+des\s+imp[oô]ts\s+des\s+entreprises)\b',line,re.I): score=88
            elif re.search(r'\bSIE\s+[A-ZÀ-Ý0-9]',line,re.I): score=82
            else: continue
            value=line
            if i+1<len(lines) and len(value)<95 and len(lines[i+1])<100:
                nxt=lines[i+1]
                if re.search(r'\b(?:brigade|service|p[oô]le|[A-ZÀ-Ý][A-ZÀ-Ý\- ]{3,})\b',nxt) and not re.search(r'\b(?:cedex|t[ée]l[ée]phone|www\.|impots\.gouv|rue|avenue|boulevard)\b',nxt,re.I):
                    value=_clean(value+' '+nxt)
            candidates.append((score,-i,value))
    return sorted(candidates,reverse=True)[0][2][:180] if candidates else ''

def extract_core_metadata(pages,filename):
    joined='\n'.join(p.get('text','') or '' for p in pages)
    first='\n'.join(p.get('text','') or '' for p in pages[:2])
    decision_date=_extract_decision_date(first)
    fiscal_scope=analyze_year_scope(pages,filename,decision_date)
    years=fiscal_scope['concerned_years_candidates']
    claim_date=''
    m=re.search(r'Date de r[ée]clamation\s*[:\-]\s*([^\n]{4,35})',joined,re.I)
    if m:claim_date=_date_iso(m.group(1))
    case_number=''
    for pat in [r'N[°º]\s*(?:de l[’\']affaire|d[’\']affaire|affaire)\s*[:\-]?\s*([^\n]{2,40})',r'Num[ée]ro d[’\']affaire\s*[:\-]\s*([^\n]{2,40})']:
        m=re.search(pat,joined,re.I)
        if m:case_number=_clean(m.group(1));break
    sie=''
    for pat in [r'(?:Poste comptable|SIE)\s*[:\-]\s*(SIE\s+[^\n]{2,70})',r'\b(SIE\s+[A-ZÀ-Ý0-9][A-Za-zÀ-ÿ0-9 .\-\']{2,60})',r'Poste comptable\s*[:\-]\s*([^\n]{2,70})']:
        m=re.search(pat,joined,re.I)
        if m:
            cand=_clean(m.group(1))
            if not re.search(r'\b(?:id|identifiant)\b',cand,re.I): sie=cand;break
    service=_extract_operational_service(pages)
    company=''
    candidates=[]
    for line in first.splitlines():
        l=_clean(line)
        if re.search(r'\b(?:SAS|SARL|SA|SASU)\b',l,re.I) and len(l)<100 and not re.search(r'direction|finances|tribunal',l,re.I): candidates.append(l)
    if candidates:
        company=min(candidates,key=len)
        company=re.sub(r'\b(?:PAR SON REPRESENTANT.*|Par son représentant.*)$','',company).strip()
    if not company: company=Path(filename).stem[:100]
    return {'company':_plausible_company(company),'fiscal_years':' ; '.join(years),'decision_date':decision_date,'claim_date':claim_date,'case_number':case_number,'sie':sie,'service':service,
            'fiscal_year_basis':'proposition sourcée par clause fiscale explicite ; validation humaine requise',
            'fiscal_scope':fiscal_scope,
            'service_basis':'service opérationnel explicite ; en-tête générique DGFiP exclu'}

def complete_excerpt(text:str,start:int,end:int,max_length:int=1250)->str:
    """Return complete sentence(s), never a fixed window cut through a statement.

    OCR pages that have no reliable sentence boundary yield an empty passage:
    context is still in the source PDF but must not masquerade as a quotation.
    """
    source=str(text or '')
    if not source or start<0 or end>len(source) or end<=start:return ''
    left=max(0,start-max_length)
    # Start after the last true punctuation or paragraph break, not inside a word.
    candidates=[m.end() for m in re.finditer(r'(?:[.!?](?:\s+|$)|\n\s*\n)',source[left:start])]
    a=left+candidates[-1] if candidates else (0 if left==0 else -1)
    if a<0:return ''
    window=source[end:min(len(source),end+max_length)]
    ends=[m.end() for m in re.finditer(r'[.!?](?=\s|$)',window)]
    if not ends:
        if end>=len(source) and source.rstrip().endswith(('.', '!', '?')):b=len(source)
        else:return ''
    else:b=end+ends[0]
    if b-a>max_length:
        # A very long clause is not quoted as a truncated "proof".
        return ''
    quote=_clean(source[a:b]);return quote if len(quote)>=35 else ''


def extract_decision_zones(pages):
    zones=[]; seen=set()
    keys=OUTCOME_POS+OUTCOME_NEG+OUTCOME_PARTIAL+['conclusion','montants retenus','résultat ip box','resultat ip box']
    for p in pages:
        txt=p.get('text','') or ''; low=_ascii(txt)
        for key in keys:
            k=_ascii(key); start=0
            while True:
                idx=low.find(k,start)
                if idx<0:break
                ex=complete_excerpt(txt,idx,idx+len(k));sk=(p.get('page'),ex[:140])
                if ex and sk not in seen:
                    seen.add(sk); zones.append({'page':p.get('page'), 'excerpt':ex,'trigger':key})
                start=idx+len(k)
    return zones[:30]

def _issue_windows(pages,issue):
    keys=ISSUES[issue];wins=[]
    for p in pages:
        txt=p.get('text','') or '';low=_ascii(txt)
        for raw in keys:
            if raw.startswith('\\b'):
                pats=[m for m in re.finditer(raw,low,re.I)]
            else:
                k=_ascii(raw);pats=[];st=0
                while True:
                    i=low.find(k,st)
                    if i<0:break
                    pats.append(type('M',(),{'start':lambda self,i=i:i,'end':lambda self,i=i,k=k:i+len(k)})());st=i+len(k)
            for m in pats:
                a=max(0,m.start()-550);b=min(len(txt),m.end()+1200);wins.append((p.get('page'),_clean(txt[a:b])))
    return wins

def _classify_window(txt):
    low=_ascii(txt);pos=sum(low.count(_ascii(k)) for k in OUTCOME_POS);neg=sum(low.count(_ascii(k)) for k in OUTCOME_NEG);part=sum(low.count(_ascii(k)) for k in OUTCOME_PARTIAL)
    if part and pos and neg:return 'favorable_partiel',.75
    if pos>neg and pos:return 'favorable',min(.9,.58+.07*pos)
    if neg>pos and neg:return 'defavorable',min(.9,.58+.07*neg)
    return 'non_qualifie',.3

def extract_issue_outcomes(pages):
    out=[]
    full='\n'.join(p.get('text','') or '' for p in pages)
    alow=_ascii(full)
    for issue in ISSUES:
        wins=_issue_windows(pages,issue)
        if not wins:continue
        score=Counter();examples=[]
        for pg,w in wins:
            o,c=_classify_window(w);score[o]+=c
            if o!='non_qualifie' and len(examples)<4:examples.append({'page':pg,'outcome':o,'excerpt':w[:900]})
        outcome='non_qualifie';conf=.35;note=''
        # High-specificity rules before generic wording.
        if issue=='IP_BOX':
            # Tribunal orders 10% taxation = favorable IP BOX even if other heads are rejected.
            if re.search(r'd[ée]charg[ée]e?.{0,280}(?:article\s+238|taux\s+(?:r[ée]duit\s+)?de\s+10)',full,re.I|re.S) or re.search(r'article\s+1er.{0,500}imposition\s+s[ée]par[ée]e\s+au\s+taux\s+de\s+10',full,re.I|re.S):
                outcome,conf,note='favorable',.98,'Le dispositif/jugement accorde l’application du taux IP BOX de 10 %.'
            # Decision table retaining same IP BOX result: RTSYS-type mixed rejection.
            elif 'montants retenus' in alow and 'resultat ip box' in alow:
                m=re.search(r'R[ée]sultat\s+IP\s*BOX[^\n]{0,120}?([\d\s.,]+)\s+([\d\s.,]+)',full,re.I)
                if m:
                    a,b=_money(m.group(1)),_money(m.group(2))
                    if a and b and abs(a-b)<=max(2,abs(a)*.001):outcome,conf,note='favorable',.96,'Le tableau de conclusion retient le même résultat IP BOX que la déclaration rectificative.'
            # Explicit IP BOX refusal in a document section / conclusion.
            if outcome=='non_qualifie':
                for pg,w in wins:
                    lw=_ascii(w)
                    if ('demande de restitution est rejetee' in lw or 'demande ne peut pas recevoir une suite favorable' in lw or 'ne peut etre considere comme eligible' in lw) and ('ip box' in lw or 'article 238' in lw):
                        outcome,conf,note='defavorable',.93,'Rejet/refus explicitement rattaché au régime IP BOX.';break
        if outcome=='non_qualifie':
            # use accumulated issue-local evidence, never whole-document title alone
            fav=score['favorable']+score['favorable_partiel']*.7;adv=score['defavorable']
            if fav>=adv+0.5:outcome,conf='favorable',min(.86,.5+fav/10)
            elif adv>=fav+0.5:outcome,conf='defavorable',min(.86,.5+adv/10)
        out.append({'issue_code':issue,'issue_label':{'IP_BOX':'IP BOX','CIR':'CIR','CII':'CII'}[issue],'outcome':outcome,'confidence':round(conf,2),'analysis_note':note,'evidence':examples})
    return out

def _process_for_stage(stage_code:str)->str:
    s=str(stage_code or '')
    if s.startswith('rpc_'): return 'RPC'
    if s.startswith('dic_'): return 'DIC'
    if s.startswith('cf_'): return 'CF'
    if s.startswith(('ta_','caa_','ce_')) or s in {'execution','ce'}: return 'CONTENTIEUX'
    if s.startswith('rescrit_'): return 'RESCRIT'
    return 'AUTRE'

def financial_semantics(stage_code:str,overall_outcome:str,pages)->dict:
    full='\n'.join(p.get('text','') or '' for p in pages)
    proc=_process_for_stage(stage_code)
    penalties=sorted(set(re.findall(r'\b(?:majoration(?:s)?|p[ée]nalit[ée]s?|int[ée]r[êe]ts?\s+de\s+retard)\b',full,re.I)))
    out=str(overall_outcome or 'non_qualifie')
    if proc=='RPC':
        if out=='defavorable':
            label='Réclamation rejetée : gain IS / restitution non obtenu(e), sans décaissement créé par le rejet.'
            mode='claim_denied'
        elif out in {'favorable','favorable_partiel'}:
            label='Réclamation admise : gain IS / restitution sécurisé(e) selon la décision.'
            mode='claim_granted'
        else:
            label='Réclamation en cours : enjeu de restitution / gain IS, sans redressement présumé.'
            mode='claim_pending'
        return {'process':proc,'mode':mode,'label':label,'cash_outflow':False,'redressment_risk':False,'penalties_explicit':bool(penalties),'penalty_terms':penalties}
    if proc in {'CF','DIC'}:
        if stage_code in {'cf_collection','cf_collection_notice'}:
            mode='assessment_or_collection'; label='Contrôle fiscal : redressement matérialisé / mis en recouvrement ; un décaissement peut en découler.'
            cash=True
        elif stage_code in {'cf_proposal','cf_admin_response','cf_rh1','cf_rh2','cf_hierarchical','cf_final'}:
            mode='redressment_proposed_or_maintained'; label='Contrôle fiscal : redressement proposé ou maintenu ; l’exposition reste distincte d’un rejet de RPC.'
            cash=False
        else:
            mode='redressment_risk'; label='Contrôle / DIC : risque de redressement potentiel ; aucun décaissement n’est présumé tant qu’il n’est pas matérialisé.'
            cash=False
        if penalties:
            label+=' Pénalités / intérêts mentionnés dans la pièce à qualifier séparément.'
        return {'process':proc,'mode':mode,'label':label,'cash_outflow':cash,'redressment_risk':True,'penalties_explicit':bool(penalties),'penalty_terms':penalties}
    return {'process':proc,'mode':'context_dependent','label':'Effet financier à qualifier selon la voie d’origine et l’acte documenté.','cash_outflow':False,'redressment_risk':False,'penalties_explicit':bool(penalties),'penalty_terms':penalties}

def extract_financial_candidates(pages,issues,stage_code=''):
    full='\n\f\n'.join(p.get('text','') or '' for p in pages)
    rows=[]
    def local_year(text,start,end):
        line_start=text.rfind('\n',0,start)+1
        previous_start=text.rfind('\n',0,max(0,line_start-1))+1
        line_end=text.find('\n',end)
        scope=text[previous_start:len(text) if line_end<0 else line_end]
        if re.search(r'\b(?:cir|cii|historique|nexus|anterieurs?|recapture)\b',_ascii(scope)):return ''
        years=_extract_fiscal_years(scope,'','')
        return years[0] if len(years)==1 else ''
    def add(year,kind,amount,label,page=0,confidence=.75,passage=''):
        if amount is None:return
        rows.append({'fiscal_year':str(year or ''),'kind':kind,'amount':float(amount),'label':label,'page':page,'confidence':confidence,'passage':passage})
    for m in re.finditer(r'(?:d[ée]gr[èe]vement|restitution|remboursement)[^\n]{0,100}?(?:IS|imp[oô]t sur les soci[ée]t[ée]s)?[^\n]{0,80}?(-?[\d][\d\s.,]*)\s*(?:\u20ac|\bEUR(?:OS?)?\b)[^\n]{0,55}?(?:au titre de|pour)\s+(?:l[’\']ann[ée]e|l[’\']exercice)?\s*(20\d{2})',full,re.I):
        add(m.group(2),'is_gain_claimed',_money(m.group(1)),'Montant de dégrèvement/restitution demandé',_find_page(pages,m.group(0)[:40]),.9,m.group(0))
    for m in re.finditer(r'(-?[\d][\d\s.,]*)\s*(?:\u20ac|\bEUR(?:OS?)?\b)\s+au\s+titre\s+de\s+l[’\']ann[ée]e\s*(20\d{2})',full,re.I):
        add(m.group(2),'is_gain_claimed',_money(m.group(1)),'Montant IS explicitement rattaché à l’exercice',_find_page(pages,m.group(0)[:30]),.9,m.group(0))
    for m in re.finditer(r'(?:r[ée]sultat\s+(?:net\s+)?IP\s*BOX|b[ée]n[ée]fice)[^\n]{0,60}?(-?[\d][\d\s.,]*)\s*(?:\u20ac|\bEUR(?:OS?)?\b)[^\n]{0,55}?(?:en|au titre de)\s*(20\d{2})',full,re.I):
        add(m.group(2),'ipbox_result',_money(m.group(1)),'Résultat IP BOX / bénéfice au taux réduit',_find_page(pages,m.group(0)[:30]),.83,m.group(0))
    for page in pages:
        text=page.get('text','') or ''
        for match in re.finditer(r'(?:restitution|d[ée]gr[èe]vement|remboursement)[^\n]{0,100}?(-?\d[\d\s.,]*)\s*(?:€|\bEUR(?:OS?)?\b)',text,re.I):
            amount=_money(match.group(1))
            if amount is None:continue
            if any(r['page']==page.get('page') and r['amount']==amount and r['kind'] in {'is_gain_claimed','amount_to_qualify'} for r in rows):continue
            add(local_year(text,match.start(),match.end()),'amount_to_qualify',amount,'Restitution / dégrèvement à qualifier',page.get('page') or 0,.65,match.group(0))
    for m in re.finditer(r'R[ée]sultat\s+(?:net\s+)?(?:de l[’\']exercice\s+)?(?:IP\s*BOX)?[^\n]{0,80}?(-?[\d][\d\s.,]*)\s*(?:\u20ac|\bEUR(?:OS?)?\b)',full,re.I):
        if 'ip box' in _ascii(m.group(0)) or 'formulaire n° 2468' in _ascii(full[max(0,m.start()-300):m.start()+50]):
            add(local_year(full,m.start(),m.end()),'ipbox_result',_money(m.group(1)),'Résultat IP BOX détecté',_find_page(pages,m.group(0)[:30]),.72,m.group(0))
    m=re.search(r'Imp[oô]t\s+sur\s+les\s+soci[ée]t[ée]s\s+brut[^\n]{0,200}?\((-?[\d][\d\s.,]*)\)',full,re.I)
    if m:add(local_year(full,m.start(),m.end()),'is_gain_accepted',_money(m.group(1)),'Écart d’IS indiqué dans le tableau de conclusion',_find_page(pages,'Impôt sur les sociétés brut'),.95,m.group(0))
    ipout=next((x['outcome'] for x in issues if x['issue_code']=='IP_BOX'),'non_qualifie')
    proc=_process_for_stage(stage_code)
    extras=[]
    for r in rows:
        if r['kind']!='is_gain_claimed': continue
        if ipout=='favorable':
            k='is_gain_accepted'; suffix='gain / restitution admis(e)'
        elif ipout=='favorable_partiel':
            k='is_gain_at_risk'; suffix='partiellement admis(e) : solde à rapprocher'
        elif ipout=='defavorable' and proc=='RPC':
            k='is_gain_at_risk'; suffix='réclamation rejetée : gain non obtenu, pas de décaissement induit'
        elif ipout=='defavorable' and proc in {'CF','DIC'}:
            k='is_gain_redressed' if stage_code in {'cf_collection','cf_collection_notice','cf_final'} else 'is_gain_at_risk'
            suffix='exposition de redressement' if k=='is_gain_at_risk' else 'redressement matérialisé'
        else:
            k=None; suffix=''
        if k:extras.append({**r,'kind':k,'label':r['label']+' : '+suffix,'confidence':min(r['confidence'],.88)})
    rows.extend(extras)
    uniq=[];seen=set()
    for r in rows:
        key=(r['fiscal_year'],r['kind'],round(r['amount'],2),r['label'])
        if key in seen:continue
        seen.add(key);uniq.append(r)
    return uniq


RISK_CATEGORY_RULES={
 'Originalité / droit d’auteur':[r'originalit[ée]',r'droit d[’\']auteur',r'empreinte personnelle',r'choix libres? et cr[ée]atifs?',r'architecture',r'effort personnalis[ée]'],
 'R&D / éligibilité technique':[r'recherche et d[ée]veloppement',r'\br\s*&\s*d\b',r'verrous? techniques?',r'incertitudes? techniques?',r'[ée]tat de l[’\']art',r'exp[ée]rimental'],
 'Nexus / dépenses qualifiées':[r'nexus',r'd[ée]penses? qualifi[ée]es?',r'ratio nexus',r'lien (?:direct )?.{0,35}d[ée]penses?',r'sous[- ]trait'],
 'Nature des revenus':[r'redevances?',r'concession',r'licen[cs]e',r'abonnements?',r'saas',r'revenus? [ée]ligibles?',r'droit d[’\']utilisation'],
 'Ventilation / méthode de valorisation':[r'ventilation',r'cl[ée] de r[ée]partition',r'co[uû]t de revient',r'co[uû]t\s*\+\s*marge',r'marge',r'revenus? mixtes?',r'allocation'],
 'Calculs / cohérence financière':[r'erreur de calcul',r'incoh[ée]ren',r'recalcul',r'ebitda',r'charges? d[’\']exploitation',r'assiette',r'r[ée]sultat ip\s*box'],
 'Justificatifs / traçabilité':[r'justificatifs?',r'pi[eè]ces?',r'annexes?',r'pointages?',r'temps de travail',r'factures?',r'contrats?',r'tra[cç]abilit[ée]',r'absence de preuve'],
 'Procédure / formalisme':[r'option',r'formulaire\s*n?[°º]?\s*2468',r'liasse',r'r[ée]clamation',r'd[ée]lai',r'recevabilit',r'prescription',r'd[ée]ch[ée]ance'],
}
RISK_AXIS={
 'Originalité / droit d’auteur':'Technique / éligibilité','R&D / éligibilité technique':'Technique / éligibilité','Nexus / dépenses qualifiées':'Technique / éligibilité',
 'Nature des revenus':'Financier / valorisation','Ventilation / méthode de valorisation':'Financier / valorisation','Calculs / cohérence financière':'Financier / valorisation',
 'Justificatifs / traçabilité':'Procédural / documentaire','Procédure / formalisme':'Procédural / documentaire'}


REJECTION_RULES={
  "Originalité / droit d'auteur":[r'originalit[ée]',r'droit d[’\']auteur',r'choix (?:libres?|cr[ée]atifs?)',r'empreinte personnelle'],
  "R&D éligible":[r'recherche et d[ée]veloppement',r'\br\s*&\s*d\b',r'd[ée]penses? de r&d',r'd[ée]penses? de recherche',r'\bcir\b|\bcii\b'],
  "Nexus / lien dépenses-actif":[r'\bnexus\b',r'rapport d[’\']assujettissement',r'ratio d[’\']assujettissement',r'num[ée]rateur',r'd[ée]nominateur',r'lien direct.{0,80}(?:actif|logiciel)'],
  "Nature des revenus / concession":[r'revenus? [ée]ligibles?',r'redevance',r'concession',r'sous-concession',r'droit d[’\']utilisation',r'abonnement',r'\bsaas\b'],
  "Ventilation des revenus":[r'ventilation',r'cl[ée] de r[ée]partition',r'revenus? mixtes?',r'co[uû]t de revient',r'co[uû]t\s*\+\s*marge'],
  "Justificatifs / traçabilité":[r'justificatifs?',r'pi[eè]ces?',r'annexes?',r'factures?',r'contrats?',r'pointages?',r'temps de travail',r'tra[cç]abilit[ée]'],
  "Calculs / cohérence chiffrée":[r'erreur de calcul',r'incoh[ée]ren',r'recalcul',r'assiette',r'r[ée]sultat ip\s*box',r'marge'],
  "Formel / procédure":[r'prescription',r'recevabilit[ée]',r'd[ée]lai',r'option',r'formulaire\s*n?[°º]?\s*2468',r'liasse'],
}
APPLIED_REASON_RULES=[
  ("R&D éligible",[
    r"(?:la soci[ée]t[ée]|vous|le contribuable).{0,220}(?:n['’]?(?:expose|justifie|d[ée]montre|[ée]tablit)\s+pas|ne\s+(?:justifie|d[ée]montre|[ée]tablit)\s+pas).{0,180}(?:r\s*&\s*d|recherche et d[ée]veloppement|d[ée]penses? de recherche)",
    r"(?:absence|insuffisance|d[ée]faut).{0,130}(?:r\s*&\s*d|recherche et d[ée]veloppement|d[ée]penses? de recherche)",
    r"(?:d[ée]penses? de (?:r\s*&\s*d|recherche et d[ée]veloppement)).{0,140}(?:non [ée]ligibles?|non justifi[ée]es?|non d[ée]montr[ée]es?)",
  ]),
  ("Originalité / droit d'auteur",[
    r"(?:la soci[ée]t[ée]|vous|les [ée]l[ée]ments (?:fournis|produits)).{0,240}(?:ne\s+(?:d[ée]montre|justifie|caract[ée]rise)\s+pas|n['’]est\s+pas\s+d[ée]montr[ée]e?).{0,160}(?:originalit[ée]|caract[èe]re original)",
    r"d[ée]faut\s+d['’]originalit[ée]",
    r"(?:logiciel|actif).{0,120}(?:non original|n['’]est pas original|ne pr[ée]sente pas.{0,40}originalit[ée])",
  ]),
  ("Justificatifs / traçabilité",[
    r"(?:absence|d[ée]faut|insuffisance).{0,100}(?:justificatifs?|pi[eè]ces?|factures?|contrats?|annexes?)",
    r"(?:justificatifs?|pi[eè]ces?|factures?|contrats?|annexes?).{0,120}(?:non (?:produits?|fournis?|justifi[ée]s?)|manquants?|insuffisants?)",
  ]),
  ("Nature des revenus / concession",[
    r"(?:revenus?|redevances?|concession|licen[cs]es?|abonnements?).{0,180}(?:non [ée]ligibles?|non justifi[ée]s?|ne (?:permet|permettent) pas)",
    r"(?:m[ée]thode d['’]identification des revenus|qualification des revenus).{0,150}(?:injustifi[ée]e?|contest[ée]e?|insuffisante?)",
  ]),
  ("Ventilation des revenus",[
    r"(?:ventilation|cl[ée] de r[ée]partition|allocation).{0,160}(?:non justifi[ée]e?|arbitraire|insuffisante?|contest[ée]e?)",
  ]),
  ("Nexus / lien dépenses-actif",[
    r"(?:nexus|rapport d['’]assujettissement|ratio d['’]assujettissement).{0,180}(?:non justifi[ée]|incorrect|incoh[ée]rent|ne peut [êe]tre retenu)",
    r"(?:lien|rattachement).{0,130}(?:d[ée]penses?|r\s*&\s*d).{0,130}(?:non d[ée]montr[ée]|non justifi[ée]|insuffisant)",
  ]),
  ("Calculs / cohérence chiffrée",[
    r"(?:erreur|incoh[ée]rence|discordance).{0,160}(?:calcul|montant|assiette|r[ée]sultat|chiffrage)",
    r"(?:calcul|chiffrage|montant).{0,140}(?:erron[ée]|incorrect|incoh[ée]rent)",
  ]),
  ("Formel / procédure",[
    r"(?:prescription|irrecevabilit[ée]|forclusion|d[ée]ch[ée]ance)",
    r"(?:option).{0,140}(?:non exerc[ée]e?|absence|irr[ée]guli[èe]re|tardive)",
    r"(?:formulaire\s*n?[°º]?\s*2468|liasse).{0,140}(?:non (?:joint|produit|d[ée]pos[ée])|absence|omission|irr[ée]gularit[ée])",
  ]),
]

_ADVERSE_REASON=re.compile(r"(?:n['’]?(?:est|a|ont|expose|apporte|produit|permet|d[ée]montre|justifie)\s+pas|ne\s+(?:permet|d[ée]montre|justifie|produit|pr[ée]sente)\s+pas|absence\s+de|d[ée]faut\s+de|insuffis(?:ant|ante|amment)|non\s+(?:justifi[ée]|d[ée]montr[ée]|[ée]ligible|produit|fourni)|rejett?e|rejet[ée]e?|refus[ée]e?|maintien\s+du\s+rehaussement|rectification\s+maintenue|contest[ée]e?)",re.I)
_CONDITIONAL_TEMPLATE=re.compile(r"^\s*(?:si|dans l['’]hypoth[èe]se o[uù])\b|si la demande est en partie rejet[ée]e?",re.I)
_DOCTRINE_ONLY=re.compile(r"\b(?:conform[ée]ment|aux termes de|boi-|cour de cassation|code g[ée]n[ée]ral des imp[oô]ts|article\s+\d+)\b",re.I)
_APPLICATION_CUE=re.compile(r"\b(?:la soci[ée]t[ée]|vous|votre|les logiciels? en cause|le contribuable|le dossier|les [ée]l[ée]ments (?:fournis|produits)|l['’]analyse du service)\b",re.I)

def _sentence_units(text:str)->list[str]:
    raw=re.split(r'(?:\r?\n)+|(?<=[.!?])\s+(?=[A-ZÀ-Ý0-9])',str(text or ''))
    out=[]
    for x in raw:
        x=_clean(x)
        if len(x)<25: continue
        if len(x)>900:
            # Preserve local reasoning blocks rather than one page-long OCR run-on sentence.
            parts=[_clean(y) for y in re.split(r'\s*[;:]\s+',x) if len(_clean(y))>=25]
            out.extend(parts or [x[:900]])
        else: out.append(x)
    return out


def _motif_decision_context(text, start, end):
    """Prefer grounds in dispositive/conclusion. A cited argument is not a rejection ground."""
    norm=_ascii(str(text or ''))
    before=norm[:start]
    headings=list(re.finditer(r'(?m)(?:^|\n)\s*(?:conclusion(?:s)?|en consequence|par ces motifs|il est decide|decision|motifs de(?: la)? decision)\s*[:\-]?\s*(?:\n|$)',norm,re.I))
    # A header must precede the passage; do not award conclusion priority because the
    # word 'conclusion' occurs elsewhere in a 150-page file.
    heading=next((m for m in reversed(headings) if m.end()<=start and start-m.end()<5000),None)
    passage=norm[max(0,start-210):min(len(norm),end+400)]
    strong=bool(re.search(r'\b(?:en consequence|des lors|pour ces raisons|au vu de ces elements|par ces motifs|maintien (?:des|de la) rectifications?|motif principal)\b',passage,re.I))
    applied=bool(_ADVERSE_REASON.search(passage)) and bool(_APPLICATION_CUE.search(passage))
    negative_decision=bool(re.search(r'\b(?:rejett?e?|refus[ée]e?|mainten(?:u|ue|ues|us)|ne peut (?:pas )?(?:etre|[ée]tre)|non [ée]ligible|ne saurait)\b',passage,re.I))
    if heading and applied and negative_decision:return 'principal_candidat',.17,'passage relié à la conclusion / au dispositif'
    if applied and negative_decision and strong:return 'secondaire_candidat',.09,'fondement défavorable formulé comme conclusion'
    if applied and negative_decision:return 'argument_a_confirmer',-.06,'objection évoquée ; vérifier si retenue dans la décision'
    return 'mention_contextuelle',-.18,'mention sans fondement de rejet suffisamment établi'


def extract_rejection_motifs(pages,stage_code='',overall_outcome=''):
    """Rank candidate grounds by applied reasoning, not keyword coverage.

    Retains every distinct cited applied ground; documentary context determines
    its role, regardless of rank. Human validation of a precise cited page remains
    indispensable for any learning statistic.
    """
    if overall_outcome=='favorable':return []
    candidates=[]
    def push(page_no,category,passage,confidence,basis,role,decision_note):
        grade='à vérifier' if role in {'argument_a_confirmer','mention_contextuelle'} else 'candidat prioritaire'
        candidates.append({'page':page_no,'category':category,'passage':passage,
                           'confidence':round(max(.25,min(.94,confidence)),2),'basis':basis,
                           'decision_role':role,'decision_note':decision_note,
                           'evidence_grade':grade,'human_validation_required':True})
    for p in pages:
        page_no=int(p.get('page') or 0);text=str(p.get('text') or '');norm=text
        for category,rules in APPLIED_REASON_RULES:
            for rr in rules:
                for m in re.finditer(rr,norm,re.I|re.S):
                    passage=complete_excerpt(norm,m.start(),m.end())
                    if not passage:continue
                    if _CONDITIONAL_TEMPLATE.search(passage):continue
                    if _DOCTRINE_ONLY.search(passage) and not _APPLICATION_CUE.search(passage):continue
                    role,bonus,note=_motif_decision_context(norm,m.start(),m.end())
                    base=.81 if _APPLICATION_CUE.search(passage) else .65
                    push(page_no,category,passage,base+bonus,'analyse des motifs appliqués',role,note)
        for u in _sentence_units(text):
            if _CONDITIONAL_TEMPLATE.search(u) or not _ADVERSE_REASON.search(u) or not _APPLICATION_CUE.search(u):continue
            if _DOCTRINE_ONLY.search(u) and not re.search(r'\b(?:analyse du service|la soci[ée]t[ée]|vous|votre)\b',u,re.I):continue
            matched=[]
            for cat,rules in REJECTION_RULES.items():
                hits=sum(1 for rr in rules if re.search(rr,u,re.I))
                if hits:matched.append((hits,cat))
            if not matched:continue
            hits,cat=sorted(matched,reverse=True)[0]
            if cat=='Formel / procédure' and not re.search(r'\b(?:prescription|irrecev|forclusion|option.{0,80}(?:non|absence|irr[ée]g)|2468.{0,80}(?:non|absence|omission)|liasse.{0,80}(?:non|absence|omission))',u,re.I):continue
            pos=norm.find(_clean(u)[:30]);role,bonus,note=_motif_decision_context(norm,max(0,pos),max(0,pos)+len(u))
            push(page_no,cat,u,min(.79,.62+.05*hits)+bonus,'objection locale à confirmer',role,note)
    rank={'principal_candidat':4,'secondaire_candidat':3,'argument_a_confirmer':2,'mention_contextuelle':1}
    best={}
    for x in candidates:
        key=(x['category'],x['page'],_clean(x['passage']).casefold())
        # Different rules can quote a whole statement and its contained sentence.
        # Keep one such citation, but never merge different facts by their prefix.
        duplicate=next((old for old in best if old[:2]==key[:2] and
                        (old[2] in key[2] or key[2] in old[2])),None)
        cur=best.get(duplicate);order=lambda z:(rank.get(z['decision_role'],0),z['confidence'],len(z['passage']))
        if cur is None or order(x)>order(cur):
            if duplicate is not None:best.pop(duplicate)
            best[key]=x
    ordered=sorted(best.values(),key=lambda x:(-rank.get(x['decision_role'],0),-x['confidence'],x['page'],x['category']))
    return ordered

def extract_risk_axes(pages):
    details=[];axis_scores=Counter();full='\n'.join(p.get('text','') or '' for p in pages)
    for cat,rules in RISK_CATEGORY_RULES.items():
        hits=[];pages_hit=set();negative=0
        for p in pages:
            txt=p.get('text','') or ''
            for rr in rules:
                for m in re.finditer(rr,txt,re.I):
                    pages_hit.add(int(p.get('page') or 0));a=max(0,m.start()-180);b=min(len(txt),m.end()+320);ex=_clean(txt[a:b]);hits.append(ex)
                    low=_ascii(ex);negative+=sum(1 for t in OUTCOME_NEG if _ascii(t) in low)+sum(1 for t in ['insuffisant','non justifi','absence de','ne permet pas','non demontre'] if t in low)
        if not hits:continue
        axis=RISK_AXIS[cat];score=min(100,18+9*len(pages_hit)+4*min(8,len(hits))+7*min(5,negative));axis_scores[axis]+=score
        details.append({'category':cat,'axis':axis,'score':score,'pages':sorted(pages_hit),'mentions':len(hits),'adverse_contexts':negative,'example':max(hits,key=len)[:700]})
    axes=[]
    for axis in ['Technique / éligibilité','Financier / valorisation','Procédural / documentaire']:
        cats=[x for x in details if x['axis']==axis];score=min(100,round(sum(x['score'] for x in cats)/max(1,len(cats)))) if cats else 0
        axes.append({'axis':axis,'score':score,'categories':len(cats),'mentions':sum(x['mentions'] for x in cats),'top_categories':[x['category'] for x in sorted(cats,key=lambda z:z['score'],reverse=True)[:3]]})
    axes.sort(key=lambda x:x['score'],reverse=True);details.sort(key=lambda x:x['score'],reverse=True)
    return {'axes':axes,'categories':details,'dominant_axis':axes[0]['axis'] if axes and axes[0]['score'] else 'Non qualifié'}

def extract_argument_map(pages):
    actor_rules=[
      ('Administration',[r'l[’\']administration (?:consid[èe]re|estime|rel[èe]ve|soutient|indique|fait valoir)',r'le service (?:consid[èe]re|estime|rel[èe]ve|soutient)',r'il vous est (?:indiqu[ée]|rappel[ée])']),
      ('Contribuable',[r'la soci[ée]t[ée] (?:soutient|fait valoir|indique|estime|consid[èe]re)',r'vous (?:soutenez|indiquez|faites valoir)',r'le contribuable (?:soutient|indique|fait valoir)']),
      ('Juridiction',[r'le tribunal (?:consid[èe]re|juge|rel[èe]ve|estime)',r'il r[ée]sulte de ce qui pr[ée]c[èe]de',r'par ces motifs',r'd[ée]cide\s*:'])]
    out=[];seen=set()
    for p in pages:
        txt=p.get('text','') or ''
        for actor,rules in actor_rules:
            for rr in rules:
                for m in re.finditer(rr,txt,re.I):
                    ex=complete_excerpt(txt,m.start(),m.end());
                    if not ex:continue
                    key=(actor,int(p.get('page') or 0),ex[:120])
                    if key in seen:continue
                    seen.add(key);low=_ascii(ex)
                    stance='défavorable' if any(_ascii(x) in low for x in OUTCOME_NEG) else ('favorable' if any(_ascii(x) in low for x in OUTCOME_POS) else 'argument')
                    themes=[]
                    for cat,rules2 in RISK_CATEGORY_RULES.items():
                        if any(re.search(x,ex,re.I) for x in rules2):themes.append(cat)
                    out.append({'actor':actor,'page':int(p.get('page') or 0),'stance':stance,'themes':themes[:3],'excerpt':ex})
    priority={'Juridiction':0,'Administration':1,'Contribuable':2};out.sort(key=lambda x:(priority.get(x['actor'],9),x['page']))
    return out[:30]

def suggest_evidence_gaps(risk,issues,stage_code):
    cats={x['category'] for x in risk.get('categories',[])};gaps=[]
    def add(title,why,examples,priority='utile'):
        if title not in {x['title'] for x in gaps}:gaps.append({'title':title,'why':why,'examples':examples,'priority':priority})
    if 'Originalité / droit d’auteur' in cats:add('Démonstration de l’originalité','Le document traite l’originalité/droit d’auteur. La réponse est plus robuste lorsqu’elle rattache les choix créatifs à des éléments techniques vérifiables.',['architecture commentée','choix de conception non imposés','extraits de code ciblés','historique de conception'],'prioritaire')
    if 'R&D / éligibilité technique' in cats:add('Chaîne de preuve technique','Le document traite R&D/verrous. Il faut relier état de l’art, incertitude, démarche et résultats.',['état de l’art daté','verrous et hypothèses','tests/itérations','résultats et échecs'],'prioritaire')
    if 'Nexus / dépenses qualifiées' in cats:add('Piste d’audit Nexus','Le lien entre dépenses de R&D et actif IP BOX doit être démontrable et réconciliable.',['temps par actif','personnel/projets','sous-traitance qualifiée','réconciliation comptable'])
    if {'Nature des revenus','Ventilation / méthode de valorisation','Calculs / cohérence financière'} & cats:add('Réconciliation de la valorisation','Le document contient un enjeu de nature/ventilation/calcul des revenus IP BOX.',['bridge CA → revenus éligibles','contrats et factures','clé de ventilation justifiée','réconciliation GL/analytique','contrôle arithmétique'],'prioritaire')
    if 'Justificatifs / traçabilité' in cats:add('Pack documentaire de traçabilité','Un risque documentaire est détecté : les assertions doivent pointer vers une pièce et une période.',['index des pièces','matrice affirmation → preuve','version/date/auteur','références de pages'],'prioritaire')
    if 'Procédure / formalisme' in cats or stage_code in {'claim','claim_decision','ta','judgment','proposal'}:add('Sécurisation procédurale','La procédure comporte des délais et actes dont la preuve de date peut être déterminante.',['preuve de dépôt/réception','chronologie des délais','accusés de réception','versions signées'])
    if not gaps:add('Contrôle de complétude','Aucun axe dominant n’est suffisamment qualifié ; vérifier les pièces structurantes avant de tirer un apprentissage.',['objet de la procédure','décision/conclusion','montants','années','service/intervenant'])
    return gaps

def document_quality(pages,core,contacts,issues,finance,risk,args):
    chars=sum(len(p.get('text','') or '') for p in pages);pages_n=max(1,len(pages));ocr=sum(1 for p in pages if 'ocr' in str(p.get('mode','')).lower())
    components={'texte_exploitable':min(100,round(chars/pages_n/12)),'métadonnées':min(100,20*sum(bool(core.get(k)) for k in ('fiscal_years','decision_date','sie','service','case_number'))),'issue_ipbox':100 if any(i.get('issue_code')=='IP_BOX' and i.get('outcome')!='non_qualifie' for i in issues) else (55 if any(i.get('issue_code')=='IP_BOX' for i in issues) else 15),'traçabilité':min(100,15*len(contacts)+12*len(finance)+8*len(args))}
    score=round(.28*components['texte_exploitable']+.24*components['métadonnées']+.28*components['issue_ipbox']+.20*components['traçabilité'])
    return {'score':score,'components':components,'pages':len(pages),'ocr_pages':ocr,'native_pages':len(pages)-ocr,'text_chars':chars,'label':'forte' if score>=75 else ('correcte' if score>=50 else 'à renforcer')}


def _plausible_company(name: str) -> str:
    """Refuse un « nom de société » qui est en réalité un morceau de phrase (extraction hasardeuse d'un considérant)."""
    text = re.sub(r"\s+", " ", str(name or "")).strip(" ,;:-")
    if not text:
        return ""
    words = text.split()
    sentence = re.search(r"\b(?:n['’]ont|pas pour|en principe|pour effet|ci-dessus|susmentionn|conform[ée]ment|attendu|consid[ée]rant|r[ée]gulariser|contribuable)\b", text, re.I)
    if len(words) > 9 or len(text) > 90 or sentence or text[:1].islower() or words[-1].lower() in {"de", "des", "du", "la", "le", "les", "sa", "son", "sur", "et", "ou"}:
        return ""
    return text


def analyze_document(pages,filename):
    from .extraction_quality import summarize_pages, field_sources
    core=extract_core_metadata(pages,filename)
    contacts=extract_contacts(pages)
    stage=extract_stage(pages)
    from .question_intelligence import extract_requests
    questions=extract_requests(pages,stage.get('code',''),filename)
    issues=extract_issue_outcomes(pages)
    zones=extract_decision_zones(pages)

    rank={'affaire suivie par':0,'correspondant':1,'inspecteur des finances publiques':2,'inspecteur principal des finances publiques':3,'supérieur hiérarchique':4,'interlocuteur':5}
    prim=sorted(contacts,key=lambda c:(rank.get(_ascii(c['role']),9),-c.get('confidence',0)))
    inspector=prim[0]['name'] if prim else ''

    overall='non_qualifie'
    ip=next((x for x in issues if x['issue_code']=='IP_BOX'),None)
    process=_process_for_stage(stage['code'])
    pending_stages={
        'rescrit_filed','rescrit_instruction',
        'dic_request','dic_response','dic_exchange','dic_project_rejection','dic_project_response','dic_decision',
        'rpc_filed','rpc_instruction',
        'cf_start','cf_request','cf_proposal','cf_observations','cf_admin_response','cf_rh1','cf_rh2',
        'cf_hierarchical','cf_interlocutor','cf_commission',
    }
    litigation_pending={'ta_filing','ta_registration','ta_memoir','ta_closure_order','ta_hearing','caa_filing','caa_memoir','caa_hearing','ce'}
    terminal_or_decision={'rescrit_decision','rpc_decision','cf_final','cf_collection','cf_collection_notice','ta_judgment','caa_decision','ce_decision','execution'}
    if stage['code'] in pending_stages:
        overall='en_cours'
    elif stage['code'] in litigation_pending:
        overall='contentieux'
    elif stage['code'] in terminal_or_decision and ip and ip.get('outcome')!='non_qualifie':
        overall=ip['outcome']
    elif ip and ip.get('outcome')!='non_qualifie' and stage['code'] in terminal_or_decision:
        overall=ip['outcome']
    else:
        # Fiscal outcome cannot be deduced from isolated keywords quoted in a
        # taxpayer submission, a court filing or a generic legal exposition.
        # An explicitly applied conclusion is required before qualifying it.
        overall='non_qualifie'

    finance=extract_financial_candidates(pages,issues,stage['code'])
    rejection_motifs=extract_rejection_motifs(pages,stage['code'],overall)
    fin_semantics=financial_semantics(stage['code'],overall,pages)
    risk=extract_risk_axes(pages)
    arguments=extract_argument_map(pages)
    gaps=suggest_evidence_gaps(risk,issues,stage['code'])
    quality=document_quality(pages,core,contacts,issues,finance,risk,arguments)
    return {
        **core,
        'algorithm_version':'9.2',
        'extraction_version':'1.0',
        'extraction_quality':summarize_pages(pages),
        'field_sources':field_sources(pages,{'doc_date':core.get('decision_date'),'fiscal_years':core.get('fiscal_years'),
                                           'sie':core.get('sie'),'service':core.get('service'),'inspector':inspector}),
        'question_requests':questions,
        'inspector':inspector,
        'stage_code':stage['code'],
        'stage_label':STAGE_LABELS.get(stage['code'],'À qualifier'),
        'stage_options':STAGE_OPTIONS,
        'stage_confidence':stage['confidence'],
        'stage_basis':stage['basis'],
        'contacts':contacts,
        'issues':issues,
        'decision_zones':zones,
        'financial_candidates':finance,
        'financial_semantics':fin_semantics,
        'rejection_motifs':rejection_motifs,
        'overall_outcome':overall,
        'risk_intelligence':risk,
        'argument_map':arguments,
        'evidence_gaps':gaps,
        'document_quality':quality,
        'analysis_summary':f"{len(contacts)} intervenant(s) · {len(issues)} sujet(s) fiscal(aux) · {len(finance)} montant(s) · {sum(x.get('decision_role') in {'principal_candidat','secondaire_candidat'} for x in rejection_motifs)} proposition(s) de motif à examiner · qualité {quality['score']}/100"
    }

def self_test():
    checks=[]
    def add(name,ok,detail=''):
        checks.append({'name':name,'ok':bool(ok),'detail':str(detail)})
    sample=[
      {'page':1,'text':"""Direction générale des Finances publiques
35414 SAINT MALO CEDEX
Saint-Malo, le 18/12/2024
Objet : Procédure contentieuse / Rejet de votre réclamation
La société a déposé une réclamation contentieuse.
Pour les exercices clos au 31/12/2020, 31/12/2021 et 31/12/2022, la société présentait un résultat bénéficiaire.
Votre demande est refusée pour les raisons exposées ci-après.""",'mode':'native'},
      {'page':2,'text':"""Analyse du service
Dans la mesure où la société n'expose pas de dépenses de recherche et développement éligibles, le ratio d'assujettissement est nécessairement égal à 0.
Votre réclamation est donc rejetée pour les trois années.
Si la demande est en partie rejetée pour défaut de justificatifs : je vous invite à m'adresser une nouvelle réclamation accompagnée des documents demandés.
À compter du jour de réception de cette lettre, vous avez deux mois pour contester cette décision devant le tribunal administratif de Rennes.""",'mode':'native'}
    ]
    a=analyze_document(sample,'decision.pdf')
    yrs=set(x.strip() for x in (a.get('fiscal_years') or '').split(';') if x.strip())
    add('Exercices fiscaux distincts de la date du courrier',yrs=={'2020','2021','2022'},a.get('fiscal_years'))
    add('En-tête DGFiP générique exclu du service',not a.get('service'),a.get('service'))
    add('Décision RPC reconnue',a.get('stage_code')=='rpc_decision',a.get('stage_code'))
    cats={x.get('category') for x in a.get('rejection_motifs') or []}
    add('Motif R&D défavorable sourcé','R&D éligible' in cats,cats)
    add('Boilerplate justificatifs non promu en motif','Justificatifs / traçabilité' not in cats,cats)
    sem=a.get('financial_semantics') or {}
    add('RPC sans IP BOX explicite : ne pas présumer une issue IP BOX',sem.get('mode')=='claim_pending' and not sem.get('cash_outflow') and not sem.get('redressment_risk'),sem)
    explicit=analyze_document([{'page':1,'text':"Objet : IP BOX, article 238 CGI. Décision de rejet de votre réclamation. Le bénéfice du régime de l'article 238 est refusé pour défaut de calcul Nexus."}],'decision.pdf')
    add('Rejet RPC IP BOX explicite sans décaissement',explicit['financial_semantics'].get('mode')=='claim_denied' and not explicit['financial_semantics'].get('cash_outflow'),explicit['financial_semantics'])
    cf=financial_semantics('cf_proposal','en_cours',[{'page':1,'text':'Proposition de rectification avec majoration.'}])
    add('CF = exposition de redressement',cf.get('redressment_risk') and not cf.get('cash_outflow') and cf.get('penalties_explicit'),cf)
    add('Étapes proposées sous forme canonique',any(x.get('value')=='rpc_decision' for x in STAGE_OPTIONS),len(STAGE_OPTIONS))
    return {'ok':all(x['ok'] for x in checks),'passed':sum(1 for x in checks if x['ok']),'total':len(checks),'checks':checks}
