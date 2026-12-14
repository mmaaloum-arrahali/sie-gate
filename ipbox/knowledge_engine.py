"""Moteur de connaissances IP BOX : constats traçables, sans conclusion fiscale automatique.

Règles : identité par famille, décision vs objection, source localisable, autonomie
par exercice, contre-exemples qualifiés et absence de généralisation sur petit corpus.
Le moteur n'infère JAMAIS une fréquence de rejet de l'ensemble du portefeuille.
"""
from __future__ import annotations
from collections import defaultdict
from .storage import db
from .admin_units import normalize_sie
from .learning import PROOFS
from .business_rules import learning_publishability
from .motif_taxonomy import group_for, group_members

SCOPE_COL = {'region': 'learning_region', 'service': 'service', 'sie': 'sie', 'inspector': 'inspector'}
DECISION_QUALITY = {'decision_admin', 'decision_judiciaire', 'jurisprudence_case'}
FINAL_WORDS = ('décision de rejet', 'decision de rejet', 'décision contentieuse',
               'decision contentieuse', 'jugement', 'arrêt ', 'arret ', 'décision de dégrèvement',
               'decision de degrevement', 'décision d’admission', 'decision d admission')
PROVISIONAL_WORDS = ('proposition de rectification', 'pr ', 'avis de vérification',
                     'saisine', 'prorogation', 'réclamation contribuable', 'reclamation contribuable')


def _valid_final(c):
    """Une mention d'issue dans le suivi ne crée jamais une décision finale."""
    title = str(c.get('document_type') or '').lower()
    source = str(c.get('source_quality') or '').lower()
    if any(w in title for w in PROVISIONAL_WORDS):
        return False
    return source in DECISION_QUALITY and any(w in title for w in FINAL_WORDS)


def _case_scope(case, scope_type, scope_value):
    if scope_type == 'global':
        return True
    col = SCOPE_COL.get(scope_type)
    if not col:
        return False
    value = case.get(col) or ''
    if scope_type == 'sie':
        return normalize_sie(value) == normalize_sie(scope_value)
    return str(value).strip().casefold() == str(scope_value or '').strip().casefold()


def _years(value):
    import re
    return sorted(set(re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)', str(value or ''))))


def knowledge_intelligence(scope_type='global', scope_value='', limit=12):
    """Propose des lectures séparées de toute publication, avec audit des sources.

    5 requêtes sur une connexion, aucune requête SQL par famille/thème. La fréquence
    décrit UNIQUEMENT les familles documentaires défavorables du périmètre.
    """
    if scope_type not in {'global', *SCOPE_COL}:
        scope_type, scope_value = 'global', ''
    if scope_type == 'sie':
        scope_value = normalize_sie(scope_value)
    with db() as con:
        families = [dict(r) for r in con.execute('''SELECT id, company_display, manual_region, manual_sie, manual_inspector
                      FROM case_families''')]
        cases = [dict(r) for r in con.execute('''SELECT c.id,c.family_id,c.doc_date,c.document_type,c.phase,c.outcome,c.validated,
                      c.source_quality,c.fiscal_years,c.learning_region,c.sie,c.service,c.inspector,c.source_file,
                      f.company_display,f.manual_region,f.manual_sie,f.manual_inspector
                      FROM cases c LEFT JOIN case_families f ON f.id=c.family_id WHERE c.validated=1''')]
        observations = [dict(r) for r in con.execute('''SELECT m.id,m.case_id,m.evidence_id,m.category,m.submotive,m.importance,
                        m.fact,m.pages,m.reading_note,m.source_file,m.human_status,m.confidence,
                        e.document_id,e.page_no,e.status AS evidence_status,e.excerpt
                        FROM motif_observations m LEFT JOIN evidence_proposals e ON e.id=m.evidence_id
                        WHERE m.human_status='confirmed' ''')]
        documents = [dict(r) for r in con.execute('SELECT id,case_id,filename,assignment_status FROM documents')]
        tracker_mentions=[dict(r) for r in con.execute('''SELECT s.family_id,s.company,s.learning_region,s.administration,s.status,s.problematic,s.comments,t.theme
                                   FROM tracker_theme_mentions t JOIN source_records s ON s.id=t.source_record_id
                                   WHERE COALESCE(s.is_current,1)=1''')]
        trackers = [dict(r) for r in con.execute('''SELECT family_id,COUNT(*) AS n FROM source_records
                             WHERE COALESCE(is_current,1)=1 GROUP BY family_id''')]

    doc_by_case = defaultdict(list)
    for d in documents:
        doc_by_case[d['case_id']].append(d)
    track_count = {t['family_id']:t['n'] for t in trackers}
    for c in cases:
        for field,manual in [('learning_region','manual_region'),('sie','manual_sie'),('inspector','manual_inspector')]:
            if c.get(manual):
                c[field] = c[manual]
    scoped = [c for c in cases if _case_scope(c, scope_type, scope_value)]
    by_id = {c['id']:c for c in scoped}
    finals = [c for c in scoped if _valid_final(c)]
    adverse = [c for c in scoped if c.get('outcome') == 'defavorable' and c.get('source_quality') not in ('taxpayer_submission','procedure_admin')]
    adverse_ids = {c['id'] for c in adverse}
    denominator = {c.get('family_id') or c['id'] for c in adverse}
    final_denominator = {c.get('family_id') or c['id'] for c in finals if c.get('outcome') == 'defavorable'}
    favorable_cases = [c for c in finals if c.get('outcome') in ('favorable','favorable_partiel')]
    favorable = {c.get('family_id') or c['id'] for c in favorable_cases}
    favorable_positions = [{'family_id':c.get('family_id') or c['id'],'company':c.get('company_display') or '',
                            'document_type':c.get('document_type') or '', 'date':c.get('doc_date') or '',
                            'exercises':_years(c.get('fiscal_years')),'outcome':c.get('outcome') or '',
                            'scope_note':'Position favorable documentée dans ce dossier ; ne préjuge pas du motif des autres dossiers.'}
                           for c in favorable_cases]
    by_theme = defaultdict(lambda:defaultdict(list))
    for m in observations:
        c = by_id.get(m['case_id'])
        if not c or c['id'] not in adverse_ids:
            continue
        fid = c.get('family_id') or c['id']
        final = _valid_final(c)
        docs = doc_by_case.get(c['id']) or []
        source_doc = next((d for d in docs if d['id'] == m.get('document_id')), docs[0] if len(docs) == 1 else None)
        loc = m.get('page_no') or m.get('pages') or ''
        source = m.get('source_file') or (source_doc or {}).get('filename') or c.get('source_file') or c.get('document_type') or ''
        source_present = bool(m.get('evidence_id') and m.get('evidence_status') in ('confirmed','validated','accepted'))
        proof_located = bool(loc and (source_present or source_doc))
        by_theme[group_for(m['category'] or 'Motif à qualifier')][fid].append({
            'source_category':m.get('category') or 'Motif à qualifier',
            'family_id':fid, 'case_id':c['id'], 'company':c.get('company_display') or 'Entreprise à qualifier',
            'date':c.get('doc_date') or '', 'exercises':_years(c.get('fiscal_years')),
            'step':c.get('document_type') or '', 'source_quality':c.get('source_quality') or '',
            'stage':('Jugement défavorable' if 'jugement' in str(c.get('document_type') or '').lower() else 'Décision administrative défavorable') if final else 'Objection ou position non définitive',
            'final':final, 'principal':m.get('importance') == 'Principal',
            'submotive':str(m.get('submotive') or '').strip(),
            'fact':str(m.get('fact') or m.get('excerpt') or '').strip()[:260],
            'source':source, 'document_id':(source_doc or {}).get('id'), 'page':str(loc),
            'proof_located':proof_located, 'evidence_id':m.get('evidence_id'),
            'service':c.get('service') or c.get('sie') or '', 'inspector':c.get('inspector') or '',
        })
    items = []
    for theme, group in by_theme.items():
        # Une famille est une observation ; en cas de multiples pièces on garde la
        # décision la mieux documentée sans supprimer les autres sources.
        all_support = [o for fam in group.values() for o in fam]
        best = [sorted(obs, key=lambda o:(o['final'],o['proof_located'],o['principal'],o['date']),reverse=True)[0] for obs in group.values()]
        best.sort(key=lambda o:(o['final'],o['principal'],o['date']),reverse=True)
        nf = len(group)
        final_ids = {o['family_id'] for o in all_support if o['final']}
        primary_ids = {o['family_id'] for o in all_support if o['principal']}
        located_ids = {o['family_id'] for o in all_support if o['proof_located']}
        provisional_ids = {o['family_id'] for o in all_support if not o['final']}
        final_n = len(final_ids)
        service_div = len({o['service'] for o in best if o['service']})
        # Seuils robustes et description prudente : la validation manager demeure toujours exigée.
        policy = learning_publishability(scope_type, nf, len(denominator), final_n, 0, False)
        if final_n >= 3 and len(primary_ids & final_ids) >= 3 and len(final_ids & located_ids) >= 3 and service_div >= 2 and policy['can_generalize']:
            tier, verdict = 'recurrence_etayee', 'Récurrence de décisions défavorables documentées, à soumettre à validation'
        elif nf >= 2 and (final_n >= 2 or len(primary_ids) >= 2):
            tier, verdict = 'signal_recurrent', 'Motif récurrent dans les pièces ; portée encore limitée'
        elif final_n:
            tier, verdict = 'decision_isolee', 'Décision défavorable documentée, cas isolé'
        else:
            tier, verdict = 'objection_provisoire', 'Objection identifiée ; pas de décision finale suffisante'
        gaps = []
        if provisional_ids - final_ids:
            gaps.append({'kind':'decision','label':'Rechercher une décision ou un acte terminal', 'count':len(provisional_ids-final_ids),
                         'families':sorted(provisional_ids-final_ids)[:10], 'priority':'haute'})
        if set(group) - located_ids:
            gaps.append({'kind':'proof','label':'Rattacher la page ou l’extrait probant', 'count':len(set(group)-located_ids),
                         'families':sorted(set(group)-located_ids)[:10], 'priority':'haute'})
        if set(group) - primary_ids:
            gaps.append({'kind':'importance','label':'Qualifier motif principal ou subsidiaire', 'count':len(set(group)-primary_ids),
                         'families':sorted(set(group)-primary_ids)[:10], 'priority':'normale'})
        if any(not o['exercises'] for o in best):
            missing = [o['family_id'] for o in best if not o['exercises']]
            gaps.append({'kind':'year','label':'Rattacher le motif à l’exercice concerné', 'count':len(missing),
                         'families':missing[:10], 'priority':'haute'})
        items.append({
            'theme':theme, 'tier':tier, 'verdict':verdict, 'support_families':nf,
            'adverse_documented_families':len(denominator), 'final_adverse_families':len(final_denominator),
            'final_families':final_n, 'provisional_families':len(provisional_ids-final_ids),
            'primary_families':len(primary_ids),'located_proof_families':len(located_ids),
            'independent_services':service_div,'decision_coverage':round(100*final_n/max(nf,1)),
            'evidence':best[:7], 'extra_source_count':max(0,len(all_support)-len(best)),
            'family_ids':sorted(group), 'proofs_to_check':PROOFS.get(theme,[])[:4],
            'gaps':gaps, 'requires_manager_validation':True,
            'can_publish_automatically':False,
            'limits': ('Le dénominateur ne porte que sur les familles défavorables documentées. '
                       'Aucune extrapolation à l’ensemble des dossiers suivis ni à la pratique du SIE.'),
        })
    order = {'recurrence_etayee':0,'signal_recurrent':1,'decision_isolee':2,'objection_provisoire':3}
    items.sort(key=lambda x:(order[x['tier']],-x['final_families'],-x['support_families'],x['theme']))
    # Regrouper les motifs fortement co-occurrents pour ne pas inventer 4 tendances
    # indépendantes issues des mêmes 6 décisions / familles.
    bundles = []
    for i, first in enumerate(items):
        a = set(first['family_ids'])
        for second in items[i+1:]:
            b = set(second['family_ids']); shared = a & b
            if len(shared) >= 3 and len(shared)/max(1,len(a|b)) >= .75:
                bundles.append({'themes':[first['theme'],second['theme']], 'shared_families':len(shared),
                                'union_families':len(a|b), 'overlap_pct':round(100*len(shared)/max(1,len(a|b))),
                                'reading':'Thèmes liés aux mêmes dossiers : ne pas les comptabiliser comme des observations indépendantes.'})
    bundles.sort(key=lambda x:(-x['shared_families'],-x['overlap_pct']))
    unique_scoped = {c.get('family_id') or c['id'] for c in scoped}
    # Le portefeuille total n'a pas de dimension rétro-propagée depuis les documents.
    if scope_type == 'global':
        portfolio = len(families)
        tracker_only = sum(1 for f in families if (f['id'] not in unique_scoped and f['id'] in track_count))
    else:
        # Chiffre partiel, explicité ; pas de faux dénominateur territorial.
        portfolio = None
        tracker_only = None
    # Excel/operational comments may explicitly describe a rejection motive,
    # even without a PDF.  Retain them as *signals*, distinct from confirmed
    # documentary grounds. Count unique families, not occurrences in comments.
    signals={}
    for mention in tracker_mentions:
        if scope_type=='region' and str(mention.get('learning_region') or '').casefold()!=str(scope_value or '').casefold():continue
        if scope_type=='sie' and normalize_sie(mention.get('administration'))!=normalize_sie(scope_value):continue
        if scope_type in {'inspector','service'}:continue  # no trustworthy join in tracker at this granularity
        group=group_for(mention.get('theme') or '')
        if group=='À qualifier':continue
        family=mention.get('family_id')
        if not family:continue
        item=signals.setdefault(group,{'theme':group,'families':set(),'rejection_families':set(),'examples':[]})
        item['families'].add(family)
        context=' '.join(str(mention.get(k) or '') for k in ('status','problematic','comments')).lower()
        rejected=any(k in context for k in ('rejet','refus','redress','maintien de rectification'))
        if rejected:item['rejection_families'].add(family)
        if len(item['examples'])<3 and family not in {x['family_id'] for x in item['examples']}:
            item['examples'].append({'family_id':family,'company':mention.get('company') or '',
                                     'status':mention.get('status') or '',
                                     'source':'suivi Excel / commentaire, sans validation documentaire',
                                     'extract':str(mention.get('problematic') or mention.get('comments') or '')[:180]})
    tracker_signals=[{'theme':key,'families':len(item['families']),
                      'rejection_context_families':len(item['rejection_families']),
                      'examples':item['examples'],'source_level':'tracker_to_confirm',
                      'note':'Piste issue du suivi ; ni motif juridiquement retenu ni décision finale établie.'}
                     for key,item in sorted(signals.items(),key=lambda kv:-len(kv[1]['families']))]
    return {
        'scope_type':scope_type,'scope_value':scope_value,'items':items[:max(1,min(int(limit),30))],
        'cooccurrences':bundles[:15], 'tracker_signals':tracker_signals[:12], 'favorable_positions':favorable_positions[:8],
        'diagnostics':{'portfolio_families':portfolio,'documented_families':len(unique_scoped),
                       'adverse_documented_families':len(denominator),'final_adverse_families':len(final_denominator),
                       'favorable_final_families':len(favorable),'tracker_only_families':tracker_only,
                       'validated_cases':len(scoped),'confirmed_observations':sum(map(len,(v for g in by_theme.values() for v in g.values()))),
                       'decision_note':'Les décisions favorables sont un contexte contradictoire global, pas automatiquement des contre-exemples du même motif.'},
        'guardrails':['Les trackers constituent des pistes de recherche, jamais des motifs établis.',
                      'La PR et la DIC ne valent pas décision définitive.',
                      'Un rejet administratif peut être suivi d’un TA ou d’une CAA : ne pas clôturer le contentieux.',
                      'Une famille ne compte qu’une fois par motif ; plusieurs exercices restent distingués dans les preuves.',
                      'Aucune publication ni affectation administrative automatique.'],
        'method':'Corpus documentaire validé → motif confirmé → regroupement par famille de motifs (sans double comptage des familles) → distinction acte définitif/provisoire → preuve et lacune → validation humaine.',
        'taxonomy_groups':{k:list(v) for k,v in __import__('ipbox.motif_taxonomy',fromlist=['MOTIF_GROUPS']).MOTIF_GROUPS.items()}
    }
