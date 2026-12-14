"""Read-only dashboard projection over the existing canonical workspace sources."""
from collections import defaultdict

from .analytics import family_worklist
from .document_lessons import TOPICS, load_lessons
from .finance import BUCKETS, _value, financial_rows, portfolio_kpis
from .scope_policy import classify_device
from .scope_research import EXCLUDED_SCHEMES, _norm
from .storage import rows


def _research_document(document):
    devices = set(classify_device(' '.join(str(document.get(k) or '')
                       for k in ('filename', 'document_type')))['devices'])
    return document.get('fiscal_scheme') not in EXCLUDED_SCHEMES and not (
        devices & {'CIR', 'CII'} and 'IP BOX' not in devices)


def build_overview(families, *, finance=None, financials=None, documents=None,
                   pages=None, lessons=None, cards=None, alerts=None, pending_motifs=None,
                   role='consultant'):
    """Project supplied snapshots; None denotes an unavailable source, [] an empty one.

    Lessons must already have passed load_lessons' exact source/page validation.
    Documents/indexing count physical files, actors distinct values on in-scope pieces.
    """
    result = dict(portfolio=None, finance=None, documents=None, learning=None,
                  actors=None, quality=None)
    # One canonical dossier per identity; keep the first snapshot consistently.
    if families is not None:
        unique = {}
        for family in families:
            unique.setdefault(family['family_id'], family)
        families = list(unique.values())
    family_ids = {f['family_id'] for f in families} if families is not None else None
    if families is not None:
        documented = sum(f.get('has_probative_document') in (True, 1) or
                         (f.get('probative_document_count') or 0) > 0 for f in families)
        result['portfolio'] = {
            'families': len(family_ids),
            'active': sum(f.get('lifecycle') == 'en_cours' for f in families),
            'priority': sum(bool((f.get('priority') or {}).get('required_now')) or
                            (f.get('priority') or {}).get('band') in {'haute', 'critique'}
                            for f in families),
            'without_probative': len(families) - documented,
            'documented': documented,
        }
    if finance is not None:
        amounts = {k['key']: k.get('amount') for k in finance.get('kpis', [])}
        known = ({f['family_id'] for f in financials if f.get('money_known')}
                 & family_ids) if financials is not None and family_ids is not None else None
        result['finance'] = {key: amounts.get(key) for key in
                             ('tracked', 'active', 'secured', 'adverse', 'contested')}
        result['finance'].update(known_families=len(known) if known is not None else None,
            unknown_families=len(family_ids - known) if known is not None else None)
    if documents is not None:
        result['documents'] = {
            'total': len(documents),
            'indexed': sum(any(str(p.get('text') or '').strip()
                              for p in pages.get(d['document_id'], []))
                           for d in documents) if pages is not None else None,
            'analyzed': sum(bool(d.get('structured_analysis')) for d in documents),
            'unassigned': sum(not d.get('family_id') for d in documents),
            'needs_review': sum(d.get('analysis_status') == 'review' and not d.get('validated')
                                for d in documents),
        }
        if pending_motifs is not None:
            result['documents']['pending_motifs'] = pending_motifs
    if documents is not None and family_ids is not None:
        scoped = [d for d in documents if d.get('family_id') in family_ids and _research_document(d)]
        result['actors'] = {key: len({_norm(d.get(field)) for d in scoped if _norm(d.get(field))})
                            for key, field in (('inspectors', 'inspector'), ('sies', 'sie'),
                                               ('directions', 'service'))}
        if lessons is not None:
            document_ids = {d['document_id'] for d in scoped}
            readings = [e for e in lessons if e.get('family_id') in family_ids
                        and e.get('document_id') in document_ids and e.get('topic') in TOPICS]
            grouped = defaultdict(list)
            for entry in readings:
                grouped[entry['topic']].append(entry)
            result['learning'] = {
                'readings': len(readings),
                'documents': len({e['document_id'] for e in readings}),
                'topics': [{'key': key, 'label': TOPICS[key],
                            'families': len({e['family_id'] for e in entries}),
                            'readings': len(entries)}
                           for key, entries in sorted(grouped.items(),
                               key=lambda item: (-len({e['family_id'] for e in item[1]}), item[0]))],
                'published': sum(c.get('validated') == 1 for c in cards) if cards is not None else None,
            }
    if role in {'manager', 'admin'} and alerts is not None:
        result['quality'] = {'open_alerts': sum(a.get('status') not in
                             {'resolved', 'dismissed', 'closed'} for a in alerts)}
    return result


def overview_payload(role='consultant', scoped_families=None):
    """Load independently so one unavailable source does not blank the dashboard."""
    errors = {}
    def fetch(section, loader):
        try:
            return loader()
        except Exception:
            errors[section] = 'source_unavailable'
            return None

    families = fetch('portfolio', family_worklist) if scoped_families is None else scoped_families
    scoped = scoped_families is not None
    ids = tuple(f['family_id'] for f in scoped_families) if scoped else ()
    marks = ','.join('?' for _ in ids) or 'NULL'
    financials = fetch('finance_coverage', financial_rows)
    if scoped:
        if financials is not None:
            owned = set(ids)
            financials = [r for r in financials if r['family_id'] in owned]
        finance = {'kpis':[{'key':key,'amount':round(sum(_value(r,key) for r in financials),2)}
                           for key in BUCKETS]} if financials is not None else None
    else:
        finance = fetch('finance', portfolio_kpis)
    documents = fetch('documents', lambda: rows('''
        SELECT d.id document_id,d.case_id,d.filename,d.sha256,d.analysis_status,
               d.assignment_status,c.family_id,c.validated,c.inspector,c.sie,c.service,
               c.document_type,c.source_quality,c.fiscal_years,c.procedure_type,c.company,
               c.doc_date,f.fiscal_scheme,
               EXISTS(SELECT 1 FROM document_analysis da WHERE da.document_id=d.id) structured_analysis
        FROM documents d LEFT JOIN cases c ON c.id=d.case_id
        LEFT JOIN curated_document_findings f ON f.document_id=d.id''' + (f' WHERE c.family_id IN ({marks})' if scoped else ''), ids))
    def load_pages():
        pages = defaultdict(list)
        query = 'SELECT p.document_id,p.page_no page,p.text FROM document_pages p'
        if scoped:
            query += f' JOIN documents d ON d.id=p.document_id JOIN cases c ON c.id=d.case_id WHERE c.family_id IN ({marks})'
        for page in rows(query+' ORDER BY p.document_id,p.page_no', ids):
            pages[page['document_id']].append(page)
        return pages
    pages = fetch('indexing', load_pages)
    lessons = fetch('learning', lambda: load_lessons(
        [d for d in documents if _research_document(d)], pages)['entries']) if documents is not None and pages is not None else None
    cards = None if scoped else fetch('published', lambda: rows('SELECT validated FROM knowledge_cards WHERE validated=1'))
    pending_motifs = None if scoped else fetch('pending_motifs', lambda: sum(
        row['n'] for row in rows("SELECT COUNT(*) n FROM evidence_proposals WHERE status='proposed'")
    ))
    # This query must never run for a consultant, even when that profile's result is cached.
    alerts = fetch('quality', lambda: rows('SELECT status FROM scope_quality_alerts')) if role in {'manager', 'admin'} else None
    result = build_overview(families, finance=finance, financials=financials, documents=documents,
                            pages=pages, lessons=lessons, cards=cards, alerts=alerts,
                            pending_motifs=pending_motifs, role=role)
    if errors:
        result['errors'] = errors
    return result
