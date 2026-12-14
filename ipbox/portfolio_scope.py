"""Shared active IP BOX registry; raw source rows remain available as evidence."""
from collections import defaultdict

from .storage import rows
from .scope_policy import is_ipbox_record, cf_scope_context, classify_device


def _independent_ipbox_families(candidates):
    """A credit-only tracker cannot erase an independently established IP BOX case."""
    if not candidates:
        return set()
    included = set()
    positive_cases = set()
    for case in rows('SELECT id,family_id,document_type,source_file FROM cases WHERE validated=1'):
        if case['family_id'] not in candidates:
            continue
        scope = classify_device(' '.join(str(case.get(key) or '') for key in ('document_type','source_file')))
        if 'IP BOX' in scope['devices']:
            included.add(case['family_id'])
            positive_cases.add(case['id'])
    for financial in rows('SELECT family_id,source_type,source_quality,source_case_id,source_record_id,ipbox_result FROM case_year_financials'):
        if financial['family_id'] not in candidates:
            continue
        human = any(str(financial.get(key) or '').startswith('human') for key in ('source_type','source_quality'))
        independent_result = financial.get('source_record_id') is None and financial.get('ipbox_result') is not None
        if human or independent_result or financial.get('source_case_id') in positive_cases:
            included.add(financial['family_id'])
    tables = {item['name'] for item in rows("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('sg_decisions','sg_steps'):
        if table in tables:
            included.update(item['family_id'] for item in rows(f'SELECT family_id,device FROM {table}')
                            if item['family_id'] in candidates and is_ipbox_record(item))
    return included


def scope_registry(records=None):
    original = list(records) if records is not None else rows('SELECT * FROM source_records WHERE family_id IS NOT NULL')
    eligible, excluded_ids = [], set()
    included_families, excluded_families = set(), set()
    contexts = defaultdict(list)
    for item in original:
        fid = item.get('family_id')
        if not is_ipbox_record(item):
            excluded_ids.add(item.get('id'))
            if fid:
                excluded_families.add(fid)
            continue
        if item.get('source_name') == 'SUIVI_OPERATIONNEL_PRIORITAIRE' and item.get('is_current') == 0:
            continue
        eligible.append(item)
        if fid:
            included_families.add(fid)
            context = cf_scope_context(item)
            if context['devices']:
                context['source_row'] = item.get('source_row')
                context['fiscal_years'] = item.get('fiscal_years') or ''
                contexts[fid].append(context)
    excluded_families -= included_families
    excluded_families -= _independent_ipbox_families(excluded_families)
    return {'records': eligible, 'excluded_record_ids': excluded_ids,
            'excluded_family_ids': excluded_families,
            'cf_context_by_family': dict(contexts)}


def active_family_ids():
    registry = scope_registry()
    return {item['id'] for item in rows('SELECT id FROM case_families')} - registry['excluded_family_ids']
