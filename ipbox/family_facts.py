"""Page-level documentary readings and candidate passages for one dossier."""
import json
import re
from collections import defaultdict

from .document_lessons import TOPICS, load_lessons, normalized_quote
from .document_scope import norm
from .extraction_quality import field_sources
from .storage import rows
from .workspace_overview import _research_document


THEMES = {key: re.compile(pattern) for key, pattern in {
    'nexus': r'\bnexus\b|ratio d.assujettissement',
    'originalite': r'originalite|choix (?:de conception|creatifs)',
    'rd': r'recherche et developpement|travaux de recherche|depenses de recherche',
    'revenus': r'redevances|revenus de (?:concession|licence)|ventilation des revenus',
    'option': r'option.{0,45}article 238|option.{0,35}regime',
    'calcul': r'resultat net|calcul du ratio|prix de revient',
    'justificatifs': r'pieces justificatives|documents justificatifs|justificatifs demandes',
    'procedure': r'proposition de rectification|observations du contribuable|demande de renseignements',
}.items()}
KINDS = {'request':'Demande', 'objection':'Objection', 'response':'Réponse',
         'decision':'Décision', 'procedural_act':'Acte de procédure'}
SIGNALS = {label: re.compile(pattern) for label, pattern in {
    'Demande mentionnée': r'nous vous (?:demandons|prions)|veuillez|il vous est demande',
    'Position exprimée': r'nous (?:considerons|estimons|contestons|maintenons)|(?:le service|la societe) (?:estime|considere|conteste|soutient|maintient)',
    'Transmission mentionnée': r'(?:a|avons) (?:transmis|communique|adresse|fourni)|vous trouverez (?:ci-joint|en annexe)',
    'Élément chiffré': r'\d[\d ,.\u202f]*\s*(?:€|euros?\b|%)',
    'Acte daté mentionné': r'\b(?:du|le|en date du)\s+\d{1,2}(?:[./-]\d{1,2}[./-]\d{2,4}|\s+[a-z]+\s+20\d{2})\b',
}.items()}


FIELDS = {
    'company': 'Société mentionnée', 'service': 'Administration', 'sie': 'SIE',
    'inspector': 'Interlocuteur', 'case_number': 'Référence du dossier',
    'doc_date': 'Date de la pièce', 'fiscal_years': 'Exercices mentionnés',
}

def labelled_lines(text):
    """Keep short headings and attachment lists which sentence splitting misses."""
    in_attachments = False
    for line in (text or '').splitlines():
        quote = normalized_quote(line)
        if len(quote) % 2 == 0 and quote[:len(quote)//2] == quote[len(quote)//2:]:
            quote = quote[:len(quote)//2].strip()
        if not quote:
            in_attachments = False
            continue
        folded = norm(quote)
        if re.search(r'(?:ci.joint|retrouver|transmettons|adressons).{0,80}(?:justificatifs|documents|pieces) suivants?', folded):
            in_attachments = True
            yield 'Demandes et justificatifs', 'Transmission annoncée', quote
        elif in_attachments and re.match(r'^[-•–]+\s*\S', quote):
            yield 'Demandes et justificatifs', 'Pièce annoncée dans l’envoi', quote
        else:
            in_attachments = False
            if re.fullmatch(r'accuse de reception (?:de la requete|du recours|de la reclamation)[ .:]*', folded):
                yield 'Procédure et décisions', 'Accusé de réception', quote
            elif re.fullmatch(r'(?:dossier|affaire|requete)\s+n[°ºo]\s*[:.]?\s*[\w/-]*\d[\w/-]*', folded):
                yield 'Identification et périmètre', 'Référence du dossier', quote


def structured_facts(data, pages, reviews):
    """Only surface excerpts that can still be located on the cited physical page."""
    texts = {p['page_no']: normalized_quote(p['text']) for p in pages}
    def evidence(group, kind, item, excerpt, summary='', status='Extraction à vérifier'):
        quote = normalized_quote(item.get(excerpt))
        page = item.get('page')
        if quote and quote in texts.get(page, ''):
            return dict(page=page, quote=quote, topic=group, kind=kind, summary=summary, status=status)

    values = {k:reviews.get(k, data.get('decision_date' if k=='doc_date' else k)) for k in FIELDS}
    if 'inspectors' in reviews and 'inspector' not in reviews:
        values.pop('inspector',None)
    for key, locations in field_sources(pages, values).items():
        for item in locations:
            summary=str(values[key])
            if key=='fiscal_years':
                summary=', '.join(y for y in dict.fromkeys(re.findall(r'\b20\d{2}\b',summary)) if y in item['passage'])
            yield evidence('Identification et périmètre', FIELDS[key], item, 'passage',
                           summary, 'Champ relu' if key in reviews else 'Extraction à vérifier')
    for key, topic, kind, excerpt in (
            ('argument_map','Arguments des parties','Argument mentionné','excerpt'),
            ('rejection_motifs','Motifs à examiner','Motif proposé','passage'),
            ('financial_candidates','Montants et calculs','Montant mentionné','passage'),
            ('decision_zones','Procédure et décisions','Passage relatif à une décision','excerpt')):
        for item in data.get(key) or []:
            yield evidence(topic,kind,item,excerpt)
    for item in (data.get('question_requests') or {}).get('questions') or []:
        yield evidence('Demandes et justificatifs','Demande relevée',item,'passage')
    for item in data.get('contacts') or []:
        if 'inspectors' in reviews or 'inspector' in reviews:
            continue
        name=normalized_quote(item.get('name'))
        page=item.get('page')
        if name and name in texts.get(page,''):
            yield evidence('Identification et périmètre','Contact mentionné',item,'name',name)


def family_document_analysis(fid):
    all_docs = rows("""SELECT d.id document_id,d.filename,d.sha256,c.family_id,c.id case_id,
        c.fiscal_years,c.source_quality,c.document_type,f.fiscal_scheme,d.analysis_status,d.assignment_status,a.structured_json FROM documents d
        JOIN cases c ON c.id=d.case_id LEFT JOIN curated_document_findings f ON f.document_id=d.id
        LEFT JOIN document_analysis a ON a.document_id=d.id WHERE c.family_id=?
        ORDER BY d.id""", (fid,))
    docs = [d for d in all_docs if d['analysis_status']!='reference_only' and d['assignment_status']!='review_required' and _research_document(d)]
    reviews=defaultdict(dict)
    for r in rows("""SELECT r.* FROM document_field_reviews r JOIN documents d ON d.id=r.document_id
                     JOIN cases c ON c.id=d.case_id WHERE c.family_id=?""",(fid,)):
        reviews[r['document_id']][r['field_key']]=r['reviewed_value']
    by_id = {d['document_id']: d for d in docs}
    pages = defaultdict(list)
    for page in rows("""SELECT p.document_id,p.page_no,p.page_no page,p.text FROM document_pages p
        JOIN documents d ON d.id=p.document_id JOIN cases c ON c.id=d.case_id
        WHERE c.family_id=? ORDER BY p.document_id,p.page_no""", (fid,)):
        if page['document_id'] in by_id:
            pages[page['document_id']].append(page)
    facts = []
    seen = set()
    for entry in load_lessons(docs, pages)['entries']:
        did, page, quote = entry['document_id'], entry['page'], entry['quote']
        seen.add((did, page, entry['topic'], quote))
        facts.append(dict(document_id=did, page=page, topic=TOPICS[entry['topic']], quote=quote,
                          status='Lecture sur pièce', kind=KINDS[entry['kind']], summary=entry.get('summary') or ''))
    for did, seq in pages.items():
        try:
            data=json.loads(by_id[did]['structured_json'] or '{}')
        except (ValueError,TypeError):
            data={}
        for fact in structured_facts(data if isinstance(data,dict) else {},seq,reviews[did]):
            if fact:
                key=(did,fact['page'],fact['kind'],fact['quote'],fact['summary'])
                if key not in seen:
                    seen.add(key)
                    facts.append(dict(document_id=did,**fact))
        for page in seq:
            number = page['page_no']
            for topic, kind, quote in labelled_lines(page['text']):
                key = (did,number,kind,quote)
                if key not in seen:
                    seen.add(key)
                    facts.append(dict(document_id=did,page=number,topic=topic,kind=kind,quote=quote,
                                      status='Extraction à vérifier',summary=''))
            for sentence in re.split(r'(?<=[.!?])\s+', normalized_quote(page['text'])):
                if not 55 <= len(sentence) <= 520:
                    continue
                folded = norm(sentence)
                signal = next((label for label, rule in SIGNALS.items() if rule.search(folded)), '')
                if not signal:
                    continue
                for topic, pattern in THEMES.items():
                    key = (did, number, topic, sentence)
                    if pattern.search(folded) and key not in seen:
                        seen.add(key)
                        facts.append(dict(document_id=did, page=number, topic=TOPICS[topic], quote=sentence,
                                          status='Passage à qualifier', kind=signal, summary=''))
    from .digibot_bridge import fold
    from .document_deadlines import deadline_clauses
    page_text={(did,p['page_no']):p['text'] for did,seq in pages.items() for p in seq}
    for (did,page),text in page_text.items():
        for due,mention,quote in deadline_clauses(text):
            facts.append(dict(document_id=did,page=page,topic='Échéances',kind=mention,quote=quote,
                              status='Échéance à vérifier',summary=due or 'Point de départ à préciser'))
    for item in rows("""SELECT g.* FROM digibot_document_facts g JOIN documents d ON d.id=g.document_id
                        JOIN cases c ON c.id=d.case_id WHERE c.family_id=?""",(fid,)):
        if fold(item['quote']) in fold(page_text.get((item['document_id'],item['page']))):
            facts.append(dict(document_id=item['document_id'],page=item['page'],topic=item['category'],
                              kind='Observation DigiBot',quote=item['quote'],summary=item['observation'],
                              status='Citation retrouvée · analyse à vérifier'))
    covered={x['document_id'] for x in facts}
    coverage=[]
    for d in all_docs:
        did=d['document_id']
        if did in covered:reason='Informations sourcées'
        elif d['assignment_status']=='review_required':reason='Affectation à vérifier'
        elif d['analysis_status']=='reference_only':reason='Pièce de référence'
        elif did not in by_id:reason='Hors périmètre IP BOX'
        elif not any((p['text'] or '').strip() for p in pages[did]):reason='Texte manquant · OCR à vérifier'
        else:reason='Texte disponible · lecture à compléter'
        coverage.append(dict(document_id=did,filename=d['filename'],reason=reason,covered=did in covered))
    return facts,coverage


def family_facts(fid):
    return family_document_analysis(fid)[0]
