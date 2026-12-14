from __future__ import annotations
from collections import Counter, defaultdict
import math,re
from .storage import rows,row,db,log
from .journey_engine import build_family_journeys
from .admin_units import normalize_sie
from .scope_policy import is_ipbox_record
from .scope_cleanup import explicit_ipbox_refund_split, SPLIT_TAG
from .motif_taxonomy import primary_axis, UNQUALIFIED
from .rejection_motifs import confirmed_rejection_observations, summarize_rejection_motifs

BUCKETS={
    'tracked':('Enjeu IS total suivi','Base financière réconciliée. Elle se décompose exclusivement en actif + sécurisé + refusé/redressé ; ne pas additionner les sous-ensembles remboursé et contesté.'),
    'active':('Enjeu IS encore actif','Part du gain d’IS suivi qui reste ouverte sans refus/redressement matérialisé.'),
    'secured':('Remboursement / admission','Gain d’IS admis ou remboursé. Le remboursement effectivement constaté est un sous-ensemble de l’admission et ne doit pas être additionné une seconde fois.'),
    'refunded':('dont remboursement effectué','Part de l’admission donnant lieu à un remboursement effectivement documenté.'),
    'adverse':('Gain IS refusé / redressé','Part du gain d’IS ayant déjà fait l’objet d’un refus, rejet, redressement ou d’une position défavorable matérialisée.'),
    'contested':('dont contesté / contentieux','Sous-ensemble du refusé/redressé actuellement contesté (réclamation, recours, TA/CAA/CE).'),
}
RISK_AXES=['Technique / éligibilité','Financier / valorisation','Procédural / documentaire']
MOTIF_CATALOG=[
    "Originalité / droit d'auteur",'R&D éligible','Nexus / lien dépenses-actif',
    'Nature des revenus / concession','Ventilation des revenus','Calculs / cohérence chiffrée',
    'Justificatifs / traçabilité','Formel / procédure'
]

def _num(v):
    try:return float(v or 0)
    except:return 0.0

def financial_amount_basis(fin):
    """Human-readable nature of the announced amount.

    IP BOX result is an accounting/tax-result basis. Gain IS is the tax benefit/exposure.
    They must never be displayed as interchangeable amounts.
    """
    result=_num(fin.get('ipbox_result'))
    gain=max(_num(fin.get('is_gain_claimed')),_num(fin.get('is_gain_at_risk')),_num(fin.get('is_gain_redressed')),_num(fin.get('is_gain_accepted')),_num(fin.get('is_gain_refunded')) )
    if result>0 and gain>0:return {'code':'ipbox_result_and_is_gain','label':"Enjeu de gain d’IS · résultat IP BOX suivi séparément",'ipbox_result':result,'is_gain':gain}
    if result>0:return {'code':'ipbox_result','label':"Résultat IP BOX contesté / suivi",'ipbox_result':result,'is_gain':0.0}
    if gain>0:return {'code':'is_gain','label':"Enjeu de gain d’IS",'ipbox_result':0.0,'is_gain':gain}
    return {'code':'unqualified','label':'Nature du montant à qualifier','ipbox_result':result,'is_gain':gain}

def _value(fin,metric):
    # V8.4: always prefer reconciled mutually-exclusive financial buckets.
    cmap={'tracked':'canonical_total','active':'canonical_active','secured':'canonical_secured','refunded':'canonical_refunded','adverse':'canonical_adverse','contested':'canonical_contested'}
    if cmap.get(metric) in fin:return _num(fin.get(cmap[metric]))
    if metric=='tracked': return max(_num(fin.get('is_gain_claimed')),_num(fin.get('is_gain_at_risk')),_num(fin.get('is_gain_redressed')),_num(fin.get('is_gain_accepted')),_num(fin.get('is_gain_refunded')))
    if metric=='active': return _num(fin.get('is_gain_at_risk'))
    if metric=='secured': return _num(fin.get('is_gain_accepted'))
    if metric=='refunded': return _num(fin.get('is_gain_refunded'))
    if metric=='adverse': return _num(fin.get('is_gain_redressed'))
    if metric=='contested': return 0.0
    return 0.0

def _canonicalize_financial_rows(data):
    """Reconcile money without double counting.

    Primary buckets are mutually exclusive: active + secured + adverse = total tracked.
    Refunded is a subset of secured. Contested is a subset of adverse.
    A TA/contentieux cannot remain in active exposure: the underlying position is already adverse
    and is now being challenged. This function never rewrites source data; it adds an auditable
    canonical view used by dashboards and BI.
    """
    for x in data:
        claim=_num(x.get('is_gain_claimed')); risk=_num(x.get('is_gain_at_risk')); red=_num(x.get('is_gain_redressed')); acc=_num(x.get('is_gain_accepted')); ref=_num(x.get('is_gain_refunded'))
        total=max(claim,risk,red,acc,ref)
        line_outcome=(x.get('issue_outcome') or '').strip().lower()
        financial_status=(x.get('financial_status') or '').strip().lower()
        # V8.8: the financial truth is year-local. A TA/CF/RPC on another fiscal year of the
        # same company must never reclassify this line through a family-level snapshot.
        if line_outcome:
            outcome=line_outcome
        elif 'cloture_favorable' in financial_status or 'clôture_favorable' in financial_status:
            outcome='favorable'
        elif 'cloture_defavorable' in financial_status or 'clôture_defavorable' in financial_status:
            outcome='defavorable'
        else:
            outcome='non_qualifie'
        stage=' '.join([str(x.get('current_stage') or ''),str(x.get('procedure_type') or '')]).lower()
        explicit_full_success=bool(total>0 and max(acc,ref)>=total-.01 and (ref>0 or 'favorable' in financial_status or line_outcome=='favorable' or outcome=='favorable'))
        contentious_context=outcome=='contentieux' or str(x.get('procedure_type') or '').strip().lower()=='contentieux' or any(k in stage for k in ['contentieux','tribunal administratif',' ta','ta ','caa','conseil d’état',"conseil d'etat"])
        # Contentious is a property of the amount still under dispute, not of every historical
        # year in the family. An explicitly fully secured/refunded line remains secured.
        contentious=bool(contentious_context and outcome not in {'favorable'} and not explicit_full_success)
        adverse_state=outcome=='defavorable' or contentious
        partial=outcome=='favorable_partiel'
        favorable=outcome=='favorable' or explicit_full_success

        secured=min(total,max(acc,ref))
        refunded=min(secured,ref)
        adverse=min(max(total-secured,0.0),red)
        remainder=max(total-secured-adverse,0.0)
        basis=[]
        if partial:
            # Une admission partielle ne permet pas d'inventer le sort du solde.
            # Le reliquat reste actif/à qualifier sauf lorsqu'un montant redressé explicite
            # couvre ce reliquat dans la source annuelle.
            if red>0 and adverse>=remainder-0.01:
                adverse+=remainder; remainder=0.0
                basis.append('issue favorable partielle : reliquat défavorable documenté par le montant redressé')
            else:
                basis.append('issue favorable partielle : reliquat non ventilé conservé actif à qualifier')
        elif adverse_state:
            adverse+=remainder; remainder=0.0; basis.append('position défavorable/contentieux : solde reclassé en refusé-redressé')
        elif favorable:
            secured+=remainder; remainder=0.0; basis.append('issue favorable : solde reclassé en sécurisé')
        active=remainder
        contested=adverse if contentious else 0.0

        # Hard conservation guardrails.
        primary=active+secured+adverse
        if total and abs(primary-total)>0.01:
            active=max(0.0,total-secured-adverse);primary=active+secured+adverse
        raw_primary=risk+acc+red
        warnings=[]
        if 'multi_year_unallocated' in str(x.get('characteristics') or ''):
            warnings.append('Montant multi-exercices non ventilé dans la source : la ventilation annuelle reste à confirmer')
        if partial and remainder>0:
            warnings.append('Admission partielle sans ventilation complète : reliquat conservé actif jusqu’à preuve contraire')
        if ref>acc+0.01 and acc>0:warnings.append('Remboursé supérieur au montant accepté brut')
        if total and raw_primary>total*1.01:warnings.append('Chevauchement détecté dans les colonnes source ; corrigé dans la vue canonique')
        if contentious and risk>0 and red==0 and adverse>0:warnings.append('Montant auparavant exposé reclassé en refusé/redressé car cette ligne reste en contestation/contentieux')
        if contested>adverse+0.01:warnings.append('Incohérence contentieux > refusé ; neutralisée')

        amount_basis=financial_amount_basis(x)
        x.update({
          'amount_basis':amount_basis['code'],'amount_basis_label':amount_basis['label'],'ipbox_result_amount':round(amount_basis['ipbox_result'],2),'is_gain_amount':round(amount_basis['is_gain'],2),
          'canonical_total':round(total,2),'canonical_active':round(active,2),'canonical_secured':round(secured,2),'canonical_refunded':round(refunded,2),
          'canonical_adverse':round(adverse,2),'canonical_contested':round(min(contested,adverse),2),'canonical_outcome':outcome or 'non_qualifie',
          'canonical_contentious':contentious,'canonical_basis':' ; '.join(basis) or 'colonnes financières sources','canonical_warnings':warnings,
          'canonical_conservation_ok':abs((active+secured+adverse)-total)<=0.01 and refunded<=secured+0.01 and contested<=adverse+0.01,
          'raw_overlap_amount':round(max(0.0,raw_primary-total),2)
        })
    return data

def _quality_label(r):
    s=(r.get('source_type') or '').lower(); q=(r.get('source_quality') or '').lower()
    if 'pdf' in s or 'decision' in q:return 'PDF / décision'
    if 'human' in s:return 'Analyse validée'
    if 'tracker' in s or 'operational' in q:return 'Suivi Excel'
    if 'estimate' in s:return 'Estimation'
    return r.get('source_label') or 'Source à qualifier'

def financial_rows(region='',family_id=''):
    sql="""SELECT f.*,cf.company_display,cf.manual_region,cf.manual_sie,cf.manual_stage,cf.manual_outcome,
      COALESCE(NULLIF(cf.manual_region,''),
       (SELECT learning_region FROM cases c WHERE c.family_id=f.family_id AND COALESCE(c.learning_region,'')<>'' ORDER BY c.validated DESC,c.doc_date DESC LIMIT 1),
       (SELECT learning_region FROM source_records s WHERE s.family_id=f.family_id AND COALESCE(s.learning_region,'')<>'' AND ipbox_tracking_scope(s.device,s.raw_json)=1 ORDER BY s.geo_confidence DESC,s.id DESC LIMIT 1),'') AS region,
      COALESCE(NULLIF(cf.manual_sie,''),
       (SELECT sie FROM cases c WHERE c.family_id=f.family_id AND COALESCE(c.sie,'')<>'' ORDER BY c.validated DESC,c.doc_date DESC LIMIT 1),
       (SELECT administration FROM source_records s WHERE s.family_id=f.family_id AND COALESCE(s.administration,'')<>'' AND ipbox_tracking_scope(s.device,s.raw_json)=1 ORDER BY s.geo_confidence DESC,s.id DESC LIMIT 1),'') AS sie
      FROM case_year_financials f JOIN case_families cf ON cf.id=f.family_id WHERE 1=1"""
    p=[]
    if family_id:sql+=' AND f.family_id=?';p.append(family_id)
    data=rows(sql,tuple(p))
    # Only explicit source-device fields establish a separate CIR/CII amount.
    # CIR/R&D/Nexus words in rejection motives remain valid IP BOX evidence.
    source_scope={s['id']:is_ipbox_record(s) for s in rows('SELECT id,device,raw_json FROM source_records')}
    data=[x for x in data if source_scope.get(x.get('source_record_id'),True)]
    if region:data=[x for x in data if (x.get('region') or '')==region]
    for x in data:
        x['source_quality_label']=_quality_label(x)
        x['sie']=normalize_sie(x.get('sie') or '')
        x['money_known']=any(_num(x.get(k))>0 for k in ('is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded','ipbox_result'))
    return _canonicalize_financial_rows(data)

def portfolio_kpis(region=''):
    data=financial_rows(region=region)
    totals={m:sum(_value(x,m) for x in data) for m in BUCKETS}
    counts={m:sum(1 for x in data if _value(x,m)>0) for m in BUCKETS}
    unknown=sum(1 for x in data if not x['money_known'])
    families=len({x['family_id'] for x in data}); years=len({(x['family_id'],x['fiscal_year']) for x in data})
    issues=rows("SELECT outcome,COUNT(*) n FROM case_issues WHERE issue_code='IP_BOX' GROUP BY outcome");issue_counts={x['outcome']:x['n'] for x in issues}
    primary=totals['active']+totals['secured']+totals['adverse'];tracked=totals['tracked']
    warnings=[]
    if abs(primary-tracked)>0.05:warnings.append(f"Écart de conservation {round(primary-tracked,2)} €")
    if totals['refunded']>totals['secured']+0.05:warnings.append('Remboursé supérieur au sécurisé')
    if totals['contested']>totals['adverse']+0.05:warnings.append('Contentieux supérieur au refusé/redressé')
    conflict_lines=[x for x in data if x.get('canonical_warnings')]
    return {'region':region,'families':families,'year_lines':years,'unknown_amount_lines':unknown,
      'kpis':[{'key':m,'label':BUCKETS[m][0],'definition':BUCKETS[m][1],'amount':round(totals[m],2),'lines':counts[m]} for m in ('tracked','active','secured','refunded','adverse','contested')],
      'issue_counts':issue_counts,
      'reconciliation':{'tracked_total':round(tracked,2),'primary_total':round(primary,2),'difference':round(primary-tracked,2),'ok':abs(primary-tracked)<=0.05 and totals['refunded']<=totals['secured']+0.05 and totals['contested']<=totals['adverse']+0.05,'warnings':warnings,'source_overlap_lines':len(conflict_lines)},
      'method_note':"Le moteur applique une conservation annuelle stricte : enjeu suivi = actif + sécurisé + refusé/redressé. Remboursé est inclus dans sécurisé ; contesté/contentieux est inclus dans refusé/redressé. La qualification est faite exercice par exercice : une procédure ouverte sur une autre année ne reclassifie jamais cette ligne."}

def _motif_axis(category):
    return primary_axis(category)

def _motif_candidates(fids):
    by_family=defaultdict(list);by_case=defaultdict(list)
    if not fids:return by_family,by_case
    qs=','.join('?' for _ in fids)
    data=rows(f"""SELECT c.family_id,c.id case_id,c.doc_date,c.outcome,c.source_quality,m.category,m.submotive,m.importance,m.pages,m.fact
      FROM motif_observations m JOIN cases c ON c.id=m.case_id
      WHERE m.human_status='confirmed' AND c.validated=1 AND c.outcome='defavorable'
        AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin')
        AND c.family_id IN ({qs})""",tuple(fids))
    for m in data:
        by_family[m['family_id']].append(m);by_case[m['case_id']].append(m)
    return by_family,by_case

def _choose_motif(line,metric,by_family,by_case):
    manual_axis=(line.get('risk_axis') or '').strip();manual_motif=(line.get('dominant_motif') or '').strip();status=(line.get('motif_status') or '').strip().lower()
    if manual_axis and manual_motif and status in {'confirmed','manual','validated'}:
        return {'qualified':manual_axis!=UNQUALIFIED,'axis':manual_axis,'motif':manual_motif,'source':'Qualification utilisateur','status':'confirmed' if manual_axis!=UNQUALIFIED else 'needs_qualification','candidates':[]}
    if metric in {'secured','refunded'}:
        return {'qualified':False,'axis':'','motif':'','source':'Non applicable','status':'not_applicable_success','candidates':[]}
    if metric in {'active','tracked'}:
        return {'qualified':False,'axis':'','motif':'','source':'Non applicable tant qu’aucune objection adverse n’est documentée','status':'not_applicable_monitoring','candidates':[]}
    exact=by_case.get(line.get('source_case_id'),[]) if line.get('source_case_id') else []
    pool=exact if exact else (by_family.get(line['family_id'],[]) if metric=='adverse' else [])
    if not pool:return {'qualified':False,'axis':'','motif':'','source':'','status':'needs_qualification','candidates':[]}
    cats=defaultdict(lambda:{'score':0,'principal':0,'items':[],'axes':set()})
    for m in pool:
        w=3 if m.get('importance')=='Principal' else 1
        d=cats[m.get('category') or ''];d['score']+=w;d['principal']+=1 if m.get('importance')=='Principal' else 0;d['items'].append(m)
        d['axes'].add(primary_axis(m.get('category'),m.get('submotive'),m.get('fact')))
    for value in cats.values():value['axis']=next(iter(value['axes'])) if len(value['axes'])==1 else UNQUALIFIED
    ranked=sorted(((v['score'],v['principal'],k,v) for k,v in cats.items() if k),reverse=True)
    chosen=None
    if len(ranked)==1:chosen=ranked[0]
    elif exact and ranked and ranked[0][1]>=1 and ranked[0][0]>=ranked[1][0]+2:chosen=ranked[0]
    if not chosen:
        return {'qualified':False,'axis':'','motif':'','source':'','status':'needs_qualification',
                'candidates':[{'motif':k,'axis':v['axis'],'score':score,'principal':principal} for score,principal,k,v in ranked[:6]]}
    score,principal,cat,d=chosen
    return {'qualified':d['axis']!=UNQUALIFIED,'axis':d['axis'],'motif':cat,'source':'PDF adverse confirmé','status':'documented' if d['axis']!=UNQUALIFIED else 'needs_qualification',
            'candidates':[{'motif':k,'axis':v['axis'],'score':s,'principal':p} for s,p,k,v in ranked[:6]]}

def scope_financial_lines(data,year='',procedure=''):
    from .procedure_truth import normalize_procedure
    lane=normalize_procedure(procedure) if procedure else None
    return [line for line in data
            if (not year or str(line.get('fiscal_year') or '')==str(year))
            and (not procedure or (lane and normalize_procedure(line.get('procedure_type'))==lane))]

def kpi_detail(metric,region='',family_ids=None,year='',procedure=''):
    if metric not in BUCKETS:return {'error':'unknown_metric'}
    data=financial_rows(region=region)
    family_set={str(x).strip() for x in (family_ids or []) if str(x).strip()}
    if family_set:
        data=[x for x in data if str(x.get('family_id') or '') in family_set]
    data=scope_financial_lines(data,year,procedure)
    data=[x for x in data if _value(x,metric)>0]
    for x in data:x['metric_amount']=round(_value(x,metric),2)
    fids=sorted({x['family_id'] for x in data});by_family,by_case=_motif_candidates(fids)
    documented_by_family=defaultdict(list)
    for observation in confirmed_rejection_observations(year=year,family_ids=fids):
        documented_by_family[observation['family_id']].append(observation)
    total=sum(x['metric_amount'] for x in data)
    by_year=defaultdict(float);by_region=defaultdict(float);by_sie=defaultdict(float);by_stage=defaultdict(float);by_source=defaultdict(float);by_proc=defaultdict(float);by_outcome=defaultdict(float);by_axis=defaultdict(float);by_motif=defaultdict(float)
    qualified_amount=0.0;unqualified_amount=0.0;qualified_lines=0;needs=[]
    for x in data:
        q=_choose_motif(x,metric,by_family,by_case);x['motif_qualification']=q;x['risk_axis']=q.get('axis') or '';x['dominant_motif']=q.get('motif') or ''
        x['rejection_motifs']=summarize_rejection_motifs(documented_by_family.get(x['family_id'],[]),
            year=x.get('fiscal_year') or '',procedure=x.get('procedure_type') or '')
        x['motifs']=x['rejection_motifs']['observations']
        by_year[x.get('fiscal_year') or 'Non précisé']+=x['metric_amount'];by_region[x.get('region') or 'Non localisé']+=x['metric_amount'];by_sie[x.get('sie') or 'SIE non précisé']+=x['metric_amount'];by_stage[x.get('current_stage') or 'Stade non précisé']+=x['metric_amount'];by_source[x.get('source_quality_label') or 'Autre']+=x['metric_amount'];by_proc[{'reclamation_contentieuse':'RPC · réclamation', 'dic':'DIC · demande complémentaire', 'demande_information':'DIC · demande complémentaire', 'controle_fiscal':'CF · contrôle fiscal', 'contentieux':'Contentieux TA/CAA', 'contentieux_ta':'Contentieux TA/CAA', 'rescrit':'Rescrit'}.get(x.get('procedure_type'),x.get('procedure_type') or 'Procédure non qualifiée')]+=x['metric_amount'];by_outcome[x.get('issue_outcome') or 'Issue non qualifiée']+=x['metric_amount']
        if metric in {'adverse','contested'}:
            if q['qualified']:
                by_axis[q['axis']]+=x['metric_amount'];by_motif[q['motif']]+=x['metric_amount'];qualified_amount+=x['metric_amount'];qualified_lines+=1
            else:
                unqualified_amount+=x['metric_amount'];needs.append(x)
    def arr(d):return [{'label':k,'amount':round(v,2)} for k,v in sorted(d.items(),key=lambda z:z[1],reverse=True)]
    success_mode=metric in {'secured','refunded'}
    qual_total=qualified_amount+unqualified_amount
    # Qualification queue is ranked by expected information gain, not only by euros.
    # A line has more learning leverage when it represents a large share of its region/SIE
    # and when the PDF engine already found plausible competing motifs that a human can arbitrate.
    region_tot=defaultdict(float);sie_tot=defaultdict(float)
    for x in data:
        if metric not in {'adverse','contested'}:continue
        region_tot[x.get('region') or 'Non localisé']+=x['metric_amount'];sie_tot[x.get('sie') or 'SIE non précisé']+=x['metric_amount']
    max_need=max([float(x.get('metric_amount') or 0) for x in needs] or [1.0])
    backlog=[]
    for x in needs:
        amt=float(x.get('metric_amount') or 0);reg=x.get('region') or 'Non localisé';sie=x.get('sie') or 'SIE non précisé';cands=x.get('motif_qualification',{}).get('candidates',[])
        rshare=100*amt/max(1.0,region_tot.get(reg,0));sshare=100*amt/max(1.0,sie_tot.get(sie,0))
        amount_component=45*math.sqrt(max(0.0,amt/max_need))
        leverage_component=min(25.0,0.35*rshare)+min(20.0,0.25*sshare)
        evidence_component=10.0 if cands else 0.0
        priority=min(100,round(amount_component+leverage_component+evidence_component))
        reasons=[]
        if rshare>=25:reasons.append(f"{rshare:.0f}% du stock défavorable régional")
        if sshare>=35:reasons.append(f"{sshare:.0f}% du stock défavorable du SIE")
        if len(cands)>=2:reasons.append('plusieurs motifs PDF à arbitrer')
        elif len(cands)==1:reasons.append('un motif PDF candidat')
        if amt>=.5*max_need:reasons.append('enjeu financier majeur de la file')
        backlog.append({'id':x.get('id'),'family_id':x.get('family_id'),'company_display':x.get('company_display'),'fiscal_year':x.get('fiscal_year'),'region':x.get('region'),'sie':x.get('sie'),'metric_amount':x.get('metric_amount'),'candidates':cands,
                        'learning_gain_score':priority,'regional_impact_pct':round(rshare,1),'sie_impact_pct':round(sshare,1),'priority_reason':' · '.join(reasons) or 'qualification utile à la représentativité'})
    backlog.sort(key=lambda z:(z['learning_gain_score'],z['metric_amount']),reverse=True)
    qualification={'applicable':metric in {'adverse','contested'},'qualified_amount':round(qualified_amount,2),'unqualified_amount':round(unqualified_amount,2),
                   'qualified_lines':qualified_lines,'unqualified_lines':len(needs),'coverage_pct':round(100*qualified_amount/qual_total,1) if qual_total else 100.0,
                   'backlog':backlog[:30],
                   'queue_method_note':"Priorité = enjeu financier + poids dans le stock défavorable de la région/SIE + présence de candidats PDF à arbitrer. Le score sert à ordonner la revue, jamais à prédire l'issue."}
    return {'metric':metric,'label':BUCKETS[metric][0],'definition':BUCKETS[metric][1],'total':round(total,2),'lines':data,
      'scope':{'region':region,'family_ids':sorted(family_set),'year':str(year or ''),'family_count':len({x.get('family_id') for x in data if x.get('family_id')})},
      'by_year':arr(by_year),'by_region':arr(by_region),'by_sie':arr(by_sie),'by_stage':arr(by_stage),'by_source':arr(by_source),'by_procedure':arr(by_proc),'by_outcome':arr(by_outcome),
      'by_axis':arr(by_axis),'by_motif':arr(by_motif),'qualification':qualification,'risk_analysis_applicable':metric in {'adverse','contested'},'success_mode':success_mode,'monitor_mode':metric in {'active','tracked'},
      'risk_axes':RISK_AXES,'motif_catalog':MOTIF_CATALOG,
      'motif_method_note':("Les graphiques de nature/motif portent uniquement sur la part du montant dont le motif est documenté ou qualifié. "
                           "Une acceptation/remboursement n'est jamais rangé artificiellement dans un motif de risque. Une exposition encore active n'est pas non plus forcée dans un motif tant qu'aucune objection adverse n'est documentée. Seuls les montants refusés/redressés sans attribution fiable alimentent la file « À qualifier ».")}

def family_finance(fid):
    data=financial_rows(family_id=fid)
    issues=rows("SELECT * FROM case_issues WHERE family_id=? ORDER BY fiscal_year,issue_code,id",(fid,))
    sources=rows("""SELECT fs.*,f.fiscal_year FROM financial_sources fs JOIN case_year_financials f ON f.id=fs.financial_id WHERE f.family_id=? ORDER BY f.fiscal_year,fs.confidence DESC,fs.id""",(fid,))
    source_by=defaultdict(list)
    for src in sources:
        source_by[str(src['fiscal_year'])].append(src)
    journey=build_family_journeys(fid)
    proc_map={'rescrit':'RESCRIT','dic':'DIC','reclamation_contentieuse':'RPC','controle_fiscal':'CF','contentieux':'CONTENTIEUX'}
    for line in data:
        year=str(line.get('fiscal_year') or '')
        line['sources']=source_by.get(year,[])
        want=proc_map.get(str(line.get('procedure_type') or '').strip().lower())
        refs=[p for p in (journey.get('processes') or []) if (not want or p.get('type')==want) and year in {str(y) for y in (p.get('years') or [])}]
        if not refs and want:
            refs=[p for p in (journey.get('processes') or []) if p.get('type')==want]
        line['process_refs']=[{'id':p.get('id'),'type':p.get('type'),'label':p.get('short_label'),'current':p.get('current') or {},'years':p.get('years') or []} for p in refs[:4]]
        native=any(any(not ev.get('financial_anchor') for ev in (p.get('events') or [])) for p in refs)
        line['process_link_status']='native' if refs and native else ('reconciled_finance' if refs else 'missing')
    totals={m:sum(_value(line,m) for line in data) for m in BUCKETS}
    return {'years':sorted(data,key=lambda x:str(x.get('fiscal_year') or '')),'issues':issues,'totals':{k:round(v,2) for k,v in totals.items()},
      'principle':"Le résultat IP BOX décrit l’assiette au taux de 10 %. La vue financière est exercice-par-exercice : enjeu suivi = actif + sécurisé + refusé/redressé. Remboursé est inclus dans sécurisé ; contesté/contentieux est inclus dans refusé/redressé. Une procédure d'un autre exercice ne reclassifie jamais cette ligne."}


def stage_timeline(fid):
    """Canonical timeline used by the UI.

    Raw events are never deleted; duplicate tracker exports are consolidated by the
    journey engine and documents from all raw rows are unioned on the visible event.
    """
    return build_family_journeys(fid).get('canonical_events',[])


def regional_finance(region):
    k=portfolio_kpis(region)
    data=financial_rows(region=region)
    by_sie=defaultdict(lambda:{'families':set(),'tracked':0.0,'active':0.0,'secured':0.0,'adverse':0.0,'refunded':0.0,'contested':0.0,'years':set()})
    for x in data:
        s=x.get('sie') or 'SIE / service non qualifié';d=by_sie[s];d['families'].add(x['family_id']);d['years'].add(str(x.get('fiscal_year') or ''));d['tracked']+=_value(x,'tracked');d['active']+=_value(x,'active');d['secured']+=_value(x,'secured');d['adverse']+=_value(x,'adverse');d['refunded']+=_value(x,'refunded');d['contested']+=_value(x,'contested')
    sies=[]
    for s,d in by_sie.items():sies.append({'name':s,'families':len(d['families']),'tracked':round(d['tracked'],2),'active':round(d['active'],2),'secured':round(d['secured'],2),'adverse':round(d['adverse'],2),'refunded':round(d['refunded'],2),'contested':round(d['contested'],2),'years':sorted(d['years'])})
    sies.sort(key=lambda x:(x['tracked']),reverse=True)
    return {'region':region,'portfolio':k,'sies':sies}

def success_insights(region=''):
    data=[x for x in financial_rows(region=region) if _num(x.get('is_gain_accepted'))>0 or _num(x.get('is_gain_refunded'))>0 or x.get('issue_outcome') in {'favorable','favorable_partiel'}]
    total_secured=sum(_num(x.get('is_gain_accepted')) for x in data); total_ref=sum(_num(x.get('is_gain_refunded')) for x in data)
    by_region=Counter(); by_sie=Counter(); by_path=Counter(); by_source=Counter(); dates=[]
    for x in data:
        by_region[x.get('region') or 'Non localisé']+=1;by_sie[x.get('sie') or 'SIE non précisé']+=1;by_path[x.get('procedure_type') or 'Non qualifié']+=1;by_source[x.get('source_quality_label') or 'Autre']+=1
        if x.get('claim_date') and x.get('refund_date'):
            try:
                from datetime import date
                a=date.fromisoformat(x['claim_date']);b=date.fromisoformat(x['refund_date']);dates.append((b-a).days)
            except:pass
    doc_cards=rows("""SELECT k.* FROM knowledge_cards k WHERE k.validated=1 AND (LOWER(k.card_type) LIKE '%success%' OR LOWER(k.card_type) LIKE '%favorable%' OR LOWER(k.title) LIKE '%accept%' OR LOWER(k.title) LIKE '%favorable%') ORDER BY k.updated_at DESC""")
    return {'region':region,'count_lines':len(data),'families':len({x['family_id'] for x in data}),'secured':round(total_secured,2),'refunded':round(total_ref,2),
      'median_days_to_refund':sorted(dates)[len(dates)//2] if dates else None,
      'by_region':[{'label':k,'count':v} for k,v in by_region.most_common()], 'by_sie':[{'label':k,'count':v} for k,v in by_sie.most_common(20)],'by_path':[{'label':k,'count':v} for k,v in by_path.most_common()],
      'source_mix':[{'label':k,'count':v} for k,v in by_source.most_common()], 'lines':data,'documented_learnings':doc_cards,
      'warning':"Les remboursements issus d’un suivi Excel prouvent une issue opérationnelle favorable et son montant lorsqu’il est renseigné. Ils ne permettent pas, sans pièce de décision, d’attribuer la réussite à un argument juridique précis."}

def issue_learning_summary(region=''):
    sql="""SELECT i.*,f.company_display,COALESCE(NULLIF(f.manual_region,''),(SELECT c.learning_region FROM cases c WHERE c.family_id=i.family_id AND c.learning_region<>'' ORDER BY c.doc_date DESC LIMIT 1),'') region FROM case_issues i JOIN case_families f ON f.id=i.family_id WHERE i.issue_code='IP_BOX'"""
    data=rows(sql)
    if region:data=[x for x in data if x.get('region')==region]
    c=Counter(x.get('outcome') or 'non_qualifie' for x in data)
    favorable=[x for x in data if x.get('outcome') in {'favorable','favorable_partiel'}]
    adverse=[x for x in data if x.get('outcome')=='defavorable']
    pending=[x for x in data if x.get('outcome') in {'en_cours','contentieux','non_qualifie'}]
    return {'counts':dict(c),'favorable':favorable,'adverse':adverse,'pending':pending,
      'interpretation':'Le learning sépare désormais l’issue IP BOX des autres sujets du même courrier (CIR, CII, procédure). Une décision intitulée « rejet » peut donc contenir une issue IP BOX favorable.'}

def update_financial(fid,year,p):
    allowed=['ipbox_result','eligible_revenue','rd_expenses','nexus_ratio','normal_tax_rate','ipbox_tax_rate','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded','financial_status','issue_outcome','procedure_type','current_stage','source_type','source_quality','source_label','page_ref','amount_note','characteristics','claim_date','decision_date','refund_date','confidence','risk_axis','dominant_motif','motif_status','motif_note','motif_source']
    vals={k:p[k] for k in allowed if k in p}
    if not vals:return family_finance(fid)
    # This endpoint represents a deliberate user correction; protect it from future
    # deterministic tracker rebuilds and make the evidence precedence explicit.
    vals['source_type']='human_edit';vals['source_quality']='human_validated'
    with db() as con:
        r=con.execute('SELECT id FROM case_year_financials WHERE family_id=? AND fiscal_year=?',(fid,str(year))).fetchone()
        if not r:
            con.execute('INSERT INTO case_year_financials(family_id,fiscal_year) VALUES(?,?)',(fid,str(year)))
        sets=[];args=[]
        numeric={'ipbox_result','eligible_revenue','rd_expenses','nexus_ratio','normal_tax_rate','ipbox_tax_rate','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded','confidence'}
        for k,v in vals.items():sets.append(f'{k}=?');args.append(float(v or 0) if k in numeric else str(v or ''))
        args.extend([fid,str(year)]); con.execute(f"UPDATE case_year_financials SET {','.join(sets)},updated_at=CURRENT_TIMESTAMP WHERE family_id=? AND fiscal_year=?",tuple(args))
    log('financial_updated','family',fid,{'year':year,**vals});return family_finance(fid)


def friendly_sie_summary(region=''):
    """Observed procedural fluidity by SIE, computed in bulk for fast navigation."""
    from .analytics import bulk_operational_snapshots
    snaps=bulk_operational_snapshots()
    fams=rows('''SELECT cf.id,cf.company_display,
      COALESCE(NULLIF(cf.manual_region,''),(SELECT learning_region FROM cases c WHERE c.family_id=cf.id AND learning_region<>'' ORDER BY c.validated DESC,c.doc_date DESC LIMIT 1),(SELECT learning_region FROM source_records s WHERE s.family_id=cf.id AND learning_region<>'' AND ipbox_tracking_scope(s.device,s.raw_json)=1 ORDER BY s.geo_confidence DESC,s.id DESC LIMIT 1),'') region,
      COALESCE(NULLIF(cf.manual_sie,''),(SELECT sie FROM cases c WHERE c.family_id=cf.id AND sie<>'' ORDER BY c.validated DESC,c.doc_date DESC LIMIT 1),(SELECT administration FROM source_records s WHERE s.family_id=cf.id AND administration<>'' AND ipbox_tracking_scope(s.device,s.raw_json)=1 ORDER BY s.geo_confidence DESC,s.id DESC LIMIT 1),'') sie
      FROM case_families cf''')
    ev_by=defaultdict(list)
    for e in rows('SELECT family_id,event_type,phase,summary FROM case_events WHERE family_id IS NOT NULL ORDER BY event_date,id'):ev_by[e['family_id']].append(e)
    by={};unqualified=[]
    for f in fams:
        snap=snaps.get(f['id']) or {}
        if region and f.get('region')!=region:continue
        sie=(f.get('sie') or '').strip()
        if not sie or any(x in sie.lower() for x in ['non qualifi','non indiqué','non indique','à qualifier','a qualifier']):
            unqualified.append({'family_id':f['id'],'company':f['company_display'],'outcome':snap.get('outcome'),'lifecycle':snap.get('lifecycle')});continue
        d=by.setdefault(sie,{'sie':sie,'region':f.get('region') or '','closed':0,'accepted':0,'rejected':0,'direct_accept':0,'accepted_after_dic':0,'accepted_after_cf':0,'accepted_after_recours':0,'in_progress':0,'families':[]})
        outcome=snap.get('outcome');lifecycle=snap.get('lifecycle')
        history=' | '.join(' '.join([str(x.get('event_type') or ''),str(x.get('phase') or ''),str(x.get('summary') or '')]) for x in ev_by[f['id']]).lower()
        has_dic=any(k in history for k in ['dic','demande_information','demande d’information',"demande d'information",'demande de justificatifs'])
        has_cf=any(k in history for k in ['controle_fiscal','contrôle fiscal','controle fiscal','proposal','proposition_rectification','proposition de rectification','3924','audit_start','vérification','verification'])
        has_recours=any(k in history for k in ['saisine_ta','tribunal administratif','requete_introductive','requête introductive','jugement_ta','judgment','memoire_','mémoire','appel','cour administrative','conseil d’état',"conseil d'etat"])
        if lifecycle=='en_cours':d['in_progress']+=1
        if lifecycle=='cloture':d['closed']+=1
        if outcome in {'favorable','favorable_partiel'}:
            d['accepted']+=1
            if has_recours:d['accepted_after_recours']+=1
            elif has_cf:d['accepted_after_cf']+=1
            elif has_dic:d['accepted_after_dic']+=1
            else:d['direct_accept']+=1
        elif outcome=='defavorable':d['rejected']+=1
        d['families'].append({'family_id':f['id'],'company':f['company_display'],'outcome':outcome,'lifecycle':lifecycle,'has_dic':has_dic,'has_cf':has_cf,'has_recours':has_recours})
    out=[]
    for d in by.values():
        n=d['closed'];denom=max(1,n);d['direct_accept_rate']=round(100*d['direct_accept']/denom,1) if n else None;d['success_rate']=round(100*d['accepted']/denom,1) if n else None
        raw=(1.00*d['direct_accept']+.65*d['accepted_after_dic']+.40*d['accepted_after_cf']+.20*d['accepted_after_recours'])/denom if n else 0;reliability=min(1,n/10)
        d['friendly_index']=round(100*raw*reliability) if n>=3 else None;d['raw_fluidity']=round(100*raw,1) if n else None;d['confidence']='renforcée' if n>=10 else ('répétée' if n>=6 else ('indicative' if n>=3 else 'exploratoire'))
        if n<3:d['label']='Échantillon trop faible pour scorer'
        elif d['friendly_index']>=60:d['label']='Fluidité IP BOX forte observée'
        elif d['friendly_index']>=35:d['label']='Fluidité IP BOX intermédiaire'
        else:d['label']='Parcours souvent complexe / peu favorable'
        d['method_note']="Le signal mesure la facilité procédurale observée : issue favorable directe > après DIC > après contrôle fiscal > après recours. Il ne décrit pas la doctrine juridique du SIE.";out.append(d)
    out.sort(key=lambda x:((x['friendly_index'] if x['friendly_index'] is not None else -1),x['closed']),reverse=True)
    return {'region':region,'sies':out,'unqualified_families':unqualified,'method_note':"Fluidité procédurale observée, distincte de la doctrine juridique. La cause d’une acceptation n’est apprise qu’à partir d’une pièce favorable."}

def _parse_money_token(value):
    s=str(value or '').replace('\u00a0',' ').replace('€','').strip()
    s=re.sub(r'\s+','',s).replace(',','.')
    s=re.sub(r'[^0-9.\-]','',s)
    if not s or s in {'-','.','-.'}:
        return None
    try:return float(s)
    except:return None


def _tracker_note_text(raw_json):
    import json
    try:
        raw=json.loads(raw_json or '{}') if not isinstance(raw_json,dict) else raw_json
    except Exception:
        raw={}
    extra=raw.get('raw_extra') or {}
    keys=['NOTE IMPORTANTE','Commentaire(s) de suivi','COMMENTAIRES \nDOSSIER','COMMENTAIRES DOSSIER','Commentaires','Note']
    return ' '.join(str(extra.get(k) or '') for k in keys).strip()


def _tracker_amount_is_superseded(raw_json):
    """Reject an amount only when the source itself explicitly says the amount is wrong/being corrected.

    This is deliberately narrow. A generic operational note never suppresses money.
    """
    txt=_tracker_note_text(raw_json).lower()
    if not txt:return False
    patterns=[
        r'erreur[^.]{0,120}montant', r'montant[^.]{0,120}erreur',
        r'montants?[^.]{0,120}(corrig|incorrect|erron)',
        r'(corrig|correction)[^.]{0,120}montants?',
    ]
    return any(re.search(p,txt,re.I) for p in patterns)


def _tracker_source_rank(label):
    """Evidence rank for the *amount*, not for the procedural stage.

    RPC tracker is closest to the claimed tax relief amount; the general Leyton/contentieux
    trackers remain useful corroborating sources. Documentary/human lines are handled above
    this function by the main evidence precedence in ``up``.
    """
    x=str(label or '').upper()
    if 'RPC_TRACKER' in x:return 80
    if 'CONTENTIEUX_IPBOX' in x:return 75
    if 'LEYTON_TRACKER' in x:return 70
    return 60


def _financial_amount_from_values(v):
    return max(_num(v.get('is_gain_claimed')),_num(v.get('is_gain_at_risk')),_num(v.get('is_gain_redressed')),_num(v.get('is_gain_accepted')),_num(v.get('is_gain_refunded')))


def _period_duplicate_source_ids(records):
    """Identify period-labelled source rows already represented by an exact annual source.

    Example: GDLX has an RPC row ``2019/2020`` and an annual 2020 Leyton row with the exact
    same amount and claim date. Counting both creates a fake extra year. We keep the raw RPC
    row for the process/audit trail but exclude its amount from KPI seeding.
    """
    out=set(); by_family=defaultdict(list)
    for r in records:by_family[r.get('family_id')].append(r)
    for arr in by_family.values():
        for r in arr:
            fy=str(r.get('fiscal_years') or '').strip()
            m=re.fullmatch(r'(20\d{2})\s*/\s*(20\d{2})',fy)
            if not m:continue
            amt=_parse_money_token(r.get('amount'))
            if amt is None:continue
            period={m.group(1),m.group(2)}
            for other in arr:
                if other.get('id')==r.get('id'):continue
                oy=set(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(other.get('fiscal_years') or '')))
                if len(oy)!=1 or not (oy & period):continue
                oamt=_parse_money_token(other.get('amount'))
                if oamt is None or abs(oamt-amt)>.01:continue
                rd=str(r.get('claim_date') or '').strip(); od=str(other.get('claim_date') or '').strip()
                if rd and od and rd!=od:continue
                out.add(int(r['id']));break
    return out


def _tracker_amount_allocations(amount, fiscal_years):
    """Return (allocations, warning).

    Explicit ``2022 : 123 €`` lines are allocated to their real year.  A single amount
    covering several years is kept once (on the first year for schema compatibility) and
    explicitly flagged as non-ventilated rather than silently presented as a precise annual value.
    """
    text=str(amount or '').replace('\u00a0',' ').strip()
    years=[]
    for y in re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(fiscal_years or '')):
        if y not in years:years.append(y)
    # A label such as "2022/2023 : 17 791 €" is one shared multi-year amount,
    # not an amount belonging only to the second year. Keep it once and flag it.
    range_match=re.search(r'(?<!\d)(20\d{2})\s*[/&–—-]\s*(20\d{2})(?!\d)\s*[:=]\s*([0-9][0-9\s.,]*)\s*€?',text)
    if range_match:
        v=_parse_money_token(range_match.group(3))
        if v is not None:
            scope=[range_match.group(1),range_match.group(2)]
            return {scope[0]:v},f"Montant global multi-exercices ({' / '.join(scope)}) non ventilé par année dans la source."
    explicit={}
    for m in re.finditer(r'(?<!\d)(20\d{2})(?!\d)\s*[:=]\s*([0-9][0-9\s.,]*)\s*€?',text):
        v=_parse_money_token(m.group(2))
        if v is not None:explicit[m.group(1)]=v
    if explicit:
        return explicit,''
    amount_value=_parse_money_token(text)
    if amount_value is None or not years:
        return {},''
    if len(years)==1:
        return {years[0]:amount_value},''
    period=re.fullmatch(r'\s*(20\d{2})\s*/\s*(20\d{2})\s*',str(fiscal_years or ''))
    if period:
        label=f"{period.group(1)}/{period.group(2)}"
        return {label:amount_value},f"Exercice fiscal décalé {label} conservé comme période unique ; aucune ventilation annuelle artificielle."
    return {years[0]:amount_value},f"Montant global multi-exercices ({' / '.join(years)}) non ventilé par année dans la source."


def seed_preanalysed_finance():
    """Create auditable per-year financial lines from the already human-structured corpus.
    This does not guess missing figures. Only explicit amounts in the curated case records are used.
    """
    import json
    # Tracker-derived finance is deterministic: rebuild it instead of accumulating stale rows
    # when parsing rules improve. Any line that was explicitly edited by a user is promoted to
    # human_edit from the audit trail before cleanup and is therefore preserved.
    with db() as con:
        for a in con.execute("SELECT entity_id,payload_json FROM audit_log WHERE event_type='financial_updated'").fetchall():
            try:
                payload=json.loads(a['payload_json'] or '{}');year=str(payload.get('year') or '')
            except Exception:
                year=''
            if a['entity_id'] and year:
                con.execute("UPDATE case_year_financials SET source_type='human_edit',source_quality='human_validated' WHERE family_id=? AND fiscal_year=?",(a['entity_id'],year))
        con.execute("""DELETE FROM case_year_financials WHERE source_type='tracker'
          AND source_case_id IS NULL AND document_id IS NULL
          AND COALESCE(source_quality,'') NOT LIKE 'human%'""")
    def up(fid,year,**vals):
        """Upsert one fiscal-period line and preserve every amount source as evidence.

        Tracker-vs-tracker conflicts are resolved deterministically for the displayed KPI, but
        *both* source rows remain linked in ``financial_sources``.  A lower-ranked tracker can
        therefore never silently replace a more specific source.
        """
        if not year:return
        source_amount=float(vals.pop('_source_amount',0) or 0)
        source_amount_kind=str(vals.pop('_source_amount_kind','gain_is') or 'gain_is')
        source_notes=str(vals.pop('_source_notes','') or '')
        source_file=str(vals.pop('_source_file','') or '')
        incoming_type=str(vals.get('source_type') or 'human_preanalysis').lower()
        incoming_label=str(vals.get('source_label') or '')
        incoming_rank=_tracker_source_rank(incoming_label) if incoming_type=='tracker' else 100
        with db() as con:
            if incoming_type=='tracker' and vals.get('source_record_id'):
                # An explicitly documented year correction belongs to this exact source,
                # not to every allocation sharing its family or source record.
                corrected=con.execute("""SELECT fiscal_year,characteristics FROM case_year_financials
                    WHERE family_id=? AND source_record_id=? AND document_id IS NOT NULL""",
                    (fid,vals['source_record_id'])).fetchall()
                for correction in corrected:
                    tag=f"documentary_year_correction:{year}:{correction['fiscal_year']}"
                    if tag in str(correction['characteristics'] or '').split('|'):
                        # Raw tracker evidence remains in source_records unchanged.
                        return
            existing=con.execute("SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?",(fid,str(year))).fetchone()
            existing=dict(existing) if existing else None
            existing_type=str(existing.get('source_type') or '').lower() if existing else ''
            existing_amount=_financial_amount_from_values(existing or {})
            existing_rank=_tracker_source_rank(existing.get('source_label')) if existing and existing_type=='tracker' else 100
            incoming_amount=_financial_amount_from_values(vals)
            blocked=False; conflict=False
            # Evidence precedence: user edit > PDF/human pre-analysis > operational tracker.
            if existing and (existing_type in {'human_edit','manual','documentary_conflict'} or existing.get('document_id')
                             or existing.get('source_case_id') or str(existing.get('source_quality') or '').startswith('human') and existing_type=='tracker'):
                blocked=True
            elif existing and incoming_type=='tracker' and existing_type in {'human_preanalysis','pdf_ocr'}:
                blocked=True
            elif existing and incoming_type=='tracker' and existing_type=='tracker' and existing_amount>0 and incoming_amount>0:
                same_amount=abs(existing_amount-incoming_amount)<=.01
                if not same_amount:
                    conflict=True
                    # The highest-ranked amount source owns the KPI; equal rank keeps the first
                    # deterministic record and still exposes the conflict in lineage.
                    if incoming_rank<=existing_rank:
                        blocked=True
                elif incoming_rank<existing_rank:
                    # Same amount, lower-ranked corroboration: keep lineage only.
                    blocked=True
            if 'source_type' not in vals:
                vals['source_type']='human_preanalysis';vals.setdefault('source_quality','human_validated');vals.setdefault('confidence',1.0);vals.setdefault('source_record_id',None)
            con.execute("INSERT OR IGNORE INTO case_year_financials(family_id,fiscal_year,source_type,source_quality,source_label,confidence) VALUES(?,?,?,?,?,?)",(fid,str(year),'human_preanalysis','human_validated','Corpus pré-analysé',1.0))
            fin=con.execute("SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?",(fid,str(year))).fetchone(); fin=dict(fin)
            if not blocked:
                allowed={'ipbox_result','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded','financial_status','issue_outcome','procedure_type','current_stage','source_label','source_type','source_quality','source_record_id','amount_note','characteristics','claim_date','decision_date','refund_date','confidence'}
                vv={k:v for k,v in vals.items() if k in allowed}
                if conflict:
                    current=str(vv.get('characteristics') or fin.get('characteristics') or '')
                    tags=[x for x in current.split('|') if x]
                    if 'source_amount_conflict' not in tags:tags.append('source_amount_conflict')
                    vv['characteristics']='|'.join(tags)
                    note=str(vv.get('amount_note') or '')
                    vv['amount_note']=(note+' · ' if note else '')+'Conflit de montants entre sources conservé dans la traçabilité.'
                if vv:
                    sets=','.join(k+'=?' for k in vv)+',updated_at=CURRENT_TIMESTAMP'
                    con.execute(f'UPDATE case_year_financials SET {sets} WHERE family_id=? AND fiscal_year=?',tuple(vv.values())+(fid,str(year)))
                    fin=con.execute("SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?",(fid,str(year))).fetchone(); fin=dict(fin)
            elif conflict:
                # Mark the canonical line even when the incoming conflicting source loses.
                current=str(fin.get('characteristics') or '')
                tags=[x for x in current.split('|') if x]
                if 'source_amount_conflict' not in tags:tags.append('source_amount_conflict')
                note=str(fin.get('amount_note') or '')
                if 'Conflit de montants entre sources' not in note:
                    note=(note+' · ' if note else '')+'Conflit de montants entre sources conservé dans la traçabilité.'
                con.execute("UPDATE case_year_financials SET characteristics=?,amount_note=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",('|'.join(tags),note,fin['id']))
            # Every tracker/document source is persisted once, including corroborating and losing
            # conflict candidates. This makes the selected KPI amount auditable.
            src_record=vals.get('source_record_id')
            if incoming_type=='tracker' and src_record:
                amount=source_amount or incoming_amount
                exists=con.execute("SELECT 1 FROM financial_sources WHERE financial_id=? AND source_record_id=? AND ABS(COALESCE(amount,0)-?)<0.01 LIMIT 1",(fin['id'],src_record,amount)).fetchone()
                if not exists:
                    outcome=str(vals.get('issue_outcome') or '')
                    notes=source_notes or str(vals.get('amount_note') or '')
                    if conflict: notes=(notes+' · ' if notes else '')+'Montant en conflit avec une autre source.'
                    con.execute("INSERT INTO financial_sources(financial_id,source_type,source_label,source_file,source_record_id,amount,amount_kind,outcome,notes,confidence) VALUES(?,?,?,?,?,?,?,?,?,?)",(fin['id'],'tracker',incoming_label,source_file,src_record,amount,source_amount_kind,outcome,notes,float(vals.get('confidence') or .65)))
    # explicit, curated cases from the supplied corpus
    mapping={}
    for c in rows('SELECT id,family_id,company,fiscal_years,amounts,outcome,procedure_type,phase,source_file FROM cases'):
        mapping[c['id']]=c
    def c(cid):return mapping.get(cid)
    # SIAGILUS: explicit requested IS reliefs
    x=c('SIAGILUS_2024_REJET')
    if x:
        up(x['family_id'],'2019',is_gain_claimed=1995,is_gain_redressed=1995,issue_outcome='defavorable',financial_status='cloture_defavorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Dégrèvement IS sollicité et rejeté')
        up(x['family_id'],'2020',is_gain_claimed=82686,is_gain_redressed=82686,issue_outcome='defavorable',financial_status='cloture_defavorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Dégrèvement IS sollicité et rejeté')
    x=c('TELECOM_DESIGN_2025_REJET')
    if x: up(x['family_id'],'2020',ipbox_result=2330550,is_gain_claimed=312746,is_gain_redressed=312746,issue_outcome='defavorable',financial_status='cloture_defavorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Demande de remboursement explicitement rejetée')
    x=c('RTSYS_2025_DECISION')
    if x: up(x['family_id'],'2022',ipbox_result=3626665,is_gain_accepted=190808,issue_outcome='favorable',financial_status='cloture_favorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Gain IS IP BOX retenu dans la décision ; CIR/CII rejetés séparément')
    x=c('CAMPBELL_2026_REJET')
    if x:
        up(x['family_id'],'2022',is_gain_claimed=77867,is_gain_redressed=77867,issue_outcome='defavorable',financial_status='cloture_defavorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Gain IS / restitution demandée et refusée')
        up(x['family_id'],'2023',is_gain_claimed=111258,is_gain_redressed=111258,issue_outcome='defavorable',financial_status='cloture_defavorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Gain IS / restitution demandée et refusée')
    x=c('MACOMPTA_2026_TA')
    if x:
        up(x['family_id'],'2020',is_gain_claimed=87750,is_gain_accepted=87750,issue_outcome='favorable',financial_status='cloture_favorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Plafond de recevabilité : la réclamation préalable limitait la décharge 2020 à 87 750 € (jugement TA Poitiers du 17/03/2026). Décharge « à concurrence du montant résultant de l’application du taux de 10 % » : montant définitif à calculer par l’administration.',characteristics='amount_ceiling')
        up(x['family_id'],'2021',is_gain_claimed=147567,is_gain_accepted=147567,issue_outcome='favorable',financial_status='cloture_favorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Plafond = montant demandé. Décharge « à concurrence du montant résultant de l’application du taux de 10 % » (jugement TA Poitiers du 17/03/2026) : montant définitif à calculer par l’administration.',characteristics='amount_ceiling')
    # CAFEYN: the corpus exposes a carry-back receivable, not a directly isolated IP BOX cash gain. Keep it as note only, not KPI.
    x=c('CAFEYN_2025_REJET')
    if x: up(x['family_id'],'2021',issue_outcome='defavorable',financial_status='cloture_defavorable',procedure_type=x['procedure_type'],current_stage=x['phase'],source_label=x['source_file'],amount_note='Créance de report en arrière 2 087 948 € mentionnée ; non assimilée automatiquement au gain IS IP BOX')
    # Derive exposure from tracker financial lines. Cross-source reconciliation happens
    # BEFORE KPI seeding: superseded amounts and duplicate period labels stay in raw audit data
    # but cannot create a second financial exposure.
    tracker_rows=[r for r in rows("SELECT * FROM source_records WHERE COALESCE(amount,'')<>''") if is_ipbox_record(r)]
    # A second tracker may repeat the combined total without the itemized comment.
    # Reuse an unambiguous explicit split only for that same family/year/total.
    split_candidates=defaultdict(list)
    for r in tracker_rows:
        split=explicit_ipbox_refund_split(r)
        if split:
            split_candidates[(r['family_id'],split['fiscal_year'])].append({**split,'evidence_source_record_id':r['id']})
    refund_splits={key:items[0] for key,items in split_candidates.items()
                   if len({(x['total_amount'],x['ipbox_amount'],x['excluded_credit_amount']) for x in items})==1}
    period_duplicate_ids=_period_duplicate_source_ids(tracker_rows)
    for r in tracker_rows:
        nature=(r.get('amount_nature') or '').lower();status=(r.get('status') or '').lower()
        if not any(k in nature for k in ['is','rembours','gain','dégrèv','degrev','restitution']): continue
        if _tracker_amount_is_superseded(r.get('raw_json')):
            continue
        if int(r.get('id') or 0) in period_duplicate_ids:
            continue
        allocations,allocation_warning=_tracker_amount_allocations(r.get('amount'),r.get('fiscal_years'))
        if not allocations: continue
        for y,amt in allocations.items():
            note='Montant issu du suivi Excel ; à confirmer par pièce'
            if allocation_warning:note+=' · '+allocation_warning
            split=refund_splits.get((r['family_id'],str(y)))
            split_note=''
            if split and not allocation_warning and len(allocations)==1 and abs(amt-split['total_amount'])<.01:
                amt=split['ipbox_amount']
                split_note=f"{SPLIT_TAG} (suivi #{split['evidence_source_record_id']}; CIR/CII exclu : {split['excluded_credit_amount']:g} €)."
                note+=' · '+split_note
            vals={'is_gain_claimed':amt,'source_type':'tracker','source_quality':r.get('source_quality') or 'operational','source_label':r.get('source_name') or 'Suivi Excel','source_record_id':r.get('id'),'procedure_type':r.get('procedure_type') or '', 'current_stage':r.get('stage_code') or '', 'issue_outcome':r.get('issue_outcome') or 'non_qualifie','claim_date':r.get('claim_date') or '','refund_date':r.get('refund_date') or '','confidence':.65,'amount_note':note,'characteristics':'multi_year_unallocated' if allocation_warning else '', '_source_amount':amt,'_source_amount_kind':r.get('amount_nature') or 'gain_is','_source_notes':allocation_warning,'_source_file':r.get('source_name') or ''}
            if split_note:vals['_source_notes']=note
            if any(k in status for k in ['rembours','admission totale','accept']) or r.get('issue_outcome')=='favorable': vals.update(is_gain_accepted=amt,is_gain_refunded=amt if ('rembours' in status or r.get('refund_date')) else 0,financial_status='cloture_favorable')
            elif any(k in status for k in ['rejet','refus','redress']) or r.get('issue_outcome')=='defavorable': vals.update(is_gain_redressed=amt,financial_status='cloture_defavorable')
            else: vals.update(is_gain_at_risk=amt,financial_status='en_cours')
            up(r['family_id'],y,**vals)
    # Curated issue-level outcomes prevent mixed letters from becoming false IP BOX rejections.
    issue_seed=[
      ('RTSYS_2025_DECISION','2022','IP_BOX','IP BOX','favorable','Le calcul IP BOX est retenu dans la décision, tandis que CIR/CII sont rejetés.'),
      ('RTSYS_2025_DECISION','2022','CIR','CIR','defavorable','Le CIR est rejeté dans la décision mixte.'),
      ('RTSYS_2025_DECISION','2022','CII','CII','defavorable','Le CII est rejeté dans la décision mixte.'),
      ('MACOMPTA_2026_TA','2020','IP_BOX','IP BOX','favorable','Le jugement admet le régime IP BOX selon le corpus fourni.'),
      ('MACOMPTA_2026_TA','2021','IP_BOX','IP BOX','favorable','Le jugement admet le régime IP BOX selon le corpus fourni.'),
      ('TELECOM_DESIGN_2025_REJET','2020','IP_BOX','IP BOX','defavorable','Rejet IP BOX documenté.'),
      ('SIAGILUS_2024_REJET','2019','IP_BOX','IP BOX','defavorable','Rejet IP BOX documenté.'),
      ('SIAGILUS_2024_REJET','2020','IP_BOX','IP BOX','defavorable','Rejet IP BOX documenté.'),
      ('CAMPBELL_2026_REJET','2022','IP_BOX','IP BOX','defavorable','Rejet de la restitution IP BOX pour défaut de justificatifs.'),
      ('CAMPBELL_2026_REJET','2023','IP_BOX','IP BOX','defavorable','Rejet de la restitution IP BOX pour défaut de justificatifs.'),
    ]
    with db() as con:
        for cid,y,code,label,outcome,note in issue_seed:
            cc=mapping.get(cid)
            if not cc: continue
            if not con.execute('SELECT 1 FROM case_issues WHERE family_id=? AND fiscal_year=? AND issue_code=? AND source_case_id=?',(cc['family_id'],y,code,cid)).fetchone():
                con.execute('INSERT INTO case_issues(family_id,fiscal_year,issue_code,issue_label,outcome,source_case_id,source_label,analysis_note,confidence) VALUES(?,?,?,?,?,?,?,?,1.0)',(cc['family_id'],y,code,label,outcome,cid,cc['source_file'],note))
    # link existing seeded PDFs to their documented event by source filename
    with db() as con:
        for e in con.execute("SELECT id,family_id,source_file FROM case_events WHERE COALESCE(source_file,'')<>''").fetchall():
            d=con.execute("SELECT d.id FROM documents d JOIN cases c ON c.id=d.case_id WHERE c.family_id=? AND d.filename=? ORDER BY d.id LIMIT 1",(e['family_id'],e['source_file'])).fetchone()
            if d: con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(e['id'],d['id'],'Pièce source de l’étape'))
    return {'financial_lines':row('SELECT COUNT(*) n FROM case_year_financials')['n'],'event_document_links':row('SELECT COUNT(*) n FROM event_documents')['n']}
