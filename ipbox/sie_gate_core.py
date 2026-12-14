"""SIE Gate: projection auditable dossier × exercice × dispositif.

Toutes les sources originales demeurent intactes. Les arbitrages humains sont
stockés à part, avec motif et auteur. Les signaux de suivi et les pièces
validées ne sont jamais présentés avec le même niveau de preuve.
"""
from __future__ import annotations
from collections import defaultdict, Counter
import csv, html, io, re
from .storage import db, rows, row, log
from .procedure_truth import validated_document_years, year_tokens, normalize_procedure
from .scope_policy import classify_device, record_scope, is_ipbox_record
from .portfolio_scope import active_family_ids
from .finance import financial_rows
from .journey_engine import _structured_source_processes
from .motif_taxonomy import primary_axis, project_motif

DECISIONS={'accepte','refuse_redresse','en_cours','a_qualifier'}
AXES=('Technique','Financier','Procédural','À qualifier')
TYPES=('DIC','CF','RPC','RH1','RH2','MEDIATION','TA','CAA','PR','AUTRE')
STATES=('ouverte','reponse','cloturee','non_qualifiee')
PLACEHOLDERS=('en cours','non qualifié','non qualifie','ras','aucun','n/a','à confirmer','a confirmer','-','')


def ensure_schema():
    with db() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS sg_decisions (
          family_id TEXT NOT NULL, fiscal_year TEXT NOT NULL, device TEXT NOT NULL,
          decision TEXT NOT NULL, subtype TEXT DEFAULT '', evidence TEXT DEFAULT '', note TEXT DEFAULT '',
          reviewed_by TEXT DEFAULT '', updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY(family_id,fiscal_year,device));
        CREATE TABLE IF NOT EXISTS sg_steps (
          id INTEGER PRIMARY KEY AUTOINCREMENT, family_id TEXT NOT NULL, fiscal_year TEXT NOT NULL,
          device TEXT NOT NULL, procedure_type TEXT NOT NULL, round_number INTEGER DEFAULT 1,
          label TEXT NOT NULL, date TEXT DEFAULT '', state TEXT DEFAULT 'non_qualifiee',
          axis TEXT DEFAULT 'À qualifier', question TEXT DEFAULT '', response TEXT DEFAULT '',
          document_id INTEGER, source_record_id INTEGER, note TEXT DEFAULT '',
          created_by TEXT DEFAULT '', updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS ix_sg_steps_family ON sg_steps(family_id,fiscal_year,device);
        CREATE TABLE IF NOT EXISTS sg_process_participants (
          id INTEGER PRIMARY KEY AUTOINCREMENT, family_id TEXT NOT NULL, fiscal_year TEXT NOT NULL,
          device TEXT NOT NULL, procedure_type TEXT NOT NULL, role TEXT NOT NULL, name TEXT NOT NULL,
          note TEXT DEFAULT '', created_by TEXT DEFAULT '', updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS ix_sg_process_participants_scope
          ON sg_process_participants(family_id,fiscal_year,procedure_type);
        ''')


def _fy(value):
    y=validated_document_years(value)
    if y:return sorted(y)
    raw=str(value or '').strip()
    if re.fullmatch(r'(?i)(?:décalé\s*)?(?:20\d{2}[\s&,;/+-]*)+',raw):return sorted(year_tokens(raw))
    return []


def _device(value):
    return classify_device(value)['device']


def _fate(value):
    s=str(value or '').casefold().strip()
    if s in ('favorable','favorable_partiel','clos_accepte','rembourse','accepté','accepte') or any(t in s for t in ('clos - accepté','clos - accepte','remboursé','remboursement accord','admis')):return 'accepte'
    if s in ('defavorable','rejet_rpc','cloture_defavorable','redressement_confirme') or any(t in s for t in ('rejet -','rejet rpc','rejete','rejeté','redressement définitif')):return 'refuse_redresse'
    if s in ('en_cours','instruction','controle_en_cours','rpc_deposee','dic_en_cours'):return 'en_cours'
    return ''


def _axis(raw):
    return primary_axis(raw, short=True)


def _valid_issue(s):
    v=re.sub(r'\s+',' ',str(s or '').strip())
    return v if v and v.casefold() not in PLACEHOLDERS and len(v)>=6 and not re.search(r'(?:azerty|qwerty|lorem ipsum|test test)',v,re.I) else ''


def _procedure(rec):
    p=normalize_procedure(rec.get('procedure_type'))
    if p:return p
    s=str(rec.get('status') or '').casefold()
    if 'dic' in s or 'dci' in s:return 'DIC'
    if 'contrôle fiscal' in s or 'controle fiscal' in s:return 'CF'
    if 'rpc' in s or 'réclamation' in s:return 'RPC'
    if 'ctx' in s or 'contentieux' in s:return 'CONTENTIEUX'
    return ''


def overview(family_id='',year='',device='',region='',limit=600):
    ensure_schema()
    active_ids=active_family_ids()
    fams={f['id']:f for f in rows('SELECT id,company_display,manual_region,manual_sie FROM case_families') if f['id'] in active_ids}
    records=rows('''SELECT id,source_name,source_sheet,source_row,family_id,fiscal_years,device,problematic,
                  issue_outcome,status,stage_code,procedure_type,learning_region,administration,source_quality,raw_json,comments,tribunal
                  FROM source_records WHERE family_id IS NOT NULL AND COALESCE(is_current,1)=1''')
    records=[r for r in records if is_ipbox_record(r)]
    finances=financial_rows()
    steps=[s for s in rows('SELECT * FROM sg_steps ORDER BY date,id') if is_ipbox_record(s)]
    manual={(x['family_id'],x['fiscal_year'],_device(x['device'])):x for x in rows('SELECT * FROM sg_decisions') if is_ipbox_record(x)}
    groups=defaultdict(lambda:{'sources':[],'finances':[],'steps':[]})
    for r in records:
        for y in _fy(r.get('fiscal_years')):
            groups[(r['family_id'],y,record_scope(r)['device'])]['sources'].append(r)
    for f in finances:
        if re.fullmatch(r'20\d{2}',str(f.get('fiscal_year') or '')):
            groups[(f['family_id'],str(f['fiscal_year']),'IP BOX')]['finances'].append(f)
    for s in steps:
        groups[(s['family_id'],s['fiscal_year'],_device(s['device']))]['steps'].append(s)
    for k in manual:groups[k] # manual decision may exist without tracker
    results=[]
    for (fid,fy,dev),bucket in sorted(groups.items()):
        fam=fams.get(fid)
        if not fam:continue
        if family_id and fid!=family_id:continue
        if year and fy!=year:continue
        if device and dev!=device:continue
        ss=bucket['sources'];ff=bucket['finances'];extra=bucket['steps']
        regions=[r['learning_region'] for r in ss if r.get('learning_region')]
        reg=fam.get('manual_region') or (Counter(regions).most_common(1)[0][0] if regions else '')
        if region and region!=reg:continue
        votes=[];processes=set();issues=[]
        for r in ss:
            fate=_fate(r.get('issue_outcome')) or _fate(r.get('stage_code')) or _fate(r.get('status'))
            if fate:votes.append((fate,r['source_name'],r['id']))
            processes.update(kind for kind, _ in _structured_source_processes(r))
            iss=_valid_issue(r.get('problematic'))
            if iss:issues.append({'text':iss,'source':r['source_name'],'source_id':r['id'],'axis':_axis(iss),
                                 'source_kind':'suivi','priority':0 if r['source_name']=='SUIVI_OPERATIONNEL_PRIORITAIRE' else (1 if r['source_name']=='CF_DIC_TA' else 2)})
        for f in ff:
            fate=_fate(f.get('issue_outcome')) or _fate(f.get('financial_status'))
            if fate:votes.append((fate,'finance:'+str(f.get('source_quality') or ''),f['id']))
            p=normalize_procedure(f.get('procedure_type'))
            if p:processes.add(p)
            iss=_valid_issue(f.get('dominant_motif'))
            if iss and f.get('motif_status') in ('confirmed','validated'):
                issues.append({'text':iss,'source':f.get('motif_source') or 'qualification_financiere','source_id':f['id'],'axis':_axis(iss),
                               'source_kind':'qualification','priority':-1})
        for s in extra:processes.add(s['procedure_type'])
        pv={v[0] for v in votes}
        # A status 'en cours' in another tracker does not invalidate proven acceptance.
        has_conflict='accepte' in pv and 'refuse_redresse' in pv
        result='a_qualifier' if not pv else ('a_qualifier' if has_conflict else ('accepte' if 'accepte' in pv else ('refuse_redresse' if 'refuse_redresse' in pv else 'en_cours')))
        override=manual.get((fid,fy,dev))
        if override:result=override['decision']
        # A disputed administrative decision and the current TA appeal are two independent facts.
        litig=bool({'CONTENTIEUX','TA','CAA'} & processes) or any(re.search(r'\b(?:TA|CAA|tribunal administratif)\b', str(r.get('status') or ''), re.I) for r in ss)
        # Corpus métier : la saisine du TA est précédée d'une position contestée.
        # Qualification présumée (jamais documentaire) lorsqu'aucun résultat explicite
        # n'a été retrouvé ; elle est signalée dans la file de fiabilisation.
        prior_rejection_inferred = bool(litig and not override and not ({'accepte','refuse_redresse'} & pv))
        if prior_rejection_inferred:result='refuse_redresse'
        stages=' '.join((str(r.get('stage_code') or '')+' '+str(r.get('status') or '')).lower() for r in ss)
        sub=''
        if result=='accepte':
            if 'CF' in processes:sub='accepté avec CF identifiée'
            elif 'DIC' in processes:sub='accepté avec DIC identifiée'
            else:sub='accepté sans DIC identifiée'
        elif result=='refuse_redresse':
            if prior_rejection_inferred:sub='Position défavorable antérieure présumée · recours TA/CAA (à confirmer)'
            elif 'rejet_rpc' in stages or 'rejet rpc' in stages:sub='RPC rejetée'
            elif 'rejet' in stages and 'CF' not in processes:sub='Rejet de la requête initiale'
            elif 'CF' in processes:sub='Redressement / refus avec CF'
            elif 'DIC' in processes:sub='Refus avec DIC'
            else:sub='Refus / redressement'
        elif result=='en_cours':sub='En instruction'
        # Principal issue is unique; do not turn many incidental comment phrases into many rejection motives.
        issues.sort(key=lambda x:(x['priority'],x['source_id']))
        principal=issues[0] if issues and result=='refuse_redresse' else None
        by_source=defaultdict(set)
        for v,src,_ in votes:by_source[src].add(v)
        divergence=len({x for x in pv if x in ('accepte','refuse_redresse')})>1
        gaps=[]
        if len({r['source_name'] for r in ss})>=2:
            for col,label in (('problematic','Motif'),('issue_outcome','Issue')):
                presented={r['source_name'] for r in ss if _valid_issue(r.get(col)) if col=='problematic'} if col=='problematic' else {r['source_name'] for r in ss if _fate(r.get(col))}
                if presented and presented!={r['source_name'] for r in ss}:gaps.append(label+' présent seulement dans certaines sources')
        if divergence:gaps.insert(0,'Contradiction acceptation / refus entre sources ou exercices financiers')
        if prior_rejection_inferred:gaps.append('Décision administrative contestée présumée avant TA/CAA ; retrouver la pièce de rejet')
        if override:gaps.append('Arbitrage consultant saisi : '+str(override.get('evidence') or 'sans pièce référencée'))
        # A later DIC does not annul a prior reimbursement absent an explicit contrary outcome.
        results.append({'family_id':fid,'company':fam['company_display'],'fiscal_year':fy,'device':dev,
          'region':reg,'sie':fam.get('manual_sie') or '', 'decision':result,'subtype':override['subtype'] if override and override.get('subtype') else sub,
          'decision_basis':'arbitrage_humain' if override else ('inference_recours_ta_a_confirmer' if prior_rejection_inferred else ('sources_contradictoires' if has_conflict else 'projection_sources')),
          'litigation_history':litig,'procedures':sorted(processes),'rounds':len({(s['procedure_type'], s['round_number']) for s in extra}),
          'dominant_issue':principal,'possible_issues':issues[:8],'issues_count':len(issues),
          'source_count':len({s['source_name'] for s in ss}),'source_rows':[{'id':s['id'],'file':s['source_name'],'line':s['source_row'],
                      'state':s.get('issue_outcome') or s.get('status'),'problematic':s.get('problematic') or ''} for s in ss],
          'finance_source_count':len(ff),'finance_sources':[{
              'financial_id':f['id'],'source_label':f.get('source_label') or '',
              'source_quality':f.get('source_quality') or '', 'document_id':f.get('document_id'),
              'page_ref':f.get('page_ref') or '',
              'document_url':f"/api/documents/{f['document_id']}/file" if f.get('document_id') else ''
          } for f in ff], 'discrepancies':gaps,'needs_review':bool(gaps or result=='a_qualifier'),
          'manual':bool(override),'manual_note':override.get('note') if override else '',
          'manual_evidence':override.get('evidence') if override else ''})
    # Filter by limit only at the API boundary; never truncate statistics.
    totals=Counter(x['decision'] for x in results)
    return {'summary':{'couples':len(results),'dossiers':len({x['family_id'] for x in results}),
       'accepte':totals['accepte'],'refuse_redresse':totals['refuse_redresse'],'en_cours':totals['en_cours'],
       'a_qualifier':totals['a_qualifier'],'a_revoir':sum(x['needs_review'] for x in results)},
       'records':results[:min(max(int(limit),1),3000)],
       'scope':{'family_id':family_id,'year':year,'device':device,'region':region},
       'method':'Une ligne par dossier × exercice × dispositif. Sources intactes ; acceptation, rejet et instruction déduits des qualifications explicites, recours historique séparé, divergences signalées. La DIC et la CF ne constituent pas seules un rejet. Les informations de suivi sont des indices, non des preuves documentaires. Les positions défavorables présumées avant TA sont signalées à vérifier.'}


def _legacy_learning_matrix(region='', include_tracking=True):
    # Matrice à deux niveaux de preuve, 1 motif principal par famille/exercice.

    # Le suivi peut témoigner d'une contestation, même si l'issue actuelle est TA.
    # Aucun motif de la colonne PROBLEMATIQUE DOSSIER n'est labellisé documenté.
    data=overview(region=region,limit=3000)['records']
    documents=defaultdict(list)
    case_rows=rows('''SELECT c.id,c.family_id,c.company,c.fiscal_years,c.learning_region,
        o.id motive_id,o.category,o.importance,o.fact,o.pages,o.source_file
        FROM cases c JOIN motif_observations o ON o.case_id=c.id
        WHERE c.validated=1 AND c.outcome='defavorable' AND o.human_status='confirmed'
        ORDER BY CASE o.importance WHEN 'Principal' THEN 0 ELSE 1 END,o.id''')
    for c in case_rows:
        for fy in validated_document_years(c.get('fiscal_years')):
            documents[(c['family_id'],fy)].append(c)
    groups=defaultdict(lambda:{'documented':{},'tracking_only':{}})
    for x in data:
        # A TA is evidence of a contested trajectory, not proof of the final issue.
        if x['decision']=='accepte':continue
        k=(x['family_id'],x['fiscal_year'])
        docs=documents.get(k) or []
        validated=docs[0] if docs else None
        original=x.get('dominant_issue') or ((x.get('possible_issues') or [None])[0])
        reg=x['region'] or ((validated or {}).get('learning_region') or 'Région à qualifier')
        if region and reg!=region:continue
        if validated:
            motive=validated.get('category') or 'À qualifier';axis=_axis(motive)
            # o.category is often a validated category rather than a free-text comment.
            detail={'family_id':x['family_id'],'company':x['company'],'year':x['fiscal_year'],
                'device':x['device'],'motive':motive,'axis':axis,
                'source':'Pièce : '+str(validated.get('source_file') or ''),
                'source_id':validated['motive_id'],'basis':'motif confirmé sur document'}
            groups[(reg,axis)]['documented'][x['family_id']]=detail
        elif original and (x['decision']=='refuse_redresse' or x['litigation_history']):
            detail={'family_id':x['family_id'],'company':x['company'],'year':x['fiscal_year'],
                'device':x['device'],'motive':original['text'],'axis':original['axis'],
                'source':original['source'],'source_id':original['source_id'],
                'basis':'colonne PROBLEMATIQUE DOSSIER (suivi non documenté)'}
            groups[(reg,original['axis'])]['tracking_only'].setdefault(x['family_id'],detail)
    out=[]
    for (reg,axis),g in groups.items():
        d=set(g['documented']);t=set(g['tracking_only'])-d
        if include_tracking or d:
            out.append({'region':reg,'axis':axis,'documented_count':len(d),'tracking_only_count':len(t),
                'total':len(d|t),'documented':list(g['documented'].values()),
                'tracking_only':[v for fid,v in g['tracking_only'].items() if fid not in d]})
    return {'cells':sorted(out,key=lambda x:(x['region'],x['axis'])),
       'method':'Familles distinctes par région et axe, motif principal unique par famille/exercice. Les pièces validées et le suivi sont conservés dans deux sous-populations. Un recours TA est un contexte de litige, non la preuve à lui seul d’un motif de refus.'}

def learning_matrix(region='', include_tracking=True, fiscal_year='', procedure=''):
    """Every confirmed ground remains visible; one family contribution per axis."""
    active = active_family_ids()
    groups = defaultdict(lambda: {'documented': {}, 'tracking_only': {}})
    tracking_scope = {(r['family_id'], y) for r in rows('SELECT family_id,fiscal_years,procedure_type FROM source_records WHERE COALESCE(is_current,1)=1')
                      if normalize_procedure(r['procedure_type']) == normalize_procedure(procedure)
                      for y in validated_document_years(r['fiscal_years'])} if procedure else None
    if include_tracking:
        for cell in _legacy_learning_matrix(region, True)['cells']:
            for item in cell['tracking_only']:
                if tracking_scope is not None and (item['family_id'],str(item.get('year'))) not in tracking_scope:
                    continue
                if not fiscal_year or str(item.get('year')) == str(fiscal_year):
                    groups[(cell['region'], cell['axis'])]['tracking_only'][item['family_id']] = item
    documents = defaultdict(list)
    for d in rows('SELECT id,case_id,filename FROM documents'):
        documents[d['case_id']].append(d)
    query = '''SELECT c.id case_id,c.family_id,c.company,c.fiscal_years,c.learning_region,c.procedure_type,
          f.company_display,f.manual_region,o.id motive_id,o.category,o.submotive,o.importance,o.fact,o.pages,o.source_file
          FROM cases c JOIN motif_observations o ON o.case_id=c.id JOIN case_families f ON f.id=c.family_id
          WHERE c.validated=1 AND c.outcome='defavorable' AND o.human_status='confirmed'
          AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin') ORDER BY o.id'''
    for value in rows(query):
        if value['family_id'] not in active:
            continue
        if procedure and normalize_procedure(value['procedure_type']) != normalize_procedure(procedure):
            continue
        ys = sorted(validated_document_years(value['fiscal_years']))
        if fiscal_year:
            ys = [y for y in ys if y == str(fiscal_year)]
        if not ys:
            continue
        reg = value['manual_region'] or value['learning_region'] or 'Région à qualifier'
        if region and reg != region:
            continue
        navigation = project_motif(value['category'],value['submotive'],value['fact'])
        for axis in navigation['families']:
            key = value['family_id']
            item = groups[(reg, axis)]['documented'].setdefault(key, {'family_id': key, 'company': value['company_display'],
                'year': '', 'years': [], 'device': 'IP BOX', 'axis': axis, 'motifs': [], 'source': 'Pièces validées',
                'source_id': value['motive_id'], 'basis': 'motifs confirmés sur documents'})
            item['years'] = sorted(set(item['years']) | set(ys))
            item['year'] = ', '.join(item['years'])
            item['motifs'].append({'id': value['motive_id'], 'category': value['category'], 'submotive': value['submotive'] or '',
                'fact': value['fact'] or '', 'pages': value['pages'] or '', 'case_id': value['case_id'],
                'navigation':navigation,'display_label':navigation['display_label'],
                'document_ids': [d['id'] for d in documents[value['case_id']]],
                'filenames': [d['filename'] for d in documents[value['case_id']]]})
            item['motive'] = ' · '.join(dict.fromkeys(m['navigation']['group'] for m in item['motifs']))
    cells = []
    for (reg, axis), g in groups.items():
        known = set(g['documented'])
        pending = set(g['tracking_only']) - known
        if not known and not include_tracking:
            continue
        cells.append({'region': reg, 'axis': axis, 'documented_count': len(known), 'tracking_only_count': len(pending),
            'total': len(known | pending), 'documented': list(g['documented'].values()),
            'tracking_only': [g['tracking_only'][k] for k in sorted(pending)]})
    return {'cells': sorted(cells, key=lambda x: (x['region'], x['axis'])),
        'method': 'Dossiers distincts par région et axe. Tous les motifs confirmés sont conservés avec leurs exercices et sources. Un dossier peut relever de plusieurs axes ; les cellules ne s’additionnent pas. Les informations à confirmer restent séparées des motifs documentés.'}


def save_decision(payload,actor='Consultant'):
    ensure_schema()
    if not is_ipbox_record(payload):raise ValueError('Le suivi est réservé à l’IP BOX ; CIR/CII restent uniquement un contexte de contrôle fiscal.')
    fid=str(payload.get('family_id') or '');fy=str(payload.get('fiscal_year') or '');dev=_device(payload.get('device'))
    dec=str(payload.get('decision') or '');note=str(payload.get('note') or '').strip()
    if fid not in active_family_ids():raise ValueError('Dossier absent du périmètre de suivi IP BOX')
    if not re.fullmatch(r'20\d{2}',fy) or dec not in DECISIONS:raise ValueError('Exercice ou qualification incorrect')
    if not note or len(note)<8:raise ValueError('Indiquez la justification de la correction (8 caractères minimum).')
    with db() as con:
        con.execute('''INSERT INTO sg_decisions(family_id,fiscal_year,device,decision,subtype,evidence,note,reviewed_by)
          VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(family_id,fiscal_year,device) DO UPDATE SET
          decision=excluded.decision,subtype=excluded.subtype,evidence=excluded.evidence,note=excluded.note,
          reviewed_by=excluded.reviewed_by,updated_at=CURRENT_TIMESTAMP''',
          (fid,fy,dev,dec,str(payload.get('subtype') or '')[:150],str(payload.get('evidence') or '')[:500],note[:3000],actor))
    log('sg_decision_edited','family',fid,{'year':fy,'device':dev,'decision':dec,'actor':actor})
    return overview(family_id=fid,year=fy,device=dev)['records'][0]


def save_step(payload,actor='Consultant'):
    ensure_schema()
    if not is_ipbox_record(payload):raise ValueError('Le suivi est réservé à l’IP BOX ; aucun round autonome CIR/CII ne peut être créé.')
    fid=str(payload.get('family_id') or '');fy=str(payload.get('fiscal_year') or '');dev=_device(payload.get('device'))
    typ=str(payload.get('procedure_type') or '').upper();state=str(payload.get('state') or 'non_qualifiee')
    axis=str(payload.get('axis') or 'À qualifier');label=str(payload.get('label') or '').strip()
    date=str(payload.get('date') or '').strip();idx=int(payload.get('id') or 0)
    raw_round = payload.get('round_number')
    if raw_round not in (None, '') and not re.fullmatch(r'[0-9]{1,3}', str(raw_round)):
        raise ValueError('Numéro de round invalide')
    round_number = int(raw_round) if raw_round not in (None, '') else None
    if fid not in active_family_ids():raise ValueError('Dossier absent du périmètre de suivi IP BOX')
    if not re.fullmatch(r'20\d{2}',fy) or typ not in TYPES or state not in STATES or axis not in AXES:raise ValueError('Paramètres de l’étape invalides')
    if not label or len(label)>250:raise ValueError('Libellé ou numéro de round invalide')
    if date and not re.fullmatch(r'20\d{2}-\d\d-\d\d',date):raise ValueError('Date au format AAAA-MM-JJ requise')
    did=payload.get('document_id') or None;rid=payload.get('source_record_id') or None
    if did and not row('SELECT d.id FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=? AND c.family_id=?',(did,fid)):raise ValueError('Document introuvable ou étranger au dossier')
    if rid and not row('SELECT id FROM source_records WHERE id=? AND family_id=?',(rid,fid)):raise ValueError('Source non rattachée au dossier')
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        if idx:
            old=con.execute('SELECT round_number FROM sg_steps WHERE id=? AND family_id=?',(idx,fid)).fetchone()
            if not old:raise ValueError('Étape introuvable dans ce dossier')
            if round_number is None:
                round_number = old['round_number']
        elif round_number is None:
            round_number = con.execute('''SELECT COALESCE(MAX(round_number),0)+1 FROM sg_steps
                WHERE family_id=? AND fiscal_year=? AND device=? AND procedure_type=?''',
                (fid,fy,dev,typ)).fetchone()[0]
        if not 1 <= round_number <= 100:
            raise ValueError('Le numéro de round doit être compris entre 1 et 100')
        vals=(fid,fy,dev,typ,round_number,label,date,state,axis,str(payload.get('question') or '')[:4000],
              str(payload.get('response') or '')[:4000],did,rid,str(payload.get('note') or '')[:2000],actor)
        if idx:
            con.execute('''UPDATE sg_steps SET fiscal_year=?,device=?,procedure_type=?,round_number=?,label=?,date=?,state=?,axis=?,
                       question=?,response=?,document_id=?,source_record_id=?,note=?,created_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?''',vals[1:]+(idx,))
        else:
            idx=con.execute('''INSERT INTO sg_steps(family_id,fiscal_year,device,procedure_type,round_number,label,date,state,axis,question,response,
                document_id,source_record_id,note,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',vals).lastrowid
    log('sg_step_edited','family',fid,{'id':idx,'year':fy,'type':typ,'actor':actor})
    return dict(row('SELECT * FROM sg_steps WHERE id=?',(idx,)))


def delete_step(idx,actor='Consultant'):
    ensure_schema();old=row('SELECT * FROM sg_steps WHERE id=?',(idx,))
    if not old:raise ValueError('Étape introuvable')
    with db() as con:con.execute('DELETE FROM sg_steps WHERE id=?',(idx,))
    log('sg_step_deleted','family',old['family_id'],{'step':idx,'actor':actor})
    return {'ok':True,'id':idx}


def steps_for(family_id='',year=''):
    ensure_schema()
    sql='SELECT * FROM sg_steps WHERE 1=1';vals=[]
    if family_id:sql+=' AND family_id=?';vals.append(family_id)
    if year:sql+=' AND fiscal_year=?';vals.append(year)
    return [s for s in rows(sql+' ORDER BY fiscal_year,procedure_type,round_number,date,id',tuple(vals)) if is_ipbox_record(s)]


def process_participants_for(family_id='',year='',procedure_type=''):
    ensure_schema()
    sql='SELECT * FROM sg_process_participants WHERE 1=1';vals=[]
    if family_id:sql+=' AND family_id=?';vals.append(family_id)
    if year:sql+=' AND fiscal_year=?';vals.append(year)
    if procedure_type:sql+=' AND procedure_type=?';vals.append(str(procedure_type).upper())
    return [x for x in rows(sql+' ORDER BY fiscal_year,procedure_type,id',tuple(vals)) if is_ipbox_record(x)]


def save_process_participant(payload,actor='Consultant'):
    ensure_schema()
    fid=str(payload.get('family_id') or '')
    fiscal_year=str(payload.get('fiscal_year') or '')
    device=_device(payload.get('device'))
    procedure_type=str(payload.get('procedure_type') or '').upper()
    role=str(payload.get('role') or '').strip().casefold()
    name=re.sub(r'\s+',' ',str(payload.get('name') or '').strip())
    note=str(payload.get('note') or '').strip()
    if fid not in active_family_ids():raise ValueError('Dossier absent du périmètre de suivi IP BOX')
    if not re.fullmatch(r'20\d{2}',fiscal_year) or procedure_type not in TYPES:raise ValueError('Exercice ou procédure invalide')
    if role not in {'inspecteur','direction','sie','service','tribunal','pole','brigade'}:raise ValueError('Rôle intervenant invalide')
    if not name or len(name)>200:raise ValueError('Nom de l’intervenant invalide')
    if role!='inspecteur':
        from .admin_units import form_entity
        entity=form_entity(role,name)
        role,name=entity['kind'],entity['name']
    with db() as con:
        idx=con.execute('''INSERT INTO sg_process_participants(family_id,fiscal_year,device,procedure_type,role,name,note,created_by)
          VALUES(?,?,?,?,?,?,?,?)''',(fid,fiscal_year,device,procedure_type,role,name,note[:1000],actor)).lastrowid
    log('sg_process_participant_added','family',fid,{'id':idx,'year':fiscal_year,'type':procedure_type,'role':role,'actor':actor})
    return dict(row('SELECT * FROM sg_process_participants WHERE id=?',(idx,)))


def delete_process_participant(idx,actor='Consultant'):
    ensure_schema();old=row('SELECT * FROM sg_process_participants WHERE id=?',(idx,))
    if not old:raise ValueError('Intervenant introuvable')
    with db() as con:con.execute('DELETE FROM sg_process_participants WHERE id=?',(idx,))
    log('sg_process_participant_deleted','family',old['family_id'],{'id':idx,'actor':actor})
    return {'ok':True,'id':idx}


def export_csv(**kwargs):
    include_sources=kwargs.pop('include_sources',True)
    data=overview(**kwargs,limit=3000)['records']
    if not include_sources:
        from .provenance import public_payload
        data=public_payload(data)
    buff=io.StringIO();w=csv.writer(buff,delimiter=';',lineterminator='\r\n')
    w.writerow(['Entreprise','Dossier','Exercice','Dispositif','Région','Décision','Parcours','Procédures','Voie TA historique',
      'Motif principal','Nature de la preuve','Fichier source','Sources','Anomalies','Arbitrage humain'])
    for a in data:
        m=a['dominant_issue'] or {};w.writerow([a['company'],a['family_id'],a['fiscal_year'],a['device'],a['region'],a['decision'],
          a['subtype'],' / '.join(a['procedures']),'Oui' if a['litigation_history'] else 'Non',m.get('text') or '',m.get('source_kind') or '',
          m.get('source') or '',a['source_count'],' | '.join(a['discrepancies']),'Oui' if a['manual'] else 'Non'])
    return '\ufeff'+buff.getvalue()


def export_html(**kwargs):
    include_sources=kwargs.pop('include_sources',True)
    data=overview(**kwargs,limit=3000);esc=html.escape
    if not include_sources:
        from .provenance import public_payload
        data=public_payload(data)
    pairs=data['records'];tot=data['summary']
    style='''body{font:14px system-ui,Arial;color:#15283f;margin:32px}h1{font-size:26px}p{color:#5a6c83}
    .k{display:flex;gap:12px;margin:22px 0}.k div{padding:15px;border:1px solid #c8d6e6;border-radius:8px;flex:1}
    .k b{display:block;font-size:24px}table{border-collapse:collapse;width:100%;font-size:11px}th{background:#e9f0f9;text-align:left}th,td{padding:9px;border-bottom:1px solid #dbe3ed;vertical-align:top}
    @media print{body{margin:13mm}.k div{break-inside:avoid}tr{break-inside:avoid}}'''
    rr=''.join('<tr>'+''.join('<td>'+esc(str(v))+'</td>' for v in [x['company'],x['fiscal_year'],x['device'],x['decision'],x['subtype'],
       ', '.join(x['procedures']),x['dominant_issue']['text'] if x['dominant_issue'] else '',
       x['dominant_issue']['source_kind'] if x['dominant_issue'] else '',', '.join(x['discrepancies'])])+'</tr>' for x in pairs)
    return f'''<!doctype html><html lang="fr"><head><meta charset="UTF-8"><title>SIE Gate — Rapport auditable</title><style>{style}</style></head><body>
    <small>SIE GATE • RAPPORT DE PORTFEUILLE • SOURCES DISTINCTES</small><h1>Décisions par dossier, exercice et dispositif</h1>
    <p>Lecture exploratoire : les informations des fichiers de suivi ne sont pas assimilées à des preuves documentaires. Les recours historiques ne déterminent pas à eux seuls l'issue actuelle.</p>
    <section class="k">{''.join(f'<div><b>{tot[t]}</b>{l}</div>' for t,l in [('accepte','Acceptés'),('refuse_redresse','Refusés / redressés'),('en_cours','En cours'),('a_revoir','À contrôler')])}</section>
    <table><thead><tr>{''.join('<th>'+t+'</th>' for t in ['Entreprise','Année','Dispositif','Décision','Sous-parcours','Voies','Motif principal','Preuve','Écarts'])}</tr></thead><tbody>{rr}</tbody></table>
    <p>Méthode : une ligne unique par dossier × exercice × dispositif. Source initiale conservée. Les observations incertaines requièrent validation.</p></body></html>'''
