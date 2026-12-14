"""Source-checked readings of supplied documents; never a manager validation."""
from collections import defaultdict
import json
import re
import unicodedata

from .procedure_truth import normalize_procedure, year_tokens
from .storage import ROOT

TOPICS = {
    'originalite': 'Originalité du logiciel et choix de conception',
    'rd': 'Travaux de R&D et éléments techniques',
    'nexus': 'Nexus et rattachement des dépenses aux actifs',
    'revenus': 'Revenus de concession et ventilation',
    'calcul': 'Calculs, coûts et rapprochements par exercice',
    'option': 'Option IP BOX et recevabilité',
    'justificatifs': 'Justificatifs ciblés et traçabilité',
    'procedure': 'Délais, recours et étapes de procédure',
}
KINDS = {'request', 'objection', 'response', 'decision', 'procedural_act'}
DECISIONS = {'decision_admin', 'decision_judiciaire', 'jurisprudence_case', 'human_validated_document'}
EXCLUDED = {'CIR', 'CIR/CF', 'CIR/IPBOX_ambigu', 'IS_non_qualifie'}


def normalized_quote(value):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(value or ''))).strip()


def prepare_lessons(records, documents, pages, reviewed_documents=()):
    """Reject unknown sources, changed files, fabricated quotes and wrong speakers."""
    docs = {d['document_id']: d for d in documents}
    page_by = {(did, int(p.get('page') or p.get('page_no') or 0)): normalized_quote(p.get('text'))
               for did, seq in pages.items() for p in seq}
    entries, invalid, seen = [], [], set()
    for record in records:
        d = docs.get(record.get('document_id'))
        if not d:
            continue  # A filtered-out document is not an invalid annotation.
        if record.get('scheme', 'IPBOX') not in {'IPBOX', 'IP_BOX', 'IP BOX'}:
            continue  # An adverse CII branch does not turn an IP BOX win into a partial win.
        quote = normalized_quote(record.get('quote'))
        page = int(record.get('page') or 0)
        kind = record.get('kind')
        document_years = year_tokens(d.get('fiscal_years'))
        entry_years = year_tokens(record.get('fiscal_years')) if record.get('fiscal_years') else document_years
        key = (record.get('document_id'), page, quote, record.get('topic'), kind)
        if key in seen:
            continue
        seen.add(key)
        valid = (kind in KINDS and record.get('topic') in TOPICS and len(quote) >= 40 and
                 entry_years <= document_years and
                 quote in page_by.get((d['document_id'], page), '') and
                 (not record.get('source_sha256') or record['source_sha256'] == d.get('sha256')) and
                 d.get('fiscal_scheme') not in EXCLUDED and
                 not (d.get('source_quality') == 'taxpayer_submission' and kind != 'response') and
                 not (kind == 'decision' and d.get('source_quality') not in DECISIONS))
        if kind == 'decision' and re.search(r'proposition de rectification|observations du contribuable|'
                                           r'réponse aux observations|avis de vérification',
                                           str(d.get('document_type') or ''), re.I):
            valid = False
        if not valid:
            invalid.append({'id': record.get('id'), 'document_id': d['document_id'], 'page': page})
            continue
        entries.append({**record, 'quote': quote, 'page': page, 'family_id': d['family_id'],
                        'case_id': d.get('case_id'), 'filename': d.get('filename') or '',
                        'company': d.get('company') or '', 'years': sorted(entry_years),
                        'fiscal_years': ';'.join(sorted(entry_years)),
                        'procedure': normalize_procedure(d.get('procedure_type')),
                        'inspector': d.get('inspector') or '', 'sie': d.get('sie') or '',
                        'direction': d.get('service') or '', 'document_date': d.get('doc_date') or '',
                        'document_role': d.get('document_type') or '',
                        'source_quality': d.get('source_quality') or '',
                        'validation': 'lecture_documentaire_assistant'})
    reviewed = {r['document_id']: r for r in reviewed_documents if r.get('document_id') in docs}
    return {'entries': entries, 'invalid': invalid, 'reviewed_documents': reviewed}


def load_lessons(documents, pages):
    records, reviewed = [], []
    for path in sorted((ROOT / 'data' / 'document_lessons').glob('*.json')):
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        records.extend(data.get('records') or [])
        reviewed.extend(data.get('reviewed_documents') or [])
    return prepare_lessons(records, documents, pages, reviewed)


def topic_summaries(entries):
    groups = defaultdict(list)
    for entry in entries:
        groups[entry['topic']].append(entry)
    order = {'decision': 0, 'objection': 1, 'response': 2, 'request': 3, 'procedural_act': 4}
    return [{'key': topic, 'title': TOPICS[topic], 'family_count': len({e['family_id'] for e in seq}),
             'entries': sorted(seq, key=lambda e: (order[e['kind']], e.get('company', ''), e.get('id', '')))}
            for topic, seq in sorted(groups.items(), key=lambda item: (-len({e['family_id'] for e in item[1]}), item[0]))]


def document_positions(entries):
    """Count documentary acts, not final procedural successes or closed families."""
    decisions = defaultdict(set)
    other = defaultdict(set)
    for entry in entries:
        if entry['kind'] == 'decision':
            decisions[entry.get('act_id') or entry['document_id']].add(entry.get('outcome') or '')
        else:
            other[entry['kind']].add(entry['document_id'])
    favorable = partial = unfavorable = 0
    for outcomes in decisions.values():
        if outcomes == {'favorable'}:
            favorable += 1
        elif outcomes == {'defavorable'}:
            unfavorable += 1
        elif 'favorable_partiel' in outcomes or {'favorable', 'defavorable'} <= outcomes:
            partial += 1
    return {'favorable': favorable, 'partial': partial, 'unfavorable': unfavorable,
            'objections': len(other['objection']), 'responses': len(other['response']),
            'requests': len(other['request']), 'documents': len({e['document_id'] for e in entries})}
