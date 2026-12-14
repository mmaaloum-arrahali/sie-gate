"""Apprentissages vérifiables par région, SIE et personne / fonction.

Read-only: aucune promotion d'un suivi Excel en décision fiscale. Les personnes
sont qualifiées par le rôle porté sur chaque pièce, non par l'étiquette famille.
"""
from __future__ import annotations

from collections import defaultdict
import unicodedata
import re

from .learning import PROOFS
from .procedure_truth import normalize_procedure, year_tokens, validated_document_years
from .storage import db, rows
from .admin_units import normalize_sie
from .portfolio_scope import active_family_ids
from .motif_taxonomy import FAMILIES, UNQUALIFIED, project_motif, group_members

SCOPES = {'global', 'region', 'city', 'sie', 'inspector', 'service'}

def city_key(value):
    value = unicodedata.normalize('NFKD', str(value or '')).casefold()
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in value if not unicodedata.combining(c))).strip()


def actor_role(case: dict) -> str:
    role = str(case.get('inspector_function') or '').casefold()
    if 'inspecteur' in role or 'inspectrice' in role:
        return 'inspecteur_documenté'
    if any(w in role for w in ('affaire suivie', 'correspondant', 'contentieux', 'interlocuteur')):
        return 'correspondant_documenté'
    return 'fonction_non_établie'


def _scope_match(c: dict, scope: str, value: str, role: str) -> bool:
    if scope == 'global':return True
    if scope == 'region':return c.get('learning_region') == value
    if scope == 'city':return bool(city_key(value)) and city_key(c.get('learning_city') or c.get('service_city')) == city_key(value)
    if scope == 'sie':return normalize_sie(c.get('sie')) == normalize_sie(value)
    if scope == 'service':return c.get('service') == value
    if scope == 'inspector':
        return str(c.get('inspector') or '').casefold() == value.casefold() and actor_role(c) == role
    return False


# Compatibility alias: all documented year decisions share one strict parser.
document_fiscal_years = validated_document_years

def _matching_cases(data, scope, value, year, procedure, role):
    return [c for c in data if _scope_match(c, scope, value, role)
            and (not year or str(year) in document_fiscal_years(c.get('fiscal_years')))
            and (not procedure or normalize_procedure(c.get('procedure_type')) == procedure)]


def learning_insights(scope_type: str = 'global', scope_value: str = '', fiscal_year: str = '',
                      procedure: str = '', theme: str = '', role: str = 'inspecteur_documenté',
                      limit: int = 50, region: str = '', sie: str = '', inspector: str = '', city: str = '',sector: str='',activity: str='',naf_version: str='') -> dict:
    if scope_type not in SCOPES:
        raise ValueError('scope_type must be global, region, city, sie, inspector or service')
    if scope_type != 'global' and not str(scope_value or '').strip():
        raise ValueError('scope_value is required for non-global scope')
    if role not in {'inspecteur_documenté', 'correspondant_documenté', 'fonction_non_établie'}:
        raise ValueError('Invalid actor role')
    if fiscal_year and (not str(fiscal_year).isdigit() or len(str(fiscal_year)) != 4):
        raise ValueError('Invalid fiscal year')
    ptype = normalize_procedure(procedure) if procedure else ''
    if procedure and not ptype:
        raise ValueError('Unknown procedure')
    limit = min(100, max(1, int(limit)))
    active_families = active_family_ids()
    # All scoped records belong to validated documents, with human-confirmed grounds.
    # No geographic or inspector labels inherited blindly from family-level BI.
    with db() as con:
        card_columns = {column['name'] for column in con.execute('PRAGMA table_info(knowledge_cards)')}
        # Inspector attribution must come from the *validated case*, NEVER
        # from a family-wide manual_inspector: it could be a contact on a
        # different procedure/year. Geography/SIE human corrections remain
        # available as explicitly marked family-level context.
        raw=con.execute('''SELECT c.*,f.manual_region AS __manual_region,f.manual_city AS __manual_city,
                                 f.manual_sie AS __manual_sie,
                                 EXISTS(SELECT 1 FROM motif_observations m
                                        WHERE m.case_id=c.id AND m.human_status='confirmed') AS __has_confirmed_motif
                          FROM cases c LEFT JOIN case_families f ON f.id=c.family_id
                          WHERE c.validated=1''').fetchall()
        all_validated=[];all_adverse=[]
        for rec in raw:
            c=dict(rec)
            if c.get('family_id') not in active_families:continue
            confirmed_motif = bool(c.pop('__has_confirmed_motif', 0))
            if c.pop('__manual_region',''):c['learning_region']=rec['__manual_region'];c['geography_basis']='manual_family'
            if c.pop('__manual_sie',''):c['sie']=rec['__manual_sie'];c['sie_basis']='manual_family'
            c['learning_city']=c.pop('__manual_city','') or c.get('service_city') or ''
            c['city_basis']='manual_family' if rec['__manual_city'] else 'validated_case' if c.get('service_city') else 'missing'
            if c.get('sie'):c['sie']=normalize_sie(c['sie'])
            all_validated.append(c)
            if (c.get('outcome') == 'defavorable' and confirmed_motif
                    and c.get('source_quality') not in ('taxpayer_submission','procedure_admin')):
                all_adverse.append(c)
    from .activity import activity_map,matches_activity
    activities=activity_map() if sector or activity or naf_version else {}
    def cross_filter(c):
        if (sector or activity or naf_version) and not matches_activity(activities.get(c.get('family_id')),sector,activity,naf_version):return False
        if region and c.get('learning_region') != region:return False
        if city and city_key(c.get('learning_city')) != city_key(city):return False
        if sie and normalize_sie(c.get('sie')) != normalize_sie(sie):return False
        if inspector and (str(c.get('inspector') or '').casefold() != inspector.casefold()
                          or actor_role(c) != role):return False
        return True
    selected = [c for c in _matching_cases(all_adverse, scope_type, scope_value, fiscal_year, ptype, role)
                if cross_filter(c)]
    validated_in_scope = [c for c in _matching_cases(all_validated, scope_type, scope_value, fiscal_year, ptype, role)
                          if cross_filter(c)]
    selected_ids = {c['id'] for c in selected}
    selected_families = {c.get('family_id') or c['id'] for c in selected}
    case_by_id = {c['id']: c for c in selected}
    case_docs = defaultdict(list)
    # Source filenames are provided if a document was not yet copied into documents.
    if selected_ids:
        place = ','.join('?' for _ in selected_ids)
        for doc in rows(f'SELECT id,case_id,filename,page_count FROM documents WHERE case_id IN ({place})', tuple(sorted(selected_ids))):
            case_docs[doc['case_id']].append({'id': doc['id'], 'filename': doc.get('filename') or '',
                                               'url': f"/api/documents/{int(doc['id'])}/file", 'pages': doc.get('page_count') or 0})
        obs = rows(f'''SELECT m.id,m.case_id,m.category,m.submotive,m.importance,m.pages,m.fact,
                              m.reading_note,m.evidence_id,m.source_file,m.human_status
                       FROM motif_observations m WHERE m.human_status='confirmed' AND m.case_id IN ({place})
                       ORDER BY m.case_id,m.category,m.id''', tuple(sorted(selected_ids)))
    else:
        obs = []
    # Published cards and submitted candidates remain a distinct governance axis.
    # A manager-approved generic card is never misrepresented as inspector-specific.
    params = (scope_type, scope_value if scope_type != 'global' else '')
    card_revision_fields = ''.join(',' + name for name in ('theme', 'submotive') if name in card_columns)
    cards = rows(f'''SELECT id,scope_type,scope_value,title,observation,recommendation,confidence,
                           source_case_ids,updated_at{card_revision_fields} FROM knowledge_cards
                    WHERE validated=1 AND scope_type=? AND scope_value=? ORDER BY updated_at DESC''', params)
    candidates = rows('''SELECT id,scope_type,scope_value,theme,statement,action,status,reviewed_at,
                                support_case_ids,support_family_ids FROM learning_candidates
                         WHERE scope_type=? AND scope_value=? AND status IN ('candidate','submitted','approved')
                         ORDER BY updated_at DESC''', params)
    # Governance remains human-authored. A filtered display only requires an actual
    # supporting validated case in that perimeter, including favorable decisions;
    # it never upgrades a candidate or rewrites an approved card's source list.
    documentary_filter = bool(fiscal_year or procedure or region or city or sie or inspector or sector or activity or naf_version)
    support_ids = {c['id'] for c in (validated_in_scope if documentary_filter else all_validated)}
    def support_matches(item, case_field, family_field=''):
        case_ids = {v.strip() for v in str(item.get(case_field) or '').split(',') if v.strip()}
        if case_ids:
            return bool(case_ids & support_ids)
        if documentary_filter:
            return False
        family_ids = {v.strip() for v in str(item.get(family_field) or '').split(',') if v.strip()} if family_field else set()
        return not family_ids or bool(family_ids & active_families)
    cards = [c for c in cards if support_matches(c, 'source_case_ids')]
    family_by_source_case = {c['id']: c.get('family_id') for c in all_validated}
    for card in cards:
        original_case_ids = {value.strip() for value in str(card.get('source_case_ids') or '').split(',') if value.strip()}
        card['source_family_ids'] = ','.join(sorted({family_by_source_case[cid] for cid in original_case_ids
                                                    if family_by_source_case.get(cid)}))
    candidates = [c for c in candidates if support_matches(c, 'support_case_ids', 'support_family_ids')]
    if theme:
        cards = [c for c in cards if theme.casefold() in (c.get('title') or '').casefold()]
        candidates = [c for c in candidates if c.get('theme') == theme]
    groups = defaultdict(lambda: {'cases': set(), 'families': set(), 'principal_families': set(),
                                   'observations': 0, 'support': []})
    for o in obs:
        navigation = project_motif(o.get('category'), o.get('submotive'), o.get('fact'))
        if theme and theme not in (o.get('category'), navigation['group']):
            continue
        c = case_by_id[o['case_id']]
        fam = c.get('family_id') or c['id']
        title = navigation['group']
        g = groups[title]
        g['families'].add(fam); g['cases'].add(c['id']);g['observations'] += 1
        if o.get('importance') == 'Principal': g['principal_families'].add(fam)
        existing_doc = case_docs.get(c['id']) or []
        g['support'].append({
            'family_id': fam, 'case_id': c['id'], 'company': c.get('company'),
            'region': c.get('learning_region') or '', 'sie': c.get('sie') or '',
            'city': c.get('learning_city') or '', 'city_basis': c.get('city_basis') or 'missing',
            'actor': c.get('inspector') or '', 'actor_role': actor_role(c),
            'actor_function_source': c.get('inspector_function') or '',
            'geography_basis': c.get('geography_basis') or 'validated_case',
            'sie_basis': c.get('sie_basis') or 'validated_case',
            'signatory': c.get('signatory') or '',
            'fiscal_years': sorted(document_fiscal_years(c.get('fiscal_years'))),
            'fiscal_years_raw': c.get('fiscal_years') or '',
            'fiscal_years_qualification': 'explicit' if document_fiscal_years(c.get('fiscal_years')) else 'non_verifie',
            'procedure': normalize_procedure(c.get('procedure_type')) or 'NON_QUALIFIE',
            'document_date': c.get('doc_date') or '', 'document_type': c.get('document_type') or '',
            'source_quality': c.get('source_quality') or '',
            'motive_id': o['id'], 'source_category': o.get('category') or '',
            'navigation_families': navigation['families'], 'display_label': navigation['display_label'],
            'navigation': navigation, 'submotive': o.get('submotive') or '',
            'importance': o.get('importance') or '', 'fact': o.get('fact') or '',
            'pages': o.get('pages') or '', 'evidence_id': o.get('evidence_id'),
            'documents': existing_doc,
            'source_filename': c.get('source_file') or o.get('source_file') or '',
            'verification': 'document_joint' if existing_doc else 'référence_source_à_consulter',
        })
    result = []
    for title,g in groups.items():
        # Repeated motifs or documents within one family are only one independent support.
        k = len(g['families']);n=len(selected_families)
        actor_roles = sorted({i['actor_role'] for i in g['support'] if i['actor']})
        diverse_sies = len({i['sie'] for i in g['support'] if i['sie']})
        # A repeated theme in two dossiers handled by one person is not a regional rule.
        strength = 'cas_documenté_isolé' if k == 1 else ('récurrence_documentaire' if k < 5 else 'corpus_à_analyser')
        conclusion = ('Un cas documenté ; aucune tendance générale ni individuelle inférable.' if k == 1 else
                      'Motif observé dans plusieurs familles ; vérifier l’indépendance des décisions avant toute généralisation.')
        evidence = sorted(g['support'], key=lambda r: (r['document_date'],r['case_id'],r['motive_id']), reverse=True)
        result.append({
            'theme': title, 'families': [family for family in (*FAMILIES, UNQUALIFIED) if any(family in e['navigation_families'] for e in evidence)],
            'source_categories': sorted({e['source_category'] for e in evidence}),
            'strength': strength, 'interpretation': conclusion,
            'support_families': k, 'scope_families': n,
            'support_cases': len(g['cases']), 'observations': g['observations'],
            'principal_families': len(g['principal_families']),
            'service_diversity': diverse_sies, 'actor_roles': actor_roles,
            'evidence': evidence, 'evidence_coverage_cases': len({x['case_id'] for x in evidence if x['documents']}),
            'preparation_checklist': list(dict.fromkeys(item for category in group_members(title) for item in PROOFS.get(category, []))),
            'status': 'observation_documentée_non_validée_comme_règle',
            'caution': 'Fréquence parmi les seules familles défavorables documentées, jamais un taux de rejet ni une politique attribuable à une personne.',
        })
    result.sort(key=lambda x: (-x['support_families'],-x['principal_families'],x['theme']))
    # Separate favorable documentary cases for a balanced qualitative reading. They do
    # not enter the denominator of objections/grounds.
    favorable = [c for c in validated_in_scope if c.get('outcome') in ('favorable','favorable_partiel')]
    # Actor/service indexes make the same documented themes navigable in either
    # direction (region -> inspector or inspector -> region), without merging roles.
    actors=defaultdict(lambda: {'families':set(),'themes':set(),'cases':set()})
    services=defaultdict(lambda: {'families':set(),'themes':set()})
    regions=defaultdict(lambda: {'families':set(),'themes':set()})
    for insight in result:
        for evidence in insight['evidence']:
            fid=evidence['family_id'];theme_name=insight['theme']
            if evidence['actor']:
                item=actors[(evidence['actor'],evidence['actor_role'])]
                item['families'].add(fid);item['themes'].add(theme_name);item['cases'].add(evidence['case_id'])
            if evidence['sie']:
                item=services[evidence['sie']];item['families'].add(fid);item['themes'].add(theme_name)
            if evidence['region']:
                item=regions[evidence['region']];item['families'].add(fid);item['themes'].add(theme_name)
    actor_profiles=sorted(({'actor':a,'role':r,'families':len(x['families']),
                             'cases':len(x['cases']),'themes':sorted(x['themes'])}
                            for (a,r),x in actors.items()),key=lambda a:(-a['families'],a['actor'],a['role']))
    sie_profiles=sorted(({'sie':key,'families':len(x['families']),'themes':sorted(x['themes'])}
                         for key,x in services.items()),key=lambda a:(-a['families'],a['sie']))
    region_profiles=sorted(({'region':key,'families':len(x['families']),'themes':sorted(x['themes'])}
                            for key,x in regions.items()),key=lambda a:(-a['families'],a['region']))
    return {
        'scope': {'type': scope_type, 'value': scope_value, 'year': str(fiscal_year or ''),
                  'procedure': ptype, 'role': role if scope_type == 'inspector' or inspector else '',
                  'cross_filters': {'region':region,'city':city,'sie':sie,'inspector':inspector,'sector':sector,'activity':activity,'naf_version':naf_version}},
        'actor_profiles':actor_profiles, 'sie_profiles':sie_profiles, 'region_profiles':region_profiles,
        'summary': {'adverse_documented_families': len(selected_families),
                    'adverse_documented_cases': len(selected_ids),
                    'distinct_themes': len(result),
                    'favorable_documented_families_separate': len({c.get('family_id') or c['id'] for c in favorable}),
                    'returned_themes': min(limit,len(result))},
        'insights': result[:limit],
        'navigation_families': [
            {'family': family,
             'support_families': len({e['family_id'] for item in result for e in item['evidence'] if family in e['navigation_families']}),
             'groups': [item for item in result if family in item['families']]}
            for family in (*FAMILIES, UNQUALIFIED)
            if family in FAMILIES or any(family in item['families'] for item in result)],
        'manager_validated_cards': cards,
        'learning_candidates': candidates,
        'notes': [
            'Rôle inspecteur uniquement si la fonction est attestée dans une pièce ; les correspondants et signataires sont distincts.',
            'Une même famille ne compte qu’une fois par motif, même avec plusieurs courriers.',
            'Les suivis Excel ne prouvent jamais une objection fiscale ; les montants ne sont pas ventilés par motif.',
            'Une décision défavorable n’est pas nécessairement définitive : contrôler les décisions ultérieures.',
            'Les candidats, les observations documentées et les fiches approuvées ne sont pas de même niveau de validation.',
        ],
    }
