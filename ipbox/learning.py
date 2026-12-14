from __future__ import annotations
import json, math
from collections import Counter
from .storage import db, rows, row
from .admin_units import normalize_sie
from .business_rules import learning_publishability

PROOFS={
"Originalité / droit d'auteur":["Architecture et structure du logiciel","Choix de conception personnels et alternatives écartées","Contraintes et arbitrages","Extraits de code/composants matérialisant les choix","Contribution des auteurs identifiés"],
"Nature des revenus / concession":["Contrats/CGV identifiant le droit d'utilisation","Factures cohérentes avec le droit concédé","Mapping comptes ↔ contrats ↔ actifs","Séparation licence/support/maintenance/hébergement","Justification du SaaS rattachable au droit d'usage"],
"Ventilation des revenus":["Méthode reproductible","Données sources auditables","Coûts inclus/exclus documentés","Test de sensibilité","Cohérence contrats/comptabilité/analytique"],
"R&D éligible":["État des connaissances","Verrous/incertitudes techniques","Démarche systématique","Résultats/itérations","Personnels qualifiés et temps"],
"Nexus / lien dépenses-actif":["Piste dépense → ressource → travaux → actif","Règles Nexus inclus/exclus","Rapprochement CIR/CII sans assimilation","Ratio par actif/exercice","Prestataires et liens capitalistiques"],
"Justificatifs / traçabilité":["Index de pièces","Annexes citées jointes","Pointages/plannings","Contrats/factures","Rapprochement comptable"],
"Calculs / cohérence chiffrée":["Reperformance indépendante","Raccordement comptable","Définition marge/EBITDA","Contrôle charges omises","Traçabilité des formules"],
"Formel / procédure":["Historique option actif × exercice","Formulaires 2467/2468 et déclaratifs","Délais de réclamation","Chronologie complète des échanges","Recevabilité séparée du fond"]}

JURIS_THEME_MAP={
"Originalité / droit d'auteur":{"Preuve","Groupe de logiciels","Logiciel","Originalité"},
"Nature des revenus / concession":{"SaaS","Redevance","Revenus","Concession"},
"Ventilation des revenus":{"SaaS","Preuve","Revenus mixtes"},
"R&D éligible":{"R&D","Preuve","CIR","CII"},
"Nexus / lien dépenses-actif":{"Nexus","R&D","Preuve"},
"Justificatifs / traçabilité":{"Preuve","Suivi analytique","Groupe de logiciels"},
"Calculs / cohérence chiffrée":{"Preuve","Nexus"},
"Formel / procédure":{"Option art. 238","Réclamation contentieuse","Option","Procédure"}}

# Mentions read from trackers are research leads only. They NEVER create a motif observation.
TRACKER_THEME_RULES=[
    ("Originalité / droit d'auteur",["originalité","originalite","orginalité","défaut originalité","defaut originalite"]),
    ("R&D éligible",["dépenses r&d","depenses r&d","problématique r&d","pbmatique r&d","absence de r&d","pas de cir","r&d"]),
    ("Nature des revenus / concession",["revenus de concession","revenus retenus"]),
    ("Ventilation des revenus",["répartition des revenus","repartition des revenus","ventilation"]),
    ("Justificatifs / traçabilité",["défaut de justificatifs","defaut de justificatifs","justificatifs revenus","défaut justificatifs"]),
    ("Calculs / cohérence chiffrée",["chiffrage","conséquences financières","consequences financieres"]),
    ("Formel / procédure",["option réalisée","option realisee","impossibilité rpc","impossibilite rpc","prescription","2468","choix de gestion"]),
]

TIER_ORDER={'Tendance renforcée':4,'Tendance documentée':3,'Signal répété':2,'Cas documenté isolé':1,'Aucune preuve PDF':0}


def wilson(k:int,n:int,z:float=1.96):
    if n<=0:return (0.0,0.0)
    p=k/n; den=1+z*z/n; center=(p+z*z/(2*n))/den
    half=z*math.sqrt((p*(1-p)+z*z/(4*n))/n)/den
    return max(0.0,center-half),min(1.0,center+half)


def _hypergeom_prob(x:int,success_total:int,total:int,draws:int):
    if x<0 or x>success_total or draws-x>total-success_total:return 0.0
    return math.comb(success_total,x)*math.comb(total-success_total,draws-x)/math.comb(total,draws)


def fisher_enrichment_p(a:int,n:int,c:int,m:int):
    """One-sided Fisher exact p-value for enrichment of the local scope.

    a/n is the local support and c/m the peer support. This is used only as a transparent
    diagnostic when sample-size guardrails are met; it is never transformed into a score.
    """
    total=n+m; successes=a+c
    if n<=0 or m<=0 or successes<=0:return 1.0
    upper=min(n,successes)
    return min(1.0,sum(_hypergeom_prob(x,successes,total,n) for x in range(a,upper+1)))

def regional_vigilance(signal:dict):
    """Transparent 0-100 regional vigilance index for one theme.

    The index is NOT a probability of rejection and never uses tracker-only Excel rows.
    It summarizes four documented dimensions from independent adverse PDF families:
      - conservative recurrence (Wilson lower bound): 45 pts
      - principal-motive share: 20 pts
      - independence/diversity of services and inspectors: 15 pts
      - local specificity vs peer corpus when statistically testable: 20 pts
    Hard caps prevent small samples from receiving high-confidence scores.
    """
    n=int(signal.get('scope_families') or 0); k=int(signal.get('support_families') or 0)
    if not n or not k:
        return {'score':0,'label':'Non documenté','confidence':'Non documenté','components':{},'explanation':'Aucune famille PDF défavorable documentée pour ce thème.'}
    wilson_low=max(0.0,min(1.0,float(signal.get('wilson_low') or 0)))
    recurrence=45.0*wilson_low
    principal_ratio=min(1.0,float(signal.get('primary_cases') or 0)/max(1,k))
    principal=20.0*principal_ratio
    service_div=int(signal.get('service_diversity') or 0); inspector_div=int(signal.get('inspector_diversity') or 0)
    diversity=7.5*min(1.0,service_div/3.0)+7.5*min(1.0,inspector_div/3.0)
    uplift=float(signal.get('uplift') or 0); p=signal.get('p_value')
    specificity=0.0
    specificity_note='Non testable : échantillon local/pairs insuffisant.'
    if p is not None:
        p=float(p)
        if uplift>0:
            effect=min(1.0,uplift/0.50)
            certainty=max(0.0,min(1.0,(0.20-p)/0.15))
            specificity=20.0*effect*certainty
        specificity_note=f"Écart local vs pairs : {round(100*uplift):+d} pts ; Fisher unilatéral p={p:.3f}."
    raw=recurrence+principal+diversity+specificity
    # Sample-size guardrails: a one/two-family corpus cannot create a high regional alert.
    cap=39.0 if n<3 else (69.0 if n<5 else 100.0)
    score=int(round(min(cap,raw)))
    if score>=70:label='Vigilance très élevée'
    elif score>=50:label='Vigilance élevée'
    elif score>=30:label='Vigilance modérée'
    else:label='Signal à surveiller'
    if n>=5 and k>=3 and (service_div>=2 or inspector_div>=2):confidence='Confiance renforcée'
    elif n>=3 and k>=2:confidence='Confiance intermédiaire'
    else:confidence='Confiance limitée'
    return {
        'score':score,'label':label,'confidence':confidence,
        'components':{
            'recurrence':round(recurrence,1),'principal':round(principal,1),'diversity':round(diversity,1),'specificity':round(specificity,1),
            'recurrence_max':45,'principal_max':20,'diversity_max':15,'specificity_max':20
        },
        'explanation':f"Indice de vigilance, pas probabilité de rejet. {k}/{n} famille(s) PDF adverse(s) ; borne basse Wilson {round(100*wilson_low)} %. {specificity_note} Les suivis Excel n'entrent pas dans le calcul."
    }


def regional_overall_index(signals:list[dict],learning_families:int):
    scored=[]
    for sig in signals:
        v=regional_vigilance(sig)
        if v['score']>0:scored.append((v['score'],sig.get('theme',''),v))
    scored.sort(reverse=True,key=lambda x:x[0])
    if not scored:
        return {'score':0,'label':'Pas assez de PDF','confidence':'Non documenté','dominant_themes':[],'method':'Aucun indice sans motif PDF adverse confirmé.'}
    weights=[.55,.30,.15]; use=scored[:3]; den=sum(weights[:len(use)])
    score=int(round(sum(weights[i]*use[i][0] for i in range(len(use)))/den))
    # Same regional sample-size caps as theme scores.
    if learning_families<3:score=min(score,39)
    elif learning_families<5:score=min(score,69)
    if score>=70:label='Vigilance très élevée'
    elif score>=50:label='Vigilance élevée'
    elif score>=30:label='Vigilance modérée'
    else:label='Vigilance limitée'
    confidence='Confiance renforcée' if learning_families>=5 else ('Confiance intermédiaire' if learning_families>=3 else 'Confiance limitée')
    return {'score':score,'label':label,'confidence':confidence,'dominant_themes':[{'theme':t,'score':sc,'label':v['label']} for sc,t,v in use],
            'method':'Moyenne pondérée des 3 thèmes les plus vigilants (55/30/15), avec caps selon le nombre de familles PDF adverses. Les Excel ne sont jamais intégrés au score.'}


def _scope_filters(scope_type,scope_value,alias='c'):
    if scope_type=='global':return '1=1',()
    col={'region':'learning_region','service':'service','sie':'sie','inspector':'inspector'}.get(scope_type)
    if not col:return '1=1',()
    return f"COALESCE({alias}.{col},'')=?",(scope_value,)


def _adverse_cases(con):
    # Denominator = adverse administrative positions that can actually contain rejection motives.
    # Taxpayer submissions and purely procedural letters are valuable context but must not dilute
    # motif frequencies. Family-level corrections are applied as an effective analytical layer;
    # original source metadata remains untouched for auditability.
    raw=con.execute("""SELECT DISTINCT c.*,
               COALESCE(f.manual_region,'') AS __manual_region,
               COALESCE(f.manual_sie,'') AS __manual_sie,
               COALESCE(f.manual_inspector,'') AS __manual_inspector
        FROM cases c LEFT JOIN case_families f ON f.id=c.family_id
        WHERE c.validated=1 AND COALESCE(c.outcome,'')='defavorable'
          AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin')
          AND EXISTS (SELECT 1 FROM motif_observations m WHERE m.case_id=c.id AND m.human_status='confirmed')""").fetchall()
    out=[]
    for r in raw:
        d=dict(r)
        mr=d.pop('__manual_region','') or ''; ms=d.pop('__manual_sie','') or ''; mi=d.pop('__manual_inspector','') or ''
        if mr:d['learning_region']=mr
        if ms:d['sie']=ms
        if d.get('sie'):d['sie']=normalize_sie(d.get('sie'))
        if mi:d['inspector']=mi
        out.append(d)
    return out


def _scope_case_rows(all_cases,scope_type,scope_value):
    if scope_type=='global':return list(all_cases)
    col={'region':'learning_region','service':'service','sie':'sie','inspector':'inspector'}.get(scope_type)
    if not col:return list(all_cases)
    target=normalize_sie(scope_value) if scope_type=='sie' else str(scope_value or '')
    out=[]
    for c in all_cases:
        value=normalize_sie(c.get(col)) if scope_type=='sie' else str(c.get(col) or '')
        if value==target:out.append(c)
    return out


def _effective_context_cases():
    """Validated document cases with family-level human overrides and canonical SIE keys."""
    raw=rows('''SELECT c.*,f.company_display family_company,f.siren family_siren,
                       COALESCE(f.manual_region,'') __manual_region,COALESCE(f.manual_sie,'') __manual_sie,
                       COALESCE(f.manual_inspector,'') __manual_inspector
                FROM cases c LEFT JOIN case_families f ON f.id=c.family_id WHERE c.validated=1 ORDER BY c.doc_date DESC''')
    out=[]
    for d0 in raw:
        d=dict(d0);mr=d.pop('__manual_region','') or '';ms=d.pop('__manual_sie','') or '';mi=d.pop('__manual_inspector','') or ''
        if mr:d['learning_region']=mr
        if ms:d['sie']=ms
        if mi:d['inspector']=mi
        if d.get('sie'):d['sie']=normalize_sie(d.get('sie'))
        out.append(d)
    return out


def _tracker_family_count(con,scope_type,scope_value,theme,tracker_only=False):
    extra=" AND s.document_state='tracker_only'" if tracker_only else ''
    if scope_type=='region':
        return con.execute(f"""SELECT COUNT(DISTINCT t.family_id) FROM tracker_theme_mentions t
            JOIN source_records s ON s.id=t.source_record_id WHERE t.learning_region=? AND t.theme=? {extra}""",(scope_value,theme)).fetchone()[0] or 0
    if scope_type=='global':
        return con.execute(f"""SELECT COUNT(DISTINCT t.family_id) FROM tracker_theme_mentions t
            JOIN source_records s ON s.id=t.source_record_id WHERE t.theme=? {extra}""",(theme,)).fetchone()[0] or 0
    return 0


def _coverage_ratio(con,scope_type,scope_value):
    if scope_type=='region':
        tracked=con.execute("SELECT COUNT(DISTINCT family_id) FROM source_records WHERE learning_region=?",(scope_value,)).fetchone()[0] or 0
        documented=con.execute("""SELECT COUNT(DISTINCT c.family_id) FROM cases c JOIN documents d ON d.case_id=c.id
            WHERE c.validated=1 AND c.learning_region=?""",(scope_value,)).fetchone()[0] or 0
    elif scope_type=='global':
        tracked=con.execute("SELECT COUNT(DISTINCT family_id) FROM source_records WHERE learning_region<>''").fetchone()[0] or 0
        documented=con.execute("SELECT COUNT(DISTINCT c.family_id) FROM cases c JOIN documents d ON d.case_id=c.id WHERE c.validated=1").fetchone()[0] or 0
    else:return 0.0
    return documented/max(1,tracked)


def _evidence_tier(k:int,scope_type:str,service_diversity:int,inspector_diversity:int):
    if k<=0:return 'Aucune preuve PDF'
    if k==1:return 'Cas documenté isolé'
    if k==2:return 'Signal répété'
    # A region/service-wide trend should not be called strengthened when all evidence comes from
    # one person/unit. Inspector profiles naturally have one inspector, so recurrence itself is used.
    if k>=5:
        if scope_type=='inspector' or max(service_diversity,inspector_diversity)>=3:return 'Tendance renforcée'
    return 'Tendance documentée'


def _theme_stats(con,case_rows,peer_rows,theme,scope_type,scope_value):
    ids=[c['id'] for c in case_rows]; peer_ids=[c['id'] for c in peer_rows]
    fams={c.get('family_id') or c['id'] for c in case_rows}; peer_fams={c.get('family_id') or c['id'] for c in peer_rows}
    def obs_for(case_ids):
        if not case_ids:return []
        qm=','.join('?'*len(case_ids))
        return [dict(r) for r in con.execute(f'''SELECT m.*,c.family_id,c.outcome,c.source_quality,c.service,
                   COALESCE(NULLIF(f.manual_sie,''),c.sie) AS sie,
                   COALESCE(NULLIF(f.manual_inspector,''),c.inspector) AS inspector,c.doc_date
            FROM motif_observations m JOIN cases c ON c.id=m.case_id
            LEFT JOIN case_families f ON f.id=c.family_id
            WHERE m.human_status='confirmed' AND m.category=? AND m.case_id IN ({qm})''',(theme,*case_ids)).fetchall()]
    obs=obs_for(ids); pob=obs_for(peer_ids)
    support_fams={o.get('family_id') or o['case_id'] for o in obs}; peer_support_fams={o.get('family_id') or o['case_id'] for o in pob}
    k,n=len(support_fams),len(fams); pk,pn=len(peer_support_fams),len(peer_fams)
    prevalence=k/max(1,n); peer_prev=pk/max(1,pn) if pn else 0.0
    lo,hi=wilson(k,n); plo,phi=wilson(pk,pn)
    services={o.get('service') for o in obs if o.get('service')}; inspectors={o.get('inspector') for o in obs if o.get('inspector')}
    tier=_evidence_tier(k,scope_type,len(services),len(inspectors))
    delta=prevalence-peer_prev
    p_value=None
    if scope_type!='global' and n>=3 and pn>=5:
        p_value=fisher_enrichment_p(k,n,pk,pn)
        if delta>=.20 and p_value<=.05:specific='Concentration locale étayée'
        elif delta>=.20 and p_value<=.15:specific='Concentration locale possible'
        else:specific='Pas de spécificité locale démontrée'
    elif scope_type=='global': specific='Référence corpus'
    else:specific='Non testable — échantillon insuffisant'
    primary_fams={o.get('family_id') or o['case_id'] for o in obs if o.get('importance')=='Principal'}
    decision_docs=len({o.get('case_id') for o in obs if (o.get('source_quality') or '') in {'decision_admin','human_validated_document','human_validated','decision_judiciaire'}})
    tracker_support=_tracker_family_count(con,scope_type,scope_value,theme,False)
    tracker_only=_tracker_family_count(con,scope_type,scope_value,theme,True)
    coverage=_coverage_ratio(con,scope_type,scope_value)
    case_ids=sorted({o['case_id'] for o in obs}); dates=[o.get('doc_date') for o in obs if o.get('doc_date')]
    result=dict(
        support_cases=len(case_ids),scope_cases=len(ids),support_families=k,scope_families=n,
        weighted_support=float(k),weighted_exposure=float(n),prevalence=prevalence,posterior_rate=prevalence,
        peer_cases=len(peer_ids),peer_support=len({o['case_id'] for o in pob}),peer_families=pn,peer_support_families=pk,
        peer_prevalence=peer_prev,peer_posterior_rate=peer_prev,uplift=delta,primary_cases=len(primary_fams),
        latest_date=max(dates) if dates else '',first_date=min(dates) if dates else '',confidence=tier,specificity=specific,
        score=0.0,transferability=0.0,source_diversity=len({(o.get('source_quality') or '') for o in obs}),counterexample_families=0,
        wilson_low=lo,wilson_high=hi,peer_wilson_low=plo,peer_wilson_high=phi,evidence_tier=tier,specificity_label=specific,
        tracker_support_families=tracker_support,coverage_ratio=coverage,source_case_ids=','.join(case_ids),source_family_ids=','.join(sorted(support_fams)),
        tracker_only_families=tracker_only,p_value=p_value,service_diversity=len(services),inspector_diversity=len(inspectors),decision_documents=decision_docs)
    if scope_type=='region': result['score']=regional_vigilance(result)['score']
    return result


def rebuild_signals():
    with db() as con:
        con.execute('DELETE FROM learning_signals')
        # Keep already-reviewed learning candidates; only refresh the open calculation queue.
        con.execute("DELETE FROM learning_candidates WHERE status='candidate'")
        all_cases=_adverse_cases(con)
        scopes=[('global','')]
        for typ,col in [('region','learning_region'),('service','service'),('sie','sie'),('inspector','inspector')]:
            vals=sorted({str(c.get(col) or '') for c in all_cases if str(c.get(col) or '')})
            scopes += [(typ,v) for v in vals]
        themes=[r[0] for r in con.execute("SELECT DISTINCT category FROM motif_observations WHERE human_status='confirmed' ORDER BY category").fetchall()]
        cols='''scope_type,scope_value,theme,support_cases,scope_cases,support_families,scope_families,weighted_support,weighted_exposure,prevalence,posterior_rate,peer_cases,peer_support,peer_families,peer_support_families,peer_prevalence,peer_posterior_rate,uplift,primary_cases,latest_date,first_date,confidence,specificity,score,transferability,source_diversity,counterexample_families,wilson_low,wilson_high,peer_wilson_low,peer_wilson_high,evidence_tier,specificity_label,tracker_support_families,tracker_only_families,coverage_ratio,p_value,service_diversity,inspector_diversity,source_case_ids,source_family_ids'''
        for typ,val in scopes:
            scoped=_scope_case_rows(all_cases,typ,val); scoped_ids={x['id'] for x in scoped}
            peer=all_cases if typ=='global' else [x for x in all_cases if x['id'] not in scoped_ids]
            if not scoped:continue
            for theme in themes:
                s=_theme_stats(con,scoped,peer,theme,typ,val)
                if not s['support_families']:continue
                values=[typ,val,theme]+[s[k] for k in cols.split(',')[3:]]
                con.execute(f"INSERT INTO learning_signals({cols}) VALUES({','.join('?'*len(values))})",values)
                # Candidate queue is deliberately selective. Regional learning is the main product;
                # global candidates provide transversal guardrails. Inspector/SIE/service remain drill-downs.
                policy=learning_publishability(typ,s['support_families'],s['scope_families'],s.get('decision_documents') or 0,0,False)
                eligible_candidate=(typ in {'region','global'} and s['support_families']>=2)
                if not eligible_candidate:continue
                locality=f" — {val}" if val else " — corpus global"
                statement=(f"Hypothèse à examiner : {theme}{locality}. "
                    f"Motif relevé dans {s['support_families']} famille(s) distincte(s) parmi "
                    f"{s['scope_families']} famille(s) défavorable(s) documentée(s). "
                    "Cette fréquence documentaire ne constitue pas un taux de rejet.")
                why=(f"Preuve actuelle : {s['decision_documents']} document(s) de décision identifié(s) "
                     f"pour {s['support_families']} famille(s) concernée(s). "
                     f"Diversité : {s['service_diversity']} service(s), {s['inspector_diversity']} inspecteur(s). ")
                if s['scope_families'] < 5:
                    why+="Échantillon trop faible pour interpréter une fréquence comme une tendance régionale. "
                else:
                    why+=(f"Fréquence parmi dossiers adverses documentés : {round(100*s['prevalence'])}% "
                          f"(intervalle Wilson 95 % : {round(100*s['wilson_low'])}–{round(100*s['wilson_high'])} %). ")
                if s['p_value'] is not None:why+=f"Comparaison pairs : test Fisher p={s['p_value']:.3f}. "
                why+=(f"Suivis Excel sans pièce séparés : {s['tracker_only_families']} famille(s). "
                      "Vérifier décisions définitives, cooccurrences et preuves avant la soumission. "
                      f"Publication : {policy['status'].replace('_',' ')} ; validation manager requise.")
                action='Relire les faits et sous-motifs avant validation. '+('Sécuriser en priorité : '+', '.join(PROOFS.get(theme,[])[:3])+'.' if PROOFS.get(theme) else '')
                con.execute('''INSERT OR IGNORE INTO learning_candidates(scope_type,scope_value,theme,submotive,candidate_type,statement,action,why_it_matters,support_case_ids,support_family_ids,evidence_score,transferability_score,status)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(typ,val,theme,'','regional_pattern' if typ=='region' else 'global_pattern',statement,action,why,s['source_case_ids'],s['source_family_ids'],0,0,'candidate'))


def _tracker_context(scope_type,scope_value):
    if scope_type=='region':recs=rows('SELECT * FROM source_records WHERE learning_region=?',(scope_value,))
    elif scope_type=='global':recs=rows('SELECT * FROM source_records')
    else:
        # Lower-level context uses the same effective/canonical document scope as the profile.
        matched=_scope_case_rows(_effective_context_cases(),scope_type,scope_value)
        fams={r.get('family_id') for r in matched if r.get('family_id')}
        recs=[r for r in rows('SELECT * FROM source_records') if r.get('family_id') in fams]
    statuses=Counter((r.get('status') or 'Non qualifié') for r in recs)
    themes=Counter()
    # One bulk query instead of one SQLite connection per source row (global profile was
    # opening ~400 connections for 395 records).
    rec_ids=[int(r['id']) for r in recs if r.get('id') is not None]
    if rec_ids:
        qm=','.join('?' for _ in rec_ids)
        for t in rows(f'SELECT theme,COUNT(*) n FROM tracker_theme_mentions WHERE source_record_id IN ({qm}) GROUP BY theme',tuple(rec_ids)):
            themes[t['theme']]+=int(t.get('n') or 0)
    tracker_only=[r for r in recs if r.get('document_state')=='tracker_only']
    return {'records':len(recs),'families':len({r.get('family_id') for r in recs if r.get('family_id')}),'tracker_only_families':len({r.get('family_id') for r in tracker_only if r.get('family_id')}),
            'statuses':[{'label':k,'count':v} for k,v in statuses.most_common(8)],'problematic_themes':[{'theme':k,'count':v} for k,v in themes.most_common(8)],
            'examples':[{'id':r['id'],'company':r.get('company'),'problematic':r.get('problematic'),'status':r.get('status'),'administration':r.get('administration'),'document_state':r.get('document_state')} for r in tracker_only if r.get('problematic')][:12],
            'note':'Le suivi Excel enrichit la couverture et la localisation. Sans PDF rapproché, il reste une piste opérationnelle affichée en rouge et ne constitue pas une preuve de motif.'}


def _reality_learning(case_rows, adverse_ids):
    """Conservative learning tiers anchored on distinct families and evidence maturity."""
    if not adverse_ids:
        return {'established':[],'repeated':[],'isolated':[],'repeated_submotives':[],'method_note':'Aucun dossier défavorable documenté.'}
    qm=','.join('?'*len(adverse_ids))
    sql=("SELECT m.category,m.submotive,m.importance,m.case_id,c.family_id,c.doc_date,c.document_type,c.phase,c.source_quality,c.service,c.sie,c.inspector "
         "FROM motif_observations m JOIN cases c ON c.id=m.case_id "
         f"WHERE m.human_status='confirmed' AND m.case_id IN ({qm})")
    obs=rows(sql,tuple(adverse_ids))
    from .motif_taxonomy import group_for
    grouped={}
    for o in obs:
        cat=group_for(o.get('category') or 'À qualifier')
        g=grouped.setdefault(cat,{'theme':cat,'families':set(),'principal_families':set(),'final_families':set(),'provisional_families':set(),'cases':set(),'dates':[],'services':set(),'inspectors':set()})
        fid=o.get('family_id') or o.get('case_id');g['families'].add(fid);g['cases'].add(o.get('case_id'))
        if o.get('importance')=='Principal':g['principal_families'].add(fid)
        typ=(str(o.get('document_type') or '')+' '+str(o.get('phase') or '')+' '+str(o.get('source_quality') or '')).lower()
        final=('decision_admin' in typ or 'décision' in typ or 'decision' in typ or 'jugement' in typ or 'rejet_rpc' in typ)
        provisional=('proposition' in typ or 'rectification' in typ or 'proposal' in typ) and not final
        if final:g['final_families'].add(fid)
        if provisional:g['provisional_families'].add(fid)
        if o.get('doc_date'):g['dates'].append(o.get('doc_date'))
        if o.get('service'):g['services'].add(o.get('service'))
        if o.get('inspector'):g['inspectors'].add(o.get('inspector'))
    # Denominators make the learning representative: a theme is read against the
    # number of adverse families in scope, and more importantly against families that
    # actually contain a final administrative/judicial position.
    adverse_family_ids={str(c.get('family_id') or c.get('id') or '') for c in case_rows if c.get('id') in adverse_ids}
    final_scope=set()
    for c in case_rows:
        if c.get('id') not in adverse_ids: continue
        typ=(str(c.get('document_type') or '')+' '+str(c.get('phase') or '')+' '+str(c.get('source_quality') or '')).lower()
        if ('decision_admin' in typ or 'décision' in typ or 'decision' in typ or 'jugement' in typ or 'rejet_rpc' in typ):
            final_scope.add(str(c.get('family_id') or c.get('id') or ''))
    final_scope_count=len(final_scope); adverse_scope_count=len(adverse_family_ids)
    established=[];repeated=[];isolated=[]
    for g in grouped.values():
        nf=len(g['families']);np=len(g['principal_families']);nfinal=len(g['final_families']);nprov=len(g['provisional_families'])
        final_pct=round(100*nfinal/max(1,final_scope_count)); adverse_pct=round(100*nf/max(1,adverse_scope_count))
        diverse=max(len(g['services']),len(g['inspectors']))
        item={'theme':g['theme'],'support_families':nf,'principal_families':np,'final_families':nfinal,'provisional_families':nprov,
              'support_cases':len(g['cases']),'first_date':min(g['dates']) if g['dates'] else '','latest_date':max(g['dates']) if g['dates'] else '',
              'service_diversity':len(g['services']),'inspector_diversity':len(g['inspectors']),'dominance_pct':round(100*np/max(1,nf)),
              'final_scope_families':final_scope_count,'adverse_scope_families':adverse_scope_count,'final_prevalence_pct':final_pct,'adverse_prevalence_pct':adverse_pct,
              'reading':('Schéma adverse récurrent confirmé par plusieurs décisions finales' if nfinal>=3 and np>=3 and diverse>=2 else ('Objection récurrente à confirmer dans les décisions finales' if nf>=2 else 'Cas documenté isolé'))}
        # Strong conclusions require repetition, decisiveness and cross-case diversity.
        if nfinal>=3 and np>=3 and diverse>=2 and final_pct>=30: established.append(item)
        elif nf>=2 and (np>=2 or nfinal>=2): repeated.append(item)
        else: isolated.append(item)
    key=lambda x:(x['final_families'],x['principal_families'],x['support_families'])
    established.sort(key=key,reverse=True);repeated.sort(key=key,reverse=True);isolated.sort(key=key,reverse=True)
    subgroups={}
    for o in obs:
        sub=str(o.get('submotive') or '').strip()
        if not sub:continue
        k=(o.get('category') or 'À qualifier',sub);g=subgroups.setdefault(k,{'category':k[0],'submotive':sub,'families':set(),'principal':set()})
        fid=o.get('family_id') or o.get('case_id');g['families'].add(fid)
        if o.get('importance')=='Principal':g['principal'].add(fid)
    subs=[{'category':g['category'],'submotive':g['submotive'],'support_families':len(g['families']),'principal_families':len(g['principal'])} for g in subgroups.values() if len(g['families'])>=2]
    subs.sort(key=lambda x:(x['support_families'],x['principal_families']),reverse=True)
    # Co-occurrence bundles: when several themes almost always occur in the same families,
    # show them as one objection bundle instead of pretending they are independent trends.
    cats=sorted(grouped); edges=[]
    for i,a in enumerate(cats):
        fa=grouped[a]['families']
        for b in cats[i+1:]:
            fb=grouped[b]['families']; inter=len(fa&fb); union=len(fa|fb); jac=inter/max(1,union)
            if inter>=3 and jac>=.75:edges.append((a,b,inter,jac))
    parent={c:c for c in cats}
    def find(x):
        while parent[x]!=x:
            parent[x]=parent[parent[x]];x=parent[x]
        return x
    def union(a,b):
        ra,rb=find(a),find(b)
        if ra!=rb:parent[rb]=ra
    for a,b,_,_ in edges:union(a,b)
    comps={}
    for c in cats:comps.setdefault(find(c),[]).append(c)
    bundles=[]
    for members in comps.values():
        if len(members)<2:continue
        common=set.intersection(*(grouped[m]['families'] for m in members))
        unionf=set.union(*(grouped[m]['families'] for m in members))
        bundles.append({'themes':members,'common_families':len(common),'union_families':len(unionf),'cooccurrence_pct':round(100*len(common)/max(1,len(unionf))),
                        'reading':'Ces thèmes apparaissent souvent dans les mêmes dossiers : ne pas les interpréter comme des tendances indépendantes.'})
    bundles.sort(key=lambda x:(x['common_families'],x['cooccurrence_pct']),reverse=True)
    return {'established':established,'repeated':repeated,'isolated':isolated,'repeated_submotives':subs,'bundles':bundles,
            'scope':{'adverse_families':adverse_scope_count,'final_adverse_families':final_scope_count},'method_note':'Une famille ne compte qu’une fois par motif. Une proposition de rectification est une objection observée, pas une doctrine acquise. Une conclusion forte exige plusieurs décisions finales, un motif principal et de la diversité entre dossiers/services. Les co-occurrences sont regroupées pour éviter le double comptage.'}

def profile(scope_type='global',scope_value=''):
    if scope_type not in {'global','region','service','sie','inspector'}:scope_type='global';scope_value=''
    if scope_type=='sie':scope_value=normalize_sie(scope_value)
    # Cases shown include all validated documents for context. Canonical SIE comparison is
    # performed in Python so CAEN / SIE CAEN / typography variants are one analytical scope.
    cases=_scope_case_rows(_effective_context_cases(),scope_type,scope_value)
    sig=rows('SELECT * FROM learning_signals WHERE scope_type=? AND scope_value=?',(scope_type,scope_value if scope_type!='global' else ''))
    sig.sort(key=lambda x:(TIER_ORDER.get(x.get('evidence_tier',''),0),x.get('support_families',0),x.get('prevalence',0)),reverse=True)
    cards=rows('SELECT * FROM knowledge_cards WHERE validated=1 AND scope_type=? AND scope_value=? ORDER BY updated_at DESC',(scope_type,scope_value if scope_type!='global' else ''))
    adverse_ids=[]
    with db() as con:
        all_adv=_adverse_cases(con); adverse_ids=[c['id'] for c in _scope_case_rows(all_adv,scope_type,scope_value)]
    sub=[]
    if adverse_ids:
        qm=','.join('?'*len(adverse_ids));sub=rows(f'''SELECT m.category,m.submotive,COUNT(DISTINCT c.family_id) support_families,COUNT(DISTINCT m.case_id) support_cases,
            COUNT(DISTINCT CASE WHEN m.importance='Principal' THEN c.family_id END) principal_families,COUNT(*) evidence_mentions,GROUP_CONCAT(DISTINCT m.case_id) case_ids
            FROM motif_observations m JOIN cases c ON c.id=m.case_id WHERE m.human_status='confirmed' AND m.case_id IN ({qm})
            GROUP BY m.category,m.submotive ORDER BY support_families DESC,principal_families DESC,evidence_mentions DESC LIMIT 50''',tuple(adverse_ids))
    fams=len({c.get('family_id') or c['id'] for c in cases})
    adverse_fams=len({(next((x.get('family_id') for x in cases if x['id']==aid),None) or aid) for aid in adverse_ids})
    reality=_reality_learning(cases,adverse_ids)
    return {'scope_type':scope_type,'scope_value':scope_value,'sample_size':len(cases),'family_size':fams,'adverse_family_size':adverse_fams,
            'confidence':'documenté' if adverse_fams>=3 else 'échantillon documentaire faible','signals':sig,'submotives':sub,'reality':reality,'cards':cards,'cases':cases,
            'operational_context':_tracker_context(scope_type,scope_value),'warning':'Peu de familles PDF défavorables : ne pas inférer une pratique générale.' if scope_type!='global' and adverse_fams<3 else '',
            'comparison_note':'Les fréquences utilisent uniquement les positions administratives défavorables documentées, dédupliquées par famille. Aucun score n’additionne les niveaux imbriqués.'}


def family_detail(fid):
    fam=row('SELECT * FROM case_families WHERE id=?',(fid,))
    if not fam:return None
    fam['cases']=rows('SELECT * FROM cases WHERE family_id=? ORDER BY doc_date',(fid,));fam['source_records']=rows('SELECT * FROM source_records WHERE family_id=? ORDER BY source_name,source_row',(fid,));fam['events']=rows('SELECT * FROM case_events WHERE family_id=? ORDER BY CASE WHEN event_date="" THEN 1 ELSE 0 END,event_date,id',(fid,));fam['arguments']=rows('SELECT * FROM argument_nodes WHERE family_id=? ORDER BY id',(fid,));fam['motifs']=rows('''SELECT m.*,c.doc_date,c.document_type,c.outcome FROM motif_observations m JOIN cases c ON c.id=m.case_id WHERE c.family_id=? ORDER BY c.doc_date,m.id''',(fid,));return fam


def learning_lab(status='candidate',limit=100):
    sql='SELECT * FROM learning_candidates';p=[]
    if status and status!='all':sql+=' WHERE status=?';p.append(status)
    sql+=' ORDER BY id DESC LIMIT ?';p.append(int(limit));return {'items':rows(sql,tuple(p)),'summary':rows('SELECT status,COUNT(*) n FROM learning_candidates GROUP BY status ORDER BY n DESC')}


def trajectory_insights():
    return {'status_distribution':rows('SELECT status,source_name,COUNT(*) n FROM source_records GROUP BY status,source_name ORDER BY n DESC'),
            'event_distribution':rows('SELECT event_type,COUNT(*) n FROM case_events GROUP BY event_type ORDER BY n DESC'),
            'debate_families':rows('''SELECT f.id,f.company_display,COUNT(DISTINCT a.side) sides,COUNT(a.id) arguments FROM case_families f JOIN argument_nodes a ON a.family_id=f.id GROUP BY f.id HAVING COUNT(DISTINCT a.side)>=2 ORDER BY arguments DESC'''),
            'note':'Les trackers reconstruisent les trajectoires ; les apprentissages de fond restent ancrés sur des pièces validées.'}


def _juris_for(priorities,procedure=''):
    js=rows('SELECT * FROM jurisprudence ORDER BY decision_date DESC'); themes=[x['category'] for x in priorities]
    def rank(j):
        try:tags=set(json.loads(j.get('themes_json') or '[]'))
        except:tags=set()
        s=sum(3*len(tags & JURIS_THEME_MAP.get(t,set())) for t in themes)
        if procedure=='reclamation_contentieuse' and 'Réclamation contentieuse' in tags:s+=3
        return s
    return sorted(js,key=lambda j:(rank(j),j.get('decision_date') or ''),reverse=True)[:7]


def playbook(service='',sie='',inspector='',procedure='',region=''):
    levels=[]
    for typ,val in [('inspector',inspector),('sie',sie),('service',service),('region',region),('global','')]:
        if typ!='global' and not val:continue
        p=profile(typ,val)
        levels.append(p)
    by_theme={}
    for lvl in levels:
        for s in lvl['signals']:
            a=by_theme.setdefault(s['theme'],{'signals':[],'proofs':PROOFS.get(s['theme'],[])})
            a['signals'].append({'scope_type':lvl['scope_type'],'scope_value':lvl['scope_value'],'evidence_tier':s.get('evidence_tier'),
                                 'support_families':int(s.get('support_families') or 0),'scope_families':int(s.get('scope_families') or 0),
                                 'prevalence':float(s.get('prevalence') or 0),'wilson_low':float(s.get('wilson_low') or 0),'wilson_high':float(s.get('wilson_high') or 0),
                                 'specificity_label':s.get('specificity_label'),'tracker_support_families':int(s.get('tracker_support_families') or 0)})
    band_order={'À sécuriser en priorité':3,'À sécuriser':2,'À vérifier':1}
    priorities=[]
    for theme,a in by_theme.items():
        sigs=a['signals']; strongest=max(sigs,key=lambda x:(TIER_ORDER.get(x['evidence_tier'],0),x['support_families']))
        if TIER_ORDER.get(strongest['evidence_tier'],0)>=3:band='À sécuriser en priorité'
        elif TIER_ORDER.get(strongest['evidence_tier'],0)>=2:band='À sécuriser'
        else:band='À vérifier'
        reason=f"{strongest['evidence_tier']} : {strongest['support_families']}/{strongest['scope_families']} famille(s) PDF défavorable(s), intervalle 95 % {round(100*strongest['wilson_low'])}–{round(100*strongest['wilson_high'])} %."
        local_specific=next((x for x in sigs if x['specificity_label'] in {'Concentration locale étayée','Concentration locale possible'}),None)
        if local_specific:reason+=f" {local_specific['specificity_label']}."
        reason+=' Les niveaux Inspecteur/SIE/Service/Région ne sont jamais additionnés.'
        priorities.append({'category':theme,'priority_band':band,'priority_reason':reason,'seen_at':[x['scope_type'] for x in sigs],
                           'proofs':a['proofs'][:5],'support_families':strongest['support_families'],'evidence_tier':strongest['evidence_tier'],
                           'confidence':strongest['evidence_tier'],'counterexamples':0,'strongest_signal':strongest,'signals_by_level':sigs,'rank':0,'score':0})
    priorities.sort(key=lambda p:(band_order.get(p['priority_band'],0),TIER_ORDER.get(p['evidence_tier'],0),p['support_families']),reverse=True);priorities=priorities[:7]
    cards=[];seen=set()
    for lvl in levels:
        for c in lvl['cards']:
            k=(c['title'],c['recommendation'])
            if k not in seen:seen.add(k);cards.append(c)
    themes={p['category'] for p in priorities}
    args=[a for a in rows('SELECT a.*,f.company_display,c.doc_date FROM argument_nodes a LEFT JOIN case_families f ON f.id=a.family_id LEFT JOIN cases c ON c.id=a.case_id ORDER BY a.confidence DESC,c.doc_date DESC') if a.get('issue_category') in themes][:12]
    evidence=[];seenp=set()
    for p in priorities:
        for proof in p['proofs']:
            if proof not in seenp:seenp.add(proof);evidence.append({'theme':p['category'],'proof':proof})
    return {'context':{'service':service,'sie':sie,'inspector':inspector,'region':region,'procedure':procedure},'levels':levels,'priorities':priorities,'cards':cards[:12],
            'precedent_arguments':args,'evidence_pack':evidence,'warnings':[],'jurisprudence':_juris_for(priorities,procedure),
            'method_note':'Aucun score composite. Les priorités reposent sur les familles PDF défavorables indépendantes, la récurrence, l’incertitude (Wilson) et, seulement lorsque les tailles le permettent, une comparaison exacte au corpus pair. Les mentions Excel restent séparées.'}
