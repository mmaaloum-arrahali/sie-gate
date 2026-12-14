"""Resolve documentary evidence and numbered exchanges against journey instances."""
from collections import defaultdict
from .procedure_truth import normalize_procedure, validated_document_years


def orchestrate_evidence(processes, documents, steps, year=''):
    by_type = defaultdict(set)
    years = {}
    by_document = defaultdict(set)
    by_source = defaultdict(set)
    for process in processes:
        pid = process['id']
        by_type[normalize_procedure(process['type'])].add(pid)
        years[pid] = set(map(str, process.get('years') or []))
        for event in process.get('events') or []:
            for doc in event.get('documents') or []:
                by_document[doc['id']].add(pid)
            if event.get('source_record_id'):
                by_source[event['source_record_id']].add(pid)

    assigned_docs = defaultdict(list)
    assigned_rounds = defaultdict(list)
    pending_docs, pending_rounds = [], []
    for doc in documents:
        if not doc.get('validated'):
            continue
        fiscal = validated_document_years(doc.get('fiscal_years') or doc.get('case_years'))
        if year and year not in fiscal:
            continue
        direct = by_document.get(doc['document_id'])
        candidates = direct or by_type[normalize_procedure(doc['procedure_type'])]
        candidates = {pid for pid in candidates if (not year or year in years[pid])
                      and (not fiscal or not years[pid] or fiscal & years[pid])}
        if len(candidates) == 1:
            assigned_docs[next(iter(candidates))].append(doc)
        else:
            pending_docs.append(doc['filename'])

    groups = defaultdict(list)
    for step in steps:
        if not year or str(step['fiscal_year']) == year:
            groups[(step['procedure_type'], str(step['fiscal_year']), step['device'], step['round_number'])].append(step)
    for (kind, fiscal, device, number), entries in groups.items():
        candidates = {pid for pid in by_type[normalize_procedure(kind)] if fiscal in years[pid]}
        for step in entries:
            for index, field in ((by_document, 'document_id'), (by_source, 'source_record_id')):
                matches = index.get(step.get(field))
                if matches:
                    candidates &= matches
        group = dict(procedure_type=kind, fiscal_year=fiscal, device=device, number=number,
                     entries=[{k: step.get(k) for k in ('id','label','question','response','date','document_id')} for step in entries])
        if len(candidates) == 1:
            assigned_rounds[next(iter(candidates))].append(group)
        else:
            pending_rounds.append(group)
    return assigned_docs, assigned_rounds, pending_docs, pending_rounds
