"""Geographic precedents: portfolio context separated from validated evidence."""
from collections import defaultdict

from .analytics import family_worklist
from .learning_insights import city_key
from .admin_units import normalize_sie, is_departement_label
from .procedure_truth import normalize_procedure, year_tokens, validated_document_years, family_year_matrix
from .journey_engine import bulk_journey_inputs, build_family_journeys
from .storage import rows
from .activity import catalogue, matches_activity


def _case_in_scope(case, procedure, year):
    return ((not procedure or normalize_procedure(case.get('procedure_type')) == procedure)
            and (not year or year in validated_document_years(case.get('fiscal_years'))))


def _annual_context(family, cases, procedure, year, journey):
    """Annual links come from an explicit process or the document's own fields."""
    reviewed = [c for c in cases if c.get('validated') and c.get('has_document')]
    matrix = family_year_matrix(family['family_id'], journey=journey, validated_cases=reviewed)
    for case in reviewed:
        ptype = normalize_procedure(case.get('procedure_type'))
        if not ptype:
            continue
        for fiscal_year in validated_document_years(case.get('fiscal_years')):
            # A reviewed PDF remains useful even before a procedural event is linked.
            if not any(p['type'] == ptype for p in matrix.get(fiscal_year, [])):
                matrix.setdefault(fiscal_year, []).append({'type': ptype, 'status': 'confirmed',
                                                           'case_ids': [str(case['id'])]})
    matches = {y: [p for p in links if not procedure or p['type'] == procedure]
               for y, links in matrix.items() if not year or y == year}
    matches = {y: links for y, links in matches.items() if links}
    matching_years = sorted(matches)
    if not procedure and not year:
        known_years = year_tokens(family.get('years'))
        matching_years = sorted(set(matching_years) | known_years)
    status = ('confirmed' if any(p['status'] == 'confirmed' for links in matches.values() for p in links)
              else 'inferred' if matching_years else 'none')
    reason = ('Procédure et exercice explicitement portés par une pièce relue.' if status == 'confirmed'
              else 'Rattachement issu du parcours ou du suivi, à confirmer par les pièces.' if status == 'inferred'
              else 'Aucun rattachement annuel explicite dans ce périmètre.')
    return matching_years, {'status': status, 'reason': reason, 'years': matching_years}


def _validated_context(procedure, year):
    ptype = normalize_procedure(procedure)
    if procedure and not ptype:
        raise ValueError('Procédure inconnue.')
    if year and (not str(year).isdigit() or len(str(year)) != 4):
        raise ValueError('Exercice attendu sur quatre chiffres.')
    return ptype, str(year or '')


def _family_cohort(procedure, year, exclude='', family_filter=None, city_filter=None, shared=None):
    """Read canonical membership once, before presentation limits or facet counts."""
    shared = {} if shared is None else shared
    if 'families' not in shared:shared['families']=family_worklist()
    families=shared['families']
    family_ids = {f['family_id'] for f in families}
    cases_by_family = defaultdict(list)
    for case in rows('''SELECT c.id,c.family_id,c.procedure_type,c.fiscal_years,c.validated,c.service_city,
                              EXISTS(SELECT 1 FROM documents d WHERE d.case_id=c.id) AS has_document
                       FROM cases c'''):
        if case['family_id'] in family_ids:
            cases_by_family[case['family_id']].append(case)
    manual_cities = {f['id']: str(f['manual_city']).strip()
                     for f in rows("SELECT id,manual_city FROM case_families WHERE manual_city<>''")
                     if str(f['manual_city']).strip()}
    selected = []
    for family in families:
        fid = family['family_id']
        if fid == exclude:
            continue
        if family_filter is not None and not family_filter(family):
            continue
        family_cases = cases_by_family[fid]
        lanes = {normalize_procedure(p) for p in family.get('process_lanes', [])}
        lanes.update(normalize_procedure(c.get('procedure_type')) for c in family_cases if c.get('validated'))
        for flag, lane in (('has_control', 'CF'), ('has_dic', 'DIC'), ('has_claim', 'RPC')):
            if family.get(flag):
                lanes.add(lane)
        if procedure and procedure not in lanes:
            continue
        scoped_cases = [c for c in family_cases if c.get('validated') and _case_in_scope(c, procedure, year)]
        cities_by_key = {city_key(c['service_city']): c['service_city']
                         for c in scoped_cases if city_key(c.get('service_city'))}
        manual = manual_cities.get(fid)
        if manual:
            cities_by_key = {city_key(manual): manual}
        if city_filter is not None and not city_filter(cities_by_key):
            continue
        selected.append((family, {'cities': sorted(cities_by_key.values(), key=str.casefold),
                                  'city_basis': 'manual_family' if manual else 'validated_case' if cities_by_key else 'missing'}))

    if selected and (procedure or year) and 'inputs' not in shared:shared['inputs']=bulk_journey_inputs()
    prefetched=shared.get('inputs')
    annual=shared.setdefault('annual',{})
    annual_selected = []
    for family, context in selected:
        fid = family['family_id']
        if fid not in annual:
            journey = build_family_journeys(fid, prefetched=prefetched.get(fid), origins_only=True) if prefetched is not None else {'processes': []}
            annual[fid] = _annual_context(family, cases_by_family[fid], procedure, year, journey)
        matching_years, membership = annual[fid]
        if year and not matching_years:
            continue
        annual_selected.append((family, {**context, 'matching_years': matching_years, 'annual_membership': membership}))
    annual_selected.sort(key=lambda item: str(item[0].get('company', '')).casefold())
    return annual_selected, manual_cities


def administrative_summaries(families):
    """Count distinct dossiers by their documented administrative city and region."""
    cohort, _ = _family_cohort('', '', shared={'families': families})
    groups, membership = {}, {}
    documents = defaultdict(list)
    for doc in rows('''SELECT d.id,d.filename,c.family_id,c.service_city,c.document_type,c.doc_date FROM documents d
                       JOIN cases c ON c.id=d.case_id WHERE c.validated=1 ORDER BY c.doc_date DESC,d.id'''):
        documents[doc['family_id']].append(doc)
    for family, context in cohort:
        region = family.get('region') or ''
        scopes = [('department' if is_departement_label(city) and city_key(city) not in {'paris','mayenne','vienne','creuse','doubs'} else 'city',
                   city_key(region), city_key(city), city) for city in context['cities']]
        if region:
            scopes.append(('region', '', city_key(region), region))
        keys = []
        for kind, region_key, place_key, name in scopes:
            key = kind, region_key, place_key
            group = groups.setdefault(key, dict(kind=kind, name=name, dossiers=0, lanes={}, members=[], documents=[]))
            group['dossiers'] += 1
            for lane in set(family.get('process_lanes') or []) - {'Non qualifié',''}:
                group['lanes'][lane] = group['lanes'].get(lane,0) + 1
            group['members'].append({'id':family['family_id'], 'name':family['company'], 'lanes':family.get('process_lanes') or []})
            for doc in documents[family['family_id']]:
                if kind=='region' or context['city_basis']=='manual_family' or city_key(doc['service_city'])==place_key:
                    group['documents'].append({'id':doc['id'],'company':family['company'],'filename':doc['filename'],
                                               'type':doc['document_type'],'date':doc['doc_date']})
            keys.append(key)
        membership[family['family_id']] = keys
    return {fid: [groups[k] for k in keys] for fid, keys in membership.items()}


def related_cases(scope_type, scope_value, *, procedure='', year='', region='', city='', sie='',
                  sector='', activity='', naf_version='', exclude='', limit=20, rank_context=None, shared=None):
    if scope_type not in {'region', 'city', 'sie', 'sector', 'activity'} or not str(scope_value).strip():
        raise ValueError('Renseignez une région, une ville ou un SIE.')
    ptype, year = _validated_context(procedure, year)

    def family_filter(family):
        return ((scope_type != 'region' or family.get('region') == scope_value)
                and (scope_type != 'sie' or normalize_sie(family.get('sie')) == normalize_sie(scope_value))
                and (scope_type not in {'sector', 'activity'} or matches_activity(
                    family.get('activity'), sector=scope_value if scope_type == 'sector' else '',
                    activity=scope_value if scope_type == 'activity' else ''))
                and (not region or family.get('region') == region)
                and (not sie or normalize_sie(family.get('sie')) == normalize_sie(sie))
                and matches_activity(family.get('activity'), sector, activity, naf_version))

    def city_filter(cities):
        return ((scope_type != 'city' or city_key(scope_value) in cities)
                and (not city or city_key(city) in cities))

    annual_selected, manual_cities = _family_cohort(ptype, year, exclude, family_filter, city_filter, shared)
    if rank_context is not None:
        from .mission_comparables import relevance_sort_key
        annual_selected.sort(key=lambda item:relevance_sort_key({**item[0],**item[1]},rank_context))
    limited = annual_selected[:max(1, min(50, int(limit)))]
    ids = [family['family_id'] for family, _ in limited]
    documents, motifs = defaultdict(list), defaultdict(list)
    if ids:
        marks = ','.join('?' for _ in ids)
        city_targets = [city_key(v) for v in (scope_value if scope_type == 'city' else '', city) if v]
        for document in rows(f'''SELECT d.id,d.filename,c.id case_id,c.family_id,c.fiscal_years,
                                       c.procedure_type,c.validated,c.service_city
                                FROM documents d JOIN cases c ON c.id=d.case_id
                                WHERE c.family_id IN ({marks}) ORDER BY d.id''', tuple(ids)):
            if not _case_in_scope(document, ptype, year):
                continue
            if city_targets and document['family_id'] not in manual_cities and any(
                    city_key(document.get('service_city')) != target for target in city_targets):
                continue
            documents[document['family_id']].append({'id': document['id'], 'filename': document['filename'],
                'case_id': str(document['case_id']), 'years': sorted(validated_document_years(document.get('fiscal_years'))),
                'validated': bool(document['validated'])})
        for motif in rows(f'''SELECT m.id,m.category,m.submotive,m.fact,m.pages,m.case_id,m.evidence_id,m.rejection_axis,
                                     m.source_file,c.family_id,c.fiscal_years,c.procedure_type,ep.document_id AS evidence_document_id
                              FROM motif_observations m JOIN cases c ON c.id=m.case_id
                              LEFT JOIN evidence_proposals ep ON ep.id=m.evidence_id
                              WHERE c.validated=1 AND m.human_status='confirmed' AND c.outcome='defavorable'
                                AND COALESCE(c.source_quality,'') NOT IN
                                    ('taxpayer_submission','procedure_admin','imported_unreviewed')
                                AND c.family_id IN ({marks}) ORDER BY m.id''', tuple(ids)):
            supporting = [d for d in documents[motif['family_id']]
                          if d['case_id'] == str(motif['case_id']) and d['validated']]
            link_basis='case_context'
            if motif.get('evidence_document_id') is not None:
                supporting = [d for d in supporting if d['id'] == motif['evidence_document_id']]
                link_basis='evidence_proposal'
            elif motif.get('source_file'):
                basename = str(motif['source_file']).replace('\\', '/').rsplit('/', 1)[-1].casefold()
                named = [d for d in supporting if str(d['filename']).casefold() == basename]
                if named:link_basis='source_file'
                # Older hand-entered observations have no evidence_id. A lone
                # reviewed attachment on that exact case survives a file rename;
                # several unnamed attachments would leave the source ambiguous.
                supporting = named or (supporting if len(supporting) == 1 else [])
            if not supporting:
                continue
            motifs[motif['family_id']].append({k: motif.get(k, '') for k in
                ('id', 'case_id', 'category', 'submotive', 'fact', 'pages','rejection_axis','fiscal_years','procedure_type','evidence_id','source_file')} |
                {'document_ids': [d['id'] for d in supporting],'document_link_basis':link_basis})
    result = []
    for family, context in limited:
        fid = family['family_id']
        from .rejection_motifs import summarize_rejection_motifs
        result.append({k: family.get(k) for k in ('family_id', 'company', 'region', 'sie', 'inspector', 'years',
                      'process_lanes', 'current_stage', 'lifecycle', 'activity', 'consultant_in_charge')} |
                      context | {'documents': documents[fid], 'motifs': motifs[fid],
                                 'rejection_motifs':summarize_rejection_motifs(motifs[fid],year=year,procedure=ptype)})
    summary = {'shown': len(result), 'with_documents': sum(bool(c['documents']) for c in result),
               'with_validated_documents': sum(any(d['validated'] for d in c['documents']) for c in result),
               'with_motifs': sum(bool(c['motifs']) for c in result)}
    return {'scope_type': scope_type, 'scope_value': scope_value, 'procedure': ptype, 'year': year,
            'total': len(annual_selected), 'shown': len(result), 'cases': result, 'summary': summary,
            'family_ids': [family['family_id'] for family, _ in annual_selected],
            'filters': {'region': region, 'city': city, 'sie': sie, 'sector': sector,
                        'activity': activity, 'naf_version': naf_version}}


def discovery_options(*, procedure='', year='', region='', city='', sie='', sector='',
                      activity='', naf_version='', exclude='', shared=None):
    """Positive family counts for contextual choices, without the card display cap.

    Territory facets ignore their own dimension and descendants. Activity facets
    keep the selected territory; sectors ignore activity, and activities keep sector.
    Each family enters each option once, even with several supporting documents.
    """
    ptype, year = _validated_context(procedure, year)
    catalogues = {}
    if naf_version:
        catalogues[naf_version] = catalogue(naf_version)
    for name, value in (('divisions', sector), ('activities', activity)):
        if not value:
            continue
        version, separator, code = str(value).partition(':')
        if not separator or not code:
            raise ValueError('Choisissez une activité ou un secteur avec sa nomenclature.')
        if version not in catalogues:
            catalogues[version] = catalogue(version)
        if not any(item['code'] == code for item in catalogues[version][name]):
            raise ValueError('Activité ou secteur absent de cette nomenclature.')

    cohort, _ = _family_cohort(ptype, year, exclude, shared=shared)
    counts = {name: {} for name in ('regions', 'cities', 'sies', 'sectors', 'activities')}
    total, unclassified = set(), set()
    selected_city, selected_sie = city_key(city), normalize_sie(sie)

    def add(facet, key, value, label, fid):
        if not key or not value:
            return
        option = counts[facet].setdefault(key, {'value': value, 'label': label, 'families': set()})
        option['families'].add(fid)

    for family, context in cohort:
        fid = family['family_id']
        item = family.get('activity') or {}
        family_region = str(family.get('region') or '').strip()
        family_sie = normalize_sie(family.get('sie'))
        cities = {city_key(value): value for value in context['cities'] if city_key(value)}
        region_matches = not region or family.get('region') == region
        city_matches = not city or selected_city in cities
        sie_matches = not sie or family_sie == selected_sie
        territory_matches = region_matches and city_matches and sie_matches
        activity_matches = matches_activity(item, sector, activity, naf_version)

        if territory_matches and activity_matches:
            total.add(fid)
        if activity_matches:
            add('regions', family_region, family_region, family_region, fid)
            if region_matches:
                for key, value in cities.items():
                    add('cities', key, value, value, fid)
                if city_matches:
                    add('sies', family_sie, family_sie, family_sie, fid)

        if not territory_matches:
            continue
        if not item.get('code'):
            unclassified.add(fid)
            continue
        version = item.get('version')
        if version not in catalogues:
            try:
                catalogues[version] = catalogue(version)
            except ValueError:
                unclassified.add(fid)
                continue
        cat = catalogues[version]
        division = next((entry for entry in cat['divisions'] if entry['code'] == item.get('division')), None)
        code = next((entry for entry in cat['activities'] if entry['code'] == item.get('code')), None)
        if not division or not code:
            unclassified.add(fid)
            continue
        if matches_activity(item, naf_version=naf_version):
            value = version + ':' + division['code']
            add('sectors', value, value, division['code'] + ' — ' + division['label'] + ' (' + version + ')', fid)
        if matches_activity(item, sector=sector, naf_version=naf_version):
            value = version + ':' + code['code']
            add('activities', value, value, code['code'] + ' — ' + code['label'] + ' (' + version + ')', fid)

    facets = {name: sorted(({'value': option['value'], 'label': option['label'],
                              'count': len(option['families'])} for option in options.values()),
                            key=lambda option: (option['label'].casefold(), option['value']))
              for name, options in counts.items()}
    return {'procedure': ptype, 'year': year,
            'filters': {'region': region, 'city': city, 'sie': sie, 'sector': sector,
                        'activity': activity, 'naf_version': naf_version, 'exclude': exclude},
            'total': len(total), 'facets': facets, 'unclassified': {'activity': len(unclassified)}}
