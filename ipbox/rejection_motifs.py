"""Read-only, lossless projection of all documented rejection observations.

Observation IDs are the counting grain. Navigation themes never split a source
observation and monetary attribution is deliberately outside this projection.
"""
from collections import defaultdict
import re

from .motif_taxonomy import FAMILIES, UNQUALIFIED, project_motif, rejection_classification
from .procedure_truth import normalize_procedure, validated_document_years
from .storage import rows

REJECTION_AXES = (*FAMILIES, UNQUALIFIED)
METHOD = ('Chaque observation confirmée compte une fois dans un seul axe. '
          'Un dossier peut comporter plusieurs motifs, y compris dans le même axe. '
          'Les thèmes de lecture conservent les objets cités sans créer de motif supplémentaire. '
          'Les pièces de contexte sont distinguées des sources précisément rattachées. '
          'Les montants ne sont pas ventilés entre ces observations.')


def _id(value):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
        return number if number > 0 and str(number) == str(value) else None
    except (TypeError, ValueError):
        return None


def _in_scope(item, year='', procedure=''):
    return (not year or str(year) in validated_document_years(item.get('fiscal_years'))) and (
        not procedure or bool(normalize_procedure(procedure)) and
        normalize_procedure(item.get('procedure_type')) == normalize_procedure(procedure))


def _project(item):
    result = dict(item)
    classification = result.get('rejection_classification')
    if not isinstance(classification, dict) or classification.get('axis') not in REJECTION_AXES:
        override = result.get('rejection_axis_override', result.get('rejection_axis')) or ''
        classification = rejection_classification(result.get('category'), result.get('submotive'),
                                                 result.get('fact'), override if override in FAMILIES else '')
    result.update(source_category=result.get('source_category') or result.get('category') or '',
                  navigation=result.get('navigation') or project_motif(result.get('category'), result.get('submotive'), result.get('fact')),
                  rejection_axis=classification['axis'], rejection_classification=classification,
                  classification_basis=classification['basis'], classification_reason=classification['reason'])
    return result


def summarize_rejection_motifs(observations, *, year='', procedure=''):
    """Summarize an already document-qualified set, retaining every original ID.

    The caller supplies documentary qualification (or uses the bulk reader below).
    Explicit draft/rejected states and rows without observation IDs are excluded.
    Comparable callers may supply exact `document_ids` instead of `documents`.
    """
    unique = {}
    for item in observations or []:
        mid = _id(item.get('id', item.get('motive_id')))
        if mid is None or mid in unique or item.get('human_status', 'confirmed') != 'confirmed':
            continue
        if not _in_scope(item, year, procedure):
            continue
        unique[mid] = {**_project(item), 'id': mid}
    evidence = [unique[mid] for mid in sorted(unique)]
    axis_ids = {axis: [] for axis in REJECTION_AXES}
    groups = {}
    source_ids, context_ids, case_ids = set(), set(), set()
    for item in evidence:
        mid, axis = item['id'], item['rejection_axis']
        axis_ids[axis].append(mid)
        label = item['navigation']['group']
        group = groups.setdefault(label, {'label': label, 'observation_ids': [], 'source_categories': [], 'axes': []})
        group['observation_ids'].append(mid)
        if item['source_category'] not in group['source_categories']:
            group['source_categories'].append(item['source_category'])
        if axis not in group['axes']:
            group['axes'].append(axis)
        if item.get('case_id'):
            case_ids.add(str(item['case_id']))
        for did in item.get('document_ids') or []:
            if _id(did):
                (context_ids if item.get('document_link_basis') == 'case_context' else source_ids).add(_id(did))
        for document in item.get('documents') or []:
            did = _id(document.get('id'))
            if did:
                (context_ids if document.get('role') == 'context' or item.get('document_link_basis') == 'case_context' else source_ids).add(did)
        for document in item.get('context_documents') or []:
            if _id(document.get('id')):
                context_ids.add(_id(document['id']))
    return {'observation_count': len(evidence), 'observation_ids': sorted(unique),
            'group_count': len(groups), 'axis_count': sum(bool(axis_ids[axis]) for axis in FAMILIES),
            'unqualified_count': len(axis_ids[UNQUALIFIED]),
            'source_count': len(source_ids), 'source_document_ids': sorted(source_ids),
            'context_document_count': len(context_ids), 'context_document_ids': sorted(context_ids),
            'source_case_ids': sorted(case_ids),
            'axes': [{'axis': axis, 'observation_count': len(mids), 'observation_ids': mids}
                     for axis, mids in axis_ids.items() if mids],
            'groups': [{**group, 'observation_count': len(group['observation_ids'])} for group in groups.values()],
            'observations': evidence, 'scope': {'year': str(year or ''), 'procedure': normalize_procedure(procedure) if procedure else ''},
            'method': METHOD}


def confirmed_rejection_observations(year='', procedure='', family_ids=None):
    """Bulk read of adverse reviewed documentary observations in the exact scope."""
    selected = None if family_ids is None else sorted({str(fid) for fid in family_ids if fid})
    if selected == []:
        return []
    condition = '' if selected is None else ' AND c.family_id IN (' + ','.join('?' for _ in selected) + ')'
    raw = rows("""SELECT c.family_id,c.id case_id,c.fiscal_years,c.procedure_type,c.outcome document_outcome,
            m.id,m.category,m.submotive,m.importance,m.fact,m.pages,m.source_file,m.rejection_axis,m.evidence_id,m.human_status,
            ep.document_id evidence_document_id
        FROM motif_observations m JOIN cases c ON c.id=m.case_id
        LEFT JOIN evidence_proposals ep ON ep.id=m.evidence_id
        WHERE m.human_status='confirmed' AND c.validated=1 AND c.outcome IN ('defavorable','mixte','favorable_partiel')
          AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin','imported_unreviewed')
          AND EXISTS(SELECT 1 FROM documents d WHERE d.case_id=c.id)
          AND c.family_id IS NOT NULL AND COALESCE(m.category,'')<>''""" + condition + ' ORDER BY m.id', tuple(selected or []))
    raw = [item for item in raw if _in_scope(item, year, procedure)]
    if not raw:
        return []
    documents = defaultdict(list)
    # One bulk document lookup; no per-family or per-observation queries.
    for document in rows('SELECT d.id,d.case_id,d.filename FROM documents d JOIN cases c ON c.id=d.case_id WHERE c.family_id IS NOT NULL' + condition,
                         tuple(selected or [])):
        documents[document['case_id']].append({'id': document['id'], 'filename': document.get('filename') or '',
                                             'url': f"/api/documents/{document['id']}/file"})
    result = []
    for item in raw:
        attachments = documents[item['case_id']]
        linked = [doc for doc in attachments if doc['id'] == item.get('evidence_document_id')]
        basis = 'evidence_proposal'
        if not linked:
            name = re.split(r'[/\\]', str(item.get('source_file') or '').strip())[-1].casefold()
            linked = [doc for doc in attachments if name and re.split(r'[/\\]', doc['filename'])[-1].casefold() == name]
            basis = 'source_file'
        precise_ids = {doc['id'] for doc in linked}
        if not linked:
            linked, basis = attachments, 'case_context'
        projected = _project({**item, 'rejection_axis_override': item.get('rejection_axis') or ''})
        result.append({**projected, 'document_link_basis': basis,
                       'documents': [{**doc, 'role': 'context' if basis == 'case_context' else 'evidence'} for doc in linked],
                       'context_documents': [{**doc, 'role': 'context'} for doc in attachments if precise_ids and doc['id'] not in precise_ids]})
    return result
