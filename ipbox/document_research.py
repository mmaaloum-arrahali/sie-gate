"""Read-only keyword search of indexed native/OCR pages, with exact source excerpts."""
import re
import unicodedata
from .storage import rows
from .portfolio_scope import active_family_ids
from .procedure_truth import validated_document_years


def fold(value):
    value = unicodedata.normalize('NFKD', str(value or '')).casefold()
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in value if not unicodedata.combining(c))).strip()


def indexed_text(text):
    characters, positions = [], []
    for position, char in enumerate(text):
        for part in unicodedata.normalize('NFKD', char).casefold():
            if unicodedata.combining(part):
                continue
            if part in 'abcdefghijklmnopqrstuvwxyz0123456789':
                characters.append(part); positions.append(position)
            elif characters and characters[-1] != ' ':
                characters.append(' '); positions.append(position)
    while characters and characters[-1] == ' ':
        characters.pop(); positions.pop()
    return ''.join(characters), positions


def search_documents(query, family_ids=None, document_ids=None, fiscal_year='', limit=40, offset=0):
    query = str(query or '').strip()
    if not 2 <= len(query) <= 300:
        raise ValueError('Indiquez de 2 à 300 caractères pour la recherche.')
    terms = list(dict.fromkeys(fold(a or b) for a, b in re.findall(r'"([^"]+)"|(\S+)', query)))
    terms = [t for t in terms if len(t) >= 2]
    if not terms or len(terms) > 12:
        raise ValueError('Indiquez de 1 à 12 mots clés ou expressions entre guillemets.')
    if fiscal_year and not re.fullmatch(r'20\d{2}', str(fiscal_year)):
        raise ValueError('Exercice invalide.')
    active = active_family_ids()
    chosen = active if family_ids is None else active & set(family_ids)
    limit = min(100, max(1, int(limit)))
    offset = min(10000, max(0, int(offset)))
    empty = {'query': query, 'terms': terms, 'items': [], 'total_matches': 0, 'limit': limit, 'offset': offset,
             'indexed_documents': 0, 'unindexed_documents': 0}
    if not chosen or document_ids == []:
        return empty
    params = list(sorted(chosen))
    where = 'c.family_id IN (' + ','.join('?' for _ in params) + ')'
    if document_ids is not None:
        ids = sorted({int(i) for i in document_ids if str(i).isdigit() and int(i) > 0})
        if not ids:
            return empty
        where += ' AND d.id IN (' + ','.join('?' for _ in ids) + ')'
        params.extend(ids)
    data = rows('''SELECT d.id document_id,d.filename,d.analysis_status,d.page_count,c.id case_id,c.family_id,
              c.company,c.validated,c.fiscal_years,p.page_no,p.text,p.extraction_mode
              FROM documents d JOIN cases c ON c.id=d.case_id
              LEFT JOIN document_pages p ON p.document_id=d.id WHERE ''' + where + ' ORDER BY d.id,p.page_no', tuple(params))
    documents = set()
    indexed = set()
    matches = []
    for value in data:
        years = sorted(validated_document_years(value.get('fiscal_years')))
        if fiscal_year and fiscal_year not in years:
            continue
        did = value['document_id']
        documents.add(did)
        text = str(value.get('text') or '')
        if not text.strip():
            continue
        indexed.add(did)
        normalized, positions = indexed_text(text)
        # Word boundaries prevent a short keyword from matching the middle of unrelated words.
        if not all(re.search(r'(?<![a-z0-9])' + re.escape(term) + r'(?![a-z0-9])', normalized) for term in terms):
            continue
        pos = positions[min(normalized.find(term) for term in terms)]
        begin = max(0, pos - 180)
        excerpt = text[begin:begin + 900].strip()
        matches.append({'document_id': did, 'filename': value['filename'], 'family_id': value['family_id'], 'company': value['company'],
                        'page_no': value['page_no'], 'excerpt': excerpt, 'fiscal_years': years,
                        'review_status': 'validated' if value['validated'] else 'to_review',
                        'extraction_mode': value['extraction_mode'], 'analysis_status': value['analysis_status'],
                        'matched_terms': terms, 'source_url': f'/api/documents/{did}/file#page={value["page_no"]}'})
    matches.sort(key=lambda x: (str(x['company'] or '').casefold(), x['document_id'], x['page_no']))
    return {**empty, 'items': matches[offset:offset + limit], 'total_matches': len(matches),
            'indexed_documents': len(indexed), 'unindexed_documents': len(documents - indexed)}
