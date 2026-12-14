"""Conservative, source-based fiscal-year qualification.

A year appearing in an administrative document may be a document date, a legal
reference, a Nexus lookback year or the fiscal exercise in dispute.  Only a
stated fiscal scope can be promoted to ``concerned``.  Results are proposals,
not user-confirmed assignments.
"""
from __future__ import annotations
import re
import unicodedata
from pathlib import Path

YEAR = re.compile(r'(?<!\d)(20(?:1\d|2\d|3\d))(?!\d)')
DATE = re.compile(r'(?<!\d)(?:[0-3]?\d)[./-](?:[01]?\d)[./-](20\d{2})(?!\d)')

def norm(text):
    text=unicodedata.normalize('NFKD',str(text or '').lower())
    return ''.join(c for c in text if not unicodedata.combining(c)).replace('’',"'")

def _dispositif(text):
    t=norm(text)
    result=[]
    if re.search(r'\b(?:ip\s*box|article\s*238|taux\s*reduit)\b',t):result.append('IP_BOX')
    if re.search(r'\b(?:cir|credit\s+d.impot\s+recherche)\b',t):result.append('CIR')
    if re.search(r'\b(?:cii|credit\s+d.impot\s+innovation)\b',t):result.append('CII')
    return result or ['NON_QUALIFIE']

def analyze_year_scope(pages, filename='', document_date=''):
    """Return only years supported by *local* fiscal anchors.

    Important: a letter dated 2025 about IS 2021 is about exercise 2021, not
    2025; statute/Nexus lookback years are not fiscal scope evidence.
    """
    evidence=[]
    # Adjacent year series e.g. "exercices 2021 et 2022".
    scope_patterns=[
       r'\b(?:(?:au\s+titre\s+des?\s+|relatif(?:s|ves?)?\s+aux?\s+|concernant\s+(?:les?|l.)\s*)(?:exercices?|annees?)|exercices?|annees?\s+(?:fiscales?|litigieuses?|visees?))\s+(?:fisca(?:l|ux)\s+)?(?:clos\s+en\s+|clotures?\s+en\s+|litigieux\s+|concernes?\s+|vises?\s+)?(?P<years>20\d{2}(?:\s*(?:,|/|;|et|a|à|au)\s*20\d{2}){0,5})',
       r'\b(?:IS|CIR|CII)\s*(?:des?\s+)?(?P<years>20\d{2}(?:\s*(?:,|/|et)\s*20\d{2}){0,4})(?!\d)',
       r'\bau\s+titre\s+d[eu]\s+l[.\']?(?:exercice|annee)\s+(?:clos\s+en\s+)?(?P<years>20\d{2})',
       r'\b(?:exercices?|annees?)\s+clos\s+(?:le|au)\s+(?:[0-3]?\d)[./-](?:[01]?\d)[./-](?P<years>20\d{2})',
       r'\b(?:exercices?|annees?)\s+(?:du|de l.annee)\s+(?P<years>20\d{2})',
       r'\b(?:demande|reclamation|requete)\s+(?:cir|cii|ip.?box|de restitution|contentieuse)?\s*(?:porte|concerne|vise)\s+(?:sur\s+)?l[.\']annee\s+(?P<years>20\d{2})',
    ]
    patterns=[re.compile(x,re.I) for x in scope_patterns]
    for p in pages:
        page=int(p.get('page') or 0)
        text=str(p.get('text') or '')
        # Collapse whitespace but never couple distant pages.
        text=re.sub(r'\s+',' ',norm(text))
        for pat in patterns:
            for m in pat.finditer(text):
                fragment=m.group(0)
                years=YEAR.findall(m.group('years'))
                # Reject malformed numbers such as IS 20120 and OCR-overlaid date stamps.
                if re.match(r'(?:is|cir|cii)\s*20\d{3}',text[m.start():m.end()+1]):continue
                before=text[max(0,m.start()-160):m.start()]
                after=text[m.end():m.end()+160]
                neighborhood=before[-80:]+fragment+after[:100]
                # Reject sections reproducing a statutory provision or Nexus
                # historical capture. They are NOT the litigated exercises.
                ref=bool(re.search(r'\b(?:recapture|article\s+238|loi\s+n[°o]|doctrine|boi-|exercices? anterieurs|a compter du|1er janvier 2019|rapport d.assujettissement)\b',fragment))
                # Explicit year at the end of a date (not a closing date) is
                # not an exercise even inside a long sentence mentioning IS.
                for year in years:
                    if ref:continue
                    # Page headers/stamps can splice '2025' after '2020,'.
                    # The second year of a multi-year series must be close
                    # enough to the first or independently evidenced.
                    if len(years)>1 and (max(map(int,years))-min(map(int,years)))>3 and year!=years[0]:continue
                    src=text[max(0,m.start()-55):min(len(text),m.end()+95)]
                    evidence.append({'year':year,'role':'exercice_concerne_candidat','page':page,
                         'passage':src[:200].strip(),'dispositifs':_dispositif(text[max(0,m.start()-350):m.end()+150]),
                         'reason':'année adjacente à un libellé fiscal explicite'})
    unique=[];seen=set()
    for e in evidence:
        key=(e['year'],e['page'],e['passage'][:90])
        if key not in seen:seen.add(key);unique.append(e)
    # In litigation briefs the dispositive scope sometimes restricts a broader
    # factual history. Prefer the explicit *limitation du litige* wording.
    all_text=' '.join(norm(p.get('text') or '') for p in pages[:4]);all_text=re.sub(r'\s+',' ',all_text)
    principal=[]
    # Explicit delimitations supersede earlier history and even acknowledged
    # errors of transcription in a party's pleading.
    limitation=re.search(r'(?:present litige (?:etant|est) limite|litige (?:est|se trouve) limite|litige porte exclusivement sur|demande est limitee aux exercices)\b.{0,70}',all_text)
    if limitation:
        limited=all_text[limitation.end():limitation.end()+330]
        principal.extend(re.findall(r'\b(?:exercice clos (?:le )?(?:[0-3]?\d)\s+(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\s+|exercice clos en |annee )(?P<year>20\d{2})\b',limited))
        if not principal:
            # The year follows a day/month in the claim's requested relief.
            principal.extend(re.findall(r'\b(?:exercice clos le )?[0-3]?\d\s+(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\s+(20\d{2})\b',limited))
    principal=sorted(set(principal))
    # Repeated closing dates form an explicit list of fiscal exercises, even
    # though each year follows a calendar date (e.g. 'exercices clos au
    # 31/12/2020, 31/12/2021 et 31/12/2022').
    for page in pages:
        txt=re.sub(r'\s+',' ',norm(page.get('text') or ''))
        for m in re.finditer(r'\bexercices? clos (?:au|le)\s+(?:[0-3]?\d)[/.-](?:[01]?\d)[/.-]20\d{2}(?:\s*(?:,|et|/)\s*(?:[0-3]?\d)[/.-](?:[01]?\d)[/.-]20\d{2})+',txt):
            yrs=re.findall(r'[0-3]?\d[/.-][01]?\d[/.-](20\d{2})',m.group())
            for yr in yrs:
                key=(yr,int(page.get('page') or 0),m.group()[:90])
                if key not in seen:
                    seen.add(key);unique.append({'year':yr,'role':'exercice_concerne_candidat','page':int(page.get('page') or 0),
                       'passage':m.group()[:200],'dispositifs':_dispositif(txt[max(0,m.start()-130):m.end()+100]),
                       'reason':'liste explicite des exercices clos'})
    # Strong evidence may live on later pages, but if there are scope anchors
    # in the opening 3 pages, prefer those over generic examples in appendices.
    early=[e for e in unique if e['page'] <= 3]
    source=early if early else unique
    years=principal or sorted({e['year'] for e in source})
    by={}
    for e in source:
        if e['year'] not in years:continue
        for d in e['dispositifs']:by.setdefault(d,set()).add(e['year'])
    return {'concerned_years_candidates':years,'by_dispositif':{k:sorted(v) for k,v in by.items()},
            'evidence':unique[:100], 'document_date':document_date,'filename':Path(filename).name,
            'requires_human_review':True,'scope_status':'a_confirmer' if years else 'non_identifie',
            'warnings':['Aucun exercice fiscal formellement identifié : affectation manuelle requise'] if not years else []}
