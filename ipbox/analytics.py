from __future__ import annotations
import re, json, math, unicodedata
from collections import Counter, defaultdict
from .storage import rows, row, db, log
from .learning import regional_vigilance, regional_overall_index
from .geo import REGIONS
from .admin_units import administration_parts, form_entity, form_label, normalize_sie as normalize_unit, is_regional_direction as _is_regional_direction, is_departement_label, _ascii_key
from .journey_engine import build_family_journeys, bulk_family_process_types
from .identity import group_context_map
from .business_rules import bulk_family_business_states, RULE_VERSION
from .finance import financial_rows, MOTIF_CATALOG
from .motif_taxonomy import project_motif, rejection_classification
from .rejection_motifs import confirmed_rejection_observations, summarize_rejection_motifs
from .scope_policy import is_ipbox_record
from .portfolio_scope import scope_registry, active_family_ids

WORKFLOWS={
 'dic':{
  'label':'DIC / réclamation IP BOX',
  'rounds':[
   ('dic_received','DIC reçue','Demande d’information ou complément reçue ; instruction ouverte.'),
   ('dic_response','Réponse DIC','Réponse contribuable préparée ou transmise, avec pièces et argumentaire.'),
   ('instruction','Instruction / échanges','Analyse par le service et éventuelles demandes complémentaires.'),
   ('proposed_rejection','PR / projet de rejet','Projet ou proposition de rejet lorsqu’un round contradictoire est formalisé.'),
   ('proposed_rejection_response','Réponse au PR','Contre-argumentaire et compléments adressés avant décision définitive.'),
   ('decision','Décision sur la demande','Acceptation, admission partielle ou rejet.'),
   ('administrative_recourse','Recours / nouvelle réclamation','Nouvelle réclamation, recours hiérarchique ou conciliateur selon le dossier.'),
   ('ta','Tribunal administratif','Saisine ou transmission au tribunal administratif.'),
   ('memoirs','Mémoires / instruction TA','Échanges de mémoires, pièces, clôture et audience éventuelle.'),
   ('judgment','Jugement TA','Jugement ou ordonnance mettant fin à l’instance de première instance.'),
   ('caa','Cour administrative d’appel','Appel devant la CAA lorsqu’il est ouvert et exercé.'),
   ('ce','Conseil d’État','Pourvoi / cassation lorsqu’il est ouvert et exercé.'),
   ('execution','Exécution / remboursement','Dégrèvement, remboursement ou exécution de la décision définitive.')
  ]},
 'control':{
  'label':'Contrôle fiscal',
  'rounds':[
   ('audit_start','Engagement du contrôle','Avis, ouverture du contrôle ou première intervention.'),
   ('requests','Demandes / échanges','Demandes de pièces, réunions, analyses et échanges contradictoires.'),
   ('proposal','Proposition de rectification','Réception de la proposition de rectification.'),
   ('taxpayer_observations','Observations contribuable','Réponse et observations adressées à l’administration.'),
   ('admin_response','Réponse administration','Réponse aux observations et position maintenue, amendée ou abandonnée.'),
   ('precollection_recourse','Recours avant mise en recouvrement','Recours hiérarchique, interlocution et/ou commission lorsqu’ils sont applicables.'),
   ('decision','Position finale du contrôle','Maintien, abandon total ou partiel des rectifications.'),
   ('collection','Mise en recouvrement / dégrèvement','Mise en recouvrement, dégrèvement ou régularisation.'),
   ('claim','Réclamation contentieuse','Réclamation formée après contrôle / mise en recouvrement.'),
   ('claim_decision','Décision sur réclamation','Admission, rejet ou admission partielle de la réclamation.'),
   ('administrative_recourse','Recours administratifs','Conciliateur ou autres recours administratifs selon le dossier.'),
   ('ta','Tribunal administratif','Saisine du tribunal administratif.'),
   ('memoirs','Mémoires / instruction TA','Échanges de mémoires, pièces, clôture et audience éventuelle.'),
   ('judgment','Jugement TA','Jugement ou ordonnance de première instance.'),
   ('caa','Cour administrative d’appel','Appel devant la CAA lorsqu’il est ouvert et exercé.'),
   ('ce','Conseil d’État','Pourvoi / cassation lorsqu’il est ouvert et exercé.'),
   ('execution','Exécution','Exécution financière ou administrative de l’issue définitive.')
  ]}
}

ONGOING_STATUS_TOKENS=('CTX-TA','7-SAISIE TA','2-RELANCE','CONTRÔLE FISCAL','CONTROLE FISCAL','RPC-DIC','5-CONTRÔLE FISCAL','5-CONTROLE FISCAL','RPC DÉPOSÉE','RPC DEPOSEE','8-SUIVI','3-DIC EN COURS','RPC-AMR','6-EN PAUSE')
POSITIVE_TOKENS=('REMBOURS','ADMISSION TOTALE','ADMISSION PARTIELLE','ACCEPTATION','ACCEPTÉ','ACCEPTE','ACCEPTÉE','ACCEPTEE','DÉGRÈV','DEGREV','FAVORABLE')
PARTIAL_TOKENS=('ADMISSION PARTIELLE','PARTIEL')
NEGATIVE_TOKENS=('REJET','DÉFAVORABLE','DEFAVORABLE','MAINTIEN')

EVENT_TO_ROUND={
 'demande_information':'dic_received','rpc_deposee':'instruction','reclamation':'administrative_recourse',
 'rejet_rpc':'decision','remboursement':'execution','saisine_ta':'ta','saisine_ta_office':'ta','requete_introductive':'ta',
 'memoire_contentieux':'memoirs','memoire_administration':'memoirs','memoire_contribuable':'memoirs',
 'controle_fiscal':'audit_start','proposition_rectification':'proposal','taxpayer_observations':'taxpayer_observations','admin_response':'admin_response',
 'administrative_recourse':'administrative_recourse','suivi':'instruction',
 'reponse_pr':'proposed_rejection_response','recours_hierarchique':'precollection_recourse','interlocuteur':'precollection_recourse','commission':'precollection_recourse',
 'mise_recouvrement':'collection','decision_reclamation':'claim_decision','jugement_ta':'judgment','appel_caa':'caa','pourvoi_ce':'ce','execution':'execution'
}

def _norm(s):
 return re.sub(r'\s+',' ',str(s or '').strip())

def _upper(s): return _norm(s).upper()

def _has_code(text,code):
 return bool(re.search(rf'(?<![A-Z0-9]){re.escape(code.upper())}(?![A-Z0-9])',_upper(text)))

def _year_tokens(text):
 return sorted(set(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(text or ''))))

def _all_family_ids_for_region(region):
 # One SQLite connection per regional resolution instead of four. National views call this
 # for every region, so this materially reduces cold-load connection churn.
 with db() as con:
  ids={r['family_id'] for r in con.execute("SELECT DISTINCT family_id FROM source_records WHERE learning_region=? AND family_id IS NOT NULL AND ipbox_tracking_scope(device,raw_json)=1",(region,)).fetchall()}
  ids|={r['family_id'] for r in con.execute("SELECT DISTINCT family_id FROM cases WHERE validated=1 AND learning_region=? AND family_id IS NOT NULL",(region,)).fetchall()}
  ids|={r['id'] for r in con.execute("SELECT id FROM case_families WHERE manual_region=?",(region,)).fetchall()}
  overridden={r['id']:r['manual_region'] or '' for r in con.execute("SELECT id,manual_region FROM case_families WHERE COALESCE(manual_region,'')<>''").fetchall()}
 # A manual family-level region is an explicit user correction and overrides inferred/source geography.
 return {x for x in ids if x and (not overridden.get(x) or overridden.get(x)==region)} & active_family_ids()

def _family_pdf(fid):
 x=row('''SELECT COUNT(*) n FROM documents d JOIN cases c ON c.id=d.case_id WHERE c.family_id=? AND c.validated=1''',(fid,))
 return int((x or {}).get('n') or 0)>0

def _family_adverse_pdf(fid):
 x=row('''SELECT COUNT(DISTINCT c.id) n FROM cases c WHERE c.family_id=? AND c.validated=1 AND c.outcome='defavorable'
   AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin')
   AND EXISTS(SELECT 1 FROM motif_observations m WHERE m.case_id=c.id AND m.human_status='confirmed')''',(fid,))
 return int((x or {}).get('n') or 0)>0

def _family_records(fid): return [r for r in rows('SELECT * FROM source_records WHERE family_id=? ORDER BY source_row',(fid,)) if is_ipbox_record(r)]
def _family_cases(fid): return rows('SELECT * FROM cases WHERE family_id=? AND validated=1 ORDER BY doc_date,id',(fid,))
def _family_events(fid):
 excluded={r['id'] for r in rows('SELECT * FROM source_records WHERE family_id=?',(fid,)) if not is_ipbox_record(r)}
 return [e for e in rows("SELECT * FROM case_events WHERE family_id=? ORDER BY CASE WHEN COALESCE(event_date,'')='' THEN 1 ELSE 0 END,event_date,id",(fid,)) if e.get('source_record_id') not in excluded]

def _date_sort_value(v):
 s=_norm(v)
 if not s:return ''
 m=re.search(r'(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})',s)
 if m:return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
 m=re.search(r'(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})',s)
 if m:return f"{int(m.group(3)):04d}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
 y=re.search(r'(?<!\d)(20\d{2})(?!\d)',s)
 return f"{y.group(1)}-00-00" if y else ''

def _snapshot_from_parts(fam,recs,cases,events,has_pdf=False,has_adverse_pdf=False):
 fid=fam.get('id') or ''
 event_types={e.get('event_type') for e in events}
 has_control=any(_norm(c.get('procedure_type')).lower()=='controle_fiscal' for c in cases) or any(x in event_types for x in ('controle_fiscal','proposition_rectification','taxpayer_observations','admin_response')) or any('CONTRÔLE FISCAL' in _upper(r.get('status')) or 'CONTROLE FISCAL' in _upper(r.get('status')) for r in recs)
 has_dic=('demande_information' in event_types) or any(_has_code(r.get('status'),'DIC') or _has_code(r.get('comments'),'DIC') for r in recs)
 has_claim=('reclamation' in event_types or 'rpc_deposee' in event_types or 'rejet_rpc' in event_types or any(_has_code(r.get('status'),'RPC') or _has_code(r.get('comments'),'RPC') or 'RÉCLAM' in _upper(r.get('comments')) or 'RECLAM' in _upper(r.get('comments')) for r in recs) or any(c.get('procedure_type')=='reclamation_contentieuse' for c in cases))
 # A claim/RPC can be a standalone DIC/reclamation path OR the continuation of a tax audit.
 # Do not create a second pseudo-process merely because 'RPC' appears inside a control-fiscal record.
 standalone_claim_event=any((e.get('event_type') in {'reclamation','rpc_deposee','rejet_rpc'}) and _norm(e.get('procedure_path')).lower()!='control' and not ('CONTRÔLE FISCAL' in _upper(e.get('phase')) or 'CONTROLE FISCAL' in _upper(e.get('phase'))) for e in events)
 standalone_claim_row=any(((_has_code((_upper(r.get('status'))+' '+_upper(r.get('comments'))),'RPC') or 'RÉCLAM' in (_upper(r.get('status'))+' '+_upper(r.get('comments'))) or 'RECLAM' in (_upper(r.get('status'))+' '+_upper(r.get('comments')))) and not ('CONTRÔLE FISCAL' in (_upper(r.get('status'))+' '+_upper(r.get('problematic'))) or 'CONTROLE FISCAL' in (_upper(r.get('status'))+' '+_upper(r.get('problematic'))))) for r in recs)
 standalone_claim_case=any(c.get('procedure_type')=='reclamation_contentieuse' for c in cases) and not has_control
 has_standalone_claim=bool(standalone_claim_event or standalone_claim_row or standalone_claim_case)
 has_ta=any(x in event_types for x in ('saisine_ta','saisine_ta_office','requete_introductive','memoire_contentieux','memoire_administration','memoire_contribuable','jugement_ta','appel_caa','pourvoi_ce')) or any(_has_code(r.get('status'),'TA') or _norm(r.get('tribunal')) for r in recs) or any(c.get('outcome')=='contentieux' for c in cases)
 # Attribute litigation to its originating path when the source makes that possible.
 ta_dic=False;ta_control=False
 for r in recs:
  rt=_upper(r.get('status'))+' '+_upper(r.get('comments'))+' '+_upper(r.get('problematic'))+' '+_upper(r.get('tribunal'))
  if not (_has_code(r.get('status'),'TA') or _norm(r.get('tribunal')) or 'TRIBUNAL' in rt or 'CONTENTIEUX' in rt):continue
  rc=('CONTRÔLE FISCAL' in rt or 'CONTROLE FISCAL' in rt or 'RECTIFICATION' in rt)
  rd=(_has_code(rt,'DIC') or _has_code(rt,'RPC') or 'RÉCLAM' in rt or 'RECLAM' in rt)
  if rc and not rd:ta_control=True
  elif rd and not rc:ta_dic=True
 for e in events:
  if e.get('event_type') not in {'saisine_ta','saisine_ta_office','requete_introductive','memoire_contentieux','memoire_administration','memoire_contribuable','jugement_ta','appel_caa','pourvoi_ce'}:continue
  ep=_norm(e.get('procedure_path')).lower()
  if ep=='control':ta_control=True
  elif ep=='dic':ta_dic=True
 # If litigation origin is not explicit, use the only structured base path; otherwise stay conservative.
 if has_ta and not (ta_dic or ta_control):
  if has_control and not (has_dic or has_standalone_claim):ta_control=True
  elif (has_dic or has_standalone_claim) and not has_control:ta_dic=True
  elif not has_control and not has_dic:ta_dic=True
 paths=[]
 if has_dic or has_standalone_claim or ta_dic:paths.append('DIC / réclamation')
 if has_control or ta_control:paths.append('Contrôle fiscal')
 if has_ta:paths.append('Contentieux / TA')
 if not paths:paths=['Non qualifié']
 positive=any(any(t in (_upper(r.get('status'))+' '+_upper(r.get('comments'))) for t in POSITIVE_TOKENS) for r in recs) or any(c.get('outcome') in {'favorable','favorable_partiel'} for c in cases)
 partial=any(any(t in (_upper(r.get('status'))+' '+_upper(r.get('comments'))) for t in PARTIAL_TOKENS) for r in recs) or any(c.get('outcome')=='favorable_partiel' for c in cases)
 negative=any(any(t in (_upper(r.get('status'))+' '+_upper(r.get('comments'))) for t in NEGATIVE_TOKENS) for r in recs) or any(c.get('outcome')=='defavorable' for c in cases)
 ongoing=any(any(t in _upper(r.get('status')) for t in ONGOING_STATUS_TOKENS) for r in recs)
 signals=[]
 for c in cases:
  d=_date_sort_value(c.get('doc_date'));out=_norm(c.get('outcome')).lower();proc=_norm(c.get('procedure_type')).lower();phase=_norm(c.get('phase')).lower()
  if out in {'favorable','favorable_partiel'}:state=('cloture',out,'Acceptation / dégrèvement')
  elif out=='defavorable':state=('cloture','defavorable','Rejet / position défavorable')
  elif out=='contentieux' or phase in {'saisine_ta','ta','requete_introductive'}:state=('en_cours','contentieux','Contentieux / TA')
  elif proc=='controle_fiscal' or phase in {'controle_fiscal','proposition_rectification','proposal','audit_start'}:state=('en_cours','en_cours','Contrôle fiscal')
  elif proc=='reclamation_contentieuse' or phase in {'rpc_deposee','dic_received','instruction'}:state=('en_cours','en_cours','DIC / réclamation en cours')
  else:state=None
  if d and state:signals.append((d,3,state))
 for r in recs:
  d=_date_sort_value(r.get('lastdate') or r.get('deadline'));txt=_upper(r.get('status'))+' '+_upper(r.get('comments'))+' '+_upper(r.get('problematic'))
  # La situation procédurale courante prime sur un résultat historique porté par la même ligne.
  # Ex. « accepté puis contrôle fiscal » = contrôle fiscal en cours ; « rejet RPC (TA) » = contentieux TA.
  if _has_code(txt,'TA') or _norm(r.get('tribunal')) or 'CONTENTIEUX' in txt:state=('en_cours','contentieux','Contentieux TA')
  elif 'CONTRÔLE FISCAL' in txt or 'CONTROLE FISCAL' in txt:state=('en_cours','en_cours','Contrôle fiscal en cours')
  elif any(t in txt for t in NEGATIVE_TOKENS):state=('cloture','defavorable','Refus / redressement')
  elif any(t in txt for t in POSITIVE_TOKENS):state=('cloture','favorable_partiel' if any(t in txt for t in PARTIAL_TOKENS) else 'favorable','Remboursement / admission' if 'REMBOURS' in txt else 'Acceptation / dégrèvement')
  elif any(t in txt for t in ONGOING_STATUS_TOKENS):state=('en_cours','en_cours','DIC / réclamation en cours' if (_has_code(txt,'DIC') or _has_code(txt,'RPC')) else 'Suivi en cours')
  else:state=None
  if d and state:signals.append((d,2,state))
 for e in events:
  d=_date_sort_value(e.get('event_date'));et=_norm(e.get('event_type')).lower();txt=_upper(e.get('summary'))+' '+_upper(e.get('phase'))
  # Un événement juridictionnel est la position courante même si sa phase mentionne aussi le contrôle fiscal.
  if et in {'saisine_ta','saisine_ta_office','requete_introductive','memoire_contentieux','memoire_administration','memoire_contribuable','appel_caa','pourvoi_ce'} or _has_code(txt,'TA') or 'TRIBUNAL' in txt:state=('en_cours','contentieux','Contentieux TA')
  elif et in {'controle_fiscal','proposition_rectification','taxpayer_observations','admin_response','mise_recouvrement'}:state=('en_cours','en_cours','Contrôle fiscal en cours')
  elif any(t in txt for t in NEGATIVE_TOKENS) or et=='rejet_rpc':state=('cloture','defavorable','Refus / redressement')
  elif any(t in txt for t in POSITIVE_TOKENS) or et in {'remboursement','execution'}:state=('cloture','favorable','Remboursement / admission')
  elif et in {'demande_information','rpc_deposee','reclamation'}:state=('en_cours','en_cours','DIC / réclamation en cours')
  else:state=None
  if d and state:signals.append((d,1,state))
 if signals:
  signals.sort(key=lambda x:(x[0],x[1]));lifecycle,outcome,current_stage=signals[-1][2]
 elif has_ta:lifecycle='en_cours';outcome='contentieux';current_stage='Contentieux TA'
 elif has_control and ongoing:lifecycle='en_cours';outcome='en_cours';current_stage='Contrôle fiscal en cours'
 elif (has_dic or has_claim) and ongoing:lifecycle='en_cours';outcome='en_cours';current_stage='DIC / réclamation en cours'
 elif positive and negative:lifecycle='cloture';outcome='mixte';current_stage='Issues successives / mixtes'
 elif positive:lifecycle='cloture';outcome='favorable_partiel' if partial else 'favorable';current_stage='Remboursement / admission' if any('REMBOURS' in (_upper(r.get('status'))+' '+_upper(r.get('comments'))) for r in recs) else 'Acceptation / dégrèvement'
 elif negative:lifecycle='cloture';outcome='defavorable';current_stage='Rejet / position défavorable'
 elif ongoing:lifecycle='en_cours';outcome='en_cours';current_stage='Suivi en cours'
 else:lifecycle='non_qualifie';outcome='non_qualifie';current_stage='À qualifier'
 if fam.get('manual_stage'):current_stage=fam['manual_stage']
 if fam.get('manual_outcome'):
  outcome=fam['manual_outcome'];lifecycle='cloture' if outcome in {'favorable','favorable_partiel','defavorable'} else ('en_cours' if outcome in {'en_cours','contentieux'} else lifecycle)
 if fam.get('manual_procedure'):paths=[fam['manual_procedure']]
 # V8.8 keeps the legacy aggregated `paths` field for backward compatibility, but also
 # exposes exact procedural lanes. DIC and RPC are never fused in this canonical list.
 structured_procs={_norm(r.get('procedure_type')).lower() for r in recs if _norm(r.get('procedure_type'))}
 structured_procs.update(_norm(c.get('procedure_type')).lower() for c in cases if _norm(c.get('procedure_type')))
 process_lanes=[]
 if 'dic' in structured_procs or has_dic: process_lanes.append('DIC')
 if 'reclamation_contentieuse' in structured_procs or has_claim: process_lanes.append('RPC')
 if 'controle_fiscal' in structured_procs or has_control: process_lanes.append('Contrôle fiscal')
 if 'contentieux' in structured_procs or has_ta: process_lanes.append('Contentieux / TA')
 if 'rescrit' in structured_procs: process_lanes.append('Rescrit')
 if not process_lanes: process_lanes=['Non qualifié']
 years=set()
 for r in recs:years.update(_year_tokens(r.get('fiscal_years')))
 for c in cases:years.update(_year_tokens(c.get('fiscal_years')))
 latest=max([_date_sort_value(e.get('event_date')) for e in events]+[_date_sort_value(c.get('doc_date')) for c in cases]+[_date_sort_value(r.get('lastdate')) for r in recs]+[''])
 return {'family_id':fid,'company':fam.get('company_display') or (recs[0].get('company') if recs else fid),'siren':fam.get('siren') or '',
  'years':sorted(years),'paths':paths,'process_lanes':process_lanes,'process_lane_count':len([p for p in process_lanes if p!='Non qualifié']),'lifecycle':lifecycle,'outcome':outcome,'current_stage':current_stage,
  'primary_status':('Contentieux TA' if outcome=='contentieux' or current_stage=='Contentieux TA' else ('Contrôle fiscal en cours' if current_stage.startswith('Contrôle fiscal') else current_stage)),
  'has_dic':bool(has_dic),'has_control':bool(has_control),'has_claim':bool(has_claim),'has_standalone_claim':bool(has_standalone_claim),'has_ta':bool(has_ta),'ta_dic':bool(ta_dic),'ta_control':bool(ta_control),'has_positive_history':bool(positive),'has_negative_history':bool(negative),'has_pdf':bool(has_pdf),'has_adverse_pdf':bool(has_adverse_pdf),'latest_event':latest,'record_count':len(recs),'case_count':len(cases),'events_count':len(events),'user_comments':fam.get('user_comments') or fam.get('notes') or '','manual_region':fam.get('manual_region') or '','manual_sie':fam.get('manual_sie') or '','manual_inspector':fam.get('manual_inspector') or ''}

def bulk_operational_snapshots(fids=None):
 """Build portfolio snapshots in bulk to eliminate SQLite N+1 reads.

 V8.8 uses the journey engine as the single source for process-lane existence; the legacy
 snapshot still computes lifecycle/outcome for backward-compatible KPIs.
 """
 wanted=set(fids or []) if fids is not None else None
 procedure_years={};appeals={}
 exact_types=bulk_family_process_types(wanted, years_by_family=procedure_years, appeal_years=appeals)
 rule_states=bulk_family_business_states(wanted if wanted is not None else None)
 group_map=group_context_map()
 lane_label={'DIC':'DIC','RPC':'RPC','CF':'Contrôle fiscal','CONTENTIEUX':'Contentieux / TA','RESCRIT':'Rescrit'}
 with db() as con:
  fams=[dict(r) for r in con.execute('SELECT * FROM case_families').fetchall()]
  recs=[dict(r) for r in con.execute('SELECT * FROM source_records WHERE family_id IS NOT NULL ORDER BY source_row').fetchall()]
  cases=[dict(r) for r in con.execute('SELECT * FROM cases WHERE validated=1 AND family_id IS NOT NULL ORDER BY doc_date,id').fetchall()]
  events=[dict(r) for r in con.execute("SELECT * FROM case_events WHERE family_id IS NOT NULL ORDER BY CASE WHEN COALESCE(event_date,'')='' THEN 1 ELSE 0 END,event_date,id").fetchall()]
  pdf={r['family_id']:int(r['n']) for r in con.execute("SELECT c.family_id,COUNT(*) n FROM documents d JOIN cases c ON c.id=d.case_id WHERE c.family_id IS NOT NULL AND c.validated=1 GROUP BY c.family_id").fetchall()}
  probative={r['family_id']:int(r['n']) for r in con.execute("SELECT c.family_id,COUNT(DISTINCT c.id) n FROM cases c WHERE c.validated=1 AND c.family_id IS NOT NULL AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin','imported_unreviewed') GROUP BY c.family_id").fetchall()}
  decisive={r['family_id']:int(r['n']) for r in con.execute("SELECT c.family_id,COUNT(DISTINCT c.id) n FROM cases c WHERE c.validated=1 AND c.family_id IS NOT NULL AND COALESCE(c.outcome,'') IN ('favorable','favorable_partiel','defavorable') AND COALESCE(c.source_quality,'') IN ('decision_admin','human_validated_document','human_validated','decision_judiciaire') GROUP BY c.family_id").fetchall()}
  adv={r['family_id']:int(r['n']) for r in con.execute("SELECT c.family_id,COUNT(DISTINCT c.id) n FROM cases c WHERE c.validated=1 AND c.outcome='defavorable' AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin') AND EXISTS(SELECT 1 FROM motif_observations m WHERE m.case_id=c.id AND m.human_status='confirmed') GROUP BY c.family_id").fetchall()}
 tracking=scope_registry(recs)
 recs=tracking['records']
 events=[e for e in events if e.get('source_record_id') not in tracking['excluded_record_ids']]
 rg=defaultdict(list);cg=defaultdict(list);eg=defaultdict(list)
 for r in recs:rg[r['family_id']].append(r)
 for c in cases:cg[c['family_id']].append(c)
 for e in events:eg[e['family_id']].append(e)
 out={}
 for f in fams:
  fid=f['id']
  if fid in tracking['excluded_family_ids']:continue
  if wanted is not None and fid not in wanted:continue
  snap=_snapshot_from_parts(f,rg[fid],cg[fid],eg[fid],pdf.get(fid,0)>0,adv.get(fid,0)>0)
  snap['document_count']=pdf.get(fid,0)
  snap['probative_document_count']=probative.get(fid,0)
  snap['decisive_document_count']=decisive.get(fid,0)
  snap['has_probative_document']=probative.get(fid,0)>0
  snap['has_decisive_document']=decisive.get(fid,0)>0
  types=set(exact_types.get(fid) or [])
  lanes=[lane_label[t] for t in ('DIC','RPC','CF','CONTENTIEUX','RESCRIT') if t in types]
  snap['process_lanes']=lanes or ['Non qualifié']
  snap['process_lane_count']=len(lanes)
  snap['procedure_years']=procedure_years.get(fid,{})
  snap['appeal_years']={lane:sorted(years) for lane,years in appeals.get(fid,{}).items()}
  snap['years']=sorted(set(snap['years']).union(*snap['procedure_years'].values()))
  snap['paths']=snap['process_lanes'].copy()
  snap['has_dic']='DIC' in types
  snap['has_claim']='RPC' in types
  snap['has_standalone_claim']='RPC' in types
  snap['has_control']='CF' in types
  snap['has_ta']='CONTENTIEUX' in types
  snap['has_rescrit']='RESCRIT' in types
  context=tracking['cf_context_by_family'].get(fid,[]) if snap['has_control'] else []
  snap['cf_related_devices']=sorted({device for source in context for device in source['devices']})
  snap['cf_scope_sources']=context
  snap['tracking_device']='IP BOX'
  # V8.9: lifecycle/outcome come from the explicit year-scoped business-rule contract,
  # never from a group member or a single free-text global status.
  rs=rule_states.get(fid) or {}
  if rs:
   snap['lifecycle']=rs.get('lifecycle') or snap.get('lifecycle')
   snap['outcome']=rs.get('outcome') or snap.get('outcome')
   snap['business_rule_stage']=rs.get('current_stage') or ''
   snap['business_rule_version']=RULE_VERSION
   snap['year_states']=rs.get('year_states') or {}
  g=group_map.get(fid)
  if g:
   snap['group_id']=g.get('id') or ''
   snap['group_name']=g.get('name') or ''
   snap['group_entities']=g.get('related_entities') or []
   snap['group_tracked_entities']=g.get('tracked_entities') or []
   snap['group_related_mentions']=g.get('related_mentions') or []
   snap['group_family_count']=len(g.get('tracked_entities') or [])
   snap['group_structure_type']=g.get('structure_type') or 'economic_group'
   snap['group_structure_status']=g.get('structure_status') or 'documented'
   snap['group_parent_label']=g.get('parent_label') or ''
   snap['group_operating_label']=g.get('operating_label') or ''
   snap['group_parent_entity']=g.get('parent_entity') or None
   snap['group_operating_entity']=g.get('operating_entity') or None
   snap['group_notes']=g.get('notes') or ''
  else:
   snap['group_id']='';snap['group_name']='';snap['group_entities']=[];snap['group_tracked_entities']=[];snap['group_related_mentions']=[];snap['group_family_count']=1
   snap['group_structure_type']='';snap['group_structure_status']='';snap['group_parent_label']='';snap['group_operating_label']='';snap['group_parent_entity']=None;snap['group_operating_entity']=None;snap['group_notes']=''
  out[fid]=snap
 return out

def family_operational_snapshot(fid):
 return bulk_operational_snapshots([fid]).get(fid) or {'family_id':fid,'company':fid,'years':[],'paths':['Non qualifié'],'lifecycle':'non_qualifie','outcome':'non_qualifie','current_stage':'À qualifier','has_pdf':False,'has_adverse_pdf':False}

def workflow_progress(fid,snapshot=None):
 snap=snapshot if snapshot is not None else family_operational_snapshot(fid); events=_family_events(fid); recs=_family_records(fid); cases=_family_cases(fid)
 reached_dic=set(); reached_cf=set(); documented_dic=set(); documented_cf=set()
 # ``reached`` describes everything that happened historically. ``latest_*`` is different:
 # it identifies where the live process is today. This distinction prevents an old refund
 # from making a later tax audit look as if it were already at "execution".
 latest_dic=[]; latest_cf=[]
 def dated(raw,*fallback):
  for value in (raw,)+fallback:
   d=_date_sort_value(value)
   if d:return d
  return ''
 def mark(path,code,date='',priority=0):
  if not code:return
  target=reached_cf if path=='control' else reached_dic
  target.add(code)
  if date:
   (latest_cf if path=='control' else latest_dic).append((date,int(priority or 0),code))
 def path_for_event(e,et):
  explicit=_norm(e.get('procedure_path')).lower()
  if explicit in {'control','dic'}:return explicit
  if et in {'controle_fiscal','proposition_rectification','taxpayer_observations','admin_response','recours_hierarchique','interlocuteur','commission','mise_recouvrement'}:return 'control'
  if et in {'demande_information','rpc_deposee','reclamation','rejet_rpc','reponse_pr'}:return 'dic'
  return ''
 def round_from_text(text,path=''):
  u=_upper(text)
  # Jurisdictional steps first: they are later than the administrative objection they contest.
  if 'CONSEIL D’ÉTAT' in u or "CONSEIL D'ETAT" in u or 'CONSEIL D ETAT' in u:return 'ce'
  if 'COUR ADMINISTRATIVE' in u or re.search(r'(?<![A-Z0-9])CAA(?![A-Z0-9])',u):return 'caa'
  if 'JUGEMENT' in u or 'ORDONNANCE' in u:return 'judgment'
  if 'MÉMOIRE' in u or 'MEMOIRE' in u or re.search(r'(?<![A-Z0-9])MED(?![A-Z0-9])',u):return 'memoirs'
  if _has_code(u,'TA') or 'TRIBUNAL' in u or 'RII' in u:return 'ta'
  if path=='control':
   if 'MISE EN RECOUVREMENT' in u:return 'collection'
   if 'DÉCISION SUR RÉCLAMATION' in u or 'DECISION SUR RECLAMATION' in u:return 'claim_decision'
   if ('RÉCLAM' in u or 'RECLAM' in u) and ('CONTENTIEU' in u or 'APRÈS CONTRÔLE' in u or 'APRES CONTROLE' in u):return 'claim'
   if re.search(r'(?<![A-Z0-9])ROC(?![A-Z0-9])',u) or 'RÉPONSE AUX OBSERVATIONS' in u or 'REPONSE AUX OBSERVATIONS' in u:return 'admin_response'
   if re.search(r'(?<![A-Z0-9])OC(?![A-Z0-9])',u) or 'OBSERVATIONS DU CONTRIBUABLE' in u:return 'taxpayer_observations'
   if re.search(r'(?<![A-Z0-9])RH[12]?(?![A-Z0-9])',u) or 'RECOURS HIÉRARCHIQUE' in u or 'RECOURS HIERARCHIQUE' in u or 'INTERLOCUTEUR' in u or 'COMMISSION' in u:return 'precollection_recourse'
   if 'PROPOSITION DE RECTIFICATION' in u or re.search(r'(?<![A-Z0-9])PR(?![A-Z0-9])',u):return 'proposal'
   if 'CONTRÔLE FISCAL' in u or 'CONTROLE FISCAL' in u or 'VÉRIF' in u or 'VERIF' in u:return 'audit_start'
  else:
   if 'RÉPONSE AU PR' in u or 'REPONSE AU PR' in u:return 'proposed_rejection_response'
   if 'PROPOSITION DE REJET' in u or 'PROJET DE REJET' in u:return 'proposed_rejection'
   if 'REJET RPC' in u or 'DÉCISION' in u or 'DECISION' in u:return 'decision'
   if _has_code(u,'RPC') or 'RÉCLAM' in u or 'RECLAM' in u:return 'administrative_recourse'
   if 'RÉPONSE DIC' in u or 'REPONSE DIC' in u:return 'dic_response'
   if _has_code(u,'DIC'):return 'dic_received'
  return ''

 doc_events=rows("SELECT e.event_type,e.phase,e.procedure_path FROM case_events e JOIN event_documents ed ON ed.event_id=e.id WHERE e.family_id=? GROUP BY e.id",(fid,))
 for de in doc_events:
  rr=EVENT_TO_ROUND.get(de.get('event_type') or '') or (de.get('phase') or '')
  pp=_norm(de.get('procedure_path')).lower()
  if pp=='control':documented_cf.add(rr)
  elif pp=='dic':documented_dic.add(rr)
  elif (de.get('event_type') or '') in {'controle_fiscal','proposition_rectification','taxpayer_observations','admin_response','recours_hierarchique','interlocuteur','commission','mise_recouvrement'}:documented_cf.add(rr)
  else:documented_dic.add(rr)

 for e in events:
  et=e.get('event_type') or ''; rr=EVENT_TO_ROUND.get(et); pp=path_for_event(e,et)
  edate=dated(e.get('event_date'),e.get('summary'),e.get('phase'))
  if rr:
   if pp:mark(pp,rr,edate,4)
   elif et in {'jugement_ta','appel_caa','pourvoi_ce','execution','saisine_ta','saisine_ta_office','requete_introductive','memoire_contentieux','memoire_administration','memoire_contribuable'}:
    if snap.get('ta_dic') or snap['has_dic'] or snap.get('has_standalone_claim'):mark('dic',rr,edate,4)
    if snap.get('ta_control') or snap['has_control']:mark('control',rr,edate,4)
   else:mark('dic',rr,edate,4)
  text=_upper(e.get('summary'))+' '+_upper(e.get('phase'))
  tr=round_from_text(text,pp or ('control' if snap.get('ta_control') else 'dic'))
  if tr:
   if pp:mark(pp,tr,edate,5)
   elif snap.get('ta_control') and not snap.get('ta_dic'):mark('control',tr,edate,5)
   elif snap.get('ta_dic') and not snap.get('ta_control'):mark('dic',tr,edate,5)

 for c in cases:
  cdate=dated(c.get('doc_date')); proc=_norm(c.get('procedure_type')).lower(); phase=_norm(c.get('phase')).lower(); out=_norm(c.get('outcome')).lower()
  path='control' if proc=='controle_fiscal' or phase in {'controle_fiscal','proposition_rectification','proposal','audit_start'} else 'dic'
  code=round_from_text(' '.join([_norm(c.get('phase')),_norm(c.get('document_type'))]),path)
  if not code:
   if phase=='proposition_rectification':code='proposal'
   elif phase=='rejet_rpc':code='decision'
   elif phase=='rpc_deposee':code='instruction'
   elif phase in {'saisine_ta','ta','requete_introductive'}:code='ta'
   elif out in {'favorable','favorable_partiel'}:code='execution'
  if code:mark(path,code,cdate,3)

 for r in recs:
  text=' '.join([_upper(r.get('status')),_upper(r.get('comments')),_upper(r.get('problematic')),_upper(r.get('tribunal'))])
  rdate=dated(r.get('lastdate'),r.get('comments'),r.get('status'))
  is_control=('CONTRÔLE FISCAL' in text or 'CONTROLE FISCAL' in text or 'RECTIFICATION' in text)
  is_ta=(_has_code(text,'TA') or _norm(r.get('tribunal')) or 'CONTENTIEUX' in text)
  path='control' if (is_control or (is_ta and snap.get('ta_control') and not snap.get('ta_dic'))) else 'dic'
  rr=round_from_text(text,path)
  if rr:mark(path,rr,rdate,2)
  if any(t in text for t in POSITIVE_TOKENS):
   if is_control:mark('control','execution',rdate,1)
   elif snap.get('has_dic') or snap.get('has_standalone_claim'):mark('dic','execution',rdate,1)
  if path=='dic' and any(t in text for t in NEGATIVE_TOKENS):mark('dic','decision',rdate,1)

 if snap['has_ta']:
  if snap.get('ta_dic'):reached_dic.add('ta')
  if snap.get('ta_control'):reached_cf.add('ta')
 if snap.get('ta_dic') and (snap['has_dic'] or snap.get('has_standalone_claim')):
  reached_dic.add('decision');reached_dic.add('administrative_recourse')

 def latest_code(candidates):
  return max(candidates,key=lambda x:(x[0],x[1]))[2] if candidates else ''
 live_dic=latest_code(latest_dic); live_cf=latest_code(latest_cf)
 def pack(kind,reached,documented,live_code=''):
  rounds=[]; index={}
  for i,(code,label,desc) in enumerate(WORKFLOWS[kind]['rounds']):
   index[code]=i; rounds.append({'code':code,'label':label,'description':desc,'reached':code in reached,'documented':code in documented})
  active=(snap['has_control'] or snap.get('ta_control')) if kind=='control' else (snap['has_dic'] or snap.get('has_standalone_claim') or snap.get('ta_dic'))
  ci=index.get(live_code,-1)
  if ci<0 and active:
   hist=[index[c] for c in reached if c in index]
   ci=max(hist) if hist else -1
  current=rounds[ci] if ci>=0 else None
  nxt=rounds[ci+1] if ci>=0 and ci+1<len(rounds) else (rounds[0] if active and rounds else None)
  return {'key':kind,'label':WORKFLOWS[kind]['label'],'active':bool(active),'rounds':rounds,'current':current,'next':nxt,'progress':round(100*(ci+1)/len(rounds)) if ci>=0 else 0,'historical_max':max([index[c] for c in reached if c in index],default=-1)}
 return {'snapshot':snap,'paths':[pack('dic',reached_dic,documented_dic,live_dic),pack('control',reached_cf,documented_cf,live_cf)],'events':events}

def _unit_family_map(region):
 unit_fams=defaultdict(set); unit_type={}; unit_sources=defaultdict(set); meta=defaultdict(lambda:{'cities':Counter(),'postcodes':Counter(),'addresses':Counter()})
 def add(raw,fid,typ,source,city='',postcode='',address=''):
  raw=_norm(raw)
  if not raw or not fid:return
  name=raw if typ!='SIE / service local' else normalize_unit(raw)
  unit_fams[name].add(fid);unit_type[name]=typ;unit_sources[name].add(source)
  if city:meta[name]['cities'][_norm(city)]+=1
  if postcode:meta[name]['postcodes'][_norm(postcode)]+=1
  if address:meta[name]['addresses'][_norm(address)]+=1
 # Tracker and PDF geography are read through one connection. PDF wins for identity/location quality.
 with db() as con:
  tracker_rows=[dict(r) for r in con.execute("SELECT family_id,administration,service_city,service_postcode,service_address,geo_status FROM source_records WHERE learning_region=? AND family_id IS NOT NULL",(region,)).fetchall()]
  case_rows=[dict(r) for r in con.execute("SELECT family_id,sie,service,service_city,service_postcode,service_address FROM cases WHERE validated=1 AND learning_region=? AND family_id IS NOT NULL",(region,)).fetchall()]
 for r in tracker_rows:
  raw=_norm(r.get('administration'))
  if not raw:continue
  typ='Direction / contrôle' if _is_regional_direction(raw) else 'SIE / service local'
  add(raw,r['family_id'],typ,'suivi',r.get('service_city'),r.get('service_postcode'),r.get('service_address'))
 for c in case_rows:
  sie=_norm(c.get('sie'))
  if sie and 'NON INDIQUÉ' not in _upper(sie) and 'NON INDIQUE' not in _upper(sie) and 'CONTROLE DIRCOFI' not in _upper(sie):
   add(sie,c['family_id'],'SIE / service local','pdf',c.get('service_city'),c.get('service_postcode'),c.get('service_address'))
  elif _norm(c.get('service')):
   add(c['service'],c['family_id'],'Direction / contrôle','pdf',c.get('service_city'),c.get('service_postcode'),c.get('service_address'))
 return unit_fams,unit_type,unit_sources,meta

def _counter_first(c):
 return c.most_common(1)[0][0] if c else ''

def region_operational(region, _all_snaps=None):
 fids=_all_family_ids_for_region(region); snaps={fid:_all_snaps[fid] for fid in fids if _all_snaps and fid in _all_snaps} if _all_snaps is not None else bulk_operational_snapshots(fids)
 counts=Counter(s['lifecycle'] for s in snaps.values()); outcomes=Counter(s['outcome'] for s in snaps.values()); stages=Counter(s['current_stage'] for s in snaps.values()); paths=Counter()
 for s in snaps.values():
  for p in (s.get('process_lanes') or s.get('paths') or []):paths[p]+=1
 pdf=sum(s['has_pdf'] for s in snaps.values()); adverse=sum(s['has_adverse_pdf'] for s in snaps.values())
 unit_fams,unit_type,unit_sources,unit_meta=_unit_family_map(region)
 # A user correction at family level wins over the inferred SIE. Remove the family
 # from any inferred local unit and attach it to the corrected one, without altering
 # the underlying source rows.
 with db() as con:
  manual_rows=[dict(r) for r in con.execute("SELECT id,manual_sie FROM case_families WHERE COALESCE(manual_sie,'')<>''").fetchall()]
  regional_pdf_outcomes=[dict(r) for r in con.execute("SELECT outcome,source_quality FROM cases WHERE validated=1 AND learning_region=?",(region,)).fetchall()]
 for mf in manual_rows:
  fid=mf.get('id')
  if fid not in snaps: continue
  for nm in list(unit_fams): unit_fams[nm].discard(fid)
  corrected=normalize_unit(mf.get('manual_sie'))
  if corrected:
   unit_fams[corrected].add(fid); unit_type[corrected]='SIE / service local'; unit_sources[corrected].add('correction utilisateur')
 units=[]
 for name,ufs in unit_fams.items():
  valid_ufs={f for f in ufs if f in snaps}
  if not valid_ufs: continue
  us=[snaps[f] for f in valid_ufs]; uc=Counter(x['lifecycle'] for x in us); uo=Counter(x['outcome'] for x in us); ust=Counter(x['current_stage'] for x in us)
  # Locality hints only when the locality is explicitly part of the SIE label.
  # This avoids showing the city of a regional direction as if it were the SIE itself.
  city=_counter_first(unit_meta[name]['cities']); postcode=_counter_first(unit_meta[name]['postcodes']); address=_counter_first(unit_meta[name]['addresses'])
  nk=_ascii_key(name)
  hints=[('ARCACHON','Arcachon','33120'),('VANDOEUVRE','Vandœuvre-lès-Nancy','54500'),('NANTES','Nantes','44000'),('ANGOULEME','Angoulême','16000'),('SOYAUX','Soyaux','16800'),('DAX','Dax','40100'),('MONT DE MARSAN','Mont-de-Marsan','40000'),('NEUILLY','Neuilly-sur-Seine','92200'),('SAINT DENIS','Saint-Denis','93200'),('VERSAILLES','Versailles','78000'),('CLICHY','Clichy','92110'),('MASSY','Massy','91300'),('LILLE','Lille','59000'),('BEAUVAIS','Beauvais','60000'),('LORIENT','Lorient','56100'),('CHAMBERY','Chambéry','73000'),('ANNECY','Annecy','74000'),('VALENCE','Valence','26000'),('BORDEAUX','Bordeaux','33000'),('TOULOUSE','Toulouse','31000'),('MARSEILLE','Marseille','13000'),('RENNES','Rennes','35000'),('DIJON','Dijon','21000'),('CAEN','Caen','14000')]
  for token,hcity,hpc in hints:
   if token in nk: city,postcode=hcity,hpc; address=''; break
  units.append({'name':name,'type':unit_type[name],'families':len(valid_ufs),'in_progress':uc['en_cours'],'closed':uc['cloture'],'unqualified':uc['non_qualifie'],
   'accepted':uo['favorable']+uo['favorable_partiel'],'rejected':uo['defavorable'],'contentious':uo['contentieux'],'pdf_families':sum(x['has_pdf'] for x in us),
   'stages':[{'label':k,'count':v} for k,v in ust.most_common(6)],'sources':sorted(unit_sources[name]),'family_ids':sorted(valid_ufs),
   'city':city,'postcode':postcode,'address':address})
 units.sort(key=lambda x:(x['type']!='SIE / service local',-x['families'],x['name']))
 local_units=sum(1 for u in units if u['type']=='SIE / service local')
 closed_positive=outcomes['favorable']+outcomes['favorable_partiel']; closed_negative=outcomes['defavorable']; closed_known=closed_positive+closed_negative
 # Regional knowledge maturity: only documentary depth can make the score high.
 # Tracker breadth is useful for portfolio coverage, but never substitutes for PDF evidence.
 coverage=(pdf/max(1,len(fids)))
 pdf_units=sum(1 for u in units if u['type']=='SIE / service local' and 'pdf' in u['sources'])
 pdf_outcomes=Counter()
 for cse in regional_pdf_outcomes:
  if cse.get('source_quality') not in {'taxpayer_submission','procedure_admin'}:
   pdf_outcomes[cse.get('outcome') or 'non_qualifie']+=1
 comp_independent=35*min(1.0,pdf/6.0)
 comp_coverage=25*min(1.0,coverage/0.40)
 comp_pdf_sie=20*min(1.0,pdf_units/4.0)
 has_neg=pdf_outcomes['defavorable']>0
 has_pos=pdf_outcomes['favorable']+pdf_outcomes['favorable_partiel']>0
 comp_outcomes=20 if has_neg and has_pos else (8 if has_neg or has_pos else 0)
 raw_knowledge=comp_independent+comp_coverage+comp_pdf_sie+comp_outcomes
 # Strict ceilings make small documentary samples impossible to over-read.
 if pdf==0: cap=0
 elif pdf==1: cap=24
 elif pdf==2: cap=39
 elif pdf<5: cap=59
 elif pdf<8: cap=79
 else: cap=100
 knowledge_score=int(round(min(raw_knowledge,cap)))
 if pdf==0:klabel='Aucune base documentaire régionale'
 elif knowledge_score>=75:klabel='Corpus régional robuste'
 elif knowledge_score>=55:klabel='Corpus régional structuré'
 elif knowledge_score>=30:klabel='Corpus régional partiel'
 else:klabel='Corpus régional émergent'
 # Collection priority is deliberately separate from risk/vigilance.
 tracker_only=sum(not s['has_pdf'] for s in snaps.values())
 active_tracker_only=sum((not s['has_pdf']) and s['lifecycle']=='en_cours' for s in snaps.values())
 accepted_tracker_only=sum((not s['has_pdf']) and s['outcome'] in {'favorable','favorable_partiel'} for s in snaps.values())
 gap_ratio=tracker_only/max(1,len(fids))
 comp_gap=45*gap_ratio
 comp_active=35*min(1.0,active_tracker_only/8.0)
 comp_success=20*min(1.0,accepted_tracker_only/5.0)
 collection_score=int(round(min(100,comp_gap+comp_active+comp_success)))
 if collection_score>=70:collection_label='Collecte documentaire prioritaire'
 elif collection_score>=45:collection_label='Collecte documentaire utile'
 elif collection_score>=20:collection_label='Compléments ciblés'
 else:collection_label='Couverture satisfaisante'
 signals=rows("SELECT * FROM learning_signals WHERE scope_type='region' AND scope_value=?",(region,))
 for s in signals:s['vigilance']=regional_vigilance(s)
 signals.sort(key=lambda x:(x['vigilance']['score'],x.get('support_families',0)),reverse=True)
 overall=regional_overall_index(signals,adverse)
 return {
  'region':region,'families':len(fids),'in_progress':counts['en_cours'],'closed':counts['cloture'],'unqualified':counts['non_qualifie'],
  'accepted':closed_positive,'rejected':closed_negative,'contentious':outcomes['contentieux'],'pdf_families':pdf,'tracker_only_families':tracker_only,
  'adverse_pdf_families':adverse,'sie_count':local_units,'direction_count':sum(1 for u in units if u['type']!='SIE / service local'),
  'stage_distribution':[{'label':k,'count':v} for k,v in stages.most_common()], 'procedure_distribution':[{'label':k,'count':v} for k,v in paths.most_common()],
  'units':units,'families_list':sorted(snaps.values(),key=lambda x:(x['lifecycle']!='en_cours',x['company'])),
  'knowledge_score':{'score':knowledge_score,'label':klabel,'pdf_cap':cap,'components':{'familles_pdf_independantes':round(comp_independent,1),'couverture_pdf':round(comp_coverage,1),'diversite_sie_pdf':round(comp_pdf_sie,1),'diversite_issues_pdf':round(comp_outcomes,1)},
    'explanation':'Maturité du corpus régional uniquement. Le score ne peut devenir élevé qu’avec plusieurs familles PDF indépendantes ; les lignes de suivi ne donnent aucun point. Un plafond strict s’applique tant que le nombre de familles PDF est faible.'},
  'collection_priority':{'score':collection_score,'label':collection_label,'components':{'ecart_pdf':round(comp_gap,1),'dossiers_actifs_sans_pdf':round(comp_active,1),'acceptations_sans_decision_pdf':round(comp_success,1)},'active_tracker_only':active_tracker_only,'accepted_tracker_only':accepted_tracker_only,
    'explanation':'Priorité de collecte des pièces manquantes. Cet indice ne mesure ni le risque fiscal ni la sévérité du service.'},
  'vigilance_index':overall,'top_themes':signals[:5],
  'favorable_rate':round(100*closed_positive/closed_known,1) if closed_known else None,'closed_known':closed_known
 }

def national_operational():
 all_ids={r['id'] for r in rows('SELECT id FROM case_families')}
 snaps=bulk_operational_snapshots(all_ids)
 regs=[]
 for region in REGIONS:
  x=region_operational(region,snaps)
  if x['families']:regs.append(x)
 mapped_ids=set()
 for r in regs:mapped_ids.update(x['family_id'] for x in r['families_list'])
 c=Counter(x['lifecycle'] for x in snaps.values());o=Counter(x['outcome'] for x in snaps.values())
 accepted=o['favorable']+o['favorable_partiel']; rejected=o['defavorable']
 return {'regions':regs,'kpis':{'families':len(snaps),'mapped_families':len(mapped_ids),'unmapped_families':max(0,len(snaps)-len(mapped_ids)),'in_progress':c['en_cours'],'closed':c['cloture'],'unqualified':c['non_qualifie'],'accepted':accepted,'rejected':rejected,'contentious':o['contentieux'],
   'pdf_families':sum(x['has_pdf'] for x in snaps.values()),'tracker_only_families':sum(not x['has_pdf'] for x in snaps.values())},
   'stage_distribution':[{'label':k,'count':v} for k,v in Counter(x['current_stage'] for x in snaps.values()).most_common()],
   'method_note':'Une famille = un dossier consolidé, même si plusieurs exercices et plusieurs lignes Excel existent. Le pilotage peut s’appuyer sur le suivi ; les motifs et apprentissages de fond ne sont renforcés que par des pièces PDF validées.'}

def acceptance_insights(region=''):
 fids=_all_family_ids_for_region(region) if region else {r['id'] for r in rows('SELECT id FROM case_families')}
 snaps=bulk_operational_snapshots(fids);accepted=[x for x in snaps.values() if x['outcome'] in {'favorable','favorable_partiel'}]
 paths=Counter();years=Counter();pdf=0;amounts=[];units=defaultdict(set);regions=defaultdict(set);problems=defaultdict(set);rounds=Counter()
 rec_by=defaultdict(list)
 for r in rows('SELECT * FROM source_records WHERE family_id IS NOT NULL ORDER BY source_row'):
  if r['family_id'] in fids:rec_by[r['family_id']].append(r)
 case_by=defaultdict(list)
 for c in rows('SELECT * FROM cases WHERE validated=1 AND family_id IS NOT NULL ORDER BY doc_date,id'):
  if c['family_id'] in fids:case_by[c['family_id']].append(c)
 for ss in accepted:
  fid=ss['family_id'];pdf+=int(ss['has_pdf']);rounds[ss.get('current_stage') or 'À qualifier']+=1
  for pth in (ss.get('process_lanes') or ss.get('paths') or []):paths[pth]+=1
  for y in ss['years']:years[y]+=1
  for r in rec_by[fid]:
   if r.get('learning_region'):regions[r['learning_region']].add(fid)
   if r.get('administration') and not _is_regional_direction(r.get('administration')):units[normalize_unit(r['administration'])].add(fid)
   if r.get('problematic'):problems[_norm(r['problematic'])].add(fid)
   try:
    if r.get('amount'):amounts.append(float(str(r['amount']).replace(' ','').replace(',','.')))
   except Exception:pass
 technical_pdf=sum(1 for ss in accepted if ss['has_pdf'] and any((c.get('outcome') in {'favorable','favorable_partiel'} and c.get('source_quality') not in {'taxpayer_submission','procedure_admin'}) for c in case_by[ss['family_id']]))
 chars={'procedures':[{'label':k,'count':v} for k,v in paths.most_common()],'years':[{'label':k,'count':v} for k,v in years.most_common()],'units':[{'label':k,'count':len(v)} for k,v in sorted(units.items(),key=lambda kv:len(kv[1]),reverse=True)[:12]],'regions':[{'label':k,'count':len(v)} for k,v in sorted(regions.items(),key=lambda kv:len(kv[1]),reverse=True)],'last_rounds':[{'label':k,'count':v} for k,v in rounds.most_common(8)],'tracker_problematic_labels':[{'label':k,'count':len(v)} for k,v in sorted(problems.items(),key=lambda kv:len(kv[1]),reverse=True)[:10]],'amount_total':round(sum(amounts),2) if amounts else None,'amount_records':len(amounts)}
 return {'region':region,'count':len(accepted),'with_pdf':pdf,'tracker_only':len(accepted)-pdf,'technical_favorable_pdf':technical_pdf,'families':accepted,'characteristics':chars,'warning':('Les acceptations sont bien comptées pour le pilotage lorsqu’elles sont indiquées dans le suivi. En revanche, aucune caractéristique technique n’est présentée comme cause de succès sans décision/PDF favorable. '+f'{technical_pdf} acceptation(s) disposent actuellement d’une pièce favorable exploitable pour un apprentissage technique.')}

def _resolved_scope_from_parts(fam,recs,cases):
 """Single source of truth for Region / SIE / Inspecteur resolution.

 The portfolio, filters and dossier workspace must consume this exact resolver. Raw source
 values are never rewritten; only the analytical label is canonicalised. Validated documents
 receive a higher weight than tracker rows, while explicit user corrections always win.
 """
 regions=Counter(); sies=Counter(); inspectors=Counter(); sie_evidence=[]
 for r in recs or []:
  if r.get('learning_region'): regions[str(r['learning_region']).strip()]+=1
  adm=r.get('administration') or ''
  if adm and not _is_regional_direction(adm):
   n=normalize_unit(adm)
   if n:
    w=2 if str(r.get('source_quality') or '') in {'tracker_operational','tracker_curated'} else 1
    sies[n]+=w; sie_evidence.append({'value':n,'raw':adm,'source':'tracker','weight':w})
 for c in cases or []:
  if c.get('learning_region'): regions[str(c['learning_region']).strip()]+=3
  raw=c.get('sie') or ''
  if raw and 'NON INDIQU' not in _upper(raw):
   n=normalize_unit(raw)
   if n:
    sies[n]+=4; sie_evidence.append({'value':n,'raw':raw,'source':'document_validé','weight':4})
  if c.get('inspector'): inspectors[_norm(c.get('inspector'))]+=4
 # Un libellé départemental (« SIE YVELINES ») ne contredit pas un SIE précis (« VERSAILLES ») : on garde le plus précis ;
 # le libellé départemental reste dans sie_evidence comme preuve, il n'est plus compté comme un concurrent.
 if len(sies)>1 and any(not is_departement_label(k) for k in sies):
  for k in [k for k in sies if is_departement_label(k)]: sies.pop(k)
 manual_region=_norm(fam.get('manual_region'))
 manual_sie=_norm(fam.get('manual_sie'))
 manual_inspector=_norm(fam.get('manual_inspector'))
 region=manual_region or (regions.most_common(1)[0][0] if regions else '')
 sie=normalize_unit(manual_sie) if manual_sie else (sies.most_common(1)[0][0] if sies else '')
 inspector=manual_inspector or (inspectors.most_common(1)[0][0] if inspectors else '')
 alternatives=[{'value':k,'weight':v} for k,v in sies.most_common() if k!=sie]
 if manual_sie: sie_basis='correction_humaine'
 elif any(x['value']==sie and x['source']=='document_validé' for x in sie_evidence): sie_basis='document_validé'
 elif sie: sie_basis='tracker_canonique'
 else: sie_basis='non_qualifie'
 sie_values=[]
 for value in [sie,*[x['value'] for x in alternatives]]:
  if value and value not in sie_values:sie_values.append(value)
 return {'region':region,'sie':sie,'inspector':inspector,'sie_basis':sie_basis,'sie_alternatives':alternatives,'sie_values':sie_values,'sie_evidence':sie_evidence}


def _qualification_profile(snap):
    """Évalue la capacité réelle d'un dossier à être revu par un consultant.

    Le score reste utile pour comparer la complétude, mais le niveau affiché repose
    d'abord sur des règles de passage obligatoires. Un dossier sans pièce probante ne
    peut donc plus être présenté comme "fiable" uniquement parce que ses champs
    administratifs sont bien renseignés.
    """
    years=[str(y) for y in (snap.get('years') or []) if str(y).strip()]
    processes=[p for p in (snap.get('process_lanes') or snap.get('paths') or []) if p and p!='Non qualifié']
    outcome=snap.get('outcome') or 'non_qualifie'
    blockers=[]; enrich=[]; contradictions=[]; facts=[]; next_actions=[]
    dims={'administrative':100,'procedure':100,'financial':100,'evidence':100}

    def fact(label,value,status='known',basis=''):
        facts.append({'label':label,'value':value or 'À préciser','status':status,'basis':basis})
    def action(label,tab,priority,kind='complete'):
        next_actions.append({'label':label,'tab':tab,'priority':priority,'kind':kind})

    # --- Périmètre et exercices -------------------------------------------------
    if years:
        fact('Exercice(s)',' · '.join(years),'known','suivi/documentation')
    else:
        blockers.append('Exercice à identifier'); dims['procedure']-=30
        fact('Exercice(s)','À identifier','missing')
        action('Identifier les exercices','case',1,'qualify')

    region=snap.get('region') or ''
    if region:
        fact('Région',region,'known','périmètre administratif')
    else:
        blockers.append('Région à identifier'); dims['administrative']-=30
        fact('Région','À identifier','missing')
        action('Identifier la région','overview',1,'qualify')

    sie=snap.get('sie') or ''
    if sie:
        fact('SIE / service',sie,'known',snap.get('sie_basis') or '')
    else:
        blockers.append('SIE / service à identifier'); dims['administrative']-=35
        fact('SIE / service','À identifier','missing')
        action('Identifier le SIE','overview',1,'qualify')

    inspector=snap.get('inspector') or ''
    if inspector:
        fact('Inspecteur / contrôleur',inspector,'known','documentation/correction')
    elif snap.get('has_control') or snap.get('has_ta'):
        enrich.append('Inspecteur / contrôleur à identifier'); dims['administrative']-=15
        fact('Inspecteur / contrôleur','À identifier','to_enrich')
        action('Renseigner l’inspecteur','overview',2,'enrich')

    alternatives=snap.get('sie_alternatives') or []
    if alternatives:
        basis=snap.get('sie_basis') or ''
        strongest_alt=max((int(x.get('weight') or 0) for x in alternatives),default=0)
        if basis=='tracker_canonique' and strongest_alt>=3:
            contradictions.append('Plusieurs SIE concurrents dans les sources'); dims['administrative']-=20
            fact('Cohérence SIE',f"{1+len(alternatives)} valeurs à rapprocher",'conflict','sources divergentes')
            action('Arbitrer les SIE','overview',0,'arbitrate')
        else:
            enrich.append('Historique SIE à vérifier'); dims['administrative']-=8
            fact('Historique SIE',f"{len(alternatives)} autre(s) valeur(s) conservée(s)",'to_enrich','historique / source secondaire')
            action('Vérifier l’historique SIE','overview',3,'enrich')

    # --- Parcours ---------------------------------------------------------------
    if processes:
        fact('Parcours',' + '.join(processes),'known','processus structurés')
    else:
        blockers.append('Voie procédurale à qualifier'); dims['procedure']-=45
        fact('Parcours','À qualifier','missing')
        action('Qualifier le parcours','case',1,'qualify')

    if outcome=='non_qualifie':
        blockers.append('Issue procédurale à qualifier'); dims['procedure']-=25
        fact('Issue','À qualifier','missing')
        action('Qualifier l’issue','case',1,'qualify')
    else:
        fact('Issue',str(outcome).replace('_',' '),'known','lecture procédurale')

    # --- Preuves ---------------------------------------------------------------
    final_outcome=outcome in {'defavorable','favorable','favorable_partiel'}
    evidence_required=bool(
        snap.get('has_ta') or snap.get('has_control') or snap.get('has_negative_history')
        or outcome in {'contentieux','defavorable','favorable','favorable_partiel'}
    )
    if snap.get('has_pdf'):
        if snap.get('has_probative_document'):
            fact('Documentation',f"{snap.get('probative_document_count') or 0} pièce(s) probante(s)",'known','documents validés')
        else:
            dims['evidence']-=45
            blockers.append('Pièce probante à qualifier')
            fact('Documentation','Pièce(s) présente(s), mais aucune preuve probante qualifiée','conflict','source non décisive / non validée')
            action('Qualifier les pièces','documents',1,'document')
        if final_outcome and not snap.get('has_decisive_document'):
            dims['evidence']-=35
            blockers.append('Décision finale à documenter')
            fact('Décision probante','Absente ou non qualifiée','missing','issue finale non soutenue par un acte décisif')
            action('Rattacher la décision finale','documents',0,'document')
        if evidence_required and snap.get('has_negative_history') and not snap.get('has_adverse_pdf'):
            enrich.append('Pièce adverse à confirmer'); dims['evidence']-=20
            fact('Preuve adverse','À confirmer','to_enrich')
            action('Rattacher la pièce adverse','documents',1,'document')
    else:
        dims['evidence']-=75 if evidence_required else 45
        enrich.append('Documentation probante à rattacher' if evidence_required else 'Documentation à rattacher')
        fact('Documentation','Aucune pièce rattachée','missing')
        action('Ajouter les documents','documents',1 if evidence_required else 3,'document')

    # --- Finance ---------------------------------------------------------------
    tracked=float(snap.get('finance_tracked') or 0)
    if tracked>0:
        fact('Enjeu IS',str(round(tracked,2)),'known','finance annuelle')
    else:
        # L'absence de montant n'est pas toujours bloquante, mais devient importante
        # dès qu'une issue fiscale est déjà matérialisée.
        dims['financial']-=50 if outcome in {'contentieux','defavorable','favorable','favorable_partiel'} else 30
        enrich.append('Enjeu IS à compléter')
        fact('Enjeu IS','À compléter','to_enrich')
        action('Compléter la finance','case',2,'finance')

    if snap.get('group_structure_type')=='parent_operating' and snap.get('group_structure_status')!='confirmed':
        enrich.append('Rôles mère / exploitation à confirmer'); dims['administrative']-=10
        fact('Rôles des entités','À confirmer','to_enrich','relation source')
        action('Confirmer les rôles des entités','overview',2,'enrich')

    for k in dims:
        dims[k]=max(0,min(100,int(dims[k])))
    score=round(.20*dims['administrative']+.30*dims['procedure']+.20*dims['financial']+.30*dims['evidence'])

    # Le niveau est gouverné par des seuils métier, pas par le score seul.
    critical_process=any(x in blockers for x in ['Exercice à identifier','Voie procédurale à qualifier','Issue procédurale à qualifier'])
    if contradictions:
        level='À arbitrer'
    elif critical_process:
        level='Bloquant'
    elif blockers:
        level='À qualifier'
    elif evidence_required and (not snap.get('has_pdf') or not snap.get('has_probative_document')):
        level='À documenter'
    elif final_outcome and not snap.get('has_decisive_document'):
        level='À documenter'
    elif enrich:
        level='À consolider'
    elif snap.get('has_probative_document') and (not final_outcome or snap.get('has_decisive_document')) and score>=80:
        level='Documenté'
    else:
        level='Exploitable'

    seen=set(); ordered=[]
    for a in sorted(next_actions,key=lambda x:(x.get('priority',9),x.get('label',''))):
        key=(a.get('label'),a.get('tab'))
        if key in seen: continue
        seen.add(key); ordered.append(a)

    return {
        'score':score,'level':level,'dimensions':dims,
        'blockers':blockers,'enrichments':enrich,'contradictions':contradictions,
        'facts':facts,'next_actions':ordered[:6],
        'needs_qualification':bool(blockers or contradictions),
        'needs_enrichment':bool(enrich),
        'reason_count':len(blockers)+len(contradictions),
        'evidence_required':evidence_required,
        'evidence_status':('décision documentée' if final_outcome and snap.get('has_decisive_document') else ('preuve disponible' if snap.get('has_probative_document') else ('requis' if evidence_required else 'à enrichir'))),
        'decisive_document_required':bool(final_outcome),
        'has_decisive_document':bool(snap.get('has_decisive_document')),
        'readiness':level,
        'confidence_band':'élevée' if level=='Documenté' else ('moyenne' if score>=60 and not contradictions else 'faible'),
    }


def _priority_profile(snap):
    """Priorise le prochain travail utile sans transformer tout manque documentaire en urgence."""
    q=snap.get('qualification') or {}
    contradictions=q.get('contradictions') or []
    blockers=q.get('blockers') or []
    enrich=q.get('enrichments') or []
    outcome=snap.get('outcome') or 'non_qualifie'
    sensitive=bool(snap.get('has_ta') or outcome=='contentieux' or 'Contentieux / TA' in (snap.get('process_lanes') or []))
    score=0; reasons=[]

    if contradictions:
        score+=50; reasons.extend(contradictions[:2])
    if blockers:
        score+=30; reasons.extend(blockers[:2])
    if q.get('evidence_required') and not snap.get('has_pdf'):
        score+=35; reasons.append('Pièce probante manquante')
    elif not snap.get('has_pdf'):
        score+=8; reasons.append('Documentation à enrichir')
    if sensitive:
        score+=12; reasons.append('Parcours contentieux / sensible')
    if enrich and not blockers:
        score+=8; reasons.extend(enrich[:1])

    amount=float(snap.get('finance_tracked') or 0)
    if amount>0:
        # 0 à 20 points : l'enjeu départage les tâches, il ne crée jamais une urgence seul.
        import math
        score+=min(20,max(0,int((math.log10(max(amount,1))-3)*5)))

    if snap.get('lifecycle')=='cloture' and not contradictions and not blockers:
        score=max(0,score-12)

    actions=q.get('next_actions') or []
    if contradictions:
        action={'label':'Arbitrer les incohérences','tab':'overview','kind':'arbitrate'}
        category='arbitrer'
    elif blockers:
        action=next((a for a in actions if a.get('kind')=='qualify'),None) or (actions[0] if actions else {'label':'Qualifier le dossier','tab':'overview','kind':'qualify'})
        category='qualifier'
    elif q.get('evidence_required') and not snap.get('has_pdf'):
        action={'label':'Rattacher la pièce clé','tab':'documents','kind':'document'}
        category='documenter'
    elif actions:
        action=actions[0]
        category='consolider'
    elif sensitive:
        action={'label':'Revoir le parcours','tab':'case','kind':'monitor'}
        category='surveiller'
    else:
        action={'label':'Ouvrir le dossier','tab':'overview','kind':'review'}
        category='ok'

    tab=action.get('tab') or 'overview'
    if tab in {'process','finance'}: tab='case'
    if score>=80: band='critique'
    elif score>=55: band='haute'
    elif score>=30: band='normale'
    else: band='faible'
    return {
        'score':int(score), 'band':band, 'category':category,
        'label':action.get('label') or 'Continuer', 'tab':tab,
        'kind':action.get('kind') or category,
        'reasons':list(dict.fromkeys(reasons))[:4],
        'required_now':bool(score>=55 or contradictions or blockers),
    }

def family_worklist(search=''):
 from .activity import activity_map
 activities=activity_map()
 fams=rows('SELECT id,company_display,siren,manual_region,manual_sie,manual_inspector FROM case_families ORDER BY company_display')
 q=_upper(search);gmap=group_context_map()
 ids=[]
 for f in fams:
  g=gmap.get(f['id']) or {}
  a=activities.get(f['id']) or {}
  hay=' '.join([str(f.get('company_display') or ''),str(f.get('siren') or ''),str(g.get('name') or ''),' '.join(g.get('related_entities') or []),a.get('code',''),a.get('label',''),a.get('sector','')])
  if not q or q in _upper(hay):ids.append(f['id'])
 snaps=bulk_operational_snapshots(ids);out=[]
 responsible={r['family_id']:r['consultant_name'] for r in rows("SELECT family_id,consultant_name FROM consultant_assignments WHERE scope_type='family'")} if rows("SELECT name FROM sqlite_master WHERE type='table' AND name='consultant_assignments'") else {}
 fin_by=defaultdict(lambda:{'tracked':0.0,'active':0.0,'secured':0.0,'adverse':0.0,'amount_natures':set(),'ipbox_result':0.0,'is_gain':0.0})
 for fr in financial_rows():
  fid=fr.get('family_id')
  if fid not in snaps:continue
  if str(fr.get('procedure_type') or '').lower() in {'contentieux','contentieux_ta','ta','caa'}:
   fin_by[fid]['ta_tracked_eur']=fin_by[fid].get('ta_tracked_eur',0)+float(fr.get('canonical_total') or 0)
  if fr.get('procedure_type') in {'controle_fiscal','CF'}:
   amounts=fin_by[fid]
   for target,source in [('cf_redressed_eur','is_gain_redressed'),('cf_tracked_eur','canonical_total')]:
    amounts[target]=amounts.get(target,0.0)+float(fr.get(source) or 0)
  lane={'dic':'DIC','demande_information':'DIC','rpc':'RPC','reclamation_contentieuse':'RPC'}.get(str(fr.get('procedure_type') or '').lower())
  if lane:
   metrics=fin_by[fid].setdefault('admissions',{}).setdefault(lane,{'admitted':0.0,'tracked':0.0})
   metrics['admitted']+=max(float(fr.get('is_gain_accepted') or 0),float(fr.get('is_gain_refunded') or 0))
   metrics['tracked']+=float(fr.get('canonical_total') or 0)
  _basis=fr.get('amount_basis') or 'unqualified'
  if _basis=='ipbox_result_and_is_gain':fin_by[fid]['amount_natures'].update(('ipbox_result','is_gain'))
  else:fin_by[fid]['amount_natures'].add(_basis)
  fin_by[fid]['ipbox_result']+=float(fr.get('ipbox_result_amount') or 0)
  fin_by[fid]['is_gain']+=float(fr.get('is_gain_amount') or 0)
  fin_by[fid]['tracked']+=float(fr.get('canonical_total') or 0)
  fin_by[fid]['active']+=float(fr.get('canonical_active') or 0)
  fin_by[fid]['secured']+=float(fr.get('canonical_secured') or 0)
  fin_by[fid]['adverse']+=float(fr.get('canonical_adverse') or 0)
 rec_by=defaultdict(list);case_by=defaultdict(list)
 for r in rows("SELECT * FROM source_records WHERE family_id IS NOT NULL"):
  if not is_ipbox_record(r):continue
  if r.get('family_id') in snaps:rec_by[r['family_id']].append(r)
 for c in rows("SELECT family_id,learning_region,sie,inspector FROM cases WHERE validated=1 AND family_id IS NOT NULL"):
  if c.get('family_id') in snaps:case_by[c['family_id']].append(c)
 fam_by={f['id']:f for f in fams}
 from .journey_engine import bulk_journey_inputs
 manual_tasks=defaultdict(list)
 reviews=defaultdict(lambda:defaultdict(dict))
 for r in rows("SELECT * FROM procedure_reviews"):
  reviews[r["family_id"]][r["lane"]][r["fiscal_year"]]=r
 calendar=defaultdict(dict)
 for t in rows('SELECT * FROM calendar_tasks'):
  calendar[t['family_id']][t['task_key']]={'key':t['task_key'],'task':t['task'],'date':t['due_date'],'owner':t['owner'],'done':bool(t['done']),'version':t['version']}
 for task in rows('SELECT e.family_id,m.event_id,m.task,m.due_date,m.due_kind FROM mission_deliverables m JOIN case_events e ON e.id=m.event_id'):
  manual_tasks[task['family_id']].append({'key':'event:'+str(task['event_id']),'task':task['task'] or 'Livrable à préciser','date':task['due_date'],'kind':task['due_kind']})
 from .document_deadlines import document_tasks
 for task in document_tasks(rows('''SELECT c.family_id,p.document_id,p.page_no,p.text FROM document_pages p
    JOIN documents d ON d.id=p.document_id JOIN cases c ON c.id=d.case_id
    WHERE d.analysis_status!='reference_only' AND COALESCE(d.assignment_status,'')!='review_required' ''')):
  manual_tasks[task['family_id']].append(task)
 journey_inputs=bulk_journey_inputs()
 for fid in ids:
  snap=snaps.get(fid)
  if not snap:continue
  snap['procedure_reviews']=reviews.get(fid,{})
  snap['cf_lifecycle']=snap['lifecycle']
  snap['next_paths']={}
  if snap.get('has_ta') or snap.get('process_lane_count',0)>1:
   processes=build_family_journeys(fid,journey_inputs[fid],origins_only=True)['processes']
   by_id={p['id']:p for p in processes}
   for step in processes:
    origin=by_id.get(step.get('origin_process_id'))
    if origin:
     routes=snap['next_paths'].setdefault(origin['type'],[])
     if step['type'] not in routes:routes.append(step['type'])
   controls={p['id'] for p in processes if p['type']=='CF'}
   origins={p.get('origin_process_id') for p in processes if p['type']=='CONTENTIEUX'}
   if controls and controls<=origins:snap['cf_lifecycle']='cloture'
   elif controls & origins and snap['lifecycle']!='cloture':snap['cf_lifecycle']='non_qualifie'
  f=fam_by[fid];scope=_resolved_scope_from_parts(f,rec_by[fid],case_by[fid])
  snap['region']=scope['region'];snap['sie']=scope['sie'];snap['inspector']=scope['inspector']
  snap['sie_basis']=scope['sie_basis'];snap['sie_alternatives']=scope['sie_alternatives'];snap['sie_values']=scope.get('sie_values') or ([scope['sie']] if scope.get('sie') else [])
  snap['documentation_status']='documented' if snap.get('has_pdf') else 'to_complete'
  ff=fin_by.get(fid) or {}
  snap['amount_natures']=sorted(ff.get('amount_natures') or {'unqualified'})
  snap['ipbox_result_total']=round(ff['ipbox_result'],2) if 'ipbox_result' in ff.get('amount_natures', ()) else None
  snap['is_gain_total']=round(ff['is_gain'],2) if 'is_gain' in ff.get('amount_natures', ()) else None
  for field in ('cf_redressed_eur','cf_tracked_eur','ta_tracked_eur'):
   snap[field]=round(ff.get(field,0.0),2)
  snap['admissions']=ff.get('admissions',{})
  snap['cf_redressed']=snap['cf_redressed_eur']>0
  snap['deliverables']=[{'key':'source:'+str(r['id']),'task':r.get('task_current') or 'Livrable à préciser','date':r.get('deadline') or '', 'kind':r.get('deadline_kind') or ''}
                        for r in rec_by[fid] if r.get('is_current') and r.get('source_priority')==100
                        and (r.get('deadline') or r.get('task_current')) and str(r.get('task_current') or '').strip().upper()!='AUCUNE']
  snap['deliverables'].extend(manual_tasks[fid])
  tasks={t['key']:t for t in snap['deliverables']}
  for k,v in calendar[fid].items():tasks[k]={**tasks.get(k,{}),**v}
  snap['deliverables']=list(tasks.values())
  snap['finance_tracked']=round(float(ff.get('tracked') or 0),2)
  snap['finance_active']=round(float(ff.get('active') or 0),2)
  snap['finance_secured']=round(float(ff.get('secured') or 0),2)
  snap['finance_adverse']=round(float(ff.get('adverse') or 0),2)
  snap['qualification']=_qualification_profile(snap)
  snap['priority']=_priority_profile(snap)
  snap['consultant_in_charge']=responsible.get(fid,'')
  snap['activity']=activities.get(fid)
  out.append(snap)
 order={'en_cours':0,'cloture':1,'non_qualifie':2};out.sort(key=lambda x:(order.get(x['lifecycle'],9),x['company']))
 return out

def _canonical_motif_rows(items):
 """Presentation-only motif de-duplication.

 Exact/near-exact observations can be repeated when the same decision was analysed or
 imported more than once. Keep one visible fact while retaining raw motif/case ids.
 Different submotives or materially different facts are never merged.
 """
 def nk(v):
  import re,unicodedata
  x=unicodedata.normalize('NFKD',str(v or ''))
  x=''.join(c for c in x if not unicodedata.combining(c)).lower()
  return re.sub(r'[^a-z0-9]+',' ',x).strip()
 groups={}
 for x0 in items or []:
  x=dict(x0)
  fact=nk(x.get('fact'))
  # Compare the complete fact: shared introductory wording is not the same ground.
  fact_sig=fact
  k=(nk(x.get('category')),nk(x.get('submotive')),nk(x.get('importance')),fact_sig)
  g=groups.setdefault(k,[]);g.append(x)
 out=[]
 for vals in groups.values():
  vals=sorted(vals,key=lambda z:(str(z.get('doc_date') or ''),int(z.get('id') or 0)))
  base=dict(vals[-1])
  base['raw_motif_ids']=[int(z['id']) for z in vals if z.get('id') is not None]
  base['source_case_ids']=sorted({str(z.get('case_id') or '') for z in vals if z.get('case_id')})
  base['duplicate_count']=max(0,len(vals)-1)
  years=sorted({y for z in vals for y in re.findall(r'20\\d{2}',str(z.get('fiscal_years') or ''))})
  if years:base['fiscal_years']=', '.join(years)
  pages=[]
  for z in vals:
   for pg in re.findall(r'\\d+',str(z.get('pages') or '')):
    if pg not in pages:pages.append(pg)
  if pages:base['pages']=', '.join(pages)
  out.append(base)
 out.sort(key=lambda z:(str(z.get('doc_date') or ''),str(z.get('category') or ''),int(z.get('id') or 0)))
 return out

def family_user_detail(fid):
 fam=row('SELECT * FROM case_families WHERE id=?',(fid,))
 if not fam or fid not in active_family_ids():return None
 snap=family_operational_snapshot(fid); wf=workflow_progress(fid,snap)
 cases=_family_cases(fid); raw_recs=_family_records(fid); raw_events=_family_events(fid)
 journeys=build_family_journeys(fid)
 # The workspace consumes the canonical layer. Raw SQLite rows remain untouched and
 # auditable, while duplicate exports no longer flood the dossier UI/statistics.
 recs=journeys.get('canonical_sources') or raw_recs
 events=journeys.get('canonical_events') or raw_events
 raw_motifs=rows("""SELECT m.*,c.company,c.doc_date,c.document_type,c.fiscal_years FROM motif_observations m JOIN cases c ON c.id=m.case_id WHERE c.family_id=? ORDER BY c.doc_date,m.id""",(fid,))
 raw_motifs=[{**m,'navigation':project_motif(m.get('category'),m.get('submotive'),m.get('fact')),
  'rejection_classification':rejection_classification(m.get('category'),m.get('submotive'),m.get('fact'),m.get('rejection_axis') or '')} for m in raw_motifs]
 motifs=_canonical_motif_rows(raw_motifs)
 docs=rows("""SELECT d.*,c.id case_id,c.document_type,c.doc_date,c.fiscal_years FROM documents d JOIN cases c ON c.id=d.case_id WHERE c.family_id=? ORDER BY c.doc_date,d.id""",(fid,))
 audit=rows("SELECT * FROM audit_log WHERE entity_type IN ('family','event','motif') AND entity_id=? ORDER BY id DESC LIMIT 30",(fid,))
 # One canonical resolver is shared with the portfolio/filter layer. This prevents a SIE
 # from being visible in a filter and disappearing when the user opens the dossier.
 scope=_resolved_scope_from_parts(fam,raw_recs,cases)
 qbase={**snap,'region':scope['region'],'sie':scope['sie'],'inspector':scope['inspector'],'sie_alternatives':scope.get('sie_alternatives') or []}
 return {**fam,'tracking_device':'IP BOX','cf_related_devices':snap.get('cf_related_devices',[]),'cf_scope_sources':snap.get('cf_scope_sources',[]),'snapshot':snap,'workflow':wf,'journeys':journeys,'cases':cases,'source_records':recs,'events':events,'motifs':motifs,'documents':docs,'audit':audit,
  'raw_motifs':raw_motifs,
  'rejection_motifs':summarize_rejection_motifs(confirmed_rejection_observations(family_ids=[fid])),
  'motif_navigation':{category:project_motif(category) for category in MOTIF_CATALOG},
  'raw_counts':{'events':len(raw_events),'source_records':len(raw_recs),'motifs':len(raw_motifs)},'canonical_counts':{'events':len(events),'source_records':len(recs),'motifs':len(motifs)},
  'derived_region':scope['region'],'derived_sie':scope['sie'],'derived_inspector':scope['inspector'],'scope_resolution':scope,
  'qualification':_qualification_profile(qbase),'editable':True}


def consolidated_year_view(fid: str, workspace: Dict[str,Any], finance: Dict[str,Any]) -> List[Dict[str,Any]]:
    """One decision-grade row per fiscal year, with operational tracker precedence.

    The priority tracker owns current milestone/task/deadline. Evidence, motifs and finance
    remain separate dimensions so operational freshness never masquerades as legal proof.
    """
    from .procedure_truth import annual_procedures, annual_disagreements, validated_document_years
    priority=rows("""SELECT * FROM source_records WHERE family_id=? AND source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND COALESCE(is_current,1)=1 ORDER BY source_priority DESC,id""",(fid,))
    priority=[record for record in priority if is_ipbox_record(record)]
    journey_model=workspace.get('journeys') or {}
    journeys=journey_model.get('processes') or []
    process_threads=journey_model.get('threads') or []
    docs=workspace.get('documents') or []; motifs=workspace.get('motifs') or []
    # Une pièce exclusivement CIR, ou ambiguë CIR / IP BOX, ne devient pas
    # automatiquement une preuve IP BOX dans la consolidation financière.
    try:
        curator_rows=rows('SELECT document_id,fiscal_scheme FROM curated_document_findings WHERE family_id=?',(fid,))
        curated_schemes={int(x['document_id']):x['fiscal_scheme'] for x in curator_rows}
    except Exception:curated_schemes={}

    source_rows=workspace.get('source_records') or []
    scope=workspace.get('scope_resolution') or {}
    fin_by={str(x.get('fiscal_year') or ''):x for x in (finance.get('years') or []) if x.get('fiscal_year')}
    years=set(fin_by)
    # Completeness guard: an exercise present in any canonical dossier source must never
    # disappear from the annual decision view, even when no priority-tracker row exists.
    years.update(str(y) for y in ((workspace.get('snapshot') or {}).get('years') or []) if str(y))
    for r in source_rows:
        years.update(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or '')))
    priority_without_year=any(not re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or '')) for r in priority)
    for r in priority: years.update(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or '')))
    if priority_without_year: years.add('À préciser')
    for p in journeys: years.update(str(y) for y in (p.get('years') or []) if str(y))
    for d in docs: years.update(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(d.get('fiscal_years') or '')))

    def dates(text):
        out=[]
        for dd,mm,yy in re.findall(r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)',str(text or '')):
            try: out.append(f'{int(yy):04d}-{int(mm):02d}-{int(dd):02d}')
            except Exception: pass
        return out
    def amt(line):
        if not line:return None
        for k in ('canonical_total','tracked','is_gain_claimed','canonical_active','active','is_gain_at_risk','is_gain_redressed','is_gain_accepted'):
            try:
                v=float(line.get(k) or 0)
                if v:return round(v,2)
            except Exception: pass
        return None  # Ne pas assimiler une absence de montant à un zéro justifié.
    out=[]
    for year in sorted(years):
        prs=[dict(r) for r in priority if (year=='À préciser' and not re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or ''))) or year in re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or ''))]
        srcs=[dict(r) for r in source_rows if (year=='À préciser' and not re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or ''))) or year in re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or ''))]
        procs=[p for p in journeys if year in {str(y) for y in (p.get('years') or [])}]
        year_threads=[t for t in process_threads if year in {str(y) for y in (t.get('years') or [])}]
        chain_labels=[]
        for t in year_threads:
            x=(t.get('label') or '').strip()
            if x and x not in chain_labels:chain_labels.append(x)
        # Fiscal procedures originate in the canonical journey, not status labels of an
        # operational tracker. A tracker status is contextual, not legal year membership.
        annual_links = annual_procedures(journey_model,year,workspace.get('cases') or [])
        annual_conflicts = annual_disagreements(fid,year,annual_links,source_rows) if year != 'À préciser' else []
        proc_labels = list(dict.fromkeys(x['label'] for x in annual_links))
        tracker_statuses = list(dict.fromkeys(str(r.get('status') or '').strip() for r in prs
                                          if str(r.get('status') or '').strip()))
        if not proc_labels and year != 'À préciser':
            proc_labels = ['À qualifier']
        if not proc_labels:
            proc_labels = ['Périmètre annuel à préciser']
        # Latest milestone is selected only from the current priority tracker when available.
        def milestone_key(r):
            ds=dates(r.get('lastdate'))
            return max(ds) if ds else ''
        milestone_row=max(prs,key=milestone_key,default=None)
        milestone_source='priority' if milestone_row else ''
        if not milestone_row:
            legacy=[r for r in srcs if str(r.get('lastdate') or '').strip()]
            milestone_row=max(legacy,key=milestone_key,default=None)
            if milestone_row:milestone_source='historical'
        # Action priority: imperative deadline, then dated deadline, then explicit task.
        actionable=[r for r in prs if str(r.get('task_current') or '').strip() and str(r.get('task_current') or '').strip().upper()!='AUCUNE']
        def action_key(r):
            ds=dates(r.get('deadline')); d=min(ds) if ds else '9999-99-99'
            return (0 if r.get('deadline_kind')=='imperative' else 1, d, -int(r.get('source_priority') or 0))
        action_row=min(actionable,key=action_key,default=(milestone_row or (prs[0] if prs else None)))
        year_docs=[]
        for d in docs:
            if curated_schemes.get(int(d.get('id') or 0),'') in ('CIR','CIR/CF','CIR/IPBOX_ambigu'):
                continue
            dys=re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(d.get('fiscal_years') or ''))
            if year in dys or (not dys and len(years)==1):
                year_docs.append({'id':d.get('id'),'filename':d.get('filename') or d.get('source_file') or 'Document','document_type':d.get('document_type') or 'Document','date':d.get('doc_date') or ''})
        # Un motif du tracker est une alerte de suivi, pas une preuve de rejet.
        # Ne consolider que les observations dont la validation humaine est explicite.
        from .motif_taxonomy import summarize
        year_motifs=[]
        for m in motifs:
            mys=validated_document_years(m.get('fiscal_years'))
            if year in mys and m.get('human_status') in {'confirmed','validated'}:
                label=(m.get('submotive') or m.get('category') or '').strip()
                if label and label not in year_motifs:year_motifs.append(label)
        validated_summary=summarize(year_motifs)
        priority_problem=[]
        for r in (prs or srcs):
            x=(r.get('problematic_clean') or r.get('problematic') or '').strip()
            if x and x not in priority_problem: priority_problem.append(x)
        followed_summary=summarize(priority_problem)
        devices=[]
        for r in (prs or srcs):
            for x in re.split(r'[-+/]',str(r.get('device') or '')):
                x=x.strip()
                if x and x not in devices:devices.append(x)
        by_authority={}
        for r in (prs or srcs):
            entity=administration_parts('service',r.get('administration'))
            if entity['name']:
                name, units=by_authority.setdefault(_ascii_key(entity['name']), (entity['name'], []))
                units.extend(u for u in entity['units'] if u not in units)
        administrations=[' · '.join([name,*units]) for name,units in by_authority.values()]
        if not administrations and scope.get('sie'):administrations=[scope.get('sie')]
        actions=[]
        for r in actionable:
            actions.append({'task':r.get('task_current') or '', 'deadline':r.get('deadline') or '', 'deadline_kind':r.get('deadline_kind') or '', 'procedure':r.get('status') or '', 'source_record_id':r.get('id')})
        out.append({
            'fiscal_year':year,'device':' / '.join(devices) or 'IPB','sie':scope.get('sie') or '',
            'region':scope.get('region') or '','inspector':scope.get('inspector') or '',
            'administration':' · '.join(administrations), 'procedures':proc_labels, 'procedure_chains':chain_labels,
            'procedure_instances':annual_links, 'operational_tracker_statuses':tracker_statuses,
            'procedure_conflicts':annual_conflicts, 'procedure_year_needs_review':bool(annual_conflicts or not annual_links),
            'procedure_year_qualification':('confirmed' if any(x['status']=='confirmed' for x in annual_links) else 'inferred' if annual_links else 'unqualified'),
            'last_milestone':(milestone_row or {}).get('lastdate') or '',
            'last_milestone_source_record_id':(milestone_row or {}).get('id'),
            'last_milestone_source_kind':milestone_source,
            'is_amount':None if 'multi_year_unallocated' in str((fin_by.get(year) or {}).get('characteristics') or '') else amt(fin_by.get(year)),
            'finance':fin_by.get(year) or {},
            'amount_warning':'Montant global multi-exercices non ventilé' if 'multi_year_unallocated' in str((fin_by.get(year) or {}).get('characteristics') or '') else '',
            'problematic':' · '.join(followed_summary['groups'][:2]),
            'problematic_details':priority_problem, 'followup_motifs':followed_summary['groups'],
            'followup_motifs_extra':followed_summary['additional'],
            'validated_motifs':validated_summary['groups'],
            'validated_motif_details':year_motifs,
            'validated_motif_details':year_motifs,
            'evidence':year_docs[:12], 'evidence_count':len(year_docs),
            'unassigned_documents':sum(1 for d in docs if not re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(d.get('fiscal_years') or ''))),
            'next_action':'' if str((action_row or {}).get('task_current') or '').strip().upper()=='AUCUNE' else ((action_row or {}).get('task_current') or ''),
            'deadline':(action_row or {}).get('deadline') or '', 'deadline_kind':(action_row or {}).get('deadline_kind') or '',
            'actions':actions, 'priority_source':bool(prs), 'source_record_ids':[r.get('id') for r in (prs or srcs)],
            'source_coverage':bool(srcs),
        })
    return out


def workspace_year_coverage(workspace: Dict[str,Any], consolidated: List[Dict[str,Any]]) -> Dict[str,Any]:
    """Cross-check that every fiscal year carried by the dossier remains visible in the UI.

    This is a presentation-integrity control, not a tax conclusion.  It protects against the
    regression where older tracker-only years disappeared after a journey refactor.
    """
    source_years=set(str(y) for y in ((workspace.get('snapshot') or {}).get('years') or []) if str(y))
    for r in (workspace.get('source_records') or []):
        source_years.update(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or '')))
    for p in ((workspace.get('journeys') or {}).get('processes') or []):
        source_years.update(str(y) for y in (p.get('years') or []) if str(y))
    for y in ((workspace.get('finance') or {}).get('years') or []):
        if str(y.get('fiscal_year') or '').strip(): source_years.add(str(y.get('fiscal_year')).strip())
    for d in (workspace.get('documents') or []):
        source_years.update(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(d.get('fiscal_years') or '')))
    represented={str(r.get('fiscal_year') or '') for r in (consolidated or []) if str(r.get('fiscal_year') or '')}
    missing=sorted(y for y in source_years if y not in represented)
    return {
        'ok':not missing,
        'source_years':sorted(source_years),
        'represented_years':sorted(represented),
        'missing_years':missing,
        'message':'Tous les exercices connus sont visibles.' if not missing else 'Exercice(s) absent(s) de la vue : '+', '.join(missing),
    }


def operational_priority_history(fid: str) -> List[Dict[str,Any]]:
    items=rows("""SELECT v.id,v.source_record_id,v.business_key,v.archived_at,v.payload_json,s.tracker_case_ref,s.device
                 FROM source_record_versions v JOIN source_records s ON s.id=v.source_record_id
                 WHERE s.family_id=? ORDER BY v.archived_at DESC,v.id DESC LIMIT 100""",(fid,))
    out=[]
    for item in items:
        x=dict(item)
        try:x['snapshot']=json.loads(x.pop('payload_json') or '{}')
        except Exception:x['snapshot']={}
        out.append(x)
    return out


def update_family(fid,payload):
 allowed=['company_display','siren','asset','notes','manual_procedure','manual_stage','manual_outcome','manual_region','manual_city','manual_sie','manual_inspector','manual_control_direction','manual_tribunal','user_comments','acceptance_characteristics']
 vals={k:str(payload.get(k) or '') for k in allowed if k in payload}
 if 'affiliation_kind' in payload or 'affiliation_service' in payload:
  from .admin_units import inspector_affiliation
  affiliation=inspector_affiliation(vals.get('manual_inspector'),payload.get('affiliation_kind'),payload.get('affiliation_service'))
  vals['inspector_affiliation']=json.dumps(affiliation,ensure_ascii=False) if affiliation else ''
 for field,kind in [('manual_sie','sie'),('manual_control_direction','direction'),('manual_tribunal','tribunal')]:
  if vals.get(field):vals[field]=form_label(kind,vals[field])
 if not vals:return family_user_detail(fid)
 with db() as con:
  sets=','.join(f'{k}=?' for k in vals)+",updated_at=CURRENT_TIMESTAMP"
  if 'manual_inspector' in vals and 'inspector_affiliation' not in vals:
   con.execute("UPDATE case_families SET inspector_affiliation='' WHERE id=? AND manual_inspector<>?",(fid,vals['manual_inspector']))
  con.execute(f'UPDATE case_families SET {sets} WHERE id=?',tuple(vals.values())+(fid,))
 log('family_updated','family',fid,vals)
 # Explicit corrections to region/SIE/inspector must be reflected immediately in
 # profiles and regional learning. The source rows remain untouched for audit.
 if any(k in vals for k in ('manual_region','manual_sie','manual_inspector')):
  from .learning import rebuild_signals
  rebuild_signals()
 return family_user_detail(fid)

def add_event(fid,payload):
 et=_norm(payload.get('event_type')) or 'suivi'; date=_norm(payload.get('event_date')); phase=_norm(payload.get('phase')); actor=_norm(payload.get('actor')); summary=_norm(payload.get('summary'))
 with db() as con:
  eid=con.execute('INSERT INTO case_events(family_id,event_date,event_type,phase,actor,summary,source_tier,confidence) VALUES(?,?,?,?,?,?,?,?)',(fid,date,et,phase,actor,summary,'human_edit',1.0)).lastrowid
 log('event_added','family',fid,{'event_id':eid,'event_type':et,'event_date':date,'summary':summary})
 return {**family_user_detail(fid),'event_id':eid}

def update_event(eid,payload):
 allowed=['event_date','event_type','phase','actor','summary']; vals={k:str(payload.get(k) or '') for k in allowed if k in payload}
 ev=row('SELECT family_id FROM case_events WHERE id=?',(eid,));
 if not ev:return None
 if 'participants' in payload:
  value=payload.get('participants')
  if not isinstance(value,dict):raise ValueError('Les intervenants de l’étape sont invalides.')
  inspectors=[];seen=set()
  for item in value.get('inspectors') or []:
   if not isinstance(item,str):raise ValueError('Chaque inspecteur doit être un nom.')
   name=' '.join(item.split())
   key=name.casefold()
   if name and key not in seen:
    if len(name)>200:raise ValueError('Le nom d’un inspecteur dépasse 200 caractères.')
    inspectors.append(name);seen.add(key)
  if len(inspectors)>10:raise ValueError('Une étape ne peut pas comporter plus de 10 inspecteurs.')
  entities=[]
  allowed_entities={'sie','direction','pole','brigade','service','tribunal','autre'}
  for entity in value.get('entities') or []:
   if not isinstance(entity,dict):raise ValueError('Une entité de contrôle est invalide.')
   kind=' '.join(str(entity.get('kind') or 'direction').split())
   name=' '.join(str(entity.get('name') or '').split())
   if name:
    if kind not in allowed_entities or len(name)>250:raise ValueError('Une entité de contrôle est invalide.')
    canonical=form_entity(kind,name)
    if canonical not in entities:entities.append(canonical)
  if len(entities)>20:raise ValueError('Une étape ne peut pas comporter plus de 20 entités.')
  status=str(value.get('status') or 'declared')
  if status not in {'declared','documented'}:raise ValueError('Le niveau de preuve des intervenants est invalide.')
  document_id=int(value.get('document_id') or 0)
  if document_id:
   document=row('SELECT d.id FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=? AND c.family_id=?',(document_id,ev['family_id']))
   if not document:raise ValueError('La pièce de référence doit appartenir à ce dossier.')
  if status=='documented' and (inspectors or entities) and not document_id:
   raise ValueError('Sélectionnez une pièce pour déclarer les inspecteurs vérifiés sur pièce.')
  page_ref=' '.join(str(value.get('page_ref') or '').split())
  note=str(value.get('note') or '').strip()
  if len(page_ref)>100 or len(note)>3000:raise ValueError('La référence de page ou la précision est trop longue.')
  participants={'inspectors':inspectors,'entities':entities,'status':status,'document_id':document_id or None,'page_ref':page_ref,'note':note}
  affiliations=[]
  for item in value.get('affiliations') or []:
   if not isinstance(item,dict):raise ValueError('Rattachement invalide.')
   name=item.get('name')
   service=' '.join(str(item.get('service') or '').split())
   if name not in inspectors or not service or len(service)>250 or any(a['name']==name for a in affiliations):
    raise ValueError('Vérifiez le nom et le service de chaque inspecteur.')
   affiliations.append({'name':name,'service':form_entity('service',service)['name']})
  if affiliations:participants['affiliations']=affiliations
  vals['participants_json']=json.dumps(participants,ensure_ascii=False)
 if vals:
  with db() as con:
   sets=','.join(f'{k}=?' for k in vals)+",updated_at=CURRENT_TIMESTAMP"
   con.execute(f'UPDATE case_events SET {sets} WHERE id=?',tuple(vals.values())+(eid,))
 log('event_updated','family',ev['family_id'],{'event_id':eid,**vals})
 return family_user_detail(ev['family_id'])

def update_motif(mid,payload):
 allowed=['category','submotive','importance','impact','fact','pages','reading_note','human_status']; vals={k:str(payload.get(k) or '') for k in allowed if k in payload}
 status=str(payload.get('human_status') or '').strip()
 if status=='confirmed':
  if not str(payload.get('fact') or '').strip():raise ValueError('Un fait retenu est requis pour confirmer un motif.')
  if not str(payload.get('pages') or '').strip():raise ValueError('Une ou plusieurs pages sources sont requises pour confirmer un motif.')
 if 'rejection_axis' in payload:
  rejection_classification('',manual_axis=payload['rejection_axis'])
  vals['rejection_axis']=payload['rejection_axis']
 m=row('''SELECT m.case_id,c.family_id FROM motif_observations m JOIN cases c ON c.id=m.case_id WHERE m.id=?''',(mid,))
 if not m:return None
 if vals:
  with db() as con:
   sets=','.join(f'{k}=?' for k in vals)+",updated_at=CURRENT_TIMESTAMP"
   con.execute(f'UPDATE motif_observations SET {sets} WHERE id=?',tuple(vals.values())+(mid,))
 log('motif_updated','family',m['family_id'],{'motif_id':mid,**vals})
 from .learning import rebuild_signals
 rebuild_signals()
 return family_user_detail(m['family_id'])

def add_manual_motif(fid,payload):
 case_id=_norm(payload.get('case_id')); category=_norm(payload.get('category')); sub=_norm(payload.get('submotive')) or 'À préciser'; fact=_norm(payload.get('fact'))
 if not case_id or not category or not fact:raise ValueError('Un PDF/dossier source, un thème et un fait sont requis.')
 status=_norm(payload.get('human_status')) or 'confirmed'
 if status=='confirmed' and not _norm(payload.get('pages')):
  raise ValueError('Une page source est requise pour confirmer un motif.')
 c=row('SELECT id,family_id,service,region,sie,inspector,source_file FROM cases WHERE id=?',(case_id,))
 if not c or c.get('family_id')!=fid:raise ValueError('Le dossier source ne correspond pas à cette famille.')
 with db() as con:
  mid=con.execute('''INSERT INTO motif_observations(case_id,category,submotive,importance,impact,fact,pages,service,region,sie,inspector,source_file,reading_note,source_type,human_status,confidence,evidence_weight)
   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(case_id,category,sub,payload.get('importance') or 'Principal',payload.get('impact') or '',fact,payload.get('pages') or '',c.get('service') or '',c.get('region') or '',c.get('sie') or '',c.get('inspector') or '',c.get('source_file') or '',payload.get('reading_note') or '','human_edit',payload.get('human_status') or 'confirmed',1.0,1.0)).lastrowid
 log('motif_added','family',fid,{'motif_id':mid,'case_id':case_id,'category':category,'submotive':sub})
 from .learning import rebuild_signals
 rebuild_signals()
 return family_user_detail(fid)

def dossier_self_test():
 """Regression checks for multi-year / parallel-process dossier logic."""
 tests=[]
 def add(name,ok,detail=''):
  tests.append({'name':name,'ok':bool(ok),'detail':detail})
 # Structural checks across the whole portfolio.
 wl=family_worklist()
 add('Portefeuille disponible',len(wl)>0,f'{len(wl)} familles')
 bad_years=[x['family_id'] for x in wl if len(x.get('years') or [])!=len(set(x.get('years') or []))]
 add('Exercices sans doublons',not bad_years,', '.join(bad_years[:5]))
 multi=[x for x in wl if len([p for p in (x.get('process_lanes') or x.get('paths') or []) if p!='Non qualifié'])>1]
 add('Processus parallèles détectables',len(multi)>0,f'{len(multi)} famille(s) avec plusieurs voies de base')
 # Regression exemplars from the bundled corpus.
 ex=family_user_detail('FAM_0F3A0C56F622')
 if ex:
  active=[p['key'] for p in ex['workflow']['paths'] if p['active']]
  jtypes={p.get('type') for p in (ex.get('journeys') or {}).get('processes',[]) if p.get('type')}
  add('DICSIT : voies procédurales dissociées et reliées',{'CF','RPC','CONTENTIEUX'}<=jtypes,f'voies={sorted(jtypes)} · workflow historique={active}')
  cp=next((p for p in ex['workflow']['paths'] if p['key']=='control'),{})
  add('DICSIT : jalon courant suit la chronologie la plus récente',bool(cp.get('current')) and cp['current']['code']=='precollection_recourse' and cp.get('next',{}).get('code')=='decision',f"current={cp.get('current',{}).get('code')} next={cp.get('next',{}).get('code')}")
 ex=family_user_detail('FAM_9A9058F14EA8')
 if ex:
  active=[p['key'] for p in ex['workflow']['paths'] if p['active']]
  add('DIGIXART : deux processus parallèles',set(active)=={'dic','control'},f'actifs={active}')
 ex=family_user_detail('FAM_DA8AE3C74898')
 if ex:
  active=[p['key'] for p in ex['workflow']['paths'] if p['active']]
  # The legacy "dic" path also contains claims. The newly attached rejection
  # documents a real RPC; only the canonical processes distinguish RPC from DIC.
  jtypes={p.get('type') for p in (ex.get('journeys') or {}).get('processes',[])}
  add('EQUASENS : DIC, RPC et contrôle restent distincts',
      {'CF','RPC','DIC'}<=jtypes and set(active)=={'dic','control'},
      f'voies={sorted(jtypes)} · workflow historique={active}')
 return {'ok':all(t['ok'] for t in tests),'passed':sum(1 for t in tests if t['ok']),'total':len(tests),'tests':tests}
