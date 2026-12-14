"""Read-only sector and rejection aggregates of the exact selected BI dossiers."""
from collections import defaultdict

from .activity import matches_activity


REJECTION_AXES = ('Technique', 'Financier', 'Procédural', 'À qualifier')
_COUNTERS = {'Technique': 'technical', 'Financier': 'financial',
             'Procédural': 'procedural', 'À qualifier': 'unassigned'}
UNCLASSIFIED_SECTORS = {'__unclassified__', 'unclassified'}


def matches_bi_activity(item, sector='', activity='', naf_version=''):
    if sector in UNCLASSIFIED_SECTORS:
        return not item and not activity and not naf_version
    return matches_activity(item, sector, activity, naf_version)


def _families(families):
    """Dossier IDs are the aggregation grain, even if a caller repeats a row."""
    return list({row['family_id']: row for row in families if row.get('family_id')}.values())


def _rejection_matrix(families, dimension):
    families = _families(families)
    dimensions = {}
    labels = {}
    seen = set()
    supporting_families = set()
    for family in families:
        key, label = dimension(family)
        labels[key] = label
        row = dimensions.setdefault(key, {name: {'motifs': set(), 'families': set()}
                                         for name in _COUNTERS.values()})
        for evidence in family.get('motif_evidence') or []:
            mid = evidence.get('id')
            if mid is None or mid in seen:
                continue
            seen.add(mid)
            counter = _COUNTERS.get(evidence.get('rejection_axis'), 'unassigned')
            row[counter]['motifs'].add(mid)
            row[counter]['families'].add(family['family_id'])
            supporting_families.add(family['family_id'])
    result = []
    for key, groups in sorted(dimensions.items()):
        row = {'key': key, 'label': labels[key]}
        for counter, value in groups.items():
            row[counter] = len(value['motifs'])
            row[counter + '_motif_ids'] = sorted(value['motifs'])
            row[counter + '_family_ids'] = sorted(value['families'])
        row['total'] = sum(row[name] for name in _COUNTERS.values())
        result.append(row)
    summary = {name: sum(row[name] for row in result) for name in _COUNTERS.values()}
    summary.update(total=len(seen), classified=len(seen) - summary['unassigned'],
                   families=len(supporting_families))
    return {'summary': summary, 'rows': result,
            'method': 'Motifs défavorables confirmés sur une pièce validée du même exercice et de la même procédure lorsque ces filtres sont actifs. '
                      'Chaque identifiant de motif figure dans une seule catégorie : Technique, Financier, Procédural, ou À qualifier si son objet reste ambigu. '
                      'Les nombres de dossiers par catégorie ne s’additionnent pas : '
                      'un dossier peut contenir plusieurs motifs distincts de catégories différentes.'}


def build_rejection_region_matrix(families):
    result = _rejection_matrix(families, lambda family: (family.get('region') or 'Non localisé', '') )
    result['rows'] = [{'region': row['key'], **{key: value for key, value in row.items() if key not in ('key', 'label')}}
                      for row in result['rows']]
    result['method'] += ' La région est celle du dossier dans le périmètre BI.'
    return result


def _sector_dimension(family):
    item = family.get('activity') or {}
    if item.get('version') and item.get('division') and item.get('code'):
        return item['version'] + ':' + item['division'], item['sector']
    return '__unclassified__', 'Activité à qualifier'


def build_rejection_sector_matrix(families):
    result = _rejection_matrix(families, _sector_dimension)
    result['method'] += ' Le secteur correspond au code NAF confirmé du dossier et à sa version ; une activité manquante reste à qualifier.'
    return result


def build_sector_bi(families):
    families = _families(families)
    groups = defaultdict(list)
    unclassified = []
    for family in families:
        item = family.get('activity') or {}
        if not item.get('version') or not item.get('division') or not item.get('code'):
            unclassified.append(family['family_id'])
            continue
        groups[(item['version'], item['division'])].append(family)
    sectors = []
    for (version, division), members in groups.items():
        activities = defaultdict(list)
        regions = defaultdict(set)
        for family in members:
            item = family['activity']
            activities[(item['code'], item['label'])].append(family['family_id'])
            regions[family.get('region') or 'Non localisé'].add(family['family_id'])
        counts = build_rejection_region_matrix(members)['summary']
        sectors.append({'key': version + ':' + division, 'code': division, 'version': version,
                        'label': members[0]['activity']['sector'],
                        'families': len(members), 'family_ids': sorted(f['family_id'] for f in members),
                        **{field: round(sum(float(f.get(field) or 0) for f in members), 2)
                           for field in ('tracked', 'active', 'secured')},
                        'documented_families': sum(bool(f.get('has_pdf')) for f in members),
                        **{name + '_motifs': counts[name] for name in _COUNTERS.values()},
                        'activities': [{'key': version + ':' + code, 'code': code, 'label': label,
                                        'families': len(ids), 'family_ids': sorted(ids)}
                                       for (code, label), ids in sorted(activities.items())],
                        'regions': [{'region': region, 'families': len(ids), 'family_ids': sorted(ids)}
                                    for region, ids in sorted(regions.items())]})
    sectors.sort(key=lambda item: (-item['families'], item['label'], item['key']))
    return {'summary': {'families': len(families), 'classified': len(families) - len(unclassified),
                        'unclassified': len(unclassified), 'sectors': len(sectors)},
            'sectors': sectors, 'unclassified_family_ids': sorted(unclassified)}


def activity_filter_options(family_ids, activities, sector='', naf_version=''):
    """Nonempty versioned facets from the active BI corpus, independent of selection."""
    family_ids = set(family_ids)
    groups = defaultdict(set)
    labels = {}
    children = defaultdict(set)
    child_labels = {}
    for fid in family_ids:
        item = activities.get(fid)
        if not item:
            continue
        key = item['version'] + ':' + item['division']
        groups[key].add(fid)
        labels[key] = item
        if not matches_bi_activity(item, sector=sector, naf_version=naf_version):
            continue
        child_key = item['version'] + ':' + item['code']
        children[child_key].add(fid)
        child_labels[child_key] = item
    return {
        'sectors': [{'value': key, 'key': key, 'code': labels[key]['division'],
                     'version': labels[key]['version'], 'label': labels[key]['sector'],
                     'count': len(ids), 'families': len(ids)}
                    for key, ids in sorted(groups.items(), key=lambda pair: (labels[pair[0]]['sector'], pair[0]))],
        'activities': [{'value': key, 'key': key, 'code': child_labels[key]['code'],
                        'version': child_labels[key]['version'], 'label': child_labels[key]['label'],
                        'sector': child_labels[key]['version'] + ':' + child_labels[key]['division'],
                        'count': len(ids), 'families': len(ids)}
                       for key, ids in sorted(children.items())],
        'naf_versions': sorted({item['version'] for fid, item in activities.items() if fid in family_ids})}
