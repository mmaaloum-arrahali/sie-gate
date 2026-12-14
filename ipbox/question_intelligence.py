from __future__ import annotations

"""Strict evidence-only thematisation of information requests during DIC/CF.

No reference to a theme is counted unless the document *asks* for an item.
Observations, taxpayer responses and judgments are not turned into questions.
All signals remain proposals pending human review.
"""
import re
import unicodedata
from collections import defaultdict

_REQUEST = re.compile(
    r"\b(?:veuillez|merci de|nous (?:vous )?(?:demandons|prions)|"
    r"vous (?:êtes|etes) (?:pri[ée]s?|invit[ée]s?)|"
    r"(?:nous |me )?(?:communiquer|transmettre|produire|fournir|justifier|pr[ée]ciser|"
    r"d[ée]tailler|faire parvenir|mettre [àa] (?:notre|ma) disposition|adresser)|"
    r"(?:pi[èe]ces|documents|justificatifs) (?:suivants?|demand[ée]s?))\b",re.I)
_RECIPIENT_REQUEST = re.compile(
    r'\b(?:veuillez|merci de|je vous (?:prie|demande)|nous (?:vous )?(?:demandons|prions)|'
    r'vous (?:êtes|etes) (?:pri[ée]s?|invit[ée]s?)|bien vouloir|'
    r'(?:pi[èe]ces|documents|justificatifs) (?:suivants?|demand[ée]s?))\b', re.I)
_CONTACT_OR_CHANNEL = re.compile(
    r'\b(?:me tiens|se tient|vous pouvez prendre contact|adh[ée]rer [àa] ce mode|'
    r'plateforme ESCALE|envois soient adress[ée]s en copie|s[ée]curit[ée] et confidentialit[ée] des transmissions)\b', re.I)
_THEMES={
    'Technique · originalité': r'\b(?:originalit[ée]|droit d.auteur|code source|architecture logicielle|choix de conception|logiciel original)\b',
    'Technique · nature des travaux': r'\b(?:r\s*&\s*d|recherche et d[ée]veloppement|verrou|incertitude|[ée]tat de l.art|prototyp|innovation|travaux techniques|travaux de recherche)\b',
    'Juridique / contractuel': r'\b(?:contrats?|licences?|concession|avenant|cgv|factures?|droit d.utilisation|droits conc[ée]d[ée]s)\b',
    'Comptabilité / traçabilité': r'\b(?:balance|grand livre|journaux?|comptabilit[ée]|comptable|fichiers? des [ée]critures|fec\b|liasse|rapprochement|pi[èe]ces justificatives)\b',
    'Finance · revenus / ventilation': r'\b(?:revenus?|chiffre d.affaires|ventilation|r[ée]partition|prestations? annexes?|maintenance|h[ée]bergement|support|prix global)\b',
    'Finance · calculs / dépenses / Nexus': r'\b(?:calcul|ratio nexus|nexus|r[ée]sultat net|d[ée]penses?|assiette|co[uû]ts?|taux r[ée]duit|m[ée]thode de valorisation)\b',
}
_ISSUES={
    'IP_BOX':r'\b(?:ip\s*box|ipbox|article\s*238\b|nexus|r[ée]gime de faveur des actifs incorporels)\b',
    'CIR':r'\b(?:cir\b|cr[ée]dit d.imp[oô]t recherche|244\s*quater\s*b)\b',
    'CII':r'\b(?:cii\b|cr[ée]dit d.imp[oô]t innovation|244\s*quater\s*b\s*ii)\b',
    'AUTRE':r'\b(?:tva\b|cotisation sur la valeur ajout[ée]e|taxe sur les salaires|cr[ée]dit d.imp[oô]t m[ée]tier|contribution [ée]conomique)\b',
}

def _ascii(value: str) -> str:
    s=unicodedata.normalize('NFKD',str(value or ''))
    return ''.join(c for c in s if not unicodedata.combining(c)).lower()

def _paragraphs(text: str):
    """Keep complete paragraphs; never manufacture a truncated quote."""
    # Hard newlines in PDF extraction are often layout wrapping. Boundaries at
    # double newlines or full-stop sentence endings prevent arbitrary slicing.
    t=str(text or '').replace('\r','\n')
    for block in re.split(r'\n\s*\n',t):
        block=re.sub(r'(?<![.!?:;])\n(?!\s*[•\-])',' ',block)
        block=re.sub(r'\s+',' ',block).strip()
        if not block:continue
        # A contact offer and a subsequent request can share a PDF paragraph.
        # Keep their exact sentences distinct so the offer is never counted.
        if _CONTACT_OR_CHANNEL.search(block):
            for part in re.split(r'(?<=[.!?])\s+',block):
                if _CONTACT_OR_CHANNEL.search(part):
                    match=_RECIPIENT_REQUEST.search(part)
                    if match and not re.search(r'ESCALE|mode d.[ée]change',part,re.I):
                        yield part[match.start():].strip()
                elif len(part)>35:
                    yield part.strip()
        elif len(block)<=550:
            yield block
        else:
            for part in re.split(r'(?<=[.!?])\s+(?=[A-ZÀ-Ÿ])',block):
                if len(part)<=550 and len(part)>35: yield part.strip()

def fiscal_scope(text: str, context: str=''):
    found=[k for k,p in _ISSUES.items() if re.search(p,text,re.I)]
    # Source-title scope may be used only if no explicit mentions in the passage.
    if not found and context:
        found=[k for k,p in _ISSUES.items() if re.search(p,context,re.I)]
    return found or ['PÉRIMÈTRE NON PRÉCISÉ']


def _list_requests(text):
    """Preserve complete PDF list items only after an explicit request introduction."""
    marker = re.compile(r'^\s*(?:\d{1,2}[).]|[•+*\-])\s+')
    closing = re.compile(r'^\s*(?:Je (?:vous|me)|Vous pouvez|Afin de traiter|[ÀA] d[ée]faut|'
                         r'L[’\']Inspect|POUR NOUS|Direction|R[ée]ception)', re.I)
    intro = []
    current = []
    active = False
    context = ''
    items = []
    def flush():
        passage = re.sub(r'\s+', ' ', ' '.join(current)).strip()
        if 40 <= len(passage) <= 1600:
            items.append((passage, context))
    for line in str(text or '').splitlines():
        if marker.match(line):
            if not active:
                context = ' '.join(intro)[-2000:]
                if not _REQUEST.search(context) or not context.rstrip().endswith(':'):
                    intro.append(line)
                    continue
                active = True
            flush()
            current = [line]
        elif active and closing.match(line):
            flush()
            current = []
            active = False
            intro = [line]
        elif active:
            current.append(line)
        else:
            intro.append(line)
    if active:
        flush()
    return items

def extract_requests(pages,stage_code='',filename=''):
    stage=str(stage_code or '').lower()
    title=_ascii(filename)
    request_stage=stage in {'dic_request','cf_request','cf_start','rpc_instruction'} or bool(re.search(r'avis.de.v[ée]rification|demande.d.information|demande.de.renseignements|demande.de.justificatifs',stage,re.I))
    request_title=bool(re.search(r'demande.d.information|demande.de.(?:pi[èe]ces|justificatifs)|avis.de.v[ée]rification|demande.de.renseignements',title,re.I))
    if not request_stage and not request_title:
        return {'applicable':False,'questions':[],'summary':[],'status':'hors demande DIC / CF'}
    # Only explicit fiscal wording of the *request*, or an unambiguous file title,
    # qualifies the fiscal scope. A CF can be general despite mentioning IP BOX later.
    scope_context=filename if len(filename)<180 else ''
    questions=[];seen=set()
    for p in pages or []:
        text=str(p.get('text') or '')
        if not text.strip():continue
        listed=_list_requests(text)
        paragraphs=[(part,scope_context,False) for part in _paragraphs(text)
                    if not any(passage in part for passage,_ in listed)]
        paragraphs.extend((passage,context,True) for passage,context in listed)
        for paragraph,request_context,is_list in paragraphs:
            if re.match(r"\s*Je vous prie d[’']agr[ée6]er\b", paragraph, re.I):continue
            if len(paragraph)<40 or not is_list and not _RECIPIENT_REQUEST.search(paragraph):continue
            # The title and boilerplate describing hypothetical rights are not demands.
            if re.search(r'\b(?:la doctrine|la jurisprudence|le tribunal|le contribuable soutient|le r[ée]gime pr[ée]voit)\b',paragraph,re.I):continue
            themes=[theme for theme,pattern in _THEMES.items() if re.search(pattern,paragraph,re.I)]
            if not themes:themes=['Autres éléments demandés']
            if len(paragraph)>(1600 if is_list else 520) or len(paragraph)<40:continue
            pg=int(p.get('page') or p.get('page_no') or 0)
            k=(pg,_ascii(paragraph)[:130]);
            if k in seen:continue
            seen.add(k)
            questions.append({'page':pg,'passage':paragraph,'themes':themes[:3],
                  'dispositifs':fiscal_scope(paragraph,request_context),
                  'confidence':'à confirmer','validation':'proposition_non_validee',
                  'provenance':'demande explicite lue dans la pièce'})
            if len(questions)>=40:break
        if len(questions)>=40:break
    counts=defaultdict(set)
    for item in questions:
        for theme in item['themes']:
            counts[theme].add(item['page'])
    return {'applicable':True,'questions':questions,'summary':[
      {'theme':k,'passages':len(v)} for k,v in sorted(counts.items(),key=lambda kv:-len(kv[1]))],
      'status':'questions proposées, à vérifier sur le PDF' if questions else 'aucune demande exploitable identifiée',
      'method':'Les thèmes décrivent les informations effectivement demandées, jamais une cause de rejet ou une règle applicable à tous les dossiers.'}


def question_dashboard(region: str=''):
    """Case-independent documentary observatory; suggestions, never published lessons."""
    import json
    from .storage import rows
    from .analytics import family_worklist
    families={x['family_id']:x for x in family_worklist('')}
    docs=rows("""SELECT a.document_id,a.stage_code,a.structured_json,c.family_id,d.filename
                  FROM document_analysis a JOIN documents d ON d.id=a.document_id
                  JOIN cases c ON c.id=d.case_id
                  ORDER BY a.document_id""")
    review_map={x['signature']:x for x in rows('SELECT signature,verdict,reviewer,reviewed_at FROM document_question_reviews')}
    items=[];unindexed=[];uniq=set()
    for d in docs:
        fid=d['family_id'];family=families.get(fid)
        if not family:continue
        if region and (family.get('region') or '')!=region: continue
        try: structured=json.loads(d['structured_json'] or '{}')
        except Exception: structured={}
        dat=structured.get('question_requests')
        if dat is None:
            pages=rows('SELECT page_no page,text FROM document_pages WHERE document_id=? ORDER BY page_no',(d['document_id'],))
            dat=extract_requests(pages,d.get('stage_code') or '',d.get('filename') or '')
        if not dat.get('applicable'):continue
        if not dat.get('questions'):
            unindexed.append({'document_id':d['document_id'],'family_id':fid,'company':family.get('company') or family.get('company_display'),'filename':d['filename']})
        for x in dat.get('questions') or []:
            for theme in x.get('themes') or []:
                for scheme in x.get('dispositifs') or ['PÉRIMÈTRE NON PRÉCISÉ']:
                    key=(fid,d['document_id'],x['page'],theme,scheme)
                    if key in uniq:continue
                    uniq.add(key)
                    items.append({'family_id':fid,'company':family.get('company') or family.get('company_display'),
                                  'region':family.get('region') or '', 'sie':family.get('sie') or '',
                                  'document_id':d['document_id'],'filename':d['filename'],
                                  'page':x['page'],'theme':theme,'scheme':scheme,'passage':x['passage'],
                                  'signature':question_signature(d['document_id'],x['page'],theme,scheme,x['passage']),
                                  'validation':'non validé'})
                    item=items[-1]
                    rev=review_map.get(item['signature'])
                    if rev:item['validation']=rev['verdict'];item['reviewer']=rev['reviewer']
    themes=defaultdict(set)
    for x in items:
        if x['validation']=='confirmed':themes[(x['theme'],x['scheme'])].add(x['family_id'])
    summaries=[{'theme':theme,'scheme':scheme,'families':len(fids)} for (theme,scheme),fids in themes.items()]
    summaries.sort(key=lambda x:(-x['families'],x['theme'],x['scheme']))
    return {'region':region,'proposals':sum(x['validation']=='non validé' for x in items),'validated':sum(x['validation']=='confirmed' for x in items),'families':len({x['family_id'] for x in items}),
            'themes':summaries,'items':items[:120],'needs_reading':unindexed[:80],
            'method_note':'Seules les questions explicitement formulées dans les pièces DIC/CF lisibles sont proposées. Les thèmes, dispositifs et extraits ne deviennent des connaissances qu’après contrôle humain. Un document scanné non lisible reste à revoir; aucune question n’est inventée.'}


def question_signature(document_id,page,theme,scheme,passage):
    import hashlib
    raw='|'.join(map(str,(document_id,page,theme,scheme,passage)))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def review_question(document_id,signature,verdict,note,reviewer):
    """Verify exact provenance before allowing a human-confirmed thematic signal."""
    from .storage import db,row,rows,log
    if verdict not in {'confirmed','dismissed'}:
        raise ValueError('Statut de revue non autorisé')
    if len(str(note or '').strip())<12:
        raise ValueError('Justification de 12 caractères requise')
    doc=row('SELECT d.id,a.stage_code,d.filename,c.family_id FROM documents d '
            'JOIN cases c ON c.id=d.case_id '
            'JOIN document_analysis a ON a.document_id=d.id WHERE d.id=?',(document_id,))
    if not doc:raise LookupError('Document sans analyse exploitable')
    pages=rows('SELECT page_no page,text FROM document_pages WHERE document_id=? ORDER BY page_no',(document_id,))
    source=extract_requests(pages,doc.get('stage_code') or '',doc.get('filename') or '')
    selected=None
    for x in source.get('questions') or []:
        for theme in x.get('themes') or []:
            for scheme in x.get('dispositifs') or []:
                if question_signature(document_id,x['page'],theme,scheme,x['passage'])==signature:
                    selected=(x,theme,scheme)
    if selected is None:
        raise ValueError('Demande introuvable dans la pièce d’origine, relancer l’analyse')
    x,theme,scheme=selected
    with db() as con:
        con.execute('INSERT INTO document_question_reviews '
                    '(signature,document_id,family_id,page_no,theme,scheme,passage,verdict,reviewer,reviewer_note) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?) '
                    'ON CONFLICT(signature) DO UPDATE SET verdict=excluded.verdict,reviewer=excluded.reviewer,'
                    'reviewer_note=excluded.reviewer_note,reviewed_at=CURRENT_TIMESTAMP',
                    (signature,document_id,doc['family_id'],x['page'],theme,scheme,x['passage'],verdict,str(reviewer or ''),note))
    log('document_request_reviewed','document',str(document_id),{'signature':signature,'verdict':verdict,'theme':theme,'scheme':scheme})
    return {'ok':True,'verdict':verdict,'document_id':document_id,'family_id':doc['family_id']}
