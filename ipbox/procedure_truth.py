"""Projection canonique non destructive des voies procédurales par exercice.

La qualification d'un exercice ne se déduit JAMAIS de la présence d'une voie
sur la même famille, ni de la date d'un courrier. Les sources d'origine sont
conservées et les signaux financiers restent distincts des preuves.
"""
from __future__ import annotations

import re
from typing import Any

from .journey_engine import build_family_journeys

PROCESS_TYPES = ('RESCRIT', 'CF', 'DIC', 'RPC', 'CONTENTIEUX')
LABELS = {'RESCRIT': 'Rescrit', 'CF': 'Contrôle fiscal', 'DIC': 'DIC',
          'RPC': 'RPC', 'CONTENTIEUX': 'Contentieux TA / CAA'}
ALIASES = {
    'rescrit': 'RESCRIT', 'cf': 'CF', 'control': 'CF',
    'controle_fiscal': 'CF', 'contrôle fiscal': 'CF', 'controle fiscal': 'CF',
    'dic': 'DIC', 'rpc': 'RPC', 'reclamation_contentieuse': 'RPC',
    'réclamation contentieuse': 'RPC', 'contentieux': 'CONTENTIEUX',
    'ta': 'CONTENTIEUX', 'caa': 'CONTENTIEUX',
    'contentieux / ta': 'CONTENTIEUX', 'contentieux ta / caa': 'CONTENTIEUX',
}


def normalize_procedure(value: str) -> str:
    name = str(value or '').strip().lower()
    return ALIASES.get(name, name.upper() if name.upper() in PROCESS_TYPES else '')


def year_tokens(value: Any) -> set[str]:
    return set(re.findall(r'(?<!\d)20\d{2}(?!\d)', str(value or '')))


def validated_document_years(value: str) -> set[str]:
    """Exact list of tax years, excluding prose with unrelated contextual years."""
    raw = str(value or '').strip()
    if not raw:
        return set()
    norm = re.sub(r'\b(?:FY|EXERCICES?|IS)\s*[:=]?\s*', '', raw, flags=re.I)
    norm = re.sub(r'(?<!\d)\d{1,2}[/-]\d{1,2}[/-](20\d{2})(?!\d)', r'\1', norm)
    residue = re.sub(r'20\d{2}', '', norm)
    if re.sub(r'[\s;,/|&+–—-]', '', residue):
        return set()
    return year_tokens(norm)


def _source_tier(event: dict) -> str:
    if event.get('financial_anchor'):
        return 'financial_reconciliation'
    if event.get('synthetic_anchor'):
        return 'structured_tracker'
    if event.get('documents') or event.get('source_tier') in ('validated_document', 'document', 'human_validated_document'):
        return 'document_link'
    return 'operational_event'


def annual_procedures(journey: dict, year: str, validated_cases: list[dict] | None = None) -> list[dict]:
    """Return only process instances explicitly carrying `year`.

    A validated document may strengthen the evidence status only if its own
    procedure type AND its own fiscal years match the process and year.
    The creation/date of an event never supplies its fiscal year.
    """
    target = str(year or '').strip()
    if not re.fullmatch(r'20\d{2}', target):
        return []
    validated_cases = validated_cases or []
    result = []
    for proc in journey.get('processes') or []:
        ptype = normalize_procedure(proc.get('type'))
        if ptype not in PROCESS_TYPES or target not in {str(y) for y in proc.get('years') or []}:
            continue
        evidence = [e for e in proc.get('events') or []
                    if target in year_tokens(e.get('fiscal_years'))]
        evidences = sorted({_source_tier(e) for e in evidence})
        verified_documents = [c for c in validated_cases
                              if c.get('validated') and
                              target in validated_document_years(c.get('fiscal_years')) and
                              normalize_procedure(c.get('procedure_type')) == ptype]
        # 'confirmed' means the document itself names this process and fiscal year;
        # it is NOT a confirmation of the substantive tax merits.
        status = 'confirmed' if verified_documents else 'inferred'
        result.append({
            'process_id': proc.get('id'), 'type': ptype, 'label': LABELS[ptype],
            'fiscal_year': target, 'status': status,
            'evidence_basis': 'validated_document' if verified_documents else
                              ('operational_year_link' if 'operational_event' in evidences
                               else ('financial_reconciliation' if 'financial_reconciliation' in evidences
                                     else 'structured_tracker')),
            'case_ids': sorted({str(c.get('id')) for c in verified_documents}),
            'source_record_ids': sorted({int(sid) for e in evidence for sid in (e.get('source_record_ids') or []) if str(sid).isdigit()}),
            'event_ids': sorted({int(e.get('id')) for e in evidence
                                 if str(e.get('id') or '').isdigit() and int(e['id']) > 0}),
            'warning': '' if verified_documents else 'Rattachement annuel issu du suivi, à confirmer par les pièces.',
        })
    return result


def year_procedure_membership(family_id: str, fiscal_year: str, procedure: str,
                              journey: dict | None = None, validated_cases: list[dict] | None = None) -> dict:
    """Intersection famille × exercice × instance; no family-wide inheritance."""
    ptype = normalize_procedure(procedure)
    if not ptype or not re.fullmatch(r'20\d{2}', str(fiscal_year or '')):
        return {'family_id': family_id, 'year': str(fiscal_year or ''), 'type': ptype,
                'status': 'disputed', 'process_ids': [],
                'reason': 'Type de procédure ou exercice non qualifié.'}
    model = journey if journey is not None else build_family_journeys(family_id)
    matches = [x for x in annual_procedures(model, fiscal_year, validated_cases) if x['type'] == ptype]
    return {
        'family_id': family_id, 'year': str(fiscal_year), 'type': ptype,
        'status': ('confirmed' if any(x['status'] == 'confirmed' for x in matches)
                   else 'inferred' if matches else 'absent'),
        'process_ids': [x['process_id'] for x in matches], 'instances': matches,
        'reason': ('Procédure explicitement liée à cet exercice.' if matches else
                   'Aucune voie de cette nature rattachée à cet exercice dans le parcours canonique.'),
    }


def family_year_matrix(family_id: str, journey: dict | None = None,
                       validated_cases: list[dict] | None = None) -> dict:
    model = journey if journey is not None else build_family_journeys(family_id)
    years = sorted({str(y) for p in model.get('processes') or []
                    for y in (p.get('years') or []) if re.fullmatch(r'20\d{2}', str(y))})
    return {year: annual_procedures(model, year, validated_cases) for year in years}


def annual_disagreements(family_id: str, year: str, annual_links: list[dict],
                         source_records: list[dict] | None = None) -> list[dict]:
    """Flag differing explicit year/procedure source assertions; never resolve automatically."""
    from .storage import rows
    if source_records is None:
        source_records = rows('SELECT id,source_name,procedure_type,fiscal_years,status FROM source_records WHERE family_id=? AND COALESCE(is_current,1)=1', (family_id,))
    actual = {x['type'] for x in annual_links}
    evidence = []
    for sr in source_records:
        if year not in year_tokens(sr.get('fiscal_years')):
            continue
        ptype = normalize_procedure(sr.get('procedure_type'))
        if not ptype or ptype in actual:
            continue
        evidence.append({'source_record_id': sr.get('id'), 'source_name': sr.get('source_name') or '',
                         'asserted_procedure': ptype, 'annual_linked_procedures': sorted(actual),
                         'status': 'à_arbitrer', 'reason': 'Qualification annuelle de suivi absente du parcours canonique.'})
    return evidence
