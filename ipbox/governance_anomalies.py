"""Read-only review radar for repeated milestones, source comments and procedural conflicts.

Alerts are review candidates, not instructions to delete: recurring DIC/CF/RPC
milestones can legitimately exist within one dossier and across fiscal years.
"""
from collections import Counter, defaultdict
import hashlib
import json
import re
import unicodedata
from .storage import rows


def normalized(value):
    value = unicodedata.normalize('NFKD', str(value or ''))
    value = ''.join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', value.lower())).strip()


def governance_anomalies(limit=120, offset=0):
    limit = max(1, int(limit))
    offset = max(0, int(offset))
    events = rows('''SELECT e.id,e.family_id,e.case_id,e.event_date,e.event_type,e.phase,e.summary,
                 e.source_file,e.source_record_id,e.source_tier,COALESCE(s.fiscal_years,'') source_exercises,f.company_display company
                 FROM case_events e JOIN case_families f ON f.id=e.family_id LEFT JOIN source_records s ON s.id=e.source_record_id
                 ORDER BY e.family_id,e.id''')
    comments = rows('''SELECT s.id,s.family_id,s.fiscal_years,
                   COALESCE(cc.corrected_comment,s.comments) comments,s.source_name,s.source_row,
                   f.company_display company FROM source_records s
                   JOIN case_families f ON f.id=s.family_id
                   LEFT JOIN source_comment_corrections cc ON cc.source_record_id=s.id
                   WHERE TRIM(COALESCE(cc.corrected_comment,s.comments,''))<>'' ORDER BY s.family_id,s.id''')
    issues = []
    def add(kind, severity, family_id, company, ids, explanation, values):
        issues.append({'kind':kind,'severity':severity,'family_id':family_id,
                       'company':company,'record_ids':sorted(set(ids)),
                       'detail':explanation,'evidence':values[:4],
                       'action':'Vérifier les sources et les exercices avant correction ; aucune suppression automatique.'})
    events_by_key = defaultdict(list)
    # Exact same date+type+phase+summary: only plausible duplication; different
    # dates and/or different fiscal years must never be silently merged.
    for e in events:
        summary=normalized(e['summary'])
        if not summary or not e.get('event_date'):continue
        key=(e['family_id'],str(e['event_date']),normalized(e['event_type']),normalized(e['phase']),summary)
        events_by_key[key].append(e)
    for values in events_by_key.values():
        if len(values)<2:continue
        a=values[0]
        different_exercises=len({str(v.get('source_exercises') or '') for v in values if v.get('source_exercises')})>1
        add('jalon_multi_exercices' if different_exercises else 'jalon_identique',
            'à rapprocher' if different_exercises else 'à vérifier',a['family_id'],a['company'],[x['id'] for x in values],
            ('Jalon commun repris pour plusieurs exercices : ne pas confondre occurrence réelle et répétition de présentation.'
             if different_exercises else 'Même date, nature, phase et commentaire ; vérifier si les sources décrivent une seule étape.'),
            [f"{v['event_date']} · {v['event_type']} · {str(v['summary'])[:120]}" for v in values])
    # A single tracked source can carry contradictory stage labels for the same
    # date, but we do not declare normal sequential procedural rounds invalid.
    by_date=defaultdict(list)
    for e in events:
        if e.get('event_date') and e.get('source_record_id'):
            by_date[(e['family_id'],e['event_date'],e['source_record_id'])].append(e)
    for values in by_date.values():
        stages={normalized(x['event_type'])+':'+normalized(x['phase']) for x in values if x.get('event_type') or x.get('phase')}
        if len(stages)<2:
            continue
        # Same-source multiple stages may be perfectly legitimate; flag only
        # when identical descriptions are assigned mutually different stages.
        by_summary=defaultdict(list)
        for v in values:
            if len(normalized(v['summary']))>=18:by_summary[normalized(v['summary'])].append(v)
        for repeated in by_summary.values():
            if len({(normalized(x['event_type']),normalized(x['phase'])) for x in repeated})<2:continue
            a=repeated[0]
            add('etape_contradictoire','à arbitrer',a['family_id'],a['company'],[x['id'] for x in repeated],
                'Même texte et même pièce source affectés à plusieurs types d’étapes à la même date.',
                [f"{v['event_date']} · {v['event_type']} / {v['phase']}" for v in repeated])
    # Repeated confirmed motifs: same documentary source, theme, subtheme and
    # passage in the same case; a repeated theme on different pages is not merged.
    motifs=rows('''SELECT m.id,m.case_id,c.family_id,f.company_display company,m.category,m.submotive,
                    m.fact,m.pages,m.source_file,m.human_status FROM motif_observations m
                    JOIN cases c ON c.id=m.case_id JOIN case_families f ON f.id=c.family_id
                    ORDER BY m.case_id,m.id''')
    motif_groups=defaultdict(list)
    for m in motifs:
        signature=(m['case_id'],normalized(m['category']),normalized(m['submotive']),
                   normalized(m['fact']),normalized(m['pages']),normalized(m['source_file']))
        if signature[3] and len(signature[3])>=15:
            motif_groups[signature].append(m)
    for dup in motif_groups.values():
        if len(dup)<2:continue
        a=dup[0]
        add('motif_duplique','à vérifier',a['family_id'],a['company'],[v['id'] for v in dup],
            'Même fait, motif, page et pièce pour plusieurs observations du même document.',
            [f"Observation {v['id']} · {v['category']} / {v['submotive']} · {v['pages']}" for v in dup])
    groups=defaultdict(list)
    for c in comments:
        n=normalized(c['comments'])
        if len(n)<28:continue
        groups[(c['family_id'],n)].append(c)
    for values in groups.values():
        if len(values)<2:continue
        a=values[0];periods=sorted({str(v['fiscal_years'] or '') for v in values})
        cross_year=len(periods)>1
        add('commentaire_multi_exercices' if cross_year else 'commentaire_repete',
            'à rapprocher' if cross_year else 'à vérifier',a['family_id'],a['company'],[x['id'] for x in values],
            ('Commentaire commun à plusieurs exercices : présumé mutualisé, ne pas supprimer sans vérifier la portée.'
             if cross_year else 'Commentaire identique plusieurs fois sur le même exercice : vérifier les sources.'),
            [f"{v['source_name']} · ligne {v['source_row']} · exercices {v['fiscal_years']}" for v in values[:3]] + ([f"Exercices différents : {', '.join(periods)}"] if len(periods)>1 else []))
    # Presentation scopes, not inferred anomalies: safe human filtering.
    try:
        from .analytics import family_worklist
        scopes={str(x['family_id']):x for x in family_worklist('')}
    except Exception:
        scopes={}
    for item in issues:
        scope=scopes.get(str(item['family_id']),{})
        item['region']=scope.get('region') or ''
        item['sie']=scope.get('sie') or ''
        item['years']=scope.get('years') or []
    severity_order={'à arbitrer':0,'à vérifier':1,'à rapprocher':2}
    issues.sort(key=lambda x:(severity_order.get(x['severity'],9),-len(x['record_ids']),x['company']))
    review_rows=rows('SELECT signature,decision,note,reviewed_by,reviewed_at FROM governance_issue_reviews')
    reviews={x['signature']:x for x in review_rows}
    for item in issues:
        sig_payload=json.dumps([item['kind'],item['family_id'],item['record_ids']],ensure_ascii=False,separators=(',',':'))
        item['signature']=hashlib.sha256(sig_payload.encode('utf-8')).hexdigest()
        item['resolution']=reviews.get(item['signature'])
    totals=dict(Counter(x['kind'] for x in issues))
    page = issues[offset:offset + limit]
    return {'count':len(issues),'shown':len(page),'offset':offset,'limit':limit,'has_more':offset + len(page) < len(issues),'by_type':totals,'items':page,
            'method_note':'Lecture seule. Les textes sont normalisés pour comparer, pas réécrits ; les répétitions multi-exercices légitimes sont conservées. Les faux positifs doivent être arbitrés humainement.'}
