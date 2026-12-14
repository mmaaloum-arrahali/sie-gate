from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

from .storage import rows
from .admin_units import normalize_sie
from .analytics import family_worklist
from .finance import financial_rows, _value
from .business_rules import actor_robustness
from .authority_directory import family_authority_context, authority_key


def _key(v: str) -> str:
    x = unicodedata.normalize('NFKD', str(v or ''))
    x = ''.join(c for c in x if not unicodedata.combining(c)).upper()
    x = re.sub(r'\b(MME|MADAME|MR|MONSIEUR|M|INSPECTEUR|CONTROLEUR|CONTRÔLEUR)\b', ' ', x)
    return re.sub(r'[^A-Z0-9]+', ' ', x).strip()


def normalize_inspector(v: str) -> str:
    """Normalisation prudente pour agréger des variantes d'un même nom."""
    return _key(v)


def _display(values):
    vals = [str(v or '').strip() for v in values if str(v or '').strip()]
    return Counter(vals).most_common(1)[0][0] if vals else ''


def _family_finance():
    out = defaultdict(lambda: {
        'tracked': 0.0, 'active': 0.0, 'secured': 0.0,
        'adverse': 0.0, 'refunded': 0.0, 'contested': 0.0,
    })
    for r in financial_rows():
        fid = r.get('family_id')
        if not fid:
            continue
        for k in out[fid]:
            out[fid][k] += _value(r, k)
    return out


def _actor_key(kind, value):
    if kind == 'sie':
        return normalize_sie(value or '')
    if kind == 'inspector':
        return normalize_inspector(value or '')
    if kind in {'control_direction','tribunal'}:
        return authority_key(value or '')
    return str(value or '').strip()


def _case_actor_value(kind, c):
    if kind == 'region':
        return c.get('learning_region') or c.get('region') or ''
    if kind == 'sie':
        return c.get('sie') or ''
    if kind == 'inspector':
        return c.get('inspector') or ''
    return ''


def _build_actor_index(kind='region'):
    """Construit l'appartenance acteur -> familles à partir de toutes les pièces validées.

    La famille canonique reste la source pour les KPI et la finance, mais une information
    portée par une pièce n'est plus perdue si elle n'est pas la valeur primaire retenue dans
    la fiche dossier. Une même famille peut donc être associée à plusieurs SIE/inspecteurs
    historiques, sans dupliquer son enjeu financier dans les agrégats.
    """
    if kind not in {'region', 'sie', 'inspector', 'control_direction', 'tribunal'}:
        kind = 'region'
    wl = family_worklist('')
    fam_by = {f['family_id']: f for f in wl}
    groups = defaultdict(lambda: {
        'family_ids': set(), 'case_ids': set(), 'direct_case_ids': set(),
        'variants': Counter(), 'primary_family_ids': set(),
    })
    authorities=family_authority_context() if kind in {'control_direction','tribunal'} else {}

    # Valeur canonique / correction humaine de la famille.
    for f in wl:
        if kind in {'control_direction','tribunal'}:
            a=authorities.get(f['family_id'],{})
            raw=a.get(kind) or ''
        else:
            raw = f.get(kind) or ''
        k = _actor_key(kind, raw)
        if not k:
            continue
        g = groups[k]
        g['family_ids'].add(f['family_id'])
        g['primary_family_ids'].add(f['family_id'])
        g['variants'][str(raw).strip()] += 3

    # Toutes les pièces validées : permet de retrouver les récurrences historiques.
    cases = rows("""SELECT id,family_id,region,learning_region,sie,inspector,doc_date,
                           outcome,source_quality,procedure_type,phase,fiscal_years
                    FROM cases
                    WHERE validated=1 AND family_id IS NOT NULL""")
    if kind not in {'control_direction','tribunal'}:
        for c in cases:
            raw = _case_actor_value(kind, c)
            k = _actor_key(kind, raw)
            if not k:
                continue
            g = groups[k]
            g['family_ids'].add(c['family_id'])
            g['case_ids'].add(c['id'])
            g['direct_case_ids'].add(c['id'])
            g['variants'][str(raw).strip()] += 1
    else:
        # Canonical authority dimensions are sourced from structured tracker fields.
        # All validated documents of a primary family are contextual support; historical
        # tribunals remain associated but do not receive a second copy of the finance.
        cases_by_family=defaultdict(list)
        for c in cases: cases_by_family[c['family_id']].append(c)
        if kind=='tribunal':
            for fid,a in authorities.items():
                current=a.get('tribunal') or ''
                for raw in a.get('tribunals_all') or []:
                    k=_actor_key(kind,raw)
                    if not k: continue
                    g=groups[k];g['family_ids'].add(fid);g['variants'][raw]+=1
                    if raw==current:g['primary_family_ids'].add(fid)
        for g in groups.values():
            for fid in g['primary_family_ids']:
                for c in cases_by_family.get(fid,[]):
                    g['case_ids'].add(c['id']);g['direct_case_ids'].add(c['id'])

    if kind == 'inspector':
        for item in rows("""SELECT DISTINCT e.family_id, n.value name FROM case_events e
                JOIN json_each(CASE WHEN json_valid(e.participants_json) THEN e.participants_json
                               ELSE '{}' END, '$.inspectors') n WHERE n.type='text'
                UNION SELECT c.family_id,dc.name FROM document_contacts dc
                JOIN documents d ON d.id=dc.document_id JOIN cases c ON c.id=d.case_id"""):
            key = normalize_inspector(item['name'])
            if key and item['family_id'] in fam_by:
                groups[key]['family_ids'].add(item['family_id'])
                groups[key]['variants'][item['name']] += 1

    return fam_by, groups, cases


def actor_overview(kind='region', *, actor_index=None):
    if kind not in {'region', 'sie', 'inspector', 'control_direction', 'tribunal'}:
        kind = 'region'
    fam_by, groups, cases = actor_index or _build_actor_index(kind)
    fin = _family_finance()

    cases_by_family = defaultdict(list)
    for c in cases:
        cases_by_family[c['family_id']].append(c)
    docs = rows("""SELECT DISTINCT c.family_id,d.id,c.source_quality,c.outcome,c.id case_id
                   FROM documents d JOIN cases c ON c.id=d.case_id
                   WHERE c.family_id IS NOT NULL""")
    docs_by_family = defaultdict(list)
    docs_by_case = defaultdict(list)
    for d in docs:
        docs_by_family[d['family_id']].append(d)
        docs_by_case[d['case_id']].append(d)

    out = []
    for k, membership in groups.items():
        fids = sorted(membership['family_ids'])
        fams = [fam_by[fid] for fid in fids if fid in fam_by]
        if not fams:
            continue
        displays = list(membership['variants'].elements())
        years, regions, sies, inspectors = set(), set(), set(), set()
        processes, outcomes = Counter(), Counter()
        totals = defaultdict(float)
        documented, adverse, favorable, contentious = set(), set(), set(), set()
        decision_docs = 0
        direct_docs = 0

        for f in fams:
            regions.add(f.get('region') or '')
            sies.add(f.get('sie') or '')
            inspectors.add(f.get('inspector') or '')
            years.update(f.get('years') or [])
            outcome = f.get('outcome') or 'non_qualifie'
            outcomes[outcome] += 1
            if outcome in {'defavorable', 'contentieux', 'mixte'}:
                adverse.add(f['family_id'])
            if outcome in {'favorable', 'favorable_partiel'}:
                favorable.add(f['family_id'])
            if outcome == 'contentieux' or f.get('has_ta'):
                contentious.add(f['family_id'])
            for p in (f.get('process_lanes') or f.get('paths') or []):
                processes[p] += 1
            if docs_by_family.get(f['family_id']):
                documented.add(f['family_id'])

        # L'enjeu financier n'est attribué qu'aux familles dont cet acteur est la valeur
        # canonique retenue, pour éviter de dupliquer le même enjeu sur plusieurs acteurs.
        for fid in membership['primary_family_ids']:
            for kk, v in fin[fid].items():
                totals[kk] += float(v or 0)

        for cid in membership['direct_case_ids']:
            dd = docs_by_case.get(cid, [])
            direct_docs += len(dd)
            decision_docs += sum(1 for d in dd if d.get('source_quality') in {'decision_admin', 'human_validated_document'})

        n = len(fams)
        coverage = round(100 * len(documented) / max(1, n))
        robust = actor_robustness(kind, n, len(documented), decision_docs, 0)
        robustness = robust['label']

        out.append({
            'key': k,
            'name': k if kind == 'sie' else (_display(displays) or k),
            'kind': kind,
            'families': n,
            'primary_families': len(membership['primary_family_ids']),
            'associated_families': n,
            'documents': direct_docs,
            'decision_documents': decision_docs,
            'documented_families': len(documented),
            'documentation_coverage': coverage,
            'adverse_families': len(adverse),
            'favorable_families': len(favorable),
            'contentious_families': len(contentious),
            'years': sorted(y for y in years if y),
            'regions': sorted(x for x in regions if x),
            'sies': sorted(x for x in sies if x),
            'inspectors': sorted(x for x in inspectors if x),
            'processes': dict(processes),
            'outcomes': dict(outcomes),
            'finance': {kk: round(float(totals.get(kk, 0.0)), 2) for kk in ('tracked','active','secured','adverse','refunded','contested')},
            'robustness': robustness,
            'robustness_detail': robust,
            'variants': [x for x, _ in membership['variants'].most_common()],
            'finance_note': 'Enjeu attribué uniquement aux dossiers pour lesquels ce périmètre est la valeur canonique retenue.',
        })
    out.sort(key=lambda x: (x['families'], x['documents'], x['finance']['tracked']), reverse=True)
    return {
        'kind': kind,
        'items': out,
        'total': len(out),
        'method_note': (
            'Tous les périmètres identifiés dans les pièces validées sont conservés. '
            'Une même famille peut apparaître dans plusieurs périmètres historiques, mais son enjeu financier '
            'n’est attribué qu’au périmètre canonique afin d’éviter les doubles comptes.'
        ),
    }


def _motif_family_counts(motifs):
    fams, subs = defaultdict(set), defaultdict(set)
    for m in motifs:
        fams[m.get('category') or 'À qualifier'].add(m.get('family_id'))
        if m.get('submotive'):
            subs[m.get('submotive')].add(m.get('family_id'))
    return (
        [{'label': k, 'families': len(v), 'count': len(v)} for k, v in sorted(fams.items(), key=lambda kv: len(kv[1]), reverse=True)],
        [{'label': k, 'families': len(v), 'count': len(v)} for k, v in sorted(subs.items(), key=lambda kv: len(kv[1]), reverse=True)],
    )


def _inspector_observations(key, family_ids):
    from .journey_engine import build_family_journeys

    observations = []
    for fid in family_ids:
        contacts = defaultdict(list)
        for contact in rows("""SELECT dc.name,dc.role,dc.page_no,dc.document_id
                FROM document_contacts dc JOIN documents d ON d.id=dc.document_id
                JOIN cases c ON c.id=d.case_id WHERE c.family_id=?""", (fid,)):
            if normalize_inspector(contact['name']) == key:
                contacts[contact['document_id']].append(contact)
        for path in build_family_journeys(fid, origins_only=True)['processes']:
            for event in path['events']:
                docs = {d['id'] for d in event.get('documents', [])}
                evidence = set()
                assignments = [a['participants'] for a in event.get('participant_assignments') or []]
                for assigned in assignments or [event.get('participants') or {}]:
                    if any(normalize_inspector(n) == key for n in assigned.get('inspectors', [])):
                        service = next((a['service'] for a in assigned.get('affiliations', [])
                                        if normalize_inspector(a['name']) == key), '')
                        evidence.add((assigned.get('document_id'), assigned.get('page_ref') or '',
                                      'Intervention vérifiée sur pièce' if assigned.get('status')=='documented'
                                      and assigned.get('document_id') else 'Intervention déclarée', service))
                for doc in docs:
                    for contact in contacts[doc]:
                        role = contact['role'] or 'rôle à préciser'
                        evidence.add((doc, str(contact['page_no'] or ''), 'Mention sur la pièce · '+role, ''))
                for doc, page, label, service in sorted(evidence, key=str):
                    observations.append(dict(family_id=fid, path_id=path['id'], path=path['label'],
                        date=event.get('event_date'), stage=event.get('stage_label') or event.get('event_type'),
                        label=label, service=service, document_id=doc, page=page))
    return observations


def actor_detail(kind, value):
    key = _actor_key(kind, value)
    fam_by, groups, cases_all = _build_actor_index(kind)
    membership = groups.get(key)
    if not membership:
        return None
    overview = actor_overview(kind, actor_index=(fam_by, groups, cases_all))
    summary = next((x for x in overview['items'] if x['key'] == key), None)
    if not summary:
        return None

    fids = sorted(membership['family_ids'])
    fams = [fam_by[fid] for fid in fids if fid in fam_by]
    direct_case_ids = sorted(membership['direct_case_ids'])
    q_fids = ','.join('?' for _ in fids)
    q_cases = ','.join('?' for _ in direct_case_ids)

    # Les motifs et pièces sont attribués à l'acteur uniquement lorsqu'ils proviennent
    # d'une pièce qui porte directement ce SIE / inspecteur / région.
    cases = []
    motifs = []
    documents = []
    if direct_case_ids:
        cases = rows(f"""SELECT c.*,f.company_display FROM cases c
                           JOIN case_families f ON f.id=c.family_id
                           WHERE c.id IN ({q_cases}) ORDER BY c.doc_date,c.id""", tuple(direct_case_ids))
        motifs = rows(f"""SELECT m.category,m.submotive,m.importance,m.fact,m.pages,m.case_id,
                                   c.family_id,c.doc_date,f.company_display
                            FROM motif_observations m
                            JOIN cases c ON c.id=m.case_id
                            JOIN case_families f ON f.id=c.family_id
                            WHERE m.human_status='confirmed' AND c.id IN ({q_cases})
                            ORDER BY c.doc_date,m.id""", tuple(direct_case_ids))
        documents = rows(f"""SELECT d.id,d.filename,d.page_count,d.analysis_status,d.assignment_status,d.case_id,
                                      c.family_id,c.doc_date,c.document_type,c.fiscal_years,c.procedure_type,c.phase,
                                      c.sie,c.inspector,c.outcome,f.company_display
                               FROM documents d JOIN cases c ON c.id=d.case_id
                               JOIN case_families f ON f.id=c.family_id
                               WHERE c.id IN ({q_cases})
                               ORDER BY COALESCE(c.doc_date,''),d.id""", tuple(direct_case_ids))

    # Contexte famille pour ne pas masquer un dossier lorsque l'acteur provient d'une
    # correction humaine de la famille mais qu'aucune pièce historique ne porte la valeur.
    contextual_documents = []
    if fids:
        contextual_documents = rows(f"""SELECT d.id,d.filename,d.case_id,c.family_id,c.doc_date,c.document_type,
                                                  c.fiscal_years,f.company_display
                                           FROM documents d JOIN cases c ON c.id=d.case_id
                                           JOIN case_families f ON f.id=c.family_id
                                           WHERE c.family_id IN ({q_fids})
                                           ORDER BY COALESCE(c.doc_date,''),d.id""", tuple(fids))

    top_motifs, top_submotifs = _motif_family_counts(motifs)
    docs_by_family = Counter(d['family_id'] for d in contextual_documents)
    dossier_rows = []
    year_stats = defaultdict(lambda: {'families': set(), 'documents': 0, 'tracked': 0.0, 'adverse': 0.0, 'secured': 0.0})
    primary_fids = set(membership['primary_family_ids'])

    for f in fams:
        qf = f.get('qualification') or {}
        years = f.get('years') or []
        dossier_rows.append({
            'family_id': f['family_id'],
            'company': f.get('company'),
            'region': f.get('region'),
            'sie': f.get('sie'),
            'inspector': f.get('inspector'),
            'years': years,
            'processes': f.get('process_lanes') or f.get('paths') or [],
            'outcome': f.get('outcome'),
            'current_stage': f.get('current_stage'),
            'documents': docs_by_family[f['family_id']],
            'has_pdf': f.get('has_pdf'),
            'finance_tracked': f.get('finance_tracked', 0) if f['family_id'] in primary_fids else 0,
            'finance_adverse': f.get('finance_adverse', 0) if f['family_id'] in primary_fids else 0,
            'finance_secured': f.get('finance_secured', 0) if f['family_id'] in primary_fids else 0,
            'qualification': qf,
            'actor_is_primary': f['family_id'] in primary_fids,
        })
        for y in years:
            year_stats[str(y)]['families'].add(f['family_id'])

    for doc in documents:
        for y in sorted(set(re.findall(r'20\d{2}', str(doc.get('fiscal_years') or '')))):
            year_stats[y]['families'].add(doc.get('family_id'))
            year_stats[y]['documents'] += 1

    # Finance uniquement sur les familles dont cet acteur est canonique.
    for fr in financial_rows():
        if fr.get('family_id') not in primary_fids or not fr.get('fiscal_year'):
            continue
        ys = year_stats[str(fr['fiscal_year'])]
        ys['families'].add(fr.get('family_id'))
        ys['tracked'] += _value(fr, 'tracked')
        ys['adverse'] += _value(fr, 'adverse')
        ys['secured'] += _value(fr, 'secured')

    timeline = [
        {
            'year': y,
            'families': len(v['families']),
            'documents': v['documents'],
            'tracked': round(v['tracked'], 2),
            'adverse': round(v['adverse'], 2),
            'secured': round(v['secured'], 2),
        }
        for y, v in sorted(year_stats.items())
    ]

    n = summary['families']
    documented = sum(1 for f in fams if f.get('has_pdf'))
    coverage = round(100 * documented / max(1, n))
    repeated = [x for x in top_motifs if x['families'] >= 2]
    robust = actor_robustness(kind, n, documented, summary.get('decision_documents') or 0, 0)
    limits = []
    if robust['level']=='cas_isole':
        limits.append('Échantillon isolé : la vue décrit le ou les cas sans inférer une pratique générale.')
    elif not robust['can_generalize']:
        limits.append('Récurrence utile mais seuil de généralisation non atteint : conclusion descriptive uniquement.')
    if coverage < robust['thresholds']['coverage']:
        limits.append(f"Couverture documentaire {coverage}% : seuil de robustesse {robust['thresholds']['coverage']}%.")
    if (summary.get('decision_documents') or 0) < robust['thresholds']['decision_docs']:
        limits.append(f"{summary.get('decision_documents') or 0} décision(s) documentée(s) : {robust['thresholds']['decision_docs']} requise(s) pour une tendance généralisable.")
    if len(primary_fids) < n:
        limits.append('Certains dossiers sont historiques pour ce périmètre ; leurs enjeux restent attribués au périmètre canonique actuel afin d’éviter les doubles comptes.')

    if robust['can_generalize']:
        conclusion = (f"{n} dossiers indépendants composent ce périmètre, dont {documented} documentés et "
                      f"{summary.get('decision_documents') or 0} décision(s) probante(s). Les tendances peuvent être proposées comme connaissance, "
                      "mais leur publication reste soumise à validation manager.")
    elif robust['level']=='recurrence':
        conclusion = (f"{n} dossiers indépendants montrent une récurrence. Elle est utile pour orienter la revue, "
                      "mais reste descriptive et ne permet pas de conclure à une pratique générale de ce périmètre.")
    else:
        conclusion = (f"{n} dossier(s) indépendant(s) : la vue documente les faits, parcours, enjeux et pièces disponibles "
                      "sans généralisation sur la posture du périmètre.")

    try:
        from .comment_intelligence import comment_summary_for_families
        operational_intelligence = comment_summary_for_families(fids, limit=10)
    except Exception:
        operational_intelligence = {'open_actions':0,'evidence_gaps':0,'date_anomalies':0,'top_actions':[]}

    return {
        'kind': kind,
        'key': key,
        'summary': summary,
        'operational_intelligence': operational_intelligence,
        'observations': _inspector_observations(key, fids) if kind=='inspector' else [],
        'dossiers': dossier_rows,
        'motifs': motifs,
        'top_motifs': top_motifs[:12],
        'top_submotifs': top_submotifs[:12],
        'repeated_motifs': repeated[:12],
        'cases': cases,
        'documents': documents,
        'contextual_documents': contextual_documents,
        'timeline': timeline,
        'conclusion': conclusion,
        'limits': limits,
        'quality': {
            'families': n,
            'primary_families': len(primary_fids),
            'documents': summary['documents'],
            'decision_documents': summary['decision_documents'],
            'documented_families': documented,
            'documentation_coverage': coverage,
            'isolated': n < 2 if kind == 'inspector' else n < 3,
            'qualification_average': round(sum((f.get('qualification') or {}).get('score', 0) for f in fams) / max(1, n)),
            'robustness': robust,
        },
    }
