from __future__ import annotations
import hashlib,json,mimetypes,os,platform,re,shutil,sqlite3,sys,urllib.parse,zipfile,threading,traceback,time,csv,io,gzip
from collections import Counter,defaultdict
from email.parser import BytesParser
from email.policy import default
from datetime import date
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from .storage import ROOT,DB_PATH,db,rows,row,execute,log
from .service_version import health_payload
from .learning import rebuild_signals,profile,playbook,family_detail,learning_lab,trajectory_insights,PROOFS,JURIS_THEME_MAP,regional_vigilance,regional_overall_index
from .knowledge_engine import knowledge_intelligence
from .pdf_engine import extract_pdf,propose_evidence,guess_metadata,sha256_bytes
from .xlsx_engine import extract_source_records
from .seed import ensure_family,extract_tracker_events,reconcile_tracker_geography
from .geo import resolve_admin_geo,REGIONS
from .analytics import national_operational,region_operational,acceptance_insights,family_user_detail,family_worklist,update_family,add_event,update_event,update_motif,add_manual_motif,WORKFLOWS,bulk_operational_snapshots,consolidated_year_view,workspace_year_coverage,operational_priority_history
from .finance import portfolio_kpis,kpi_detail,family_finance,stage_timeline,regional_finance,success_insights,friendly_sie_summary,financial_rows,_value,financial_amount_basis
from .document_intelligence import analyze_document, STAGE_OPTIONS, STAGE_LABELS
from .digibot_bridge import DIGIBOT_URL, build_prompt, validate_answer
from .document_research import search_documents
from .consultant_assignments import assignments_for, save_assignment
from .workspace_editor import get_editor,save_note,delete_note,add_year,delete_year,rank_document
from .workspace_intake import create_intake,IntakeConflict
from .profiles import create_consultant_profile
from .digibot_session import SESSION as DIGIBOT_SESSION
from .bi_engine import regional_bi
from .bi_traceability import BI_FILTER_KEYS, scope_metadata, csv_export
from .scope_policy import is_ipbox_record, record_scope
from .portfolio_scope import active_family_ids
from .learning_insights import learning_insights
from .motif_taxonomy import primary_axis
from .procedure_truth import year_procedure_membership, family_year_matrix
from .journey_engine import build_family_journeys,PROCESS_DEFS
from .posture import posture_intelligence
from .ocr_runtime import engine_status
from .canonical import canonical_source_records
from .data_quality import structured_coverage,entity_resolution_candidates,deduplication_summary,semantic_reconciliation,financial_source_integrity,portfolio_completeness
from .identity import identity_quality
from .business_rules import RULE_CATALOG, document_assignment_policy
from .actors import actor_overview, actor_detail
from .priority_tracker import parse_priority_source, ingest_priority_tracker
from .family_governance import family_impact,duplicate_candidates,merge_families,delete_family,governance_history
from .governance_anomalies import governance_anomalies
from .comment_intelligence import refresh_comment_intelligence,refresh_record_comment_facts,family_comment_intelligence,alert_detail
from .sie_directory import territory_map,service_public_lookup
from .authority_directory import family_authority_context
from .access_control import identify as privileged_identity, login as privileged_login, configured as privileged_configured
from .integrity_rules import run as run_integrity_audit
from . import sie_gate_core as sg
from .sie_gate_export import build_xlsx

STATIC=ROOT/'static';DOCS=ROOT/'data'/'documents';SOURCES=ROOT/'data'/'sources';BACKUPS=ROOT/'data'/'backups'
for p in (DOCS,SOURCES,BACKUPS):p.mkdir(parents=True,exist_ok=True)

_CACHE={};_CACHE_LOCK=threading.Lock();_CACHE_INFLIGHT={};_CACHE_EPOCH=0
_ANALYSIS_SEMAPHORE=threading.Semaphore(2)
_ANALYSIS_LOCK=threading.RLock();_ANALYSIS_JOBS={}

def _analysis_running(did):
    with _ANALYSIS_LOCK:
        thread=_ANALYSIS_JOBS.get(int(did))
        return bool(thread and thread.is_alive())
def _cached(key,ttl,fn):
    """Deduplicates concurrent identical GETs; does not hold global lock during I/O.

    Invalidations use an epoch so a slow request cannot repopulate the cache with
    values computed before a write. Bounded LRU-like eviction avoids unbounded growth.
    """
    global _CACHE_EPOCH
    with _CACHE_LOCK:
        now=time.monotonic(); item=_CACHE.get(key)
        if item and now-item[0]<ttl:return item[1]
        epoch=_CACHE_EPOCH
        if key in _CACHE_INFLIGHT:
            event=_CACHE_INFLIGHT[key]; owner=False
        else:
            event=threading.Event();_CACHE_INFLIGHT[key]=event;owner=True
    if not owner:
        event.wait(30)
        with _CACHE_LOCK:
            item=_CACHE.get(key)
            if item and time.monotonic()-item[0]<ttl:return item[1]
        # On failure/timeout, compute outside the lock rather than block the page.
        return fn()
    try:
        value=fn()
        with _CACHE_LOCK:
            if _CACHE_EPOCH==epoch:
                if len(_CACHE)>220:
                    for expired in sorted(_CACHE,key=lambda k:_CACHE[k][0])[:55]:_CACHE.pop(expired,None)
                _CACHE[key]=(time.monotonic(),value)
        return value
    finally:
        with _CACHE_LOCK:
            _CACHE_INFLIGHT.pop(key,None)
            event.set()

def _invalidate_cache():
    global _CACHE_EPOCH
    with _CACHE_LOCK:
        _CACHE_EPOCH+=1
        _CACHE.clear()

def home_payload():
    return {'national':national_operational(),'finance':portfolio_kpis()}

def _bi_query_params(q):
    return {k:(q.get(k) or [''])[0] for k in BI_FILTER_KEYS}

def _filtered_bi_export(q):
    f=_bi_query_params(q);d=regional_bi(**f);families=d.get('families') or [];fids={x.get('family_id') for x in families if x.get('family_id')}
    manual={x['id']:x for x in rows("SELECT id,manual_region,manual_city,manual_sie,manual_inspector,manual_control_direction,manual_tribunal,manual_stage,manual_outcome,user_comments FROM case_families") if x['id'] in fids}
    fin=[x for x in financial_rows() if x.get('family_id') in fids and (not f.get('year') or str(x.get('fiscal_year') or '')==str(f.get('year')))]
    fin_by=defaultdict(list)
    for x in fin:fin_by[x.get('family_id')].append(x)
    out=[]
    for fam in families:
        # Preserve the same confirmed activity projection as the selected BI dossier.
        # Repeating annual financial lines must not borrow another family's NAF data.
        family_activity=fam.get('activity') or {}
        fid=fam.get('family_id');base={
          'family_id':fid,'company':fam.get('company') or '','region':fam.get('region') or '','city':fam.get('city') or '','sie':fam.get('sie') or '',
          'naf_code':family_activity.get('code') or '','naf_version':family_activity.get('version') or '',
          'sector_code':family_activity.get('division') or '','sector':family_activity.get('sector') or '',
          'activity':family_activity.get('label') or '',
          'inspector':fam.get('inspector') or '','control_direction':fam.get('control_direction') or '','tribunal':fam.get('tribunal') or '',
          'processes':' | '.join(fam.get('processes') or []),'current_stage':fam.get('current_stage') or '','outcome':fam.get('outcome') or '',
          'tracked_family':fam.get('tracked') or 0,'active_family':fam.get('active') or 0,'secured_family':fam.get('secured') or 0,'adverse_family':fam.get('redressed') or 0,'contested_family':fam.get('contested') or 0,
        };base.update({k:(manual.get(fid) or {}).get(k,'') for k in ('manual_region','manual_city','manual_sie','manual_inspector','manual_control_direction','manual_tribunal','manual_stage','manual_outcome','user_comments')})
        lines=fin_by.get(fid) or [None]
        for line in lines:
            r=dict(base)
            if line:
                r.update({'fiscal_year':line.get('fiscal_year') or '','amount_basis':line.get('amount_basis_label') or financial_amount_basis(line)['label'],
                  'financial_id':line.get('id'),'source_record_id':line.get('source_record_id'),
                  'source_case_id':line.get('source_case_id'),'document_id':line.get('document_id'),'page_ref':line.get('page_ref') or '',
                  'ipbox_result':line.get('ipbox_result'),'is_gain_claimed':line.get('is_gain_claimed') or 0,'is_gain_at_risk':line.get('is_gain_at_risk') or 0,'is_gain_redressed':line.get('is_gain_redressed') or 0,
                  'is_gain_accepted':line.get('is_gain_accepted') or 0,'is_gain_refunded':line.get('is_gain_refunded') or 0,'tracked':line.get('canonical_total') or 0,'active':line.get('canonical_active') or 0,'secured':line.get('canonical_secured') or 0,'adverse':line.get('canonical_adverse') or 0,'contested':line.get('canonical_contested') or 0,
                  'amount_note':line.get('amount_note') or '','source_label':line.get('source_label') or '','source_quality':line.get('source_quality') or ''})
            else:r.update({'fiscal_year':'','amount_basis':'Nature du montant à qualifier','ipbox_result':None,'is_gain_claimed':None,'is_gain_at_risk':0,'is_gain_redressed':0,'is_gain_accepted':0,'is_gain_refunded':0,'tracked':0,'active':0,'secured':0,'adverse':0,'contested':0,'amount_note':'','source_label':'','source_quality':''})
            out.append(r)
    return f,out

def _motif_axis(category, submotive='', fact=''):
    return primary_axis(category, submotive, fact)


def _procedure_from_stage(stage_code):
    s=str(stage_code or '').strip()
    if s.startswith('rpc_'): return 'reclamation_contentieuse'
    if s.startswith('dic_'): return 'dic'
    if s.startswith('cf_'): return 'controle_fiscal'
    if s.startswith(('ta_','caa_','ce')) or s=='execution': return 'contentieux'
    if s.startswith('rescrit_'): return 'rescrit'
    return 'non_qualifie'

def _search_directory():
    active=active_family_ids()
    entries={}
    for f in rows("SELECT id,company_display,siren,manual_region,manual_sie,manual_inspector FROM case_families"):
        if f['id'] in active:
            entries[f['id']]={'family_id':f['id'],'company':f['company_display'],'siren':f['siren'],
                              'aliases':set(),'contacts':set(),'region':f['manual_region'] or ''}
            entries[f['id']]['contacts'].update((kind,f[key]) for kind,key in (
                ('region','manual_region'),('sie','manual_sie'),('inspector','manual_inspector')) if f[key])
    for r in rows("SELECT family_id,alias_display FROM entity_aliases"):
        if r['family_id'] in entries and r['alias_display']:
            entries[r['family_id']]['aliases'].add(r['alias_display'])
    for r in rows("""SELECT DISTINCT family_id,learning_region region,sie,inspector FROM cases
                     UNION SELECT DISTINCT family_id,learning_region,administration,'' FROM source_records
                     WHERE COALESCE(is_current,1)=1"""):
        item=entries.get(r['family_id'])
        if item:
            item['contacts'].update((k,r[k]) for k in ('region','sie','inspector') if r[k])
            if not item['region'] and r['region']:item['region']=r['region']
    return list(entries.values())


def _norm_passage(text):
    import unicodedata
    s=unicodedata.normalize('NFKD',str(text or ''))
    s=''.join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r'\s+',' ',s).strip()

def _passage_belongs_to_page(document_id,page_no,excerpt):
    if not excerpt or int(page_no or 0)<=0:return False
    pg=row('SELECT text FROM document_pages WHERE document_id=? AND page_no=?',(int(document_id),int(page_no)))
    if not pg:return False
    source=_norm_passage(pg.get('text') or '')
    target=_norm_passage(excerpt)
    if len(target)<25:return False
    if target in source:return True
    toks=[x for x in re.findall(r'[a-z0-9]{3,}',target) if x not in {'dans','avec','pour','cette','votre','vous','plus','ainsi','sont','etre','être'}]
    if not toks:return False
    common=sum(1 for t in set(toks) if t in source)
    return common/max(1,len(set(toks)))>=0.72

def _document_passages(document_id,q='',page=0,limit=40):
    pgs=rows('SELECT page_no,text FROM document_pages WHERE document_id=? ORDER BY page_no',(int(document_id),))
    query=_norm_passage(q); qterms=set(re.findall(r'[a-z0-9]{3,}',query))
    items=[]
    for pg in pgs:
        pn=int(pg.get('page_no') or 0)
        if page and pn!=int(page):continue
        text=str(pg.get('text') or '')
        # Paragraph first; sentence windows only when OCR flattened the page.
        chunks=[re.sub(r'\s+',' ',x).strip() for x in re.split(r'\n\s*\n|\n(?=[A-ZÉÈÀÂÎÔÛÇ0-9])',text) if len(re.sub(r'\s+',' ',x).strip())>=35]
        if len(chunks)<3:
            units=[re.sub(r'\s+',' ',x).strip() for x in re.split(r'(?<=[.!?;:])\s+(?=[A-ZÉÈÀÂÎÔÛÇ0-9])',text) if x.strip()]
            chunks=[]
            for i,u in enumerate(units):
                v=u
                if len(v)<180 and i+1<len(units):v+=' '+units[i+1]
                if len(v)>=35:chunks.append(v)
        seen=set()
        for ch in chunks:
            key=_norm_passage(ch)[:220]
            if key in seen:continue
            seen.add(key)
            norm=_norm_passage(ch)
            if query:
                cterms=set(re.findall(r'[a-z0-9]{3,}',norm))
                common=len(qterms & cterms)
                exact=1 if query in norm else 0
                if not common and not exact:continue
                score=exact*100 + common/max(1,len(qterms))*40
            else:
                score=min(20,len(ch)/80)
            items.append({'page_no':pn,'text':ch[:1400],'score':round(float(score),2)})
    items.sort(key=lambda x:(-x['score'],x['page_no']))
    return items[:max(1,min(int(limit or 40),100))]

def _documentation_backlog(region,operations=None):
    """Prioritise missing evidence instead of merely counting missing PDFs.

    The score is operational: adverse/contentious + high financial stake + missing current-step
    evidence rise first. It does not claim legal risk.
    """
    o=operations or region_operational(region)
    fams={x.get('family_id'):x for x in (o.get('families_list') or []) if x.get('family_id')}
    if not fams:return []
    money=defaultdict(lambda:{'tracked':0.0,'active':0.0,'secured':0.0,'adverse':0.0,'contested':0.0})
    for x in financial_rows(region=region):
        d=money[x['family_id']]
        for k in d:d[k]+=_value(x,k)
    qs=','.join('?' for _ in fams)
    event_rows=rows(f"""SELECT e.id,e.family_id,e.event_date,e.event_type,e.phase,e.stage_code,e.summary,COUNT(ed.document_id) docs
      FROM case_events e LEFT JOIN event_documents ed ON ed.event_id=e.id
      WHERE e.family_id IN ({qs}) GROUP BY e.id ORDER BY COALESCE(e.event_date,''),e.id""",tuple(fams))
    ev_by=defaultdict(list)
    for e in event_rows:ev_by[e['family_id']].append(e)
    out=[]
    for fid,snap in fams.items():
        m=money[fid];gaps=[]
        no_pdf=not bool(snap.get('has_pdf'))
        if no_pdf:gaps.append('Aucune pièce PDF rattachée au dossier')
        undoc=[e for e in ev_by.get(fid,[]) if int(e.get('docs') or 0)==0 and (e.get('event_type') or e.get('stage_code') or e.get('phase'))]
        if undoc:
            last=undoc[-1];lbl=last.get('phase') or last.get('stage_code') or last.get('event_type') or 'étape connue'
            gaps.append(f"Étape connue sans pièce : {lbl}")
        outcome=snap.get('outcome') or 'non_qualifie';stage=snap.get('current_stage') or 'À qualifier'
        if snap.get('has_ta') or outcome=='contentieux':expected='Décision/rejet à l’origine du litige + requête/mémoires/actes TA selon le stade'
        elif snap.get('has_control'):expected='Avis de contrôle, PR, observations/ROC puis décision ou mise en recouvrement selon le stade'
        elif snap.get('has_dic') or snap.get('has_claim'):expected='DIC/réponse puis décision de réclamation ; joindre le rejet si un recours est engagé'
        elif outcome in {'favorable','favorable_partiel'}:expected='Décision d’acceptation/dégrèvement ou preuve de remboursement'
        else:expected='Pièce fiscale source correspondant au stade actuel'
        if not gaps and m['adverse']<=0 and m['active']<=0:continue
        priority=0
        if m['contested']>0 or snap.get('has_ta'):priority+=55
        elif m['adverse']>0 or outcome=='defavorable':priority+=45
        elif m['active']>0 or snap.get('lifecycle')=='en_cours':priority+=30
        elif outcome in {'favorable','favorable_partiel'}:priority+=12
        if no_pdf:priority+=28
        if undoc:priority+=12
        stake=max(m['tracked'],m['adverse'],m['active'])
        if stake>=500000:priority+=15
        elif stake>=150000:priority+=10
        elif stake>=50000:priority+=5
        if not gaps and priority<40:continue
        out.append({'family_id':fid,'company':snap.get('company') or fid,'current_stage':stage,'outcome':outcome,'priority':min(100,priority),
                    'tracked':round(m['tracked'],2),'active':round(m['active'],2),'adverse':round(m['adverse'],2),'contested':round(m['contested'],2),
                    'gaps':gaps,'expected':expected,'missing_event_ids':[e['id'] for e in undoc[-3:]],'has_pdf':bool(snap.get('has_pdf'))})
    out.sort(key=lambda x:(x['priority'],x['contested'],x['adverse'],x['active'],x['tracked']),reverse=True)
    return out

def region_cockpit(region):
    o=region_operational(region);fin=regional_finance(region)
    inspectors=rows("""SELECT COALESCE(NULLIF(cf.manual_inspector,''),NULLIF(c.inspector,'')) name,COUNT(DISTINCT c.family_id) families,COUNT(DISTINCT c.id) documents
      FROM cases c JOIN case_families cf ON cf.id=c.family_id WHERE c.validated=1 AND c.learning_region=? AND COALESCE(NULLIF(cf.manual_inspector,''),NULLIF(c.inspector,''))<>''
      GROUP BY name ORDER BY families DESC,documents DESC LIMIT 20""",(region,))
    motifs=rows("""SELECT m.category,m.submotive,COUNT(DISTINCT c.family_id) families,COUNT(*) observations,
      SUM(CASE WHEN m.importance='Principal' THEN 1 ELSE 0 END) principal
      FROM motif_observations m JOIN cases c ON c.id=m.case_id WHERE m.human_status='confirmed' AND c.validated=1 AND c.outcome='defavorable'
      AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin') AND c.learning_region=?
      GROUP BY m.category,m.submotive ORDER BY families DESC,principal DESC,observations DESC""",(region,))
    axes=defaultdict(lambda:{'families':set(),'observations':0,'principal':0,'motifs':Counter()})
    famcats=rows("""SELECT DISTINCT c.family_id,m.category,m.submotive FROM motif_observations m JOIN cases c ON c.id=m.case_id
      WHERE m.human_status='confirmed' AND c.validated=1 AND c.outcome='defavorable'
      AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin') AND c.learning_region=?""",(region,))
    for x in famcats:
        a=_motif_axis(x.get('category'));axes[a]['families'].add(x.get('family_id'));axes[a]['motifs'][x.get('category') or 'À qualifier']+=1
    for x in motifs:
        a=_motif_axis(x.get('category'));axes[a]['observations']+=int(x.get('observations') or 0);axes[a]['principal']+=int(x.get('principal') or 0)
    axis_rows=[]
    for name in ['Technique / éligibilité','Financier / valorisation','Procédural / documentaire']:
        d=axes[name];axis_rows.append({'axis':name,'families':len(d['families']),'observations':d['observations'],'principal':d['principal'],'top_motifs':[{'label':k,'count':v} for k,v in d['motifs'].most_common(5)]})
    sigs=rows("SELECT theme,support_families,scope_families,evidence_tier,confidence,prevalence FROM learning_signals WHERE scope_type='region' AND scope_value=? ORDER BY support_families DESC,score DESC LIMIT 8",(region,))
    docs_backlog=_documentation_backlog(region,o)
    fin_rec=(fin.get('portfolio') or {}).get('reconciliation',{})
    return {'region':region,'operations':o,'finance':fin,'inspectors':inspectors,'risk_axes':axis_rows,'motifs':motifs[:30],'learning_themes':sigs,
            'documentation_backlog':docs_backlog,'documentation_summary':{'families_to_complete':len(docs_backlog),'high_priority':sum(1 for x in docs_backlog if x['priority']>=70),'amount_to_document':round(sum(max(x['adverse'],x['active']) for x in docs_backlog),2)},
            'financial_integrity':fin_rec,
            'business_rules':[
              {'code':'FIN_CONSERVATION','label':'Conservation financière','ok':bool(fin_rec.get('ok')),'detail':'Enjeu suivi = actif + sécurisé + refusé/redressé'},
              {'code':'TA_IS_ADVERSE','label':'Contentieux correctement classé','ok':True,'detail':'TA/contentieux est inclus dans refusé/redressé puis identifié comme sous-ensemble contesté'},
              {'code':'SUBSETS','label':'Sous-ensembles non additionnés','ok':True,'detail':'Remboursé ⊂ sécurisé ; contesté ⊂ refusé/redressé'}
            ]}


def learning_axes_overview():
    """Family-level validated risk learning by region.

    One family contributes at most once to one category/axis. Repeated wording in a
    long decision therefore cannot make a region look artificially more risky.
    """
    data=rows("""SELECT c.learning_region region,c.family_id,m.category,m.submotive,m.importance
      FROM motif_observations m JOIN cases c ON c.id=m.case_id
      WHERE m.human_status='confirmed' AND c.validated=1 AND c.outcome='defavorable'
      AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin') AND COALESCE(c.learning_region,'')<>''""")
    # First collapse PDF observations to family/category.
    famcat={}
    for x in data:
        k=(x.get('region'),x.get('family_id'),x.get('category') or 'À qualifier')
        cur=famcat.setdefault(k,{'region':x.get('region'),'family_id':x.get('family_id'),'category':x.get('category') or 'À qualifier','submotives':set(),'principal':False})
        if x.get('submotive'):cur['submotives'].add(x.get('submotive'))
        if x.get('importance')=='Principal':cur['principal']=True
    reg=defaultdict(lambda:{'families':set(),'axes':defaultdict(lambda:{'families':set(),'principal_families':set(),'motifs':defaultdict(set)})})
    for x in famcat.values():
        r=x['region'];fid=x['family_id'];a=_motif_axis(x['category']);d=reg[r];d['families'].add(fid);ad=d['axes'][a];ad['families'].add(fid)
        if x['principal']:ad['principal_families'].add(fid)
        ad['motifs'][x['category']].add(fid)
    out=[]
    for r,d in reg.items():
        axes=[]
        for a in ['Technique / éligibilité','Financier / valorisation','Procédural / documentaire']:
            ad=d['axes'][a]
            motifs=sorted(({'label':k,'count':len(v)} for k,v in ad['motifs'].items()),key=lambda x:(x['count'],x['label']),reverse=True)[:4]
            axes.append({'axis':a,'families':len(ad['families']),'observations':len(ad['families']),'principal':len(ad['principal_families']),'top_motifs':motifs})
        out.append({'region':r,'families':len(d['families']),'axes':axes})
    out.sort(key=lambda x:(x['families'],sum(a['families'] for a in x['axes'])),reverse=True)
    return {'regions':out,'method_note':"Seuls les motifs confirmés humainement sur des documents défavorables validés alimentent cette lecture. Une famille ne pèse qu’une fois par motif, quelle que soit la longueur ou le nombre de pièces."}


def _analysis_is_protected(did,analysis):
    if analysis and analysis.get('review_status')!='auto':return True
    corrections=row('SELECT COUNT(*) n FROM document_field_reviews WHERE document_id=?',(did,)) or {}
    motifs=row("SELECT COUNT(*) n FROM evidence_proposals WHERE document_id=? AND status IN ('confirmed','rejected')",(did,)) or {}
    return bool(corrections.get('n') or motifs.get('n'))

def analysis_jobs(limit=25):
    jobs=rows("""SELECT d.id document_id,d.case_id,d.filename,d.analysis_status,d.analysis_progress,d.analysis_phase,d.analysis_message,d.analysis_started_at,d.analysis_finished_at,d.page_count,d.extraction_mode,c.family_id,f.company_display,
      COALESCE((SELECT COUNT(*) FROM evidence_proposals ep WHERE ep.document_id=d.id AND ep.status='proposed'),0) pending_proposals,
      COALESCE((SELECT a.review_status FROM document_analysis a WHERE a.document_id=d.id),'') review_status
      FROM documents d JOIN cases c ON c.id=d.case_id LEFT JOIN case_families f ON f.id=c.family_id
      WHERE d.analysis_status IN ('queued','analyzing','error')
         OR (COALESCE(d.analysis_finished_at,'')<>'' AND datetime(d.analysis_finished_at) >= datetime('now','-10 minutes'))
      ORDER BY CASE d.analysis_status WHEN 'analyzing' THEN 0 WHEN 'queued' THEN 1 WHEN 'error' THEN 2 ELSE 3 END,d.id DESC LIMIT ?""",(limit,))
    for j in jobs:
        orphan=j.get('analysis_status') in {'queued','analyzing'} and not _analysis_running(j['document_id'])
        protected=_analysis_is_protected(j['document_id'],{'review_status':j['review_status']} if j.get('review_status') else None) if j.get('analysis_status')=='error' or orphan else False
        if protected:
            j.update(next_action='review',review_needed=True,retry_available=False,next_action_label='Consulter l’analyse conservée')
            continue
        if j.get('analysis_status')=='error' or orphan:
            j['next_action']='retry';j['review_needed']=False;j['retry_available']=True
            j['next_action_label']='Traitement interrompu · reprendre' if orphan else 'Échec de l’analyse · réessayer'
        elif j.get('analysis_status') in {'review','done','completed'}:
            n=int(j.get('pending_proposals') or 0)
            info_pending=(j.get('review_status') or 'auto') not in {'human_reviewed','validated'}
            j['next_action']='review';j['review_needed']=bool(n or info_pending)
            parts=[]
            if info_pending:parts.append('informations')
            if n:parts.append(f'{n} apprentissage(s)')
            j['next_action_label']='À valider : '+', '.join(parts) if parts else 'Analyse revue'
        else:j['next_action']='wait';j['next_action_label']='Traitement en cours'
    return jobs

def _set_doc_progress(did,progress,phase,message,status=None,finished=False):
    with db() as con:
        vals=[max(0,min(100,int(progress))),phase or '',message or ''];sets="analysis_progress=?,analysis_phase=?,analysis_message=?"
        if status is not None:sets+=",analysis_status=?";vals.append(status)
        if progress>0 and not finished:sets+=",analysis_started_at=CASE WHEN COALESCE(analysis_started_at,'')='' THEN CURRENT_TIMESTAMP ELSE analysis_started_at END"
        if finished:sets+=",analysis_finished_at=CURRENT_TIMESTAMP"
        vals.append(did);con.execute(f"UPDATE documents SET {sets} WHERE id=?",tuple(vals))

def document_corpus_intelligence(did,structured,fid,region=''):
    cats=[x.get('category') for x in (structured.get('risk_intelligence') or {}).get('categories',[]) if x.get('category')]
    similar=[]
    if cats:
        qs=','.join('?' for _ in cats)
        similar=rows(f"""SELECT c.family_id,f.company_display,COUNT(DISTINCT m.category) overlap,COUNT(*) observations,
          GROUP_CONCAT(DISTINCT m.category) matched_categories
          FROM motif_observations m JOIN cases c ON c.id=m.case_id JOIN case_families f ON f.id=c.family_id
          WHERE m.human_status='confirmed' AND c.validated=1 AND m.category IN ({qs}) AND c.family_id<>?
          GROUP BY c.family_id ORDER BY overlap DESC,observations DESC LIMIT 8""",tuple(cats)+(fid,))
    reg_patterns=[]
    if region:
        reg_patterns=rows("SELECT theme,support_families,scope_families,evidence_tier,confidence,prevalence,uplift FROM learning_signals WHERE scope_type='region' AND scope_value=? ORDER BY support_families DESC,score DESC LIMIT 10",(region,))
    juris=[];keywords=set()
    for c in cats:
        for w in re.findall(r'[A-Za-zÀ-ÿ]{5,}',c.lower()):keywords.add(w)
    for j in rows('SELECT * FROM jurisprudence ORDER BY decision_date DESC'):
        blob=' '.join(str(j.get(k) or '') for k in j.keys()).lower();score=sum(1 for w in keywords if w in blob)
        if score:juris.append({**j,'match_score':score})
    juris.sort(key=lambda x:(x['match_score'],x.get('decision_date') or ''),reverse=True)
    snap=bulk_operational_snapshots([fid]).get(fid) or {};contradictions=[];newout=structured.get('overall_outcome')
    if newout in {'favorable','favorable_partiel'} and snap.get('has_negative_history'):contradictions.append('Cette pièce est favorable alors que le dossier contient aussi une issue défavorable historique : conserver les deux trajectoires.')
    if newout=='defavorable' and snap.get('has_positive_history'):contradictions.append('Cette pièce est défavorable alors que le dossier contient une issue favorable historique : vérifier s’il s’agit d’un contrôle ou d’un exercice ultérieur.')
    if structured.get('stage_code') in {'audit_start','proposal'} and snap.get('has_positive_history'):contradictions.append('Un contrôle fiscal intervient après une issue favorable historique : le dossier doit rester ouvert sur une nouvelle branche de procédure.')
    q=(structured.get('document_quality') or {}).get('score',0);novelty=max(0,100-12*len(similar));learning_value=round(.45*q+.35*min(100,18*len(cats))+.20*novelty)
    return {'similar_cases':similar,'regional_patterns':reg_patterns,'jurisprudence_candidates':juris[:6],'contradictions':contradictions,'learning_value':{'score':learning_value,'label':'élevée' if learning_value>=75 else ('utile' if learning_value>=50 else 'limitée'),'basis':'qualité documentaire + richesse des motifs + rareté dans le corpus'}}


def _document_review_pack(did:int,doc:dict,analysis_row:dict,structured:dict):
    """Build a domain-specific human review queue.

    Extracted metadata are proposals only. Rejection/rectification learning is
    separately anchored to a precise passage that the reviewer can replace.
    """
    case=row("SELECT * FROM cases WHERE id=?",(doc.get('case_id'),)) or {}
    reviewed_values={x['field_key']:x['reviewed_value'] for x in rows(
        'SELECT field_key,reviewed_value FROM document_field_reviews WHERE document_id=?',(did,))}
    issues=structured.get('issues') or []
    ip=next((x for x in issues if x.get('issue_code')=='IP_BOX'),None) or {}
    info=[]
    def add(key,label,value,current='',confidence=.7,kind='text',help_text='',options=None):
        value=str(value or '').strip();current=str(current or '').strip()
        original_value=value
        if key in reviewed_values:
            # Human review is the authoritative displayed value; the model's
            # original suggestion remains retained separately for provenance.
            current=reviewed_values[key]
            value=current
        if not value and kind!='stage' and key not in reviewed_values:return
        same=value.lower()==current.lower() if current and value else False
        review_state='human_reviewed' if key in reviewed_values else ('already_present' if same else 'proposed')
        item={'key':key,'label':label,'value':value,'current':current,'confidence':round(float(confidence or .7),2),'kind':kind,'status':review_state,'help':help_text}
        sources=(structured.get('field_sources') or {}).get(key,[])
        if key in reviewed_values and value!=original_value:sources=[]
        item['sources']=sources
        read_scores=[s.get('read_confidence') for s in sources if s.get('read_confidence') is not None]
        if read_scores:item['read_confidence']=min(float(v) for v in read_scores)
        if options is not None:item['options']=options
        info.append(item)
    add('doc_date','Date du document / décision',structured.get('decision_date'),case.get('doc_date'),.88,'date',"Date de la pièce. Elle n'est jamais utilisée comme exercice fiscal par défaut.")
    add('fiscal_years','Exercice(s) fiscal(aux) concerné(s) — à confirmer',structured.get('fiscal_years'),case.get('fiscal_years'),.72,'text',"Proposition tirée de passages à contexte fiscal explicite. Vérifier les pages et séparer date du courrier, année de contrôle, historique Nexus et exercice litigieux.")
    add('service','Service / direction opérationnelle',structured.get('service'),case.get('service'),.76,'text',"L'en-tête générique « Direction générale des Finances publiques » et l'adresse postale sont exclus.")
    add('sie','SIE / poste comptable',structured.get('sie'),case.get('sie'),.82)
    add('inspector','Inspecteur / correspondant',structured.get('inspector'),case.get('inspector'),.78)
    add('phase','Étape / round',structured.get('stage_code') or 'non_qualifie',case.get('phase'),structured.get('stage_confidence') or .72,'stage',structured.get('stage_basis') or '',structured.get('stage_options') or STAGE_OPTIONS)
    out=structured.get('overall_outcome')
    out_conf=ip.get('confidence') if ip and ip.get('outcome')==out else (.72 if out in {'en_cours','contentieux'} else .60)
    add('outcome','Issue IP BOX proposée',out,case.get('outcome'),out_conf,'outcome',ip.get('analysis_note') or 'Issue IP BOX uniquement ; CIR/CII restent des sujets distincts.')
    proposed=rows("SELECT * FROM evidence_proposals WHERE document_id=? ORDER BY confidence DESC,page_no,id",(did,))
    pending=[x for x in proposed if x.get('status')=='proposed']
    financial=structured.get('financial_candidates') or []
    favorable=out in {'favorable','favorable_partiel'}
    process=_procedure_from_stage(structured.get('stage_code'))
    learning_label='Motifs défavorables'
    if process=='reclamation_contentieuse':learning_label='Motifs de rejet de la RPC'
    elif process in {'controle_fiscal','dic'}:learning_label='Motifs de rectification / risque à qualifier'
    elif process=='contentieux':learning_label='Motifs défavorables à rattacher au contentieux'
    success_profile={}
    if favorable:
        success_profile={
          'mode':'success_profile','title':'Apprentissage de succès proposé',
          'principle':"Un succès n'alimente pas un motif de risque. Il documente le parcours, le délai, l'administration et le niveau d'enjeu.",
          'sie':structured.get('sie') or case.get('sie') or '',
          'stage':structured.get('stage_code') or case.get('phase') or '',
          'decision_date':structured.get('decision_date') or case.get('doc_date') or '',
          'fiscal_years':structured.get('fiscal_years') or case.get('fiscal_years') or '',
          'financial_candidates':financial[:8]
        }
    default_motifs=["Originalité / droit d'auteur","R&D éligible","Nexus / lien dépenses-actif","Nature des revenus / concession","Ventilation des revenus","Justificatifs / traçabilité","Calculs / cohérence chiffrée","Formel / procédure"]
    learned=[str(x.get('category') or '').strip() for x in rows("SELECT DISTINCT category FROM motif_observations WHERE COALESCE(category,'')<>'' ORDER BY category") if str(x.get('category') or '').strip()]
    motif_categories=list(dict.fromkeys(default_motifs+learned))
    return {
      'review_status':analysis_row.get('review_status') or 'auto',
      'info_proposals':info,
      'fiscal_scope_evidence':(structured.get('fiscal_scope') or {}),
      'info_pending':sum(1 for x in info if x['status']=='proposed'),
      'evidence_pending':len(pending),
      'evidence_high_confidence':sum(1 for x in pending if float(x.get('confidence') or 0)>=.78),
      'financial_candidates':financial[:12],
      'financial_semantics':structured.get('financial_semantics') or {},
      'learning_label':learning_label,
      'stage_options':structured.get('stage_options') or STAGE_OPTIONS,
      'rejection_motifs':structured.get('rejection_motifs') or [],
      'motif_categories':motif_categories,
      'success_profile':success_profile,
      'next_step':"Confirmer les métadonnées, puis valider uniquement les motifs réellement appliqués et sourcés. Chaque motif confirmé doit conserver un passage précis de la pièce."
    }

def dashboard():
    stats=row('''SELECT COUNT(*) cases,SUM(validated) validated,COUNT(DISTINCT family_id) evidence_families,COUNT(DISTINCT NULLIF(inspector,'')) inspectors,COUNT(DISTINCT NULLIF(sie,'')) sies FROM cases''') or {}
    src=row('SELECT COUNT(*) n,COUNT(DISTINCT family_id) families FROM source_records') or {'n':0,'families':0}
    queue=row("SELECT COUNT(*) n FROM evidence_proposals WHERE status='proposed'") or {'n':0}
    cand=row("SELECT COUNT(*) n FROM learning_candidates WHERE status='candidate'") or {'n':0}
    cards=row('SELECT COUNT(*) n FROM knowledge_cards WHERE validated=1') or {'n':0}
    events=row('SELECT COUNT(*) n FROM case_events') or {'n':0}
    signals=rows("""SELECT * FROM learning_signals WHERE scope_type='global' ORDER BY CASE evidence_tier WHEN 'Tendance renforcée' THEN 4 WHEN 'Tendance documentée' THEN 3 WHEN 'Signal répété' THEN 2 WHEN 'Cas documenté isolé' THEN 1 ELSE 0 END DESC, support_families DESC, prevalence DESC LIMIT 8""")
    recent=rows('SELECT * FROM cases ORDER BY COALESCE(doc_date,created_at) DESC LIMIT 8')
    status=rows('SELECT status,COUNT(*) n FROM source_records GROUP BY status ORDER BY n DESC LIMIT 8')
    return {'stats':stats,'source_records':src,'review_queue':queue['n'],'learning_queue':cand['n'],'knowledge_cards':cards['n'],'events':events['n'],'signals':signals,'recent':recent,'tracker_status':status}

def case_detail(cid):
    c=row('SELECT c.*,f.company_display family_company,f.siren family_siren FROM cases c LEFT JOIN case_families f ON f.id=c.family_id WHERE c.id=?',(cid,))
    if not c:return None
    c['canonical_region']=_case_region(c)
    c['motifs']=rows("SELECT * FROM motif_observations WHERE case_id=? ORDER BY CASE importance WHEN 'Principal' THEN 0 ELSE 1 END,id",(cid,))
    c['documents']=rows('SELECT id,filename,page_count,extraction_mode,analysis_status,imported_at FROM documents WHERE case_id=? ORDER BY imported_at DESC',(cid,))
    c['evidence']=rows("SELECT * FROM evidence_proposals WHERE case_id=? ORDER BY CASE status WHEN 'proposed' THEN 0 WHEN 'confirmed' THEN 1 ELSE 2 END,page_no,id",(cid,))
    c['pending_count']=sum(1 for x in c['evidence'] if x['status']=='proposed')
    if c.get('family_id'):
        c['timeline']=rows('SELECT * FROM case_events WHERE family_id=? ORDER BY CASE WHEN event_date="" THEN 1 ELSE 0 END,event_date,id',(c['family_id'],))[-20:]
        c['arguments']=rows('SELECT * FROM argument_nodes WHERE family_id=? ORDER BY id',(c['family_id'],))
    else:c['timeline']=[];c['arguments']=[]
    return c

def parse_multipart(h):
    ctype=h.headers.get('Content-Type','');length=int(h.headers.get('Content-Length','0'));body=h.rfile.read(length)
    raw=b'Content-Type: '+ctype.encode()+b'\r\nMIME-Version: 1.0\r\n\r\n'+body;msg=BytesParser(policy=default).parsebytes(raw);fields={};files=[]
    if not msg.is_multipart():return fields,files
    for part in msg.iter_parts():
        name=part.get_param('name',header='content-disposition');fn=part.get_filename();payload=part.get_payload(decode=True) or b''
        if fn:files.append({'field':name,'filename':Path(fn).name,'content':payload,'content_type':part.get_content_type()})
        elif name:fields[name]=payload.decode(part.get_content_charset() or 'utf-8',errors='replace')
    return fields,files

def diagnostics():
    tests=[]
    def add(name,ok,detail,blocking=True):tests.append({'name':name,'ok':bool(ok),'detail':str(detail),'blocking':blocking})
    add('Python >= 3.10',sys.version_info>=(3,10),sys.version.split()[0]);add('SQLite',True,sqlite3.sqlite_version)
    try:
        with db() as con:con.execute('SELECT 1').fetchone();con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('last_doctor','ok')")
        add('Base SQLite lecture/écriture',True,DB_PATH)
    except Exception as e:add('Base SQLite lecture/écriture',False,e)
    add('Dossier data inscriptible',os.access(ROOT/'data',os.W_OK),ROOT/'data')
    try:
        from . import pdf_engine;add('Moteur PDF local',True,'pypdf embarqué')
    except Exception as e:add('Moteur PDF local',False,e)
    try:
        from . import xlsx_engine;add('Moteur XLSX local',True,'lecteur OOXML embarqué - sans Excel/OpenPyXL')
    except Exception as e:add('Moteur XLSX local',False,e)
    # Fast capability probe. Unlike the old diagnostic, this does not claim OCR is
    # operational merely because a Python package imports: it verifies the external
    # Tesseract executable and/or a constructible RapidOCR engine. A full inference
    # test is available through `main.py --ocr-doctor` / TESTER_OCR.bat.
    try:
        osr=engine_status(deep=True)
        engines=[]
        if osr.get('tesseract',{}).get('available'):
            t=osr['tesseract'];engines.append(f"Tesseract {t.get('version','')} · {t.get('language','')}")
        if osr.get('rapidocr',{}).get('available'):
            engines.append(osr['rapidocr'].get('kind') or 'RapidOCR')
        ocr_ok=bool(osr.get('ok'))
        ocr_detail=(' + '.join(engines) if engines else 'Aucun moteur OCR exécutable') + (' · PyMuPDF OK' if osr.get('pymupdf',{}).get('available') else ' · PyMuPDF absent')
    except Exception as e:
        ocr_ok=False;ocr_detail=f'Diagnostic OCR impossible : {e}'
    add('OCR local pour scans',ocr_ok,ocr_detail,blocking=False)
    # Portability checks specifically catch the historical 404 caused by build-machine paths.
    pdf_rows=rows('SELECT id,filename,stored_path FROM documents'); pdf_missing=[]; pdf_bad=[]
    for d in pdf_rows:
        p=_resolve_storage_path(d.get('stored_path'),d.get('filename'),DOCS)
        if not p: pdf_missing.append(d.get('filename'))
        else:
            try:
                with p.open('rb') as pdf:
                    if pdf.read(5)!=b'%PDF-':pdf_bad.append(d.get('filename'))
            except Exception:pdf_bad.append(d.get('filename'))
    add('Pièces PDF accessibles',not pdf_missing and not pdf_bad,f"{len(pdf_rows)-len(pdf_missing)-len(pdf_bad)}/{len(pdf_rows)} PDF accessibles" + (f" · absents: {pdf_missing[:3]} — noms de fichiers probablement altérés à l'extraction du ZIP : voir docs/DEPANNAGE.md" if pdf_missing else '') + (f" · illisibles: {pdf_bad[:3]}" if pdf_bad else ''),blocking=False)
    xls_rows=rows("SELECT id,filename,stored_path FROM source_files WHERE LOWER(filename) LIKE '%.xlsx' OR LOWER(filename) LIKE '%.xlsm'"); xls_missing=[]; xls_bad=[]
    for x in xls_rows:
        p=_resolve_storage_path(x.get('stored_path'),x.get('filename'),SOURCES)
        if not p:xls_missing.append(x.get('filename'))
        else:
            try:
                if p.read_bytes()[:2]!=b'PK':xls_bad.append(x.get('filename'))
            except Exception:xls_bad.append(x.get('filename'))
    add('Sources XLSX accessibles',not xls_missing and not xls_bad,f"{len(xls_rows)-len(xls_missing)-len(xls_bad)}/{len(xls_rows)} classeur(s) accessibles",blocking=False)
    priority_rows=rows("SELECT id,filename,stored_path FROM source_files WHERE source_type='priority_tracker'");priority_missing=[]
    for x in priority_rows:
        if not _resolve_storage_path(x.get('stored_path'),x.get('filename'),SOURCES):priority_missing.append(x.get('filename'))
    add('Suivi opérationnel prioritaire accessible',not priority_missing,f"{len(priority_rows)-len(priority_missing)}/{len(priority_rows)} source(s) accessible(s)",blocking=False)
    geo=row("""SELECT COUNT(*) total,
        SUM(CASE WHEN learning_region<>'' THEN 1 ELSE 0 END) resolved,
        SUM(CASE WHEN geo_status='conflict' THEN 1 ELSE 0 END) conflict,
        SUM(CASE WHEN geo_status='unresolved' THEN 1 ELSE 0 END) unresolved,
        SUM(CASE WHEN geo_status='multi_regional' THEN 1 ELSE 0 END) multi_regional,
        SUM(CASE WHEN geo_status='national' THEN 1 ELSE 0 END) national
        FROM source_records""") or {}
    add('Géographie prudente',True,f"{int(geo.get('resolved') or 0)}/{int(geo.get('total') or 0)} lignes rattachées à une région · {int(geo.get('conflict') or 0)} conflit(s) · {int(geo.get('unresolved') or 0)} non localisée(s) · {int(geo.get('national') or 0)} nationale(s) ; aucune n'est forcée dans le learning régional")
    counts={t:row(f'SELECT COUNT(*) n FROM {t}')['n'] for t in ['cases','case_families','source_records','case_events','argument_nodes','motif_observations','knowledge_cards','learning_signals','learning_candidates','jurisprudence']}
    # Seuls les prérequis techniques bloquent le démarrage. Un fichier introuvable (PDF, classeur) ou l'absence d'OCR
    # est un avertissement : l'application reste utilisable sur les données de la base.
    blocking=[t for t in tests if t.get('blocking',True)]
    warnings=[{'name':t['name'],'detail':t['detail']} for t in tests if not t['ok'] and not t.get('blocking',True)]
    return {'ok':all(t['ok'] for t in blocking),'warnings':warnings,'root':str(ROOT),'db':str(DB_PATH),'tests':tests,'counts':counts,'geography':geo}

def make_governance_db_snapshot(tag='governance'):
    import datetime
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    target=BACKUPS/f'ipbox_{re.sub(r"[^a-z0-9_-]+","_",str(tag).lower())}_{stamp}.db'
    src=sqlite3.connect(DB_PATH);dst=sqlite3.connect(target)
    try: src.backup(dst)
    finally:
        dst.close();src.close()
    return target

def make_backup():
    import datetime
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S');target=BACKUPS/f'ipbox_backup_{stamp}.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        if DB_PATH.exists():z.write(DB_PATH,'data/ipbox.db')
        for folder,name in [(DOCS,'documents'),(SOURCES,'sources')]:
            for p in folder.glob('*'):
                if p.is_file():z.write(p,f'data/{name}/{p.name}')
    return target

def jurisprudence_insights():
    groups={}
    for j in rows('SELECT * FROM jurisprudence ORDER BY decision_date DESC'):
        try:themes=json.loads(j.get('themes_json') or '[]')
        except Exception:themes=[]
        for theme in themes:
            g=groups.setdefault(theme,{'theme':theme,'decisions':0,'favorable':0,'defavorable':0,'neutral':0,'latest_date':'','codes':[],'examples':[]});g['decisions']+=1;side=(j.get('side') or 'neutral').lower()
            if 'fav' in side and 'defav' not in side:g['favorable']+=1
            elif 'defav' in side:g['defavorable']+=1
            else:g['neutral']+=1
            if (j.get('decision_date') or '')>g['latest_date']:g['latest_date']=j.get('decision_date') or ''
            g['codes'].append(j.get('code'))
            if len(g['examples'])<3:g['examples'].append({'code':j.get('code'),'title':j.get('title'),'idea':j.get('idea'),'solution':j.get('solution'),'side':j.get('side'),'date':j.get('decision_date')})
    return {'themes':sorted(groups.values(),key=lambda x:(x['decisions'],x['latest_date']),reverse=True),'method_note':"Couverture du corpus jurisprudentiel ; le volume n'est pas un vote doctrinal."}


# ---------------------------------------------------------------------------
# Exploration layer: themes, drill-down documentation and regional map.
# ---------------------------------------------------------------------------
REGION_ORDER=[
    'Bretagne','Normandie','Hauts-de-France','Île-de-France','Grand Est',
    'Pays de la Loire','Centre-Val de Loire','Bourgogne-Franche-Comté',
    'Nouvelle-Aquitaine','Auvergne-Rhône-Alpes','Provence-Alpes-Côte d’Azur',
    'Occitanie','Corse','Guadeloupe','Martinique','Guyane','La Réunion','Mayotte'
]

REGION_DOC={
    'title':'Apprentissages régionaux — méthode',
    'summary':"La région d'apprentissage est le territoire administratif réellement rattachable au dossier. Le siège physique d'une direction multi-régionale n'est jamais utilisé seul.",
    'rules':[
        "Les apprentissages régionaux proviennent uniquement des motifs confirmés dans des PDF validés.",
        "Les lignes Excel enrichissent la population, le SIE/service, la géographie et les pistes d'analyse ; lorsqu'aucun PDF n'est rapproché elles sont affichées en rouge : SOURCE = SUIVI.",
        "Les doublons multi-exercices sont neutralisés par famille indépendante.",
        "Une DIRCOFI couvrant plusieurs régions (Nord, Centre-Est, Centre-Ouest, Sud-Est/Outre-mer) reste NON ATTRIBUÉE si aucun SIE, département, ville, tribunal ou élément documentaire local ne permet de choisir la région.",
        "Le niveau de preuve reste distinct de l'indice de vigilance. L'indice régional 0–100 est explicable et utilise uniquement les PDF défavorables : borne basse de Wilson, poids des motifs principaux, diversité indépendante et spécificité locale lorsque testable.",
        "La localisation physique d'un siège administratif est conservée séparément de la région utilisée pour l'apprentissage."
    ]
}

THEME_DOCS={
    "Originalité / droit d'auteur": "Preuve du caractère original du logiciel : apport intellectuel propre, choix de conception et éléments techniques qui dépassent une simple description fonctionnelle.",
    "Nature des revenus / concession": "Qualification des revenus rattachables au droit d'utilisation ou à la concession de l'actif incorporel et séparation des prestations accessoires.",
    "Ventilation des revenus": "Méthode d'allocation des revenus mixtes entre composantes éligibles et non éligibles, avec données sources auditables et méthode reproductible.",
    "R&D éligible": "Démonstration de la nature R&D des travaux rattachés à l'actif : état de l'art, verrous, démarche systématique, résultats et ressources.",
    "Nexus / lien dépenses-actif": "Traçabilité entre dépenses, travaux et actif éligible, ainsi que règles d'inclusion/exclusion du ratio Nexus.",
    "Justificatifs / traçabilité": "Qualité de la piste d'audit documentaire : pièces, annexes, contrats, factures, pointages et rapprochements permettant de reproduire l'analyse.",
    "Calculs / cohérence chiffrée": "Robustesse des calculs IP BOX : raccordement comptable, cohérence des agrégats, charges incluses et formules reproductibles.",
    "Formel / procédure": "Recevabilité, option, chronologie déclarative, délais et articulation réclamation / contrôle / contentieux."
}

HELP_DOCS={
    'overview':{
        'title':'Comment lire IPBox Case Intelligence',
        'body':[
            "Chaque chiffre est un point d'entrée. Un clic doit conduire au détail, aux dossiers sources ou à la méthode de calcul.",
            "Le moteur distingue quatre couches : source brute, observation confirmée, signal calculé et apprentissage humain validé.",
            "Un signal statistique n'est jamais automatiquement une règle métier. Il doit rester traçable jusqu'aux dossiers et pièces qui le soutiennent.",
            "Les profils Inspecteur / SIE / Service / Région sont comparés au corpus pair afin d'éviter de confondre fréquence générale et spécificité locale."
        ]
    },
    'signals':{
        'title':'Niveaux de preuve et comparaison',
        'body':[
            "Unité statistique = famille de dossier indépendante ; plusieurs exercices ou pièces d'une même famille ne gonflent pas le support.",
            "Le niveau documentaire est une règle lisible : 1 famille = cas isolé ; 2 = signal répété ; 3+ = tendance documentée ; 5+ avec diversité de sources = tendance renforcée.",
            "La fréquence observée est accompagnée d'un intervalle de Wilson à 95 %. Pour la région uniquement, un indice de vigilance 0–100 est affiché en plus, avec ses 4 composantes et des plafonds stricts lorsque l'échantillon est faible.",
            "La comparaison locale vs pairs n'est qualifiée qu'à partir de 3 familles locales et 5 familles dans le corpus pair ; sinon elle est explicitement 'non testable'.",
            "Inspecteur, SIE, service et région sont des périmètres imbriqués : leurs valeurs ne sont jamais additionnées. Le scoring synthétique est réservé à la région et ne double-compte donc aucun niveau inférieur.",
            "Les suivis Excel restent séparés : ils peuvent faire apparaître une piste en rouge mais n'augmentent jamais le niveau de preuve."
        ]
    },
    'themes':{
        'title':'Classement des motifs par thème',
        'body':[
            "Un thème regroupe plusieurs sous-motifs juridiquement ou opérationnellement proches.",
            "Le détail d'un thème affiche les sous-motifs, les dossiers sources, les régions, les signaux, les apprentissages validés et la jurisprudence reliée.",
            "Les occurrences sont comptées à la fois en observations, dossiers et familles pour éviter qu'un même dossier multi-exercices ne domine artificiellement le corpus."
        ]
    },
    'regions':REGION_DOC,
    'learning':{
        'title':'Learning Lab',
        'body':[
            "Le moteur calcule des candidats d'apprentissage, mais seul un consultant peut les promouvoir en cartes de connaissance.",
            "Une carte validée conserve sa portée (inspecteur, SIE, service ou global), ses dossiers sources et sa recommandation opérationnelle.",
            "La généralisation doit tenir compte des contre-exemples, de la taille de l'échantillon et de la présence du même motif dans des familles indépendantes."
        ]
    },
    'trackers':{
        'title':'Trackers vs preuves',
        'body':[
            "Les fichiers de suivi servent à reconstruire le portefeuille, les statuts et les trajectoires.",
            "Ils ne sont pas assimilés à une décision administrative ou à une pièce probante tant que le document source n'est pas disponible et validé.",
            "Cette séparation évite qu'un libellé opérationnel court devienne une pseudo-règle juridique."
        ]
    },
    'playbook':{
        'title':'Argumentaire adaptatif',
        'body':[
            "L'argumentaire affiche le contexte Inspecteur → SIE → Service → Région → Global → Jurisprudence, mais n'additionne pas ces niveaux entre eux.",
            "La priorité est une bande explicite (À vérifier / À sécuriser / À sécuriser en priorité) fondée sur le niveau documentaire, la récurrence et, si l'échantillon le permet, la comparaison aux pairs.",
            "Les preuves proposées sont des points de contrôle à préparer, pas des conclusions automatiques sur l'éligibilité."
        ]
    }
}

def _juris_theme_matches(theme):
    wanted=JURIS_THEME_MAP.get(theme,set())
    out=[]
    for j in rows('SELECT * FROM jurisprudence ORDER BY decision_date DESC'):
        try: tags=set(json.loads(j.get('themes_json') or '[]'))
        except Exception: tags=set()
        if wanted & tags: out.append(j)
    return out[:12]

def theme_catalog():
    themes=[]
    cats=rows("SELECT category,COUNT(*) observations,COUNT(DISTINCT case_id) cases,SUM(CASE WHEN importance='Principal' THEN 1 ELSE 0 END) principal_mentions,MAX(id) last_observation_id FROM motif_observations WHERE human_status='confirmed' GROUP BY category ORDER BY cases DESC,observations DESC,category")
    all_cases={c['id']:c for c in rows('SELECT * FROM cases WHERE validated=1')}
    for x in cats:
        theme=x['category']; case_ids=[r['case_id'] for r in rows("SELECT DISTINCT case_id FROM motif_observations WHERE human_status='confirmed' AND category=?",(theme,))]
        fams=set(); regs=Counter(); inspectors=set(); sies=set(); latest=''
        for cid in case_ids:
            c=all_cases.get(cid)
            if not c: continue
            fams.add(c.get('family_id') or cid);regs[_case_region(c)]+=1
            if c.get('inspector'):inspectors.add(c['inspector'])
            if c.get('sie'):sies.add(c['sie'])
            latest=max(latest,c.get('doc_date') or '')
        top_region=regs.most_common(1)[0][0] if regs else ''
        themes.append({**x,'theme':theme,'families':len(fams),'regions':len([k for k in regs if k!='Non localisé']),'inspectors':len(inspectors),'sies':len(sies),'latest_date':latest,'top_region':top_region,'description':THEME_DOCS.get(theme,''),'proof_count':len(PROOFS.get(theme,[]))})
    return {'themes':themes,'methodology':HELP_DOCS['themes']}

def theme_detail(theme,scope_type='global',scope_value=''):
    if not theme:return None
    obs=rows("""SELECT m.*,c.company,c.asset,c.doc_date,c.document_type,c.family_id,c.outcome,c.source_quality,c.evidence_weight c_weight
               FROM motif_observations m JOIN cases c ON c.id=m.case_id
               WHERE m.human_status='confirmed' AND m.category=? ORDER BY c.doc_date DESC,m.id""",(theme,))
    if not obs:return None
    case_map={}
    region_counter=Counter();sub=defaultdict(lambda:{'submotive':'','observations':0,'cases':set(),'families':set(),'principal':0,'examples':[]})
    for o in obs:
        cid=o['case_id'];case_map.setdefault(cid,{'id':cid,'company':o['company'],'asset':o['asset'],'doc_date':o['doc_date'],'document_type':o['document_type'],'family_id':o['family_id'],'outcome':o['outcome'],'source_quality':o['source_quality'],'facts':[]})
        case_map[cid]['facts'].append({'submotive':o['submotive'],'importance':o['importance'],'fact':o['fact'],'pages':o['pages'],'source_file':o['source_file']})
        c=row('SELECT * FROM cases WHERE id=?',(cid,)) or {}
        region_counter[_case_region(c)]+=1
        k=o['submotive'] or 'À qualifier';g=sub[k];g['submotive']=k;g['observations']+=1;g['cases'].add(cid);g['families'].add(o['family_id'] or cid);g['principal']+=1 if o.get('importance')=='Principal' else 0
        if len(g['examples'])<3:g['examples'].append({'case_id':cid,'company':o['company'],'fact':o['fact'],'pages':o['pages']})
    submotives=[]
    for g in sub.values():submotives.append({'submotive':g['submotive'],'observations':g['observations'],'cases':len(g['cases']),'families':len(g['families']),'principal':g['principal'],'examples':g['examples']})
    submotives.sort(key=lambda z:(z['families'],z['principal'],z['observations']),reverse=True)
    signals=rows('''SELECT * FROM learning_signals WHERE theme=? ORDER BY CASE scope_type WHEN 'inspector' THEN 1 WHEN 'sie' THEN 2 WHEN 'service' THEN 3 WHEN 'region' THEN 4 ELSE 5 END, CASE evidence_tier WHEN 'Tendance renforcée' THEN 4 WHEN 'Tendance documentée' THEN 3 WHEN 'Signal répété' THEN 2 WHEN 'Cas documenté isolé' THEN 1 ELSE 0 END DESC, support_families DESC''',(theme,))
    selected_signal=None
    for s in signals:
        if s['scope_type']==scope_type and (scope_type=='global' or s['scope_value']==scope_value): selected_signal=s;break
    case_ids=set(case_map)
    cards=[]
    for c in rows('SELECT * FROM knowledge_cards WHERE validated=1 ORDER BY updated_at DESC'):
        ids={x.strip() for x in (c.get('source_case_ids') or '').split(',') if x.strip()}
        text=' '.join([c.get('title') or '',c.get('observation') or '',c.get('recommendation') or '']).lower()
        if ids & case_ids or theme.lower().split('/')[0].strip() in text:cards.append(c)
    regions=[{'region':k,'cases':v} for k,v in region_counter.most_common()]
    cases=list(case_map.values())
    return {'theme':theme,'description':THEME_DOCS.get(theme,''),'proofs':PROOFS.get(theme,[]),'summary':{'observations':len(obs),'cases':len(cases),'families':len({x.get('family_id') or x['id'] for x in cases}),'principal':sum(1 for x in obs if x.get('importance')=='Principal'),'regions':len([x for x in region_counter if x!='Non localisé'])},'submotives':submotives,'cases':cases,'regions':regions,'signals':signals[:30],'selected_signal':selected_signal,'knowledge_cards':cards[:12],'jurisprudence':_juris_theme_matches(theme),'methodology':HELP_DOCS['themes']}

def help_doc(topic='overview'):
    return HELP_DOCS.get(topic,HELP_DOCS['overview'])


def sources_summary():
    return {'by_source':rows('SELECT source_name,COUNT(*) records,COUNT(DISTINCT family_id) families FROM source_records GROUP BY source_name ORDER BY records DESC'),'files':rows('SELECT * FROM source_files ORDER BY imported_at DESC'),'quality':rows('SELECT source_quality,COUNT(*) n FROM source_records GROUP BY source_quality ORDER BY n DESC')}


# ---------------------------------------------------------------------------
# Trustworthy geography, tracker/PDF separation and transparent evidence.
# ---------------------------------------------------------------------------
def _resolve_storage_path(stored_path,filename='',folder=None):
    """Resolve stored paths portably, including legacy absolute build-machine paths."""
    folder=folder or DOCS
    raw=Path(str(stored_path or ''))
    candidates=[]
    if raw.is_absolute(): candidates.append(raw)
    else: candidates.append(ROOT/raw)
    if filename:
        candidates += [folder/filename]
        candidates += list(folder.glob('*_'+Path(filename).name))
    if raw.name:
        candidates += [folder/raw.name]
        # Portable recovery for legacy ZIPs where Windows extracted an accented
        # suffix with a different codepage. Seed files always start with a stable
        # ASCII hash prefix (e.g. seed_7dc7ea62108d_), so match on that prefix
        # rather than trusting the human-readable suffix.
        # Documents importés : « <16 hexadécimaux>_nom.pdf ». Le préfixe est de l'ASCII pur : il retrouve le fichier
        # quelle que soit la façon dont l'outil d'extraction (Explorateur Windows, page de code OEM 437/850) a altéré les accents.
        h=re.match(r'^([0-9a-fA-F]{16})_',raw.name) or re.match(r'^([0-9a-fA-F]{16})_',Path(filename or '').name)
        if h: candidates += sorted(folder.glob(h.group(1)+'_*'))
        m=re.match(r'^(seed_[0-9a-fA-F]{12}_|doc_[0-9a-fA-F]{12,64}\.)', raw.name)
        if m:
            prefix=m.group(1)
            if prefix.endswith('.'):
                candidates += list(folder.glob(prefix[:-1]+'*'))
            else:
                candidates += list(folder.glob(prefix+'*'))
    # Last-resort filename recovery: compare a de-mojibaked/ASCII-normalized
    # form. This keeps old packages readable without mutating the database.
    def _portable_name(x):
        import unicodedata
        t=str(x or '')
        for enc in ('cp437','cp850','cp1252','latin1'):
            try:
                cand=t.encode(enc).decode('utf-8')
                if cand!=t: t=cand
            except Exception:
                pass
        t=unicodedata.normalize('NFKD',t)
        return ''.join(ch for ch in t if not unicodedata.combining(ch)).casefold()
    target_names={_portable_name(filename),_portable_name(raw.name)}-{''}
    if target_names:
        try:
            for existing in folder.iterdir():
                if existing.is_file() and _portable_name(existing.name) in target_names:
                    candidates.append(existing)
        except Exception:
            pass
    for c in candidates:
        try:
            if c.exists() and c.is_file(): return c.resolve()
        except Exception: pass
    return None

def _case_region(c):
    return (c.get('learning_region') or '').strip() or 'Non localisé'

def _learning_adverse_where(alias='c'):
    return f"{alias}.validated=1 AND COALESCE({alias}.outcome,'')='defavorable' AND COALESCE({alias}.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin') AND EXISTS (SELECT 1 FROM motif_observations mx WHERE mx.case_id={alias}.id AND mx.human_status='confirmed')"


def _case_document_id(case_id,source_file=''):
    if source_file:
        d=row("SELECT id,filename FROM documents WHERE case_id=? AND filename=? ORDER BY id LIMIT 1",(case_id,source_file))
        if d:return d
    return row("SELECT id,filename FROM documents WHERE case_id=? ORDER BY CASE analysis_status WHEN 'ready' THEN 0 ELSE 1 END,id LIMIT 1",(case_id,))


CARD_TITLE_THEMES={
    'Originalité : les fonctionnalités ne suffisent pas':{"Originalité / droit d'auteur"},
    'Originalité ≠ innovation':{"Originalité / droit d'auteur"},
    'R&D / Nexus : deuxième filtre autonome':{'R&D éligible','Nexus / lien dépenses-actif'},
    'CII / innovation ne sécurise pas le Nexus':{'Nexus / lien dépenses-actif'},
    'Le contrat et la facture doivent matérialiser le revenu éligible':{'Nature des revenus / concession'},
    'Une clé de ventilation non documentée est vulnérable':{'Ventilation des revenus'},
    'Traçabilité : les annexes manquantes deviennent un motif de fond':{'Justificatifs / traçabilité'},
    'Les erreurs de calcul fragilisent même un dossier argumenté':{'Calculs / cohérence chiffrée'},
    "La régularisation de l'option n'est pas nécessairement le point bloquant":{'Formel / procédure'},
    'Réclamation conservatoire : prévoir la régularisation documentaire':{'Formel / procédure','Justificatifs / traçabilité'},
    'Pierre REVERDY : grille cohérente sur deux décisions':set(),
    'DIRCOFI Sud-Est : contrôle quantitatif poussé':{'Calculs / cohérence chiffrée'},
    "Primo-option vs cessation : reconstruire l'historique avant l'argument juridique":{'Formel / procédure'},
    "Originalité : la preuve doit descendre au code et à l'architecture":{"Originalité / droit d'auteur"},
    'Nexus : ne pas revendiquer une dérogation globale contre sa propre analytique':{'Nexus / lien dépenses-actif'},
    'R&D IP BOX : démonstration autonome, pas simple renvoi au CIR':{'R&D éligible'}
}
CARD_THEME_TOKENS={
    "Originalité / droit d'auteur":['originalit','architecture'],
    'R&D éligible':['r&d','recherche','incertitude'],
    'Nexus / lien dépenses-actif':['nexus','lien direct'],
    'Justificatifs / traçabilité':['justific','traçabil','annexe'],
    'Calculs / cohérence chiffrée':['calcul','chiffr','reperformance'],
    'Nature des revenus / concession':['contrat','facture','redevance','concession'],
    'Ventilation des revenus':['ventilation','répartition','allocation','clé'],
    'Formel / procédure':['option','réclamation','rpc','procédure','primo','cessation','prescription']
}

def _cards_for_theme_and_cases(theme,case_ids,limit=10):
    case_ids=set(case_ids); out=[]; tokens=CARD_THEME_TOKENS.get(theme,[])
    for k in rows("SELECT * FROM knowledge_cards WHERE validated=1 ORDER BY CASE WHEN origin LIKE 'human%' THEN 0 ELSE 1 END,updated_at DESC"):
        title=k.get('title') or ''
        explicit=CARD_TITLE_THEMES.get(title)
        if explicit is not None:
            semantic=theme in explicit
        else:
            text=' '.join([title,k.get('observation') or '',k.get('recommendation') or '']).lower()
            semantic=any(t in text for t in tokens)
        if not semantic: continue
        src={x.strip() for x in (k.get('source_case_ids') or '').split(',') if x.strip()}
        if (src & case_ids) or not src or k.get('scope_type')=='global':out.append(k)
        if len(out)>=limit:break
    return out

def _region_human_cards(region_case_ids,region,limit=20):
    region_case_ids=set(region_case_ids); out=[]
    for k in rows("SELECT * FROM knowledge_cards WHERE validated=1 ORDER BY CASE WHEN origin LIKE 'human%' THEN 0 ELSE 1 END,updated_at DESC"):
        src={x.strip() for x in (k.get('source_case_ids') or '').split(',') if x.strip()}
        if (src & region_case_ids) or (k.get('scope_type')=='region' and k.get('scope_value')==region):out.append(k)
        if len(out)>=limit:break
    return out


def _years_from_text(text):
    vals=[]
    for y in re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(text or '')):
        if y not in vals: vals.append(y)
    return vals


def _group_tracker_records(records):
    """Aggregate Excel rows into one visible dossier/family while keeping audit links.

    V8.6 canonicalizes repeated exports *before* building the family card. Raw IDs are
    kept so theme/event audit links still point to every underlying tracker row.
    """
    records = canonical_source_records(records)
    # Bulk-load audit links once. V8.7 executed two SQLite queries per raw source row
    # (themes + events), which made the regional/import screens scale linearly with duplicates.
    all_raw_ids=sorted({int(rid) for r in records for rid in (r.get('raw_ids') or ([r.get('id')] if r.get('id') else [])) if rid})
    themes_by={} ; events_by={}
    if all_raw_ids:
        qs=','.join('?' for _ in all_raw_ids)
        for t in rows(f'SELECT source_record_id,theme FROM tracker_theme_mentions WHERE source_record_id IN ({qs})',tuple(all_raw_ids)):
            themes_by.setdefault(int(t['source_record_id']),[]).append(t.get('theme'))
        for e in rows(f'SELECT source_record_id,event_type FROM case_events WHERE source_record_id IN ({qs})',tuple(all_raw_ids)):
            events_by.setdefault(int(e['source_record_id']),[]).append(e.get('event_type'))
    grouped={}
    for r in records:
        key=r.get('family_id') or ('ROW_'+str(r.get('id')))
        g=grouped.setdefault(key,{
            'family_id':r.get('family_id'),'company':r.get('company') or 'Société non renseignée','siren':r.get('siren') or '',
            'learning_region':r.get('learning_region') or '','document_state':'tracker_only','years':set(),'statuses':set(),'administrations':set(),
            'tribunals':set(),'problematic':set(),'comments':set(),'source_records':[],'themes':set(),'event_types':set(),'latest_date':'','record_count':0
        })
        g['record_count']+=1
        if r.get('siren') and not g['siren']:g['siren']=r['siren']
        for y in _years_from_text(r.get('fiscal_years')):g['years'].add(y)
        if r.get('status'):g['statuses'].add(str(r['status']).strip())
        if r.get('administration'):g['administrations'].add(str(r['administration']).strip())
        if r.get('tribunal'):g['tribunals'].add(str(r['tribunal']).strip())
        if r.get('problematic'):g['problematic'].add(str(r['problematic']).strip())
        if r.get('comments'):g['comments'].add(str(r['comments']).strip())
        blob=' '.join(str(r.get(k) or '') for k in ['status','problematic','comments']).lower()
        # Business-readable process labels, consolidated across all Excel rows of the same dossier.
        if 'dic' in blob or 'demande d’information' in blob or "demande d'information" in blob:g['event_types'].add('demande_information')
        if 'proposition de rectification' in blob or re.search(r'(^|[^a-z])pr([^a-z]|$)',blob):g['event_types'].add('proposition_rectification')
        if 'contrôle fiscal' in blob or 'controle fiscal' in blob or 'vérification' in blob or 'verification' in blob:g['event_types'].add('controle_fiscal')
        if 'rejet' in blob:g['event_types'].add('rejet_rpc')
        if 'rpc' in blob or 'réclamation' in blob or 'reclamation' in blob:g['event_types'].add('reclamation')
        if 'rii' in blob or 'requête' in blob or 'requete' in blob or 'saisine' in blob or 'tribunal' in blob:g['event_types'].add('contentieux_ta')
        if 'mémoire' in blob or 'memoire' in blob:g['event_types'].add('memoire_contentieux')
        if 'rembours' in blob or 'admission totale' in blob or 'dégrèvement' in blob or 'degrevement' in blob:g['event_types'].add('remboursement')
        if r.get('lastdate') and str(r['lastdate'])>g['latest_date']:g['latest_date']=str(r['lastdate'])
        raw_ids=r.get('raw_ids') or ([r.get('id')] if r.get('id') else [])
        for rid in raw_ids:
            for theme in themes_by.get(int(rid),[]):
                if theme:g['themes'].add(theme)
            for event_type in events_by.get(int(rid),[]):
                if event_type:g['event_types'].add(event_type)
        item={k:r.get(k) for k in ['id','fiscal_years','status','administration','problematic','comments','source_name','source_sheet','source_row','lastdate','document_state']}
        item['source_count']=int(r.get('source_count') or 1)
        item['raw_ids']=list(raw_ids)
        item['problematic_clean']=r.get('problematic_clean') or ''
        item['comments_clean']=r.get('comments_clean') or ''
        g['source_records'].append(item)
    event_labels={'demande_information':'DIC / demande d’information','proposition_rectification':'Proposition de rectification','rejet_rpc':'Rejet de réclamation','reclamation':'Réclamation contentieuse','controle_fiscal':'Contrôle fiscal','contentieux_ta':'Contentieux / TA','saisine_ta':'Saisine TA','requete_introductive':'Requête TA','memoire_contentieux':'Mémoire contentieux','memoire_administration':'Mémoire administration','memoire_contribuable':'Mémoire contribuable','remboursement':'Remboursement / admission','suivi':'Suivi'}
    out=[]
    for g in grouped.values():
        g['years']=sorted(g['years'])
        g['statuses']=sorted(g['statuses'])
        g['administrations']=sorted(g['administrations'])
        g['tribunals']=sorted(g['tribunals'])
        g['problematic']=sorted(g['problematic'])
        g['comments']=sorted(g['comments'])
        g['themes']=sorted(g['themes'])
        g['event_types']=sorted(event_labels.get(x,x) for x in g['event_types'])
        g['source_records']=sorted(g['source_records'],key=lambda x:(str(x.get('fiscal_years') or ''),int(x.get('source_row') or 0)))
        out.append(g)
    out.sort(key=lambda x:(x['company'],','.join(x['years'])))
    return out


def region_map_data():
    # Three populations are kept separate: tracker population, any PDF coverage, and the
    # adverse administrative PDF denominator used for motif learning.
    tracker=rows("""SELECT learning_region region,COUNT(*) records,COUNT(DISTINCT family_id) families,
        COUNT(DISTINCT CASE WHEN document_state='tracker_only' THEN family_id END) tracker_only_families
        FROM source_records WHERE COALESCE(learning_region,'')<>'' GROUP BY learning_region""")
    pdf=rows("""SELECT c.learning_region region,COUNT(DISTINCT c.id) cases,COUNT(DISTINCT c.family_id) families,
        COUNT(DISTINCT NULLIF(c.sie,'')) sies,COUNT(DISTINCT NULLIF(c.inspector,'')) inspectors,MAX(c.doc_date) latest_date
        FROM cases c JOIN documents d ON d.case_id=c.id
        WHERE c.validated=1 AND COALESCE(c.learning_region,'')<>'' GROUP BY c.learning_region""")
    adverse=rows(f"""SELECT c.learning_region region,COUNT(DISTINCT c.id) cases,COUNT(DISTINCT c.family_id) families
        FROM cases c WHERE COALESCE(c.learning_region,'')<>'' AND {_learning_adverse_where('c')} GROUP BY c.learning_region""")
    tmap={x['region']:x for x in tracker}; pmap={x['region']:x for x in pdf}; amap={x['region']:x for x in adverse}
    result=[]
    for reg in REGIONS:
        t=tmap.get(reg,{}) ; p=pmap.get(reg,{}) ; a=amap.get(reg,{})
        tf=int(t.get('families') or 0); pf=int(p.get('families') or 0); af=int(a.get('families') or 0)
        sigs=rows("SELECT * FROM learning_signals WHERE scope_type='region' AND scope_value=?",(reg,))
        for sig in sigs: sig['vigilance']=regional_vigilance(sig)
        sigs.sort(key=lambda x:(int(x.get('vigilance',{}).get('score') or 0),int(x.get('support_families') or 0)),reverse=True)
        regional_index=regional_overall_index(sigs,af)
        result.append({'region':reg,'pdf_cases':int(p.get('cases') or 0),'pdf_families':pf,'learning_cases':int(a.get('cases') or 0),'learning_families':af,
            'tracker_families':tf,'tracker_records':int(t.get('records') or 0),'tracker_only_families':int(t.get('tracker_only_families') or 0),
            'documentation_coverage':pf/max(1,tf),'sies':int(p.get('sies') or 0),'inspectors':int(p.get('inspectors') or 0),'latest_date':p.get('latest_date') or '',
            'top_theme':sigs[0]['theme'] if sigs else '','learnings':sigs[:4],'regional_index':regional_index})
    unresolved=row("SELECT COUNT(*) records,COUNT(DISTINCT family_id) families FROM source_records WHERE COALESCE(learning_region,'')='' AND geo_status='unresolved'") or {'records':0,'families':0}
    multi=row("SELECT COUNT(*) records,COUNT(DISTINCT family_id) families FROM source_records WHERE COALESCE(learning_region,'')='' AND geo_status='multi_regional'") or {'records':0,'families':0}
    national=row("SELECT COUNT(*) records,COUNT(DISTINCT family_id) families FROM source_records WHERE COALESCE(learning_region,'')='' AND geo_status='national'") or {'records':0,'families':0}
    conflict=row("SELECT COUNT(*) records,COUNT(DISTINCT family_id) families FROM source_records WHERE COALESCE(learning_region,'')='' AND geo_status='conflict'") or {'records':0,'families':0}
    return {'regions':result,'active_regions':sum(1 for x in result if x['pdf_families'] or x['tracker_families']),
        'pdf_families':len({r['family_id'] for r in rows("SELECT DISTINCT c.family_id FROM cases c JOIN documents d ON d.case_id=c.id WHERE c.validated=1 AND c.learning_region<>''") if r.get('family_id')}),
        'learning_families':len({r['family_id'] for r in rows(f"SELECT DISTINCT c.family_id FROM cases c WHERE c.learning_region<>'' AND {_learning_adverse_where('c')}") if r.get('family_id')}),
        'tracker_families':len({r['family_id'] for r in rows("SELECT DISTINCT family_id FROM source_records WHERE learning_region<>''") if r.get('family_id')}),
        'unresolved':unresolved,'multi_regional':multi,'national':national,'conflict':conflict,'methodology':REGION_DOC}


def region_detail(region):
    base=next((x for x in region_map_data()['regions'] if x['region']==region),None)
    if not base:return {'error':'unknown_region','region':region}
    prof=profile('region',region)
    signals=list(prof.get('signals') or [])
    for sig in signals:sig['vigilance']=regional_vigilance(sig)
    signals.sort(key=lambda x:(int(x.get('vigilance',{}).get('score') or 0),int(x.get('support_families') or 0)),reverse=True)
    themes=[]
    for sig in signals:
        theme=sig['theme']; k=int(sig.get('support_families') or 0); n=int(sig.get('scope_families') or 0)
        facts=rows(f"""SELECT c.id case_id,c.company,c.family_id,c.doc_date,c.service,c.sie,c.inspector,m.submotive,m.importance,m.fact,m.pages,m.source_file
            FROM motif_observations m JOIN cases c ON c.id=m.case_id
            WHERE m.human_status='confirmed' AND c.learning_region=? AND m.category=? AND {_learning_adverse_where('c')}
            ORDER BY CASE m.importance WHEN 'Principal' THEN 0 ELSE 1 END,c.doc_date DESC,m.id LIMIT 12""",(region,theme))
        for f in facts:
            d=_case_document_id(f['case_id'],f.get('source_file') or '')
            f['document_id']=d['id'] if d else None; f['document_filename']=d['filename'] if d else ''
        sub=rows(f"""SELECT m.submotive,COUNT(DISTINCT c.family_id) families,COUNT(*) observations,
            SUM(CASE WHEN m.importance='Principal' THEN 1 ELSE 0 END) principal
            FROM motif_observations m JOIN cases c ON c.id=m.case_id
            WHERE m.human_status='confirmed' AND c.learning_region=? AND m.category=? AND {_learning_adverse_where('c')}
            GROUP BY m.submotive ORDER BY families DESC,principal DESC,observations DESC LIMIT 8""",(region,theme))
        red_raw=rows("""SELECT s.*,t.mention_text
            FROM tracker_theme_mentions t JOIN source_records s ON s.id=t.source_record_id
            WHERE t.learning_region=? AND t.theme=? AND s.document_state='tracker_only'
            ORDER BY s.company,s.source_row LIMIT 200""",(region,theme))
        red=_group_tracker_records(red_raw)
        case_ids={f['case_id'] for f in facts}
        cards=_cards_for_theme_and_cases(theme,case_ids,8)
        lo,hi=round(100*float(sig.get('wilson_low') or 0)),round(100*float(sig.get('wilson_high') or 0))
        spec=sig.get('specificity_label') or 'Non testable — échantillon insuffisant'
        know=f"{k}/{n} famille(s) administratives défavorables documentées par PDF dans la région comportent ce motif ({sig.get('evidence_tier')}; intervalle 95 % {lo}–{hi} %)."
        if n<3:
            limit="Échantillon régional trop faible pour parler d'une pratique régionale. Il s'agit d'un signal documentaire à conserver comme point de vigilance."
        elif spec=='Concentration locale étayée':
            limit="Le motif est plus concentré localement que dans le corpus pair selon le test prévu par le moteur. Cela reste une observation de corpus, pas une doctrine opposable."
        elif spec=='Concentration locale possible':
            limit="Une concentration locale est possible, mais le niveau de preuve statistique reste insuffisant pour conclure à une pratique stabilisée."
        elif spec=='Pas de spécificité locale démontrée':
            limit="Le motif est documenté dans la région, mais le corpus ne démontre pas qu'il y soit plus spécifique que dans les autres régions."
        else:
            limit="La comparaison région/pairs n'est pas interprétable avec les tailles d'échantillon actuelles."
        proofs=PROOFS.get(theme,[])[:5]
        action=("Sécuriser en priorité : "+'; '.join(proofs[:3])+'.') if proofs else "Relire les faits sources et documenter la réponse dossier par dossier."
        if cards:
            action="Apprentissage humain déjà validé disponible. "+action
        themes.append({**sig,'theme':theme,'vigilance':sig.get('vigilance') or regional_vigilance(sig),'key_submotives':sub,'facts':facts,'tracker_leads':red,'validated_knowledge':cards,
            'recommended_proofs':proofs,'prepared_analysis':{'what_we_know':know,'what_we_cannot_conclude':limit,'practical_implication':action,
            'data_gap':f"{len(red)} dossier(s) du suivi Excel sont visibles sans PDF rapproché pour ce thème ; ils ne renforcent pas le niveau de preuve." if red else "Aucune piste tracker-only identifiée pour ce thème dans cette région."}})
    tracker_records=rows("""SELECT * FROM source_records WHERE learning_region=? ORDER BY CASE document_state WHEN 'tracker_only' THEN 0 ELSE 1 END,company,source_row LIMIT 1200""",(region,))
    tracker_fams={r.get('family_id') for r in tracker_records if r.get('family_id')}
    tracker_only_groups=_group_tracker_records([r for r in tracker_records if r.get('document_state')=='tracker_only'])
    pdf_cases=rows("""SELECT c.*, (SELECT d.id FROM documents d WHERE d.case_id=c.id ORDER BY d.id LIMIT 1) document_id,
        (SELECT d.filename FROM documents d WHERE d.case_id=c.id ORDER BY d.id LIMIT 1) document_filename
        FROM cases c WHERE c.validated=1 AND c.learning_region=? ORDER BY c.doc_date DESC""",(region,))
    pdf_fams={c.get('family_id') for c in pdf_cases if c.get('family_id')}
    human_cards=_region_human_cards({c['id'] for c in pdf_cases},region,20)
    headline_themes=[t for t in themes if int(t.get('support_families') or 0)>0][:3]
    summary_text=(f"{region} : {base['learning_families']} famille(s) PDF défavorable(s) alimentent actuellement le learning. " +
        ("Les points les plus documentés sont "+', '.join(t['theme'] for t in headline_themes)+'.' if headline_themes else "Aucun motif régional suffisamment documenté n'est encore disponible."))
    regional_index=regional_overall_index(signals,int(base.get('learning_families') or 0))
    return {'region':region,**base,'regional_index':regional_index,'regional_summary':summary_text,'themes':themes,'cases':pdf_cases,'tracker_records':tracker_records,
        'tracker_only_groups':tracker_only_groups,
        'knowledge_cards':human_cards[:20],
        'geo_sources':rows("""SELECT administration,service_address,service_city,service_postcode,geo_basis,geo_source,geo_status,COUNT(*) n
            FROM source_records WHERE learning_region=? GROUP BY administration,service_address,service_city,service_postcode,geo_basis,geo_source,geo_status ORDER BY n DESC LIMIT 50""",(region,)),
        'sies':rows("SELECT sie name,COUNT(DISTINCT family_id) count FROM cases WHERE validated=1 AND learning_region=? AND COALESCE(sie,'')<>'' GROUP BY sie ORDER BY count DESC",(region,)),
        'inspectors':rows("SELECT inspector name,COUNT(DISTINCT family_id) count FROM cases WHERE validated=1 AND learning_region=? AND COALESCE(inspector,'')<>'' GROUP BY inspector ORDER BY count DESC",(region,)),
        'services':rows("SELECT service name,COUNT(DISTINCT family_id) count FROM cases WHERE validated=1 AND learning_region=? AND COALESCE(service,'')<>'' GROUP BY service ORDER BY count DESC",(region,)),
        'warning':f"SOURCE = SUIVI EXCEL — {len(tracker_fams-pdf_fams)} famille(s) suivie(s) n'ont pas de PDF rapproché dans cette région. Elles sont affichées en rouge et n'augmentent jamais le niveau de preuve.",
        'methodology':REGION_DOC,'profile_note':prof.get('comparison_note','')}


def regional_overview():
    base=region_map_data(); active=[]
    for r in base['regions']:
        if not (r['pdf_families'] or r['tracker_families']):continue
        active.append(r)
    active.sort(key=lambda x:(x['learning_families'],x['pdf_families'],x['tracker_families']),reverse=True)
    return {**base,'regions':active,'headline':'Apprentissages par région',
        'method_note':'Le learning repose uniquement sur des positions administratives défavorables documentées par PDF et dédupliquées par famille. Les Excel enrichissent la géographie et font ressortir des pistes en rouge, sans jamais être convertis en preuve.',
        'interpretation':'Commencer par une région, puis ouvrir un thème pour lire le fait retenu, la page source, l’apprentissage humain validé et les preuves à sécuriser.'}


def geo_audit():
    groups=rows("""SELECT administration,tribunal,learning_region,location_region,service_address,service_city,service_postcode,geo_basis,geo_source,geo_status,COUNT(*) records,COUNT(DISTINCT family_id) families,COUNT(DISTINCT CASE WHEN document_state='tracker_only' THEN family_id END) tracker_only_families FROM source_records GROUP BY administration,tribunal,learning_region,location_region,service_address,service_city,service_postcode,geo_basis,geo_source,geo_status ORDER BY geo_status DESC,records DESC,administration""")
    for g in groups:
        resolved=resolve_admin_geo(administration=g.get('administration',''),tribunal=g.get('tribunal',''))
        g['territorial_regions']=resolved.get('territorial_regions',[])
        g['canonical_service']=resolved.get('canonical_service','')
        g['official_source_url']=resolved.get('source_url','')
        g['needs_review']=g.get('geo_status') in {'unresolved','multi_regional','conflict'}
    review=rows("""SELECT id,company,siren,status,administration,tribunal,source_name,source_sheet,source_row,geo_status,geo_basis,geo_source,service_city,service_postcode,learning_region,document_state
        FROM source_records WHERE COALESCE(learning_region,'')='' ORDER BY CASE geo_status WHEN 'conflict' THEN 0 WHEN 'unresolved' THEN 1 WHEN 'multi_regional' THEN 2 WHEN 'national' THEN 3 ELSE 4 END,company,source_row""")
    return {
        'items':groups,'records_needing_review':review,
        'resolved_records':sum(int(x.get('records') or 0) for x in groups if x.get('learning_region')),
        'excluded_records':sum(int(x.get('records') or 0) for x in groups if not x.get('learning_region')),
        'method_note':'Le référentiel distingue région d’apprentissage et adresse physique. Les lignes sans ancrage local fiable sont exclues du learning régional au lieu d’être forcées dans la région du siège administratif.'
    }

def _ingest_xlsx(filename,content):
    sha=hashlib.sha256(content).hexdigest();existing=row('SELECT * FROM source_files WHERE sha256=?',(sha,))
    if existing:return {'filename':filename,'duplicate':True,'source_file_id':existing['id'],'records':existing['record_count']}
    parsed=extract_source_records(content,filename)
    if any(r.get('source') in {'ONELAW_TRACKER','LEYTON_TRACKER'} for r in parsed['records']):
        raise ValueError('Utilisez la synchronisation des suivis dans la dataroom avec un profil administrateur pour prévisualiser la mise à jour.')
    target=SOURCES/f'{sha[:12]}_{Path(filename).name}';target.write_bytes(content);count=0
    with db() as con:
        sfid=con.execute('INSERT INTO source_files(filename,stored_path,sha256,record_count,source_type) VALUES(?,?,?,?,?)',(filename,str(target.relative_to(ROOT)),sha,0,'xlsx')).lastrowid
        for r in parsed['records']:
            if not is_ipbox_record(r):continue
            fid=ensure_family(con,r.get('company',''),r.get('siren',''));geo=resolve_admin_geo(administration=r.get('administration',''),tribunal=r.get('tribunal',''))
            cur=con.execute("""INSERT OR IGNORE INTO source_records(source_name,source_sheet,source_row,source_key,family_id,company,company_norm,siren,fiscal_years,status,administration,tribunal,problematic,comments,lastdate,deadline,amount,amount_nature,evidence_weight,source_quality,raw_json,learning_region,location_region,service_address,service_city,service_postcode,geo_basis,geo_confidence,geo_source,geo_status,document_state,procedure_type,stage_code,issue_outcome,claim_date,dic_date,refund_date,device)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(r.get('source'),r.get('source_sheet'),r.get('source_row'),r.get('opportunity',''),fid,r.get('company'),r.get('company_norm'),r.get('siren',''),r.get('fiscal_years',''),r.get('status',''),r.get('administration',''),r.get('tribunal',''),r.get('problematic',''),r.get('comments',''),r.get('lastdate',''),r.get('deadline',''),str(r.get('amount','') or ''),r.get('amount_nature',''),float(r.get('evidence_weight',.35)),r.get('source_quality','tracker_operational'),json.dumps(r,ensure_ascii=False),geo.get('learning_region',''),geo.get('location_region',''),geo.get('address',''),geo.get('city',''),geo.get('postcode',''),geo.get('basis',''),float(geo.get('confidence',0)),geo.get('source',''),geo.get('geo_status','unresolved'),'tracker_only',r.get('procedure_type',''),r.get('stage_code',''),r.get('issue_outcome',''),r.get('claim_date',''),r.get('dic_date',''),r.get('refund_date',''),record_scope(r)['raw_device']))
            if cur.rowcount:
                count+=1;sid=cur.lastrowid
                for ev_date,ev_type,summary in extract_tracker_events(r.get('comments',''),r.get('lastdate',''),r.get('status','')):
                    proc=r.get('procedure_type','');legacy_path='control' if proc=='controle_fiscal' else ('dic' if proc in {'dic','reclamation_contentieuse'} else '')
                    con.execute('INSERT INTO case_events(family_id,event_date,event_type,phase,actor,summary,source_record_id,source_tier,confidence,fiscal_years,outcome,procedure_path,stage_code) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(fid,ev_date,ev_type,r.get('status',''),r.get('administration',''),summary,sid,r.get('source_quality','tracker_operational'),float(r.get('evidence_weight',.35)),r.get('fiscal_years',''),r.get('issue_outcome',''),legacy_path,r.get('stage_code','')))
                blob=((r.get('problematic') or '')+' '+(r.get('comments') or '')).lower()
                from .learning import TRACKER_THEME_RULES
                for theme,keys in TRACKER_THEME_RULES:
                    if any(k in blob for k in keys):
                        con.execute('INSERT OR IGNORE INTO tracker_theme_mentions(source_record_id,family_id,theme,mention_text,learning_region,source_name,confidence) VALUES(?,?,?,?,?,?,?)',(sid,fid,theme,(r.get('problematic') or r.get('comments') or '')[:900],geo.get('learning_region',''),r.get('source',''),float(r.get('evidence_weight',.35))))
        # Reconcile missing geography with the other integrated Excel sources before deciding
        # whether a tracker row is covered by a document. This is enrichment only, never evidence.
        reconcile_tracker_geography(con)
        con.execute("UPDATE source_records SET document_state='tracker_only'")
        con.execute("""UPDATE source_records AS s SET document_state='documented' WHERE EXISTS (
            SELECT 1 FROM cases c JOIN documents d ON d.case_id=c.id
            WHERE c.family_id=s.family_id AND c.family_id IS NOT NULL AND c.validated=1
              AND COALESCE(c.learning_region,'')<>'' AND c.learning_region=COALESCE(s.learning_region,''))""")
        con.execute('UPDATE source_files SET record_count=? WHERE id=?',(count,sfid))
    rebuild_signals();refresh_comment_intelligence();log('xlsx_imported','source_file',str(sfid),{'filename':filename,'records':count,'recognized':parsed['recognized']})
    return {'filename':filename,'source_file_id':sfid,'records':count,'recognized':parsed['recognized'],'sheets':parsed['sheets']}



def _persist_document_analysis(con,cid,fid,did,pages,filename):
    analysis=analyze_document(pages,filename)
    con.execute("""INSERT OR REPLACE INTO document_analysis(document_id,overall_outcome,procedure_type,stage_code,fiscal_years,company_detected,service_detected,sie_detected,inspector_detected,decision_date,claim_date,case_number,structured_json,confidence,review_status,updated_at)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
      (did,analysis.get('overall_outcome','non_qualifie'),_procedure_from_stage(analysis.get('stage_code','')),analysis.get('stage_code',''),analysis.get('fiscal_years',''),analysis.get('company',''),analysis.get('service',''),analysis.get('sie',''),analysis.get('inspector',''),analysis.get('decision_date',''),analysis.get('claim_date',''),analysis.get('case_number',''),json.dumps(analysis,ensure_ascii=False),.8,'auto'))
    for c in analysis.get('contacts',[]):
        try:
            con.execute("INSERT OR IGNORE INTO document_contacts(document_id,name,role,email,phone,page_no,confidence) VALUES(?,?,?,?,?,?,?)",
              (did,c.get('name',''),c.get('role',''),c.get('email',''),c.get('phone',''),int(c.get('page') or c.get('page_no') or 0),float(c.get('confidence') or .7)))
        except Exception:
            pass
    # R9.1 reliability gate:
    # detected issues and amounts remain *document proposals*. They do not mutate the
    # case/finance corpus before a human review. The structured JSON remains the audit
    # source used by the review screen.
    return analysis

def backfill_document_analysis(limit=200):
    done=0;errors=[]
    for d in rows("""SELECT d.*,c.family_id FROM documents d JOIN cases c ON c.id=d.case_id LEFT JOIN document_analysis a ON a.document_id=d.id WHERE a.document_id IS NULL ORDER BY d.id LIMIT ?""",(limit,)):
        try:
            p=_resolve_storage_path(d.get('stored_path'),d.get('filename'),DOCS)
            if not p: continue
            pages=rows('SELECT page_no page,text,extraction_mode mode FROM document_pages WHERE document_id=? ORDER BY page_no',(d['id'],))
            if not pages:
                pages,mode,error=extract_pdf(p)
                with db() as con:
                    for pg in pages: con.execute('INSERT OR IGNORE INTO document_pages(document_id,page_no,text,extraction_mode) VALUES(?,?,?,?)',(d['id'],pg['page'],pg['text'],pg['mode']))
            if pages:
                with db() as con:_persist_document_analysis(con,d['case_id'],d['family_id'],d['id'],pages,d['filename'])
                done+=1
        except Exception as e: errors.append({'document_id':d['id'],'file':d.get('filename'),'error':str(e)})
    return {'processed':done,'errors':errors[:20]}


def _background_analyze_document(did:int,cid:str,fid:str,target:Path,filename:str):
    """Analyse persistante : l'upload rend la main avant OCR et l'avancement survit à la navigation."""
    # Throttle des écritures SQLite de progression : ne pas bloquer les lectures
    # de l'interface à chaque changement de page durant l'OCR.
    last={'time':0.0,'phase':'','pct':-1}
    def prog(p,phase,msg):
        now=time.monotonic()
        if (phase==last['phase'] and p-last['pct']<4 and now-last['time']<0.8):return
        last.update(time=now,phase=phase,pct=p)
        try:_set_doc_progress(did,p,phase,msg,status='analyzing')
        except Exception:pass
    try:
        _set_doc_progress(did,3,'queued','Analyse locale démarrée',status='analyzing')
        _ANALYSIS_SEMAPHORE.acquire()
        try: pages,mode,error=extract_pdf(target,allow_ocr=True,progress_cb=prog)
        finally: _ANALYSIS_SEMAPHORE.release()
        if mode in {'needs_ocr','unreadable'} or (mode=='native_partial' and error):
            raise RuntimeError(error or 'Extraction incomplète : l’OCR doit être repris.')
        if not any(str(pg.get('text') or '').strip() for pg in pages):
            raise RuntimeError(error or 'Aucun texte exploitable : l’OCR doit être repris.')
        _set_doc_progress(did,90,'structuring','Structuration fiscale et chronologique',status='analyzing')
        with db() as con:
            con.execute('DELETE FROM document_pages WHERE document_id=?',(did,))
            for pg in pages:
                con.execute('INSERT OR REPLACE INTO document_pages(document_id,page_no,text,extraction_mode) VALUES(?,?,?,?)',(did,pg['page'],pg.get('text',''),pg.get('mode','')))
            con.execute("UPDATE documents SET page_count=?,extraction_mode=?,native_text_chars=? WHERE id=?",(len(pages),mode,sum(len(x.get('text','') or '') for x in pages),did))
            if pages:
                con.execute('DELETE FROM document_contacts WHERE document_id=?',(did,))
                con.execute('DELETE FROM case_issues WHERE document_id=?',(did,))
                con.execute("DELETE FROM evidence_proposals WHERE document_id=? AND status='proposed'",(did,))
                analysis=_persist_document_analysis(con,cid,fid,did,pages,filename)
                # R9.1: OCR / analyse documentaire = propositions à valider, jamais
                # mutation silencieuse du dossier. Une date de lettre, une adresse DGFiP
                # ou une étape détectée ne deviennent des faits qu'après validation humaine.
                con.execute("UPDATE cases SET status='Analyse documentaire à valider',updated_at=CURRENT_TIMESTAMP WHERE id=?",(cid,))
                for pr in propose_evidence(pages,analysis):
                    con.execute("INSERT INTO evidence_proposals(case_id,document_id,page_no,category,submotive,excerpt,confidence,status) VALUES(?,?,?,?,?,?,?,'proposed')",(cid,did,pr['page'],pr['category'],pr['submotive'],pr['excerpt'],pr['confidence']))
        if not pages:raise RuntimeError(error or 'Aucun texte exploitable')
        _set_doc_progress(did,97,'learning','Comparaison au corpus local',status='analyzing')
        try: rebuild_signals()
        except Exception: pass
        completion='Analyse terminée · prête à consulter' if not error else 'Analyse disponible · OCR à vérifier : '+error[:220]
        review_pages=(analysis.get('extraction_quality') or {}).get('review_pages') or []
        if not error and review_pages:completion='Analyse disponible · pages à vérifier : '+', '.join(map(str,review_pages[:12]))
        _set_doc_progress(did,100,'done',completion,status='review',finished=True)
        _invalidate_cache()
        log('document_analysis_completed','case',cid,{'document_id':did,'file':filename,'mode':mode,'error':error})
    except Exception as e:
        try:
            _set_doc_progress(did,100,'error',str(e)[:300],status='error',finished=True);_invalidate_cache()
            log('document_analysis_failed','case',cid,{'document_id':did,'file':filename,'error':str(e)})
        except Exception: pass
        print('[ANALYSE PDF ERROR]',filename,str(e));traceback.print_exc()

def _start_analysis_job(did:int,cid:str,fid:str,target:Path,filename:str):
    with _ANALYSIS_LOCK:
        if _analysis_running(did):return False
        _set_doc_progress(did,1,'queued','En attente du moteur local',status='queued')
        def work():
            try:_background_analyze_document(did,cid,fid,target,filename)
            finally:
                with _ANALYSIS_LOCK:
                    if _ANALYSIS_JOBS.get(did) is threading.current_thread():_ANALYSIS_JOBS.pop(did,None)
        thread=threading.Thread(target=work,daemon=True,name=f'pdf-{did}')
        _ANALYSIS_JOBS[did]=thread
        try:thread.start()
        except Exception:
            _ANALYSIS_JOBS.pop(did,None);raise
        return True

def _unique_case_id(base:str):
    cid=base;idx=0
    while row('SELECT id FROM cases WHERE id=?',(cid,)):
        idx+=1;cid=f'{base}_{idx}'
    return cid

def _normalize_import_inspectors(value):
    if value is None:return []
    if not isinstance(value,list):raise ValueError('La liste des inspecteurs doit être un tableau.')
    names=[];seen=set()
    for raw in value:
        if not isinstance(raw,str):raise ValueError('Chaque inspecteur doit être un nom de texte.')
        name=re.sub(r'\s+',' ',raw).strip()
        if len(name)>250:raise ValueError('Le nom d’un inspecteur ne peut dépasser 250 caractères.')
        key=name.casefold()
        if name and key not in seen:
            names.append(name);seen.add(key)
    if len(names)>10:raise ValueError('Vous pouvez ajouter jusqu’à 10 inspecteurs par document.')
    return names

def _attach_import_inspectors(con,event_id,document_id,names,filename):
    if not names:return
    event=con.execute('SELECT participants_json FROM case_events WHERE id=?',(event_id,)).fetchone()
    if not event:raise ValueError('L’étape sélectionnée n’existe plus.')
    try:participants=json.loads(event['participants_json'] or '{}')
    except (TypeError,ValueError):participants={}
    if not isinstance(participants,dict):participants={}
    current=participants.get('inspectors')
    if not isinstance(current,list):current=[]
    merged=[];seen=set()
    for value in current+names:
        if not isinstance(value,str):continue
        name=re.sub(r'\s+',' ',value).strip();key=name.casefold()
        if name and key not in seen:merged.append(name);seen.add(key)
    added=any(name.casefold() not in {str(value).casefold() for value in current if isinstance(value,str)} for name in names)
    if added:
        participants['inspectors']=merged
        participants['status']='declared'
        import_note='Inspecteurs déclarés lors de l’import de '+Path(filename).name
        participants['note']='\n'.join(part for part in (str(participants.get('note') or '').strip(),import_note) if part)[:3000]
        con.execute('UPDATE case_events SET participants_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(json.dumps(participants,ensure_ascii=False),event_id))
    for name in names:
        con.execute("INSERT OR IGNORE INTO document_contacts(document_id,name,role,page_no,confidence) VALUES(?,?,?,0,1.0)",
                    (document_id,name,'Inspecteur / contrôleur déclaré'))

def _store_pdfs_on_event(eid:int, fields:dict, files:list):
    """Enregistre immédiatement les PDF, rattache le round, puis analyse hors requête HTTP."""
    ev=row('SELECT * FROM case_events WHERE id=?',(eid,))
    if not ev:return {'error':'event_not_found'},404
    pdfs=[f for f in files if Path(f['filename']).suffix.lower()=='.pdf']
    if not pdfs:return {'error':'pdf_required','detail':'Sélectionnez au moins un PDF.'},400
    out=[];fid=ev['family_id'];fam=row('SELECT * FROM case_families WHERE id=?',(fid,)) or {}
    for f in pdfs:
        sha=sha256_bytes(f['content']);ex=row('SELECT * FROM documents WHERE sha256=?',(sha,))
        if ex:
            owner=row('SELECT family_id FROM cases WHERE id=?',(ex.get('case_id'),)) or {}
            if owner.get('family_id')!=fid:
                out.append({'filename':f['filename'],'error':'duplicate_another_family','detail':'Cette pièce appartient déjà à un autre dossier. Son affectation doit être revue explicitement.','document_id':ex['id']});continue
            with db() as con:con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(eid,ex['id'],fields.get('role') or 'pièce de l’étape'))
            out.append({'filename':f['filename'],'duplicate':True,'document_id':ex['id'],'case_id':ex.get('case_id'),'analysis_status':ex.get('analysis_status') or 'review','view_url':f"/api/documents/{ex['id']}/file"});continue
        target=DOCS/f'{sha[:16]}_{Path(f["filename"]).name}';target.write_bytes(f['content'])
        procedure_path=(fields.get('procedure_path') or ev.get('procedure_path') or '').strip();procedure_type={'dic':'dic','control':'controle_fiscal','rpc':'reclamation_contentieuse'}.get(procedure_path, fam.get('manual_procedure',''))
        cid=_unique_case_id('STEP_'+str(eid)+'_'+sha[:16].upper())
        try:
            with db() as con:
                con.execute("""INSERT INTO cases(id,family_id,company,asset,doc_date,document_type,status,service,region,sie,inspector,fiscal_years,source_file,procedure_type,phase,outcome,source_quality,evidence_weight,validated,learning_region) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (cid,fid,fam.get('company_display') or 'Dossier',fam.get('asset',''),fields.get('document_date') or '',fields.get('document_type') or 'Pièce de round','Analyse en attente','',fam.get('manual_region',''),fam.get('manual_sie',''),fam.get('manual_inspector',''),fields.get('fiscal_years') or ev.get('fiscal_years') or '',f['filename'],procedure_type,ev.get('phase') or ev.get('event_type',''),'non_qualifie','imported_unreviewed',0.0,0,fam.get('manual_region','')))
                cur=con.execute("INSERT INTO documents(case_id,filename,stored_path,sha256,page_count,extraction_mode,analysis_status,native_text_chars,analysis_progress,analysis_phase,analysis_message) VALUES(?,?,?,?,0,'pending','queued',0,1,'queued','Enregistré · analyse en attente')",(cid,f['filename'],str(target.relative_to(ROOT)),sha));did=cur.lastrowid
                con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(eid,did,fields.get('role') or 'pièce de l’étape'))
        except sqlite3.IntegrityError:
            ex=row('SELECT * FROM documents WHERE sha256=?',(sha,))
            if not ex:raise
            owner=row('SELECT family_id FROM cases WHERE id=?',(ex.get('case_id'),)) or {}
            if owner.get('family_id')!=fid:
                out.append({'filename':f['filename'],'error':'duplicate_another_family','detail':'Cette pièce vient d’être enregistrée dans un autre dossier. Aucun rattachement créé.'});continue
            did=ex['id'];cid=ex['case_id']
            with db() as con:con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(eid,did,fields.get('role') or 'pièce de l’étape'))
            out.append({'filename':f['filename'],'duplicate':True,'document_id':did,'case_id':cid,'analysis_status':ex.get('analysis_status') or 'review','view_url':f'/api/documents/{did}/file'});continue
        _start_analysis_job(did,cid,fid,target,f['filename']);out.append({'filename':f['filename'],'document_id':did,'case_id':cid,'analysis_status':'queued','analysis_progress':1,'view_url':f'/api/documents/{did}/file'})
    _invalidate_cache()
    return {'ok':True,'saved':True,'analysis_async':True,'results':out,'family_id':fid},201

def _header_units(text):
    """Read the printed direction and its units from the opening letterhead."""
    lines = [line.strip() for line in (text or '').splitlines()[:20]]
    direction = ''
    units = []
    for index, line in enumerate(lines):
        match = re.search(r"direction (?:régionale|départementale) des finances publiques", line, re.I)
        if match:
            title = [line[match.start():]]
            for tail in lines[index+1:index+3]:
                if not re.match(r"^(?:de |et |d[’']|[A-Z]{1,2} d[’'])", tail, re.I):
                    break
                title.append(tail)
            if not direction:
                direction = ' '.join(title)
        if direction and re.match(r"^(?:p[oô]le|division|brigade|service)\s", line, re.I):
            units.extend(re.split(r" +[-–] +(?=(?:division|brigade|service|p[oô]le) )", line, flags=re.I))
        if re.search(r'pour nous joindre|affaire suivie par|correspondant\s*:',line,re.I):
            break
    return {'direction':direction,'units':list(dict.fromkeys(units))} if direction and units else None


def _contact_header_service(text, name):
    """Identify the unit immediately above a named case-contact block on the same page."""
    marker = re.search(r"(?im)^\s*affaire suivie par\s*:\s*" + re.escape(name) + r"\s*$", text or '')
    if not marker:
        return ''
    for line in reversed(text[:marker.start()].splitlines()[-6:]):
        line = line.strip()
        if not line or '@' in line or line.casefold().rstrip(' :') == 'pour nous joindre':
            continue
        return line if re.fullmatch(r"(?:p[oô]le|division|brigade|SIE|service)\s+[^:;@]{3,100}", line, re.I) else ''
    return ''


def family_workspace_payload(fid):
    """Build the exact dossier payload used by the HTTP workspace route.

    Core dossier data is mandatory; secondary enrichments are isolated so a single
    analytical failure cannot blank the whole screen.  This function is also called
    by the application verifier, which makes VERIFIER_APPLICATION exercise the same
    composition path as the real UI instead of only checking static modules.
    """
    d=family_user_detail(fid)
    if not d:
        return None
    warnings=[]
    from .family_facts import family_document_analysis
    try:d['piece_facts'],d['piece_coverage']=family_document_analysis(fid)
    except Exception as exc:
        d['piece_facts']=[]
        warnings.append('piece_facts')
        log('workspace_partial_error','family',fid,{'part':'piece_facts','error':str(exc)})
    try:d['consultant_assignments']=assignments_for(fid)
    except Exception:d['consultant_assignments']=[];warnings.append('consultant_assignments')
    try:d['finance']=family_finance(fid)
    except Exception as exc:
        warnings.append('finance');d['finance']={'years':[],'issues':[]};log('workspace_partial_error','family',fid,{'part':'finance','error':str(exc)})
    try:d['stage_documents']=stage_timeline(fid)
    except Exception as exc:
        warnings.append('stage_documents');d['stage_documents']=[];log('workspace_partial_error','family',fid,{'part':'stage_documents','error':str(exc)})
    try:d['consolidated_years']=consolidated_year_view(fid,d,d['finance'])
    except Exception as exc:
        warnings.append('consolidated_years');d['consolidated_years']=[];log('workspace_partial_error','family',fid,{'part':'consolidated_years','error':str(exc)})
    try:d['year_coverage']=workspace_year_coverage(d,d.get('consolidated_years') or [])
    except Exception as exc:
        warnings.append('year_coverage');d['year_coverage']={'ok':False,'source_years':[],'represented_years':[],'missing_years':[],'message':str(exc)};log('workspace_partial_error','family',fid,{'part':'year_coverage','error':str(exc)})
    try:d['operational_history']=operational_priority_history(fid)
    except Exception as exc:
        warnings.append('operational_history');d['operational_history']=[];log('workspace_partial_error','family',fid,{'part':'operational_history','error':str(exc)})
    try:d['operational_intelligence']=family_comment_intelligence(fid)
    except Exception as exc:
        warnings.append('operational_intelligence');d['operational_intelligence']={'top_actions':[],'latest_milestones':[],'evidence_items':[],'date_quality':[]};log('workspace_partial_error','family',fid,{'part':'operational_intelligence','error':str(exc)})
    try:d['document_analysis']=rows("""SELECT a.*,d.filename,d.case_id FROM document_analysis a JOIN documents d ON d.id=a.document_id JOIN cases c ON c.id=d.case_id WHERE c.family_id=? ORDER BY a.updated_at DESC""",(fid,))
    except Exception as exc:
        warnings.append('document_analysis');d['document_analysis']=[];log('workspace_partial_error','family',fid,{'part':'document_analysis','error':str(exc)})
    # Revue documentaire distincte des observations validées et des statistiques.
    try:
        d['curated_document_findings']=rows("""SELECT f.*,d.filename,d.case_id,d.page_count,d.extraction_mode FROM curated_document_findings f JOIN documents d ON d.id=f.document_id WHERE f.family_id=? ORDER BY f.dated DESC,f.document_id DESC""",(fid,))
        d['scope_quality_alerts']=rows("""SELECT * FROM scope_quality_alerts WHERE family_id=? AND status<>'resolved' ORDER BY CASE severity WHEN 'critical' THEN 0 ELSE 1 END,created_at DESC""",(fid,))
    except Exception as exc:
        warnings.append('curated_review');d['curated_document_findings']=[];d['scope_quality_alerts']=[]
    try:
        d['contact_mentions']=rows("""SELECT dc.document_id,dc.page_no,dc.name,dc.role,p.text
            FROM document_contacts dc JOIN documents d ON d.id=dc.document_id
            LEFT JOIN document_pages p ON p.document_id=dc.document_id AND p.page_no=dc.page_no
            JOIN cases c ON c.id=d.case_id WHERE c.family_id=? ORDER BY dc.document_id,dc.page_no,dc.id""", (fid,))
        for mention in d['contact_mentions']:
            mention['service'] = _contact_header_service(mention.pop('text'), mention['name'])
        d['unit_headers'] = []
        for page in rows('''SELECT p.text FROM document_pages p JOIN documents d ON d.id=p.document_id
                JOIN cases c ON c.id=d.case_id WHERE c.family_id=? AND p.page_no=1''',(fid,)):
            header = _header_units(page['text'])
            if header:
                d['unit_headers'].append(header)
        d['contacts']=rows("""SELECT dc.name,dc.role,COUNT(DISTINCT dc.document_id) documents,COUNT(*) occurrences,MIN(dc.page_no) first_page,GROUP_CONCAT(DISTINCT d.filename) files FROM document_contacts dc JOIN documents d ON d.id=dc.document_id JOIN cases c ON c.id=d.case_id WHERE c.family_id=? GROUP BY dc.name,dc.role ORDER BY documents DESC,occurrences DESC,dc.name""",(fid,))
    except Exception as exc:
        warnings.append('contacts');d['contacts']=[];log('workspace_partial_error','family',fid,{'part':'contacts','error':str(exc)})
    try:
        auth=family_authority_context().get(fid,{})
        d['control_direction']=d.get('manual_control_direction') or auth.get('control_direction') or ''
        d['control_unit']=auth.get('control_unit') or ''
        d['tribunal']=d.get('manual_tribunal') or auth.get('tribunal') or ''
    except Exception as exc:
        d['control_direction']=d.get('manual_control_direction') or '';d['tribunal']=d.get('manual_tribunal') or '';log('workspace_partial_error','family',fid,{'part':'authority_context','error':str(exc)})
    from .local_context import administrative_summaries
    try:
        geography=_cached('administrative-summaries',60,lambda:administrative_summaries(_cached('worklist',60,family_worklist)))
        d['administrative_territories']=geography.get(fid,[])
    except Exception as exc:
        warnings.append('administrative_territories')
        log('workspace_partial_error','family',fid,{'part':'administrative_territories','error':str(exc)})
    try:d['actor_playbook']=_cached('family-playbook:'+fid,20,lambda:playbook('',d.get('derived_sie') or '',d.get('derived_inspector') or '','',d.get('derived_region') or ''))
    except Exception as exc:
        warnings.append('actor_playbook');d['actor_playbook']={'levels':[],'priorities':[]};log('workspace_partial_error','family',fid,{'part':'actor_playbook','error':str(exc)})
    try:
        all_candidates=rows("SELECT * FROM learning_candidates WHERE status<>'rejected' ORDER BY updated_at DESC,id DESC")
        d['learning_candidates']=[x for x in all_candidates if fid in [v.strip() for v in str(x.get('support_family_ids') or '').split(',') if v.strip()]]
    except Exception as exc:
        warnings.append('learning_candidates');d['learning_candidates']=[];log('workspace_partial_error','family',fid,{'part':'learning_candidates','error':str(exc)})
    from .workspace_editor import excluded_years
    hidden=excluded_years(fid)
    if hidden:
        d['excluded_years']=sorted(hidden)
        for owner,key in [(d,'consolidated_years'),(d.get('finance') or {},'years')]:
            owner[key]=[r for r in owner.get(key,[]) if str(r.get('fiscal_year') or r.get('year')) not in hidden]
        for owner in [d,d.get('snapshot') or {},*(d.get('journeys') or {}).get('processes',[])]:
            if isinstance(owner.get('years'),list):
                owner['years']=[y for y in owner['years'] if str(y) not in hidden]
    from .admin_units import form_entity
    for field,kind in [('control_direction','direction'),('tribunal','tribunal')]:
        if d.get(field):
            d[field]=form_entity(kind,d[field])['name']
    d['partial_warnings']=warnings
    return d

_ANALYSIS_COLUMNS={'company':'company_detected','service':'service_detected','sie':'sie_detected','inspector':'inspector_detected','stage_code':'stage_code','overall_outcome':'overall_outcome','fiscal_years':'fiscal_years','decision_date':'decision_date','claim_date':'claim_date'}

def _merge_without_overwriting(stored,fresh,analysis_row):
    """Complète en mémoire une analyse enregistrée avec les champs que la version courante de l'algorithme sait produire.
    Les valeurs déjà enregistrées (colonnes, résumé curaté, revues) priment toujours : consulter une analyse ne la modifie pas."""
    merged={**fresh,**(stored or {})}
    for key,column in _ANALYSIS_COLUMNS.items():
        value=(analysis_row or {}).get(column)
        if value not in (None,'') and (key not in fresh or isinstance(fresh.get(key),str)):merged[key]=value
    return merged

from . import consultant_portal

def _request_actor(handler):
    if getattr(handler,"consultant_identity",None):
        return {**handler.consultant_identity,"role":"consultant"}
    # Browser role headers and localStorage are not authentication credentials.
    uid=(handler.headers.get("X-IPBox-User") or "consultant").strip() or "consultant"
    prof=row("SELECT id,display_name,role,active FROM workspace_users WHERE id=? AND active=1",(uid,))
    if not prof:
        return {"id":"consultant","display_name":"Consultant","role":"consultant"}
    role=str(prof.get("role") or "consultant")
    token=(handler.headers.get("X-IPBox-Session") or "").strip()
    if role in {"manager","admin"} and not privileged_identity(uid,token):
        return {"id":"consultant","display_name":"Consultant","role":"consultant"}
    return {"id":prof['id'],"display_name":prof.get('display_name') or uid,"role":role}

def _can_review(actor):
    return (actor or {}).get("role") in {"manager","admin"}

def _learning_manager_queue():
    return {
        "submitted":rows("SELECT * FROM learning_candidates WHERE status='submitted' ORDER BY updated_at DESC"),
        "changes_requested":rows("SELECT * FROM learning_candidates WHERE status='changes_requested' ORDER BY updated_at DESC"),
        "validated":rows("SELECT * FROM learning_candidates WHERE status='validated' ORDER BY updated_at DESC LIMIT 30"),
        "counts":{x['status']:x['n'] for x in rows("SELECT status,COUNT(*) n FROM learning_candidates GROUP BY status")}
    }

def observed_rpc_funnel(region='',sie='',inspector=''):
    """Descriptive, family-level procedure events. No adverse final-outcome claim."""
    from .analytics import family_worklist
    scope={str(x['family_id']) for x in family_worklist('') if (not region or str(x.get('region') or '')==region) and (not sie or str(x.get('sie') or '')==sie) and (not inspector or str(x.get('inspector') or '')==inspector)}
    event_rows=rows("SELECT family_id,event_type FROM case_events WHERE event_type IN ('reclamation','rpc_deposee','rejet_rpc','requete_introductive','saisine_ta','saisine_ta_office','jugement_ta')")
    by_kind={name:set() for name in ('reclamation','rpc_deposee','rejet_rpc','requete_introductive','saisine_ta','saisine_ta_office','jugement_ta')}
    for item in event_rows:
        fid=str(item['family_id'])
        if fid in scope:by_kind[item['event_type']].add(fid)
    rpc=(by_kind['reclamation']|by_kind['rpc_deposee']|by_kind['rejet_rpc'])
    rejected=by_kind['rejet_rpc']
    ta=by_kind['requete_introductive']|by_kind['saisine_ta']|by_kind['saisine_ta_office']
    return {'scope_families':len(scope),'rpc_traces':len(rpc),
      'rpc_rejection_traces':len(rejected),'rpc_rejection_to_ta':len(rejected & ta),
      'ta_traces':len(ta),'judgment_traces':len(by_kind['jugement_ta']),
      'funnel':['RPC identifiée','Rejet de RPC signalé','Recours TA après rejet signalé'],
      'method_note':('Comptage par dossier distinct des traces procédurales du suivi et des pièces. '
         'Le dépôt initial d’une RPC est parfois absent du tracker. Les groupes ne sont pas un '
         'entonnoir strictement exhaustif, le rejet administratif n’est pas un rejet juridictionnel, '
         'et une affaire au TA reste censurée tant que son issue finale n’est pas connue. '
         'Aucune probabilité régionale ne peut être déduite de ces seules observations.')}

class Handler(BaseHTTPRequestHandler):
    server_version='IPBoxCI'
    def log_message(self, fmt, *args):
        try:
            print('[HTTP]', fmt % args, flush=True)
        except (OSError, ValueError):
            # A closed launcher pipe must not abort the HTTP response.
            pass
    def send_json(self,obj,status=200):
        if _request_actor(self).get('role') != 'admin':
            from .provenance import public_payload
            obj=public_payload(obj)
        b=json.dumps(obj,ensure_ascii=False,default=str,separators=(',',':')).encode('utf-8')
        # Les listes de dossiers dépassent 500 Ko : gzip réduit le temps de transfert
        # et l'allocation navigateur, sans dépendance externe ni changement du contrat JSON.
        encoded=len(b)>12288 and 'gzip' in self.headers.get('Accept-Encoding','').lower()
        if encoded:b=gzip.compress(b,compresslevel=4)
        try:
            self.send_response(status)
            self.send_header('Content-Type','application/json; charset=utf-8')
            if encoded:self.send_header('Content-Encoding','gzip')
            self.send_header('Content-Length',str(len(b)))
            self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(b)
        except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError,OSError):
            # Le navigateur peut quitter un écran pendant une réponse ; ne pas envoyer un deuxième 500.
            return
    def send_file(self,p:Path,download=False):
        if not p or not p.exists():return self.send_error(404)
        size=p.stat().st_size;ctype=mimetypes.guess_type(p.name)[0] or 'application/octet-stream';start=0;end=size-1;partial=False
        rng=self.headers.get('Range','')
        if rng.startswith('bytes='):
            try:
                spec=rng[6:].split(',')[0].strip();a,b=(spec.split('-',1)+[''])[:2]
                if a:start=int(a);end=int(b) if b else min(size-1,start+4*1024*1024)
                elif b:start=max(0,size-int(b));end=size-1
                if start<0 or start>=size or end<start:raise ValueError
                end=min(end,size-1);partial=True
            except Exception:
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
        try:
            self.send_response(206 if partial else 200);self.send_header('Content-Type',ctype);self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1));self.send_header('Cache-Control','no-store' if p.suffix.lower()=='.html' else ('private, max-age=3600' if p.suffix.lower() in {'.js','.css'} else 'private, max-age=60'))
            if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            if download:self.send_header('Content-Disposition',f'attachment; filename="{p.name}"')
            self.end_headers()
            with p.open('rb') as fh:
                fh.seek(start);remaining=end-start+1
                while remaining>0:
                    chunk=fh.read(min(1024*256,remaining))
                    if not chunk:break
                    self.wfile.write(chunk);remaining-=len(chunk)
        except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError,OSError):return
    def body_json(self):
        n=int(self.headers.get('Content-Length','0'));return json.loads(self.rfile.read(n) or b'{}')
    def consultant_gate(self,path,write=False):
        if write and path=='/api/auth/consultant/password':
            if not _can_review(_request_actor(self)):
                self.send_json({'error':'forbidden'},403)
            else:
                data=self.body_json()
                try:
                    consultant_portal.set_password(data.get('user'),data.get('password'))
                    self.send_json({'ok':True})
                except ValueError as exc:self.send_json({'detail':str(exc)},400)
            return True
        if not consultant_portal.enabled():
            return False
        if path=='/api/health' or (write and path=='/api/auth/manager'):
            return False
        if not write and not path.startswith('/api/'):
            if path in {'/','/consultant','/consultant.html'}:
                self.send_file(STATIC/'index.html')
                return True
            return False
        if path=='/api/auth/consultant/profiles' and not write:
            self.send_json(consultant_portal.selectable_profiles())
            return True
        if path=='/api/auth/consultant/select' and write:
            uid=self.body_json().get('user')
            if row("SELECT 1 FROM consultant_credentials WHERE uid=?", (uid,)):
                self.send_json({'password_required':True})
                return True
            token=consultant_portal.select_profile(uid)
            self.send_json({'token':token} if token else {'detail':'Profil indisponible.'},200 if token else 403)
            return True
        token=self.headers.get('X-IPBox-Session','')
        if write and path=='/api/auth/consultant':
            data=self.body_json()
            session=consultant_portal.login(data.get('user'),data.get('password'))
            self.send_json({'token':session} if session else {'detail':'Identifiants incorrects.'},200 if session else 401)
            return True
        if _can_review(_request_actor(self)):
            return False
        self.consultant_identity=consultant_portal.identity(token)
        if not write and path=='/api/session':
            actor=self.consultant_identity or {'id':'consultant','display_name':'Consultant','role':'consultant'}
            profiles=rows("SELECT id,display_name,role FROM workspace_users WHERE active=1 AND id<>'consultant' ORDER BY display_name")
            self.send_json({'actor':actor,'profiles':profiles,'select_profile':not self.consultant_identity,'scoped':True})
            return True
        if not self.consultant_identity:
            self.send_json({'detail':'Connexion requise.'},401)
            return True
        uid=self.consultant_identity['id']
        if not write and (path in consultant_portal.SHARED_READS or consultant_portal.SHARED_DETAIL.fullmatch(path)):
            return False
        if write and path in {'/api/activities/lookup','/api/documents/match-preview','/api/import'}:
            # Import verifies each file and its target after decoding multipart data.
            return False
        if not write and path=='/api/workspace/control-followups':
            from .control_followups import portfolio_control_followups
            self.send_json(portfolio_control_followups(consultant_portal.owned_families(uid)))
            return True
        if not write and path in {'/api/worklist','/api/workspace/overview'}:
            owned={r['family_id'] for r in rows("SELECT family_id FROM consultant_assignments WHERE consultant_id=? AND scope_type='family'",(uid,))}
            work=[f for f in _cached('worklist',60,family_worklist) if f['family_id'] in owned]
            if path.endswith('/overview'):
                from .workspace_overview import overview_payload
                self.send_json(_cached('overview:'+repr((uid,sorted(owned))),60,lambda:overview_payload(scoped_families=work)))
            else:self.send_json(work)
            return True
        if not write and path=='/api/workspace/research':
            from .scope_research import research_payload
            q=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            args={key:q[key][0] for key in ('axis','value','year','procedure','naf_code') if key in q}
            owned=consultant_portal.owned_families(uid)
            self.send_json(research_payload(**args,owned=owned))
            return True
        if not write and path=='/api/jobs':
            owned=consultant_portal.owned_families(uid)
            self.send_json({'jobs':[j for j in analysis_jobs() if j['family_id'] in owned]})
            return True
        if write and path in consultant_portal.BODY_FAMILY_WRITES:
            data=self.body_json()
            if consultant_portal.owns(uid,data.get('family_id')) or (path=='/api/workspace/intakes' and not data.get('family_id')):
                self.body_json=lambda:data
                return False
        mutation=consultant_portal.FAMILY_WRITES.fullmatch(path)
        if write and mutation and consultant_portal.owns(uid,urllib.parse.unquote(mutation[1])):
            return False
        if write and consultant_portal.may_edit_child(uid,path):
            return False
        if write and path=='/api/auth/logout':
            consultant_portal.logout(token)
            self.send_json({'ok':True})
        elif not write and path in {'/api/consultant/suivi','/api/consultant/comparables'}:
            self.send_json(consultant_portal.portfolio(uid,path.endswith('/comparables')))
        elif consultant_portal.allows(uid,path,write):
            if not write:
                fid=urllib.parse.unquote(path.split('/')[3])
                data=get_editor(fid)
                data['events']=rows('SELECT DISTINCT event_date,event_type,summary FROM case_events WHERE family_id=? ORDER BY event_date,event_type',(fid,))
                self.send_json(data)
            else:
                return False
        else:
            self.send_json({'detail':'Accès réservé au responsable du dossier.'},403)
        return True
    def do_GET(self):
        u=urllib.parse.urlparse(self.path);path=u.path;q=urllib.parse.parse_qs(u.query)
        try:
            if self.consultant_gate(path):return
            global_quality=path in {'/api/data-quality','/api/integrity-audit','/api/corpus-reliability'} or (path=='/api/quality/scope' and not (q.get('family_id') or [''])[0])
            if global_quality and not _can_review(_request_actor(self)):
                return self.send_json({'error':'forbidden','detail':'Le contrôle global de qualité est réservé aux managers et administrateurs.'},403)
            if path=='/api/health':return self.send_json(health_payload())
            if path=='/api/local-context/options':
                from .local_context import discovery_options
                try:return self.send_json(discovery_options(**{k:(q.get(k) or [''])[0] for k in ('procedure','year','region','city','sie','sector','activity','naf_version','exclude')}))
                except ValueError as exc:return self.send_json({'error':'invalid_scope','detail':str(exc)},400)
            if path=='/api/mission-comparables':
                from .mission_comparables import mission_comparables
                try:return self.send_json(mission_comparables(limit=(q.get('limit') or ['20'])[0],**{k:(q.get(k) or [''])[0] for k in ('procedure','year','region','city','sie','sector','activity','naf_version','exclude')}))
                except ValueError as exc:return self.send_json({'error':'invalid_scope','detail':str(exc)},400)
            if path=='/api/dossiers/check-existing':
                from .dossier_lookup import check_existing_dossiers
                try:return self.send_json(check_existing_dossiers(**{k:(q.get(k) or [''])[0] for k in ('company','siren','exclude_family_id')}))
                except ValueError as exc:return self.send_json({'error':'invalid_identity','detail':str(exc)},400)
            if path=='/api/mission-discovery-options':
                from .mission_comparables import mission_discovery_options
                try:return self.send_json(mission_discovery_options(**{k:(q.get(k) or [''])[0] for k in ('procedure','year','region','city','sie','sector','activity','naf_version','exclude')}))
                except ValueError as exc:return self.send_json({'error':'invalid_scope','detail':str(exc)},400)
            if path=='/api/local-context':
                from .local_context import related_cases
                try:return self.send_json(related_cases((q.get('scope_type') or [''])[0],(q.get('scope_value') or [''])[0],limit=(q.get('limit') or ['20'])[0],**{k:(q.get(k) or [''])[0] for k in ('procedure','year','region','city','sie','sector','activity','naf_version','exclude')}))
                except ValueError as exc:return self.send_json({'error':'invalid_scope','detail':str(exc)},400)
            if path=='/api/trackers/status':
                if _request_actor(self).get('role')!='admin':return self.send_json({'error':'forbidden'},403)
                return self.send_json({'files':rows("SELECT filename,record_count,imported_at FROM source_files WHERE source_type='tracker_sync' ORDER BY id DESC LIMIT 8")})
            if path=='/api/activities/catalogue':
                from .activity import catalogue
                try:return self.send_json(catalogue((q.get('version') or ['NAFRev2'])[0]))
                except ValueError as exc:return self.send_json({'error':'invalid_activity','detail':str(exc)},400)
            m=re.fullmatch(r'/api/families/([^/]+)/activity',path)
            if m:
                from .activity import activity_map
                return self.send_json({'activity':activity_map().get(urllib.parse.unquote(m.group(1)))})
            if path=='/api/sie-gate/overview':
                args={k:(q.get(k) or [''])[0] for k in ('family_id','year','device','region')}
                try:args['limit']=max(1,min(3000,int((q.get('limit') or ['600'])[0])))
                except ValueError:return self.send_json({'error':'invalid_limit'},400)
                return self.send_json(_cached('sg-overview:'+repr(args),15,lambda:sg.overview(**args)))
            if path=='/api/sie-gate/learning-matrix':
                return self.send_json(_cached('sg-matrix:'+str(q),15,lambda:sg.learning_matrix((q.get('region') or [''])[0],fiscal_year=(q.get('fiscal_year') or [''])[0],procedure=(q.get('procedure') or [''])[0])))
            if path=='/api/sie-gate/steps':
                return self.send_json({'steps':sg.steps_for((q.get('family_id') or [''])[0],(q.get('year') or [''])[0])})
            if path=='/api/sie-gate/participants':
                return self.send_json({'participants':sg.process_participants_for((q.get('family_id') or [''])[0],(q.get('year') or [''])[0],(q.get('procedure_type') or [''])[0])})
            if path=='/api/sie-gate/source-brief':
                sid=int((q.get('id') or ['0'])[0] or 0)
                src=row('''SELECT id,source_name,source_sheet,source_row,company,fiscal_years,
                  procedure_type,status,issue_outcome,problematic,comments,administration
                  FROM source_records WHERE id=?''',(sid,))
                if not src:return self.send_json({'error':'source_not_found'},404)
                src['facts']=rows('''SELECT fact_kind,event_date,action_state,label,excerpt,quality_flag
                       FROM source_comment_facts WHERE source_record_id=? ORDER BY ordinal LIMIT 80''',(sid,))
                correction=row('SELECT corrected_comment,updated_at FROM source_comment_corrections WHERE source_record_id=?',(sid,))
                src['corrected_comment']=correction['corrected_comment'] if correction else ''
                src['correction_date']=correction['updated_at'] if correction else ''
                return self.send_json(src)
            if path=='/api/sie-gate/export.xlsx':
                args={k:(q.get(k) or [''])[0] for k in ('family_id','year','device','region')}
                blob=build_xlsx(**args,include_sources=_request_actor(self).get('role')=='admin')
                self.send_response(200)
                self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                self.send_header('Content-Disposition','attachment; filename="SIE_Gate_Reporting.xlsx"')
                self.send_header('Content-Length',str(len(blob)));self.send_header('Cache-Control','no-store')
                self.end_headers();self.wfile.write(blob);return
            if path.startswith('/api/sie-gate/export.'):
                ext=path.rsplit('.',1)[-1]
                if ext not in ('csv','html'):return self.send_json({'error':'unknown_export'},404)
                args={k:(q.get(k) or [''])[0] for k in ('family_id','year','device','region')}
                args['include_sources']=_request_actor(self).get('role')=='admin'
                contents=(sg.export_csv(**args) if ext=='csv' else sg.export_html(**args)).encode('utf-8')
                self.send_response(200);self.send_header('Content-Type',('text/csv' if ext=='csv' else 'text/html')+'; charset=utf-8')
                self.send_header('Content-Disposition',f'attachment; filename="SIE_Gate_Rapport.{ext}"')
                self.send_header('Content-Length',str(len(contents)));self.send_header('Cache-Control','no-store')
                self.end_headers();self.wfile.write(contents);return

            if path=='/api/knowledge/rpc-funnel':
                filt={k:(q.get(k)or[''])[0] for k in ('region','sie','inspector')}
                return self.send_json(_cached('rpc-funnel:'+str(filt),30,lambda:observed_rpc_funnel(**filt)))
            if path=='/api/integrity-audit':return self.send_json(_cached('integrity-audit',45,lambda:run_integrity_audit(int((q.get('limit')or['120'])[0]))))
            if path=='/api/corpus-reliability':
                from .corpus_integrity import scorecard
                return self.send_json(_cached('corpus-reliability',20,scorecard))
            m=re.fullmatch(r'/api/families/([^/]+)/editor',path)
            if m:
                fid=urllib.parse.unquote(m.group(1));result=get_editor(fid)
                return self.send_json(result or {'error':'not_found'},200 if result else 404)

            if path=='/api/ai/digibot/status':return self.send_json({'provider':'digibot','url':DIGIBOT_URL,**DIGIBOT_SESSION.snapshot()})
            if path=='/api/session':
                actor=_request_actor(self);return self.send_json({'actor':actor,'scoped':consultant_portal.enabled(),'manager_pin_configured':privileged_configured(),'profiles':rows("SELECT id,display_name,role FROM workspace_users WHERE active=1 ORDER BY CASE role WHEN 'consultant' THEN 1 WHEN 'manager' THEN 2 ELSE 3 END,display_name")})
            if path=='/api/actors':
                typ=(q.get('type')or['region'])[0];return self.send_json(_cached('actors:'+typ,20,lambda:actor_overview(typ)))
            if path=='/api/actors/detail':
                typ=(q.get('type')or['region'])[0];val=(q.get('value')or[''])[0];d=_cached('actor-detail:'+typ+':'+val,20,lambda:actor_detail(typ,val));return self.send_json(d or {'error':'not_found'},200 if d else 404)
            if path=='/api/sie-map':
                region=(q.get('region')or[''])[0];sie=(q.get('sie')or[''])[0];city=(q.get('city')or[''])[0]
                return self.send_json(_cached('sie-map:'+region+':'+city+':'+sie,20,lambda:territory_map(region,sie,city)))
            if path=='/api/alerts':
                kind=(q.get('kind')or['open_actions'])[0];region=(q.get('region')or[''])[0];sie=(q.get('sie')or[''])[0];inspector=(q.get('inspector')or[''])[0];family_id=(q.get('family_id')or[''])[0]
                return self.send_json(alert_detail(kind,region,sie,inspector,family_id))
            if path=='/api/sie-directory/lookup':
                address=(q.get('address')or[''])[0]
                try:return self.send_json(service_public_lookup(address))
                except ValueError as exc:return self.send_json({'error':'invalid_query','detail':str(exc)},400)
            if path=='/api/manager/queue':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Accès manager requis.'},403)
                d=_learning_manager_queue();d['actor']=actor;return self.send_json(d)
            if path=='/api/governance/duplicates':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Accès Manager/Admin requis.'},403)
                d=duplicate_candidates(int((q.get('limit')or['60'])[0] or 60));d['actor']=actor;return self.send_json(d)
            if path=='/api/governance/anomalies':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Accès Manager/Admin requis.'},403)
                page_limit=min(250,max(1,int((q.get('limit')or['120'])[0]))); page_offset=max(0,int((q.get('offset')or['0'])[0]))
                return self.send_json(_cached(f'governance:anomalies:{page_limit}:{page_offset}',12,lambda:governance_anomalies(page_limit,page_offset)))
            if path=='/api/governance/history':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Accès Manager/Admin requis.'},403)
                return self.send_json({'items':governance_history(int((q.get('limit')or['80'])[0] or 80)),'actor':actor})
            m=re.fullmatch(r'/api/governance/families/([^/]+)/impact',path)
            if m:
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Accès Manager/Admin requis.'},403)
                d=family_impact(urllib.parse.unquote(m.group(1)));return self.send_json(d or {'error':'not_found'},200 if d else 404)
            if path=='/api/diagnostics':return self.send_json(diagnostics())
            if path=='/api/workspace/control-followups':
                from .control_followups import portfolio_control_followups
                return self.send_json(_cached('workspace-control-followups',15,portfolio_control_followups))
            if path=='/api/workspace/overview':
                from .workspace_overview import overview_payload
                actor=_request_actor(self)
                role=actor.get('role') or 'consultant'
                return self.send_json(_cached('workspace-overview:'+str(actor.get('id') or 'consultant')+':'+role,15,lambda:overview_payload(role)))
            if path=='/api/workspace/research':
                from .scope_research import research_payload
                args={key:(q.get(key) or [''])[0] for key in ('axis','value','year','procedure','naf_code')}
                args['axis']=args['axis'] or 'all'
                try:
                    payload=_cached('workspace-research:'+json.dumps(args,sort_keys=True,ensure_ascii=False),15,lambda:research_payload(**args))
                except ValueError as error:
                    return self.send_json({'error':'invalid_research_scope','detail':str(error)},400)
                return self.send_json(payload)
            if path=='/api/home':return self.send_json(_cached('home',15,home_payload))
            if path=='/api/dashboard':return self.send_json(_cached('dashboard',15,dashboard))
            if path=='/api/national':return self.send_json(_cached('national',15,national_operational))
            if path=='/api/finance/kpis':
                region=(q.get('region')or[''])[0];return self.send_json(_cached('finance:'+region,12,lambda:portfolio_kpis(region)))
            if path=='/api/finance/detail':
                family_ids=[x for x in ((q.get('family_ids')or[''])[0] or '').split(',') if x]
                return self.send_json(kpi_detail((q.get('metric')or[''])[0],(q.get('region')or[''])[0],family_ids=family_ids,year=(q.get('year')or[''])[0],procedure=(q.get('procedure')or[''])[0]))
            if path=='/api/procedures/diagnostic':
                from .procedure_readout import procedure_readout
                fid=(q.get('family_id')or[''])[0]
                if not fid or not row('SELECT id FROM case_families WHERE id=?',(fid,)):
                    return self.send_json({'error':'family_not_found'},404)
                return self.send_json(procedure_readout(fid,(q.get('year')or[''])[0]))
            if path=='/api/friendly-sies':
                region=(q.get('region')or[''])[0];return self.send_json(_cached('friendly:'+region,15,lambda:friendly_sie_summary(region)))
            if path=='/api/success-insights':return self.send_json(success_insights((q.get('region')or[''])[0]))
            if path=='/api/ai/ipbox/curated':
                try:did=int((q.get('document_id') or ['0'])[0])
                except ValueError:return self.send_json({'error':'document_id_invalid'},400)
                rec=row('SELECT f.*,d.filename,d.page_count,d.extraction_mode FROM curated_document_findings f JOIN documents d ON d.id=f.document_id WHERE f.document_id=?',(did,))
                if not rec:return self.send_json({'document_id':did,'available':False,'message':'Aucune note documentaire de revue préétablie pour cette pièce.'})
                for field in ('findings_json','inconsistencies_json'):
                    try:rec[field]=json.loads(rec.get(field) or '[]')
                    except Exception:rec[field]=[]
                rec['available']=True
                rec['automated_digibot_analysis']=False
                rec['file_url']=f'/api/documents/{did}/file'
                return self.send_json(rec)
            if path=='/api/quality/scope':
                fid=(q.get('family_id')or[''])[0]
                if fid:return self.send_json({'items':rows('SELECT a.*,f.company_display FROM scope_quality_alerts a LEFT JOIN case_families f ON f.id=a.family_id WHERE a.family_id=?',(fid,))})
                return self.send_json({'items':rows("SELECT a.*,f.company_display FROM scope_quality_alerts a LEFT JOIN case_families f ON f.id=a.family_id ORDER BY CASE a.severity WHEN 'critical' THEN 0 ELSE 1 END, a.family_id")})
            if path=='/api/workflows':return self.send_json(WORKFLOWS)
            if path=='/api/region-operations':
                region=(q.get('region')or[''])[0];return self.send_json(_cached('regionops:'+region,12,lambda:region_operational(region)))
            if path=='/api/region-cockpit':
                region=(q.get('region')or[''])[0];return self.send_json(_cached('cockpit:'+region,12,lambda:region_cockpit(region)))
            if path=='/api/learning-axes':return self.send_json(_cached('learningaxes',20,learning_axes_overview))
            if path=='/api/posture-intelligence':
                region=(q.get('region')or[''])[0];return self.send_json(_cached('posture:'+region,20,lambda:posture_intelligence(region)))
            if path=='/api/bi/regions':
                filters=_bi_query_params(q)
                cache_key='bi:'+json.dumps(filters,ensure_ascii=False,sort_keys=True)
                return self.send_json(_cached(cache_key,20,lambda:regional_bi(**filters)))
            if path=='/api/jobs':return self.send_json({'jobs':analysis_jobs()})
            mstatus=re.fullmatch(r'/api/documents/(\d+)/status',path)
            if mstatus:
                d=row("SELECT d.id document_id,d.case_id,d.filename,d.analysis_status,d.analysis_progress,d.analysis_phase,d.analysis_message,d.analysis_started_at,d.analysis_finished_at,d.page_count,d.extraction_mode,c.family_id,c.fiscal_years,c.procedure_type,c.phase,c.doc_date FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?",(int(mstatus.group(1)),))
                if d:d['linked_event_ids']=[r['event_id'] for r in rows('SELECT event_id FROM event_documents WHERE document_id=? ORDER BY event_id',(d['document_id'],))]
                return self.send_json(d or {'error':'not_found'},200 if d else 404)
            if path=='/api/knowledge/questions':
                from .question_intelligence import question_dashboard
                region=(q.get('region') or [''])[0]
                return self.send_json(_cached('questions:'+region,120,lambda:question_dashboard(region)))
            if path=='/api/acceptances':
                region=(q.get('region')or[''])[0];return self.send_json(_cached('accept:'+region,12,lambda:acceptance_insights(region)))
            if path=='/api/worklist':
                qq=(q.get('q')or[''])[0];return self.send_json(family_worklist(qq) if qq else _cached('worklist',60,family_worklist))
            if path=='/api/reference/jurisdictions':
                from .reference_directory import jurisdictions
                return self.send_json(jurisdictions())
            if path=='/api/reference/entity':
                from .admin_units import form_entity
                return self.send_json(form_entity((q.get('kind') or ['service'])[0],(q.get('name') or [''])[0][:250]))
            if path=='/api/reference/cities':
                from .reference_directory import city_suggestions
                return self.send_json(city_suggestions((q.get('q') or [''])[0]))
            if path=='/api/search':
                needle=_norm_passage((q.get('q') or [''])[0]).strip()
                terms=needle.split()
                if not terms:return self.send_json({'families':[],'actors':[]})
                matches=[];actors=set()
                for item in _cached('search-directory',60,_search_directory):
                    company=item['company']
                    name=_norm_passage(company)
                    siren=str(item.get('siren') or '')
                    fields=[value for _,value in item['contacts']]
                    for kind,value in item['contacts']:
                        if all(t in _norm_passage(value) for t in terms):actors.add((kind,value))
                    compact=''.join(terms)
                    if compact in (name.replace(' ',''),siren):rank=0
                    elif name.startswith(needle):rank=1
                    elif all(t in name for t in terms) or any(all(t in _norm_passage(alias) for t in terms) for alias in item['aliases']):rank=2
                    elif all(t in _norm_passage(' '.join([company,siren,*fields])) for t in terms):rank=3
                    else:continue
                    matches.append((rank,name,item['family_id'],company,item['region']))
                return self.send_json({'families':[{'family_id':fid,'company':company,'region':region} for _,_,fid,company,region in sorted(matches)[:40]],
                                       'actors':[{'kind':kind,'name':name} for kind,name in sorted(actors)[:18]]})
            if path=='/api/options':
                bi_opts=_cached('bi:options:qualification',20,lambda:regional_bi().get('filter_options',{}))
                portfolio_ids=active_family_ids()
                from .admin_units import administration_parts
                from .reference_directory import jurisdictions
                catalog={}
                raw_entities=[('service',r['service']) for r in rows("SELECT DISTINCT service FROM cases WHERE COALESCE(service,'')<>''")]
                for kind,key in [('sie','sies'),('direction','control_directions'),('tribunal','tribunals')]:
                    raw_entities.extend((kind,v) for v in bi_opts.get(key,[]) if isinstance(v,str))
                for r in rows("SELECT manual_sie,manual_control_direction,manual_tribunal,inspector_affiliation FROM case_families"):
                    raw_entities.extend((k,r[field]) for k,field in [('sie','manual_sie'),('direction','manual_control_direction'),('tribunal','manual_tribunal')] if r[field])
                    if r['inspector_affiliation']:
                        try:
                            a=json.loads(r['inspector_affiliation'])
                            if isinstance(a,dict) and a.get('service'):raw_entities.append((a.get('kind') or 'service',a['service']))
                        except ValueError:
                            pass
                raw_entities.extend((r['kind'],r['name']) for r in rows('''SELECT DISTINCT
                    json_extract(j.value,'$.kind') kind,json_extract(j.value,'$.name') name
                    FROM case_events e JOIN json_each(CASE WHEN json_valid(e.participants_json)
                    THEN e.participants_json ELSE '{}' END,'$.entities') j WHERE j.type='object' ''') if r['kind'] and r['name'])
                raw_entities.extend(('tribunal',r['value']) for r in jurisdictions()['items'])
                for kind,value in raw_entities:
                    entity=administration_parts(kind,value)
                    if entity['name']:catalog.setdefault(entity['kind'],set()).add(entity['name'])
                    for unit in entity['units']:
                        child=administration_parts('service',unit)
                        catalog.setdefault(child['kind'],set()).add(child['name'])
                catalog={k:sorted(names) for k,names in catalog.items()}
                assigned=consultant_portal.owned_families(self.consultant_identity['id']) if getattr(self,'consultant_identity',None) else None
                if assigned is not None:portfolio_ids=portfolio_ids & assigned
                return self.send_json({'entity_catalog':catalog,'services':sorted(set().union(*(catalog.get(k,[]) for k in ('service','brigade','pole')))),
                  'cities':bi_opts.get('cities',[]),'sies':catalog.get('sie',[]),'inspectors':bi_opts.get('inspectors',[]),'years':bi_opts.get('years',[]),
                  'control_directions':catalog.get('direction',[]),'tribunals':catalog.get('tribunal',[]),
                  'regions':REGION_ORDER,'themes':[x['theme'] for x in theme_catalog()['themes']],
                  'process_stages':{kind:[{'code':code,'label':label} for code,label,_ in definition['stages']] for kind,definition in PROCESS_DEFS.items()},
                  'cases':[c for c in rows('SELECT id,company,asset,validated,family_id FROM cases ORDER BY company') if assigned is None or c['family_id'] in assigned],
                  'families':[f for f in rows('SELECT id,company_display,siren FROM case_families ORDER BY company_display') if f['id'] in portfolio_ids],
                  'juris':rows('SELECT code,title FROM jurisprudence ORDER BY decision_date DESC')})
            if path=='/api/cases':
                search=(q.get('q')or[''])[0].strip();status=(q.get('status')or[''])[0];sql="SELECT DISTINCT c.* FROM cases c LEFT JOIN motif_observations m ON m.case_id=c.id WHERE 1=1";p=[]
                if search:
                    like=f'%{search}%';sql+=' AND (c.company LIKE ? OR c.asset LIKE ? OR c.inspector LIKE ? OR c.sie LIKE ? OR c.service LIKE ? OR m.category LIKE ? OR m.submotive LIKE ? OR m.fact LIKE ?)';p += [like]*8
                if status=='validated':sql+=' AND c.validated=1'
                if status=='review':sql+=' AND c.validated=0'
                sql+=' ORDER BY COALESCE(c.doc_date,c.created_at) DESC';return self.send_json(rows(sql,tuple(p)))
            m=re.fullmatch(r'/api/cases/([^/]+)',path)
            if m:
                d=case_detail(urllib.parse.unquote(m.group(1)));return self.send_json(d or {'error':'not_found'},200 if d else 404)
            if path=='/api/families':
                search=(q.get('q')or[''])[0].strip();sql='''SELECT f.*,COUNT(DISTINCT c.id) evidence_cases,COUNT(DISTINCT s.id) tracker_records,COUNT(DISTINCT e.id) events FROM case_families f LEFT JOIN cases c ON c.family_id=f.id LEFT JOIN source_records s ON s.family_id=f.id LEFT JOIN case_events e ON e.family_id=f.id WHERE 1=1''';p=[]
                if search:sql+=' AND (f.company_display LIKE ? OR f.siren LIKE ?)';p += [f'%{search}%']*2
                sql+=' GROUP BY f.id ORDER BY evidence_cases DESC,tracker_records DESC,f.company_display';return self.send_json(rows(sql,tuple(p)))
            m=re.fullmatch(r'/api/families/([^/]+)',path)
            if m:
                d=family_detail(urllib.parse.unquote(m.group(1)));return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/families/([^/]+)/workspace',path)
            if m:
                fid=urllib.parse.unquote(m.group(1));d=family_workspace_payload(fid)
                identity=getattr(self,'consultant_identity',None)
                if d:d['can_edit_milestones']=not identity or consultant_portal.owns(identity['id'],fid)
                return self.send_json(d or {'error':'not_found'},200 if d else 404)
            if path=='/api/themes':return self.send_json(theme_catalog())
            if path=='/api/themes/detail':
                d=theme_detail((q.get('theme')or[''])[0],(q.get('scope_type')or['global'])[0],(q.get('scope_value')or[''])[0]);return self.send_json(d or {'error':'not_found'},200 if d else 404)
            if path=='/api/regions':return self.send_json(region_map_data())
            if path=='/api/regional-intelligence':return self.send_json(_cached('regional-intelligence',20,regional_overview))
            if path=='/api/geo-audit':return self.send_json(geo_audit())
            if path=='/api/regions/detail':return self.send_json(region_detail((q.get('region')or[''])[0]))
            if path=='/api/docs':return self.send_json(help_doc((q.get('topic')or['overview'])[0]))
            if path=='/api/jurisprudence/insights':return self.send_json(jurisprudence_insights())
            m=re.fullmatch(r'/api/jurisprudence/([^/]+)',path)
            if m:
                d=row('SELECT * FROM jurisprudence WHERE code=?',(urllib.parse.unquote(m.group(1)),));return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/knowledge/(\d+)',path)
            if m:
                d=row('SELECT * FROM knowledge_cards WHERE id=?',(int(m.group(1)),));return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/learning/(\d+)',path)
            if m:
                d=row('SELECT * FROM learning_candidates WHERE id=?',(int(m.group(1)),));return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/source-records/(\d+)',path)
            if m:
                sid=int(m.group(1))
                d=row('''SELECT s.*,cc.corrected_comment comments_display,cc.reviewed_by comment_reviewer,
                    cc.updated_at comment_reviewed_at FROM source_records s
                    LEFT JOIN source_comment_corrections cc ON cc.source_record_id=s.id WHERE s.id=?''',(sid,))
                if d and d.get('comments_display') is None:d['comments_display']=d.get('comments') or ''
                return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/source-records/(\d+)/file',path)
            if m:
                if _request_actor(self).get('role') != 'admin':return self.send_json({'error':'forbidden','detail':'Les fichiers de suivi sont réservés à l’administration.'},403)
                rec=row('SELECT * FROM source_records WHERE id=?',(int(m.group(1)),))
                if not rec:return self.send_json({'error':'not_found'},404)
                label=(rec.get('source_name') or '').upper()
                files=rows('SELECT * FROM source_files ORDER BY imported_at DESC,id DESC')
                chosen=row('SELECT * FROM source_files WHERE id=?',(rec.get('source_file_id'),)) if rec.get('source_file_id') else None
                for sf in ([] if chosen else files):
                    name=(sf.get('filename') or '').upper()
                    if ('LEYTON' in label and 'ETAT DE SUIVI OL ET LEYTON' in name) or ('ONELAW' in label and 'ETAT DE SUIVI OL ET LEYTON' in name) or ('RPC_2023' in label and 'RPC 23' in name) or ('RPC_2025' in label and ('SUIVI RCP' in name or 'SUIVI RPC' in name)):
                        chosen=sf;break
                if not chosen and files:chosen=files[0] if len(files)==1 else None
                p=_resolve_storage_path(chosen.get('stored_path'),chosen.get('filename'),SOURCES) if chosen else None
                return self.send_file(p) if p else self.send_json({'error':'source_file_not_found','detail':'Le registre est présent mais le classeur d’origine n’a pas pu être rapproché.'},404)
            m=re.fullmatch(r'/api/source-files/(\d+)/file',path)
            if m:
                if _request_actor(self).get('role')!='admin':return self.send_json({'error':'forbidden','detail':'Les classeurs de suivi sont réservés à l’administration.'},403)
                d=row('SELECT stored_path,filename FROM source_files WHERE id=?',(int(m.group(1)),));p=_resolve_storage_path(d.get('stored_path'),d.get('filename'),SOURCES) if d else None;return self.send_file(p) if p else self.send_json({'error':'file_not_found','detail':'Le fichier source n’est pas présent dans ce package local.'},404)
            if path=='/api/data-quality':
                return self.send_json(_cached('data-quality',30,lambda:{'coverage':structured_coverage(),'deduplication':deduplication_summary(),'semantic':semantic_reconciliation(),'financial_sources':financial_source_integrity(),'identity':identity_quality(),'completeness':portfolio_completeness(250),'business_rules':RULE_CATALOG,'entity_candidates':entity_resolution_candidates(30)}))
            if path=='/api/profile':
                typ=(q.get('type')or['global'])[0];val=(q.get('value')or[''])[0]
                return self.send_json(_cached('profile:'+typ+':'+val,20,lambda:profile(typ,val)))
            if path=='/api/knowledge/intelligence':
                typ=(q.get('type')or['global'])[0];val=(q.get('value')or[''])[0]
                cache_key='knowledge-v2:'+typ+':'+val
                return self.send_json(_cached(cache_key,60,lambda:knowledge_intelligence(typ,val)))
            if path=='/api/learning/insights':
                try:
                    args={name:(q.get(name) or [''])[0] for name in ('scope_type','scope_value','fiscal_year','procedure','theme','role','region','city','sie','inspector','sector','activity','naf_version')}
                    args['scope_type']=args['scope_type'] or 'global'
                    args['role']=args['role'] or 'inspecteur_documenté'
                    args['limit']=int((q.get('limit') or ['50'])[0])
                    return self.send_json(_cached('learninginsights:'+repr(sorted(args.items())),20,lambda:learning_insights(**args)))
                except (ValueError,TypeError) as exc:
                    return self.send_json({'error':'invalid_learning_filters','detail':str(exc)},400)
            if path=='/api/procedures/annual':
                fid=(q.get('family_id') or [''])[0]
                if not fid or not row('SELECT id FROM case_families WHERE id=?',(fid,)):
                    return self.send_json({'error':'family_not_found'},404)
                year=(q.get('year') or [''])[0];ptype=(q.get('procedure') or [''])[0]
                model=build_family_journeys(fid)
                verified_cases=rows('SELECT id,validated,procedure_type,fiscal_years FROM cases WHERE family_id=? AND validated=1',(fid,))
                if year and ptype:
                    return self.send_json(year_procedure_membership(fid,year,ptype,journey=model,validated_cases=verified_cases))
                matrix=family_year_matrix(fid,journey=model,validated_cases=verified_cases)
                return self.send_json({'family_id':fid,'years':({year:matrix.get(year,[])} if year else matrix),
                                       'method':'Voies procédurales uniquement rattachées aux années par leurs propres sources.'})
            if path=='/api/learning':return self.send_json(learning_lab((q.get('status')or['candidate'])[0]))
            if path=='/api/trajectory':return self.send_json(trajectory_insights())
            if path=='/api/sources':
                if _request_actor(self).get('role')!='admin':return self.send_json({'error':'forbidden'},403)
                return self.send_json(sources_summary())
            if path=='/api/knowledge':
                typ=(q.get('type')or[''])[0];val=(q.get('value')or[''])[0];sql='SELECT * FROM knowledge_cards WHERE validated=1';p=[]
                if typ:sql+=' AND scope_type=?';p.append(typ)
                if val:sql+=' AND scope_value=?';p.append(val)
                sql+=' ORDER BY updated_at DESC';return self.send_json(rows(sql,tuple(p)))
            if path=='/api/playbook':
                args=tuple((q.get(k)or[''])[0] for k in ('service','sie','inspector','procedure','region'))
                return self.send_json(_cached('playbook:'+json.dumps(args,ensure_ascii=False),60,lambda:playbook(*args)))
            if path=='/api/jurisprudence':
                js=rows('SELECT * FROM jurisprudence ORDER BY decision_date DESC');qq=(q.get('q')or[''])[0].lower().strip()
                if qq:js=[x for x in js if qq in ' '.join(str(v) for v in x.values()).lower()]
                return self.send_json(js)
            m=re.fullmatch(r'/api/documents/(\d+)/analysis',path)
            if m:
                did=int(m.group(1));doc=row("SELECT d.*,c.family_id,c.company,c.document_type,c.doc_date FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?",(did,))
                if not doc:return self.send_json({'error':'document_not_found'},404)
                a=row("SELECT a.* FROM document_analysis a WHERE a.document_id=?",(did,))
                if _analysis_running(did):
                    return self.send_json({'processing':True,'document_id':did,'filename':doc['filename'],
                        'analysis_message':doc.get('analysis_message') or 'Traitement en cours',
                        'analysis_progress':doc.get('analysis_progress') or 1},202)
                orphan=doc.get('analysis_status') in {'queued','analyzing'} and not _analysis_running(did)
                reviewed=bool(a and _analysis_is_protected(did,a))
                indexed=row('SELECT COUNT(*) n FROM document_pages WHERE document_id=? AND LENGTH(TRIM(COALESCE(text,\'\')))>0',(did,))
                unreadable=bool(a and not indexed['n'] and not reviewed)
                if not reviewed and (doc.get('analysis_status')=='error' or orphan or unreadable):
                    return self.send_json({'processing':False,'document_id':did,'filename':doc['filename'],
                        'analysis_status':'error','retry_available':not reviewed,
                        'analysis_message':doc.get('analysis_message') or 'Traitement interrompu ou texte non exploitable. Reprenez l’analyse.',
                        'family_id':doc.get('family_id')},200)
                if not a:
                    if getattr(self,'consultant_identity',None) and not consultant_portal.owns(self.consultant_identity['id'],doc['family_id']):
                        return self.send_json({'document_id':did,'analysis_status':doc.get('analysis_status'),'structured':{},'retry_available':False})
                    p=_resolve_storage_path(doc.get('stored_path'),doc.get('filename'),DOCS)
                    if not p:return self.send_json({'error':'file_not_found'},404)
                    if doc.get('analysis_status') not in {'queued','analyzing'}:_start_analysis_job(did,doc['case_id'],doc['family_id'],p,doc['filename'])
                    st=row("SELECT analysis_status,analysis_progress,analysis_phase,analysis_message FROM documents WHERE id=?",(did,)) or {}
                    return self.send_json({'processing':True,'document_id':did,'filename':doc['filename'],**st},202)
                a={**a,'filename':doc['filename'],'case_id':doc['case_id'],'family_id':doc['family_id'],'company':doc['company'],'document_type':doc['document_type'],'doc_date':doc['doc_date']}
                try:a['structured']=json.loads(a.get('structured_json') or '{}')
                except Exception:a['structured']={}
                # Lecture seule : l'affichage est complété en mémoire, jamais réécrit en base. Une ré-analyse reste une action explicite.
                if 'risk_intelligence' not in a['structured'] or a['structured'].get('algorithm_version') not in {'9.1','9.2'}:
                    pgs=rows('SELECT page_no page,text,extraction_mode mode FROM document_pages WHERE document_id=? ORDER BY page_no',(did,))
                    if pgs:a['structured']=_merge_without_overwriting(a['structured'],analyze_document(pgs,a.get('filename') or ''),a)
                if 'question_requests' not in a['structured']:
                    from .question_intelligence import extract_requests
                    pgs=rows('SELECT page_no page,text,extraction_mode mode FROM document_pages WHERE document_id=? ORDER BY page_no',(did,))
                    a['structured']['question_requests']=extract_requests(pgs,a['structured'].get('stage_code') or a.get('stage_code') or '',a.get('filename') or '')
                    a['structured']['algorithm_version']='9.2'
                fam=row('SELECT manual_region FROM case_families WHERE id=?',(a.get('family_id'),)) or {}
                reg=row("SELECT learning_region FROM cases WHERE family_id=? AND COALESCE(learning_region,'')<>'' ORDER BY validated DESC,doc_date DESC LIMIT 1",(a.get('family_id'),)) or {}
                a['corpus_intelligence']=_cached('docintel:'+str(did),30,lambda:document_corpus_intelligence(did,a['structured'],a.get('family_id'),fam.get('manual_region') or reg.get('learning_region') or ''))
                a['contacts']=rows('SELECT * FROM document_contacts WHERE document_id=? ORDER BY confidence DESC,page_no,name',(did,));a['issues']=rows('SELECT * FROM case_issues WHERE document_id=? ORDER BY fiscal_year,issue_code,id',(did,)) or (a['structured'].get('issues') or []);a['financial_sources']=rows('SELECT fs.*,f.fiscal_year FROM financial_sources fs JOIN case_year_financials f ON f.id=fs.financial_id WHERE fs.document_id=? ORDER BY f.fiscal_year,fs.confidence DESC,fs.id',(did,));a['proposals']=rows("SELECT * FROM evidence_proposals WHERE document_id=? ORDER BY CASE status WHEN 'proposed' THEN 0 WHEN 'confirmed' THEN 1 ELSE 2 END,confidence DESC,page_no,category,id",(did,))
                a['validation_pack']=_document_review_pack(did,doc,a,a['structured'])
                a['can_reread']=a.get('review_status')=='auto' and not any(p.get('status')=='human_reviewed' for p in a['validation_pack']['info_proposals']) and not any(p.get('status') in {'confirmed','rejected'} for p in a['proposals'])
                return self.send_json(a)
            m=re.fullmatch(r'/api/families/([^/]+)/assignments',path)
            if m:
                fid=urllib.parse.unquote(m.group(1))
                if not row('SELECT id FROM case_families WHERE id=?',(fid,)):return self.send_json({'error':'family_not_found'},404)
                return self.send_json({'family_id':fid,'assignments':assignments_for(fid),'consultants':rows('SELECT id,display_name,role FROM workspace_users WHERE active=1 ORDER BY display_name')})
            if path=='/api/documents/search':
                try:
                    chosen=((q.get('family_ids') or [''])[0]).split(',') if 'family_ids' in q or (q.get('scope') or [''])[0]=='selection' else None
                    docs=((q.get('document_ids') or [''])[0]).split(',') if 'document_ids' in q or (q.get('documents_scope') or [''])[0]=='selection' else None
                    return self.send_json(search_documents((q.get('q') or [''])[0],family_ids=chosen,document_ids=docs,
                        fiscal_year=(q.get('fiscal_year') or [''])[0],limit=int((q.get('limit') or ['40'])[0]),offset=int((q.get('offset') or ['0'])[0])))
                except (ValueError,TypeError) as exc:return self.send_json({'error':'invalid_search','detail':str(exc)},400)
            m=re.fullmatch(r'/api/documents/(\d+)/passages',path)
            if m:
                did=int(m.group(1))
                doc=row('SELECT id FROM documents WHERE id=?',(did,))
                if not doc:return self.send_json({'error':'document_not_found'},404)
                query=(q.get('q')or[''])[0]
                try:page=int((q.get('page')or['0'])[0] or 0)
                except Exception:page=0
                try:limit=int((q.get('limit')or['40'])[0] or 40)
                except Exception:limit=40
                return self.send_json({'document_id':did,'items':_document_passages(did,query,page,limit)})
            m=re.fullmatch(r'/api/documents/(\d+)/file',path)
            if m:
                d=row('SELECT stored_path,filename FROM documents WHERE id=?',(int(m.group(1)),));p=_resolve_storage_path(d.get('stored_path'),d.get('filename'),DOCS) if d else None;return self.send_file(p) if p else self.send_json({'error':'file_not_found','detail':'PDF absent du package local ou chemin non réparable.'},404)
            if path=='/api/export/bi.csv':
                filters,data=_filtered_bi_export(q)
                metadata=scope_metadata(filters,data)
                b=('\ufeff'+csv_export(metadata,data,include_sources=_request_actor(self).get('role')=='admin')).encode('utf-8');self.send_response(200);self.send_header('Content-Type','text/csv; charset=utf-8');self.send_header('Content-Disposition','attachment; filename="ipbox_perimetre_filtre.csv"');self.send_header('X-IPBox-Filters',urllib.parse.quote(json.dumps(filters,ensure_ascii=False)));self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b);return
            if path=='/api/export/governance.json':
                filters,data=_filtered_bi_export(q);fids=sorted({x.get('family_id') for x in data if x.get('family_id')});qs=','.join('?' for _ in fids)
                payload={'version':'governance_export_v1','filters':filters,'families':rows(f"SELECT * FROM case_families WHERE id IN ({qs})",tuple(fids)) if fids else [],'financials':rows(f"SELECT * FROM case_year_financials WHERE family_id IN ({qs})",tuple(fids)) if fids else [],'audit':rows(f"SELECT * FROM audit_log WHERE entity_type='family' AND entity_id IN ({qs}) ORDER BY id",tuple(fids)) if fids else []}
                b=json.dumps(payload,ensure_ascii=False,indent=2,default=str).encode('utf-8');self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Disposition','attachment; filename="ipbox_gouvernance_filtree.json"');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b);return
            if path=='/api/export/knowledge':
                payload={'cases':rows('SELECT * FROM cases'),'families':rows('SELECT * FROM case_families'),'source_records':rows('SELECT * FROM source_records'),'events':rows('SELECT * FROM case_events'),'arguments':rows('SELECT * FROM argument_nodes'),'motifs':rows('SELECT * FROM motif_observations'),'knowledge_cards':rows('SELECT * FROM knowledge_cards'),'signals':rows('SELECT * FROM learning_signals'),'learning_candidates':rows('SELECT * FROM learning_candidates'),'jurisprudence':rows('SELECT * FROM jurisprudence')}
                if _request_actor(self).get('role')!='admin':
                    from .provenance import public_payload
                    payload=public_payload(payload)
                b=json.dumps(payload,ensure_ascii=False,indent=2,default=str).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Disposition','attachment; filename="ipbox_knowledge_export.json"');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b);return
            if path.startswith('/api/'):return self.send_json({'error':'not_found'},404)
            rel='index.html' if path in {'/',''} else path.lstrip('/');target=(STATIC/rel).resolve()
            if STATIC.resolve() not in target.parents and target!=STATIC.resolve():return self.send_error(403)
            return self.send_file(target if target.exists() else STATIC/'index.html')
        except Exception as e:return self.send_json({'error':'server_error','detail':str(e)},500)
    def do_POST(self):
        path=urllib.parse.urlparse(self.path).path
        try:
            if self.consultant_gate(path,write=True):return
            if path=='/api/auth/manager':
                data=self.body_json();uid=str(data.get('user') or '').strip()
                token=privileged_login(uid,str(data.get('pin') or ''))
                if not token:return self.send_json({'error':'unauthorized','detail':'Code manager incorrect ou non configuré.'},403)
                return self.send_json({'token':token,'user':uid,'expires_in':28800})
            if path=='/api/workspace/profiles':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Seuls les managers et administrateurs peuvent ajouter un profil consultant.'},403)
                try:
                    profile=create_consultant_profile(self.body_json().get('display_name'),actor)
                    _invalidate_cache()
                    return self.send_json(profile,201)
                except PermissionError as exc:return self.send_json({'error':'forbidden','detail':str(exc)},403)
                except ValueError as exc:return self.send_json({'error':'invalid_profile','detail':str(exc)},400)
            _invalidate_cache()
            if path in {'/api/trackers/preview','/api/trackers/apply'}:
                actor=_request_actor(self)
                if actor.get('role')!='admin':return self.send_json({'error':'forbidden','detail':'La synchronisation des trackers est réservée à l’administration.'},403)
                from .tracker_sync import preview_sync,apply_sync
                fields,files=parse_multipart(self)
                if len(files)!=1 or Path(files[0]['filename']).suffix.lower() not in {'.xlsx','.xlsm'}:return self.send_json({'error':'one_workbook_required','detail':'Sélectionnez un seul classeur XLSX / XLSM.'},400)
                f=files[0]
                try:
                    if path.endswith('/preview'):return self.send_json(preview_sync(f['filename'],f['content']))
                    result=apply_sync(f['filename'],f['content'],fields.get('token',''),actor)
                    refresh_comment_intelligence();rebuild_signals();_invalidate_cache()
                    return self.send_json(result)
                except ValueError as exc:return self.send_json({'error':'tracker_sync','detail':str(exc)},400)
            if path=='/api/activities/lookup':
                from .activity import lookup_siren
                try:return self.send_json(lookup_siren(self.body_json().get('siren')))
                except ValueError as exc:return self.send_json({'error':'activity_lookup','detail':str(exc)},400)
            m=re.fullmatch(r'/api/families/([^/]+)/activity',path)
            if m:
                from .activity import save_activity
                try:return self.send_json(save_activity(urllib.parse.unquote(m.group(1)),self.body_json(),_request_actor(self)))
                except ValueError as exc:return self.send_json({'error':'invalid_activity','detail':str(exc)},400)
            retry=re.fullmatch(r'/api/documents/(\d+)/retry-analysis',path)
            if retry:
                did=int(retry.group(1));document=row('SELECT d.*,c.family_id FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?',(did,))
                if not document:return self.send_json({'error':'document_not_found'},404)
                analysis=row('SELECT review_status FROM document_analysis WHERE document_id=?',(did,))
                if _analysis_is_protected(did,analysis):
                    return self.send_json({'error':'reviewed_analysis','detail':'L’analyse a été revue humainement. Ses corrections sont conservées ; utilisez la correction documentaire.'},409)
                target=_resolve_storage_path(document.get('stored_path'),document.get('filename'),DOCS)
                if not target:return self.send_json({'error':'file_not_found','detail':'Le PDF source est introuvable.'},404)
                started=_start_analysis_job(did,document['case_id'],document['family_id'],target,document['filename'])
                return self.send_json({'ok':True,'document_id':did,'started':started,'processing':True},202)
            if path=='/api/workspace/procedure-review':
                p=self.body_json()
                fid,lane,year,outcome,note=(str(p.get(k) or '').strip() for k in ('family_id','lane','year','outcome','note'))
                if lane not in ('DIC','RPC','CF','TA','RESCRIT','RH1','RH2') or outcome not in ('en_cours','favorable','defavorable','favorable_partiel') or not 1<=len(note)<=2000:
                    return self.send_json({'error':'Qualification ou justification manquante.'},422)
                snap=bulk_operational_snapshots([fid]).get(fid,{})
                available=snap.get('appeal_years',{}) if lane in ('RH1','RH2') else snap.get('procedure_years',{})
                if year not in map(str,available.get('CONTENTIEUX' if lane=='TA' else lane,[])):
                    return self.send_json({'error':'Exercice hors du parcours sélectionné.'},422)
                actor=_request_actor(self).get('display_name') or 'Consultant'
                with db() as con:
                    con.execute('INSERT INTO procedure_reviews VALUES(?,?,?,?,?,?) ON CONFLICT(family_id,lane,fiscal_year) DO UPDATE SET outcome=excluded.outcome,note=excluded.note,actor=excluded.actor',(fid,lane,year,outcome,note,actor))
                log('procedure_review','family',fid,{'lane':lane,'year':year,'outcome':outcome,'actor':actor,'note':note})
                _invalidate_cache()
                return self.send_json({'ok':True})
            if path=='/api/workspace/calendar':
                p=self.body_json()
                fid,key,task,due,owner=(str(p.get(k) or '').strip() for k in ('family_id','key','task','date','owner'))
                try:
                    if due:due=date.fromisoformat(due).isoformat()
                    if not re.fullmatch(r'(?:source|event|manual):[A-Za-z0-9_-]{1,120}|doc:\d+:\d+:[a-f0-9]{16}:[a-f0-9]{8}',key) or not 0<len(task)<=500 or owner not in ('Consultant','ONE LAW'):
                        raise ValueError()
                    version=int(p.get('version',0))
                except (TypeError,ValueError):return self.send_json({'error':'Données du calendrier invalides'},422)
                with db() as con:
                    if not con.execute('SELECT 1 FROM case_families WHERE id=?',(fid,)).fetchone():return self.send_json({'error':'Dossier introuvable'},404)
                    values=(task,due,owner,int(p.get('done') is True))
                    if version==0:
                        cur=con.execute('INSERT OR IGNORE INTO calendar_tasks VALUES(?,?,?,?,?,?,1)',(fid,key,*values))
                    else:
                        cur=con.execute('UPDATE calendar_tasks SET task=?,due_date=?,owner=?,done=?,version=version+1 WHERE family_id=? AND task_key=? AND version=?',(*values,fid,key,version))
                    if not cur.rowcount:return self.send_json({'error':'Échéance déjà modifiée. Actualisez la page.'},409)
                _invalidate_cache()
                return self.send_json({'ok':True,'version':version+1})
            if path=='/api/workspace/intakes':
                try:
                    result=create_intake(self.body_json(),_request_actor(self), scoped=bool(getattr(self,'consultant_identity',None)))
                    _invalidate_cache()
                    return self.send_json(result,201)
                except IntakeConflict as exc:return self.send_json({'error':'intake_conflict','detail':str(exc),'family_id':exc.family_id},409)
                except ValueError as exc:return self.send_json({'error':'invalid_intake','detail':str(exc)},422)
            if path=='/api/sie-gate/decisions':
                try:
                    p=self.body_json();actor=_request_actor(self)
                    result=sg.save_decision(p,actor.get('display_name') or actor.get('name') or 'Consultant')
                    _invalidate_cache();return self.send_json({'ok':True,'record':result})
                except (ValueError,TypeError) as e:return self.send_json({'error':'invalid_decision','detail':str(e)},422)
            if path=='/api/sie-gate/steps':
                try:
                    p=self.body_json();actor=_request_actor(self)
                    result=sg.save_step(p,actor.get('display_name') or actor.get('name') or 'Consultant')
                    _invalidate_cache();return self.send_json({'ok':True,'step':result})
                except (ValueError,TypeError) as e:return self.send_json({'error':'invalid_step','detail':str(e)},422)
            if path=='/api/sie-gate/participants':
                try:
                    p=self.body_json();actor=_request_actor(self)
                    result=sg.save_process_participant(p,actor.get('display_name') or actor.get('name') or 'Consultant')
                    _invalidate_cache();return self.send_json({'ok':True,'participant':result})
                except (ValueError,TypeError) as e:return self.send_json({'error':'invalid_participant','detail':str(e)},422)
            m=re.fullmatch(r'/api/sie-gate/participants/(\d+)/delete',path)
            if m:
                try:
                    actor=_request_actor(self);result=sg.delete_process_participant(int(m.group(1)),actor.get('display_name') or 'Consultant')
                    _invalidate_cache();return self.send_json(result)
                except ValueError as e:return self.send_json({'error':'invalid_participant','detail':str(e)},422)
            m=re.fullmatch(r'/api/sie-gate/steps/(\d+)/delete',path)
            if m:
                try:
                    actor=_request_actor(self);result=sg.delete_step(int(m.group(1)),actor.get('display_name') or 'Consultant')
                    _invalidate_cache();return self.send_json(result)
                except ValueError as e:return self.send_json({'error':'invalid_step','detail':str(e)},422)
            if path=='/api/ai/digibot/browser':
                p=self.body_json();action=str(p.get('action') or '')
                if action not in {'open','send','collect'}:return self.send_json({'error':'invalid_action'},400)
                if action=='send':
                    try:did=int(p.get('document_id') or 0)
                    except Exception:return self.send_json({'error':'invalid_document_id'},422)
                    document=row('SELECT * FROM documents WHERE id=?',(did,))
                    if not document:return self.send_json({'error':'document_not_found'},404)
                    target=_resolve_storage_path(document.get('stored_path'),document.get('filename'),DOCS)
                    if not target:return self.send_json({'error':'missing_pdf'},422)
                    passages=rows('SELECT page_no page,text FROM document_pages WHERE document_id=? ORDER BY page_no',(did,))
                    if not any(str(x.get('text') or '').strip() for x in passages):
                        passages,_,_=extract_pdf(target,allow_ocr=False)
                    if not passages:return self.send_json({'error':'missing_pages','detail':'Analysez d’abord ce PDF pour obtenir des pages lisibles.'},422)
                    prompt=build_prompt(passages,document.get('filename') or '')['prompt']
                    result=DIGIBOT_SESSION.enqueue('send',prompt=prompt,file_path=str(target),document_id=did)
                else:result=DIGIBOT_SESSION.enqueue(action,document_id=p.get('document_id'))
                return self.send_json(result,200 if not result.get('error') else 422)
            if path=='/api/documents/match-preview':
                fields,files=parse_multipart(self)
                if not files:return self.send_json({'error':'no_file'},400)
                f=files[0]
                if Path(f['filename']).suffix.lower()!='.pdf':return self.send_json({'error':'not_a_pdf'},400)
                try:
                    import tempfile
                    with tempfile.TemporaryDirectory(prefix='ipbox_match_') as tmp:
                        candidate=Path(tmp)/'preview.pdf';candidate.write_bytes(f['content'])
                        pages,_,_=extract_pdf(candidate,allow_ocr=False)
                    text='\n'.join(str(x.get('text') or '') for x in pages[:5])
                    return self.send_json({'filename':f['filename'],**rank_document(f['filename'],text)})
                except Exception as e:return self.send_json({'error':'preview_failed','detail':str(e)},422)
            m=re.fullmatch(r'/api/families/([^/]+)/editor/(notes|years)(?:/([^/]+))?',path)
            if m:
                fid=urllib.parse.unquote(m.group(1));kind=m.group(2);item=m.group(3);p=self.body_json()
                try:
                    if kind=='notes':
                        if p.get('action')=='delete' and item:return self.send_json(delete_note(fid,int(item)))
                        return self.send_json(save_note(fid,p,_request_actor(self).get('display_name','Consultant'),int(item) if item else None))
                    if kind=='years':
                        if p.get('action')=='delete' and item:result=delete_year(fid,item)
                        else:result=add_year(fid,p)
                        _invalidate_cache();return self.send_json(result)
                except (ValueError,TypeError) as e:return self.send_json({'error':'invalid_edit','detail':str(e)},422)
            if path in {'/api/ai/digibot/prepare','/api/ai/digibot/import','/api/ai/digibot/pages'}:
                p=self.body_json()
                try: did=int(p.get('document_id') or 0)
                except (TypeError,ValueError):return self.send_json({'error':'document_id_invalid'},400)
                document=row('SELECT id,filename,stored_path FROM documents WHERE id=?',(did,))
                if not document:return self.send_json({'error':'document_not_found'},404)
                if path.endswith('/pages'):
                    from .digibot_bridge import visual_batch
                    target=_resolve_storage_path(document.get('stored_path'),document.get('filename'),DOCS)
                    if not target or not target.is_file():return self.send_json({'detail':'PDF original indisponible.'},404)
                    try:return self.send_json(visual_batch(target,int(p.get('first') or 1),document['filename']))
                    except (ValueError,TypeError,RuntimeError) as exc:return self.send_json({'detail':str(exc)},422)
                pages=rows('SELECT page_no page,text FROM document_pages WHERE document_id=? ORDER BY page_no',(did,))
                visual=path.endswith('/import') and p.get('first') is not None
                if visual:
                    try:first=int(p['first'])
                    except (TypeError,ValueError):return self.send_json({'detail':'Page invalide'},422)
                    count=row('SELECT page_count FROM documents WHERE id=?',(did,))['page_count']
                    if first<1 or (count and first>count):return self.send_json({'detail':'Page invalide'},422)
                    last=min(first+1,count) if count else first+1
                    pages=[pg for pg in pages if first<=pg['page']<=last]
                    for n in range(first,last+1):
                        if not any(pg['page']==n for pg in pages):pages.append({'page':n,'text':''})
                # PDF natif présent mais pages non encore indexées : relecture à la demande,
                # sans OCR répétitif ni transmission au service externe.
                if not visual and not any(len(str(pg.get('text') or '').strip())>=30 for pg in pages):
                    target=_resolve_storage_path(document.get('stored_path'),document.get('filename'),DOCS)
                    if target and target.suffix.lower()=='.pdf':
                        extracted,mode,err=extract_pdf(target,allow_ocr=False)
                        if any(len(str(pg.get('text') or '').strip())>=30 for pg in extracted):
                            with db() as con:
                                for pg in extracted:
                                    con.execute('INSERT OR REPLACE INTO document_pages(document_id,page_no,text,extraction_mode) VALUES(?,?,?,?)',
                                                (did,pg['page'],pg.get('text',''),pg.get('mode','native')))
                            pages=[{'page':pg['page'],'text':pg.get('text','')} for pg in extracted]
                if not visual and not any(len(str(pg.get('text') or '').strip())>=30 for pg in pages):
                    return self.send_json({'error':'no_readable_pages','detail':'Document sans texte exploitable. Lancez d’abord l’analyse OCR de cette pièce dans IPBox ; le fichier PDF reste consultable ci-dessous.'},409)
                try:
                    if path.endswith('/prepare'):
                        result=build_prompt(pages,str(document.get('filename') or 'Document'))
                        return self.send_json({'document_id':did,'filename':document['filename'],'file_url':f'/api/documents/{did}/file',**result})
                    result=validate_answer(p.get('response'),pages)
                    with db() as con:
                        con.executemany('''INSERT OR IGNORE INTO digibot_document_facts
                            (document_id,page,category,quote,observation) VALUES (?,?,?,?,?)''',
                            [(did,x['page'],x['categorie'],x['citation'],x['observation']) for x in result['faits'] if x['source_verifiee']])
                    _invalidate_cache()
                    log('digibot_result_imported','document',str(did),{'motifs_candidats':len(result['motifs_retenus_candidats']),'citations_exclues':len(result['propositions_exclues']),'auto_validation':False})
                    return self.send_json({'document_id':did,'filename':document['filename'],**result})
                except (ValueError,TypeError) as exc:
                    return self.send_json({'error':'digibot_import_invalid','detail':str(exc)},422)
            if path=='/api/governance/families/merge':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Fusion réservée aux profils Manager/Admin.'},403)
                p=self.body_json()
                if str(p.get('confirmation') or '').strip().upper()!='FUSIONNER':return self.send_json({'error':'confirmation_required','detail':'Tapez FUSIONNER pour confirmer la consolidation.'},409)
                backup=make_governance_db_snapshot('avant_fusion')
                try:
                    d=merge_families(str(p.get('source_id') or ''),str(p.get('target_id') or ''),actor,str(p.get('reason') or '').strip(),str(p.get('finance_policy') or 'prefer_target'))
                    rebuild_signals();_invalidate_cache();d['database_snapshot']=backup.name;return self.send_json(d)
                except LookupError as e:return self.send_json({'error':'not_found','detail':str(e)},404)
                except ValueError as e:return self.send_json({'error':'invalid_merge','detail':str(e)},400)
            m=re.fullmatch(r'/api/governance/families/([^/]+)/delete',path)
            if m:
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Suppression réservée aux profils Manager/Admin.'},403)
                p=self.body_json();fid=urllib.parse.unquote(m.group(1));backup=make_governance_db_snapshot('avant_suppression')
                try:
                    d=delete_family(fid,actor,str(p.get('confirmation') or ''),str(p.get('reason') or '').strip())
                    rebuild_signals();_invalidate_cache();d['database_snapshot']=backup.name;return self.send_json(d)
                except LookupError as e:return self.send_json({'error':'not_found','detail':str(e)},404)
                except ValueError as e:return self.send_json({'error':'confirmation_required','detail':str(e)},409)
            if path=='/api/knowledge/questions/review':
                from .question_intelligence import review_question
                p=self.body_json();actor=_request_actor(self)
                try:
                    result=review_question(int(p.get('document_id') or 0),str(p.get('signature') or ''),
                      str(p.get('verdict') or ''),str(p.get('note') or '').strip(),actor.get('display_name') or actor.get('role') or 'Consultant')
                    _invalidate_cache();return self.send_json(result)
                except (ValueError,LookupError) as exc:return self.send_json({'error':'invalid_review','detail':str(exc)},400)
            if path=='/api/quality/scope/resolve':
                if not _can_review(_request_actor(self)):return self.send_json({'error':'forbidden','detail':'L’arbitrage qualité est réservé aux managers et administrateurs.'},403)
                p=self.body_json();sig=str(p.get('signature') or '').strip();status=str(p.get('status') or '').strip()
                note=str(p.get('note') or '').strip()
                if status not in ('open','reviewed','resolved'):
                    return self.send_json({'error':'invalid_status'},400)
                prior=row('SELECT * FROM scope_quality_alerts WHERE signature=?',(sig,))
                if not prior:return self.send_json({'error':'alert_not_found'},404)
                if status in ('reviewed','resolved') and len(note)<12:
                    return self.send_json({'error':'note_required','detail':'Précisez votre arbitrage (au moins 12 caractères).'},400)
                actor=_request_actor(self)
                with db() as con:
                    con.execute('''CREATE TABLE IF NOT EXISTS scope_quality_decisions (
                      id INTEGER PRIMARY KEY AUTOINCREMENT,signature TEXT NOT NULL,family_id TEXT NOT NULL,
                      previous_status TEXT,new_status TEXT,note TEXT,reviewer TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
                    con.execute('INSERT INTO scope_quality_decisions(signature,family_id,previous_status,new_status,note,reviewer) VALUES(?,?,?,?,?,?)',
                                (sig,prior['family_id'],prior.get('status') or 'open',status,note,actor.get('display_name') or actor.get('role') or 'Consultant'))
                    con.execute('UPDATE scope_quality_alerts SET status=? WHERE signature=?',(status,sig))
                _invalidate_cache();log('scope_quality_reviewed','family',prior['family_id'],{'signature':sig,'status':status})
                return self.send_json({'ok':True,'signature':sig,'status':status})
            if path=='/api/import':
                fields,files=parse_multipart(self)
                if not files:return self.send_json({'error':'no_file'},400)
                actor=_request_actor(self)
                try: assignments=json.loads(fields.get('assignments_json') or '{}')
                except Exception: assignments={}
                res=[]
                for f in files:
                    assign=assignments.get(f['filename']) if isinstance(assignments,dict) else {}
                    assign=assign if isinstance(assign,dict) else {}
                    ext=Path(f['filename']).suffix.lower()
                    if getattr(self,'consultant_identity',None):
                        cid=assign.get('case_id') or fields.get('case_id')
                        case=row('SELECT family_id FROM cases WHERE id=?',(cid,)) if cid else None
                        target_fid=assign.get('family_id') or (case or {}).get('family_id')
                        if ext!='.pdf' or not consultant_portal.owns(actor['id'],target_fid) or (cid and (case or {}).get('family_id')!=target_fid):
                            res.append({'filename':f['filename'],'error':'forbidden','detail':'Choisissez un PDF et un dossier de votre portefeuille.'})
                            continue
                    if ext in {'.xlsx','.xlsm'}:
                        try:
                            parsed=parse_priority_source(f['content'],f['filename'])
                            res.append(ingest_priority_tracker(f['filename'],f['content'],parsed=parsed));refresh_comment_intelligence()
                            rebuild_signals()
                        except ValueError:
                            try:res.append(_ingest_xlsx(f['filename'],f['content']))
                            except Exception as e:res.append({'filename':f['filename'],'error':'XLSX non reconnu ou illisible','detail':str(e)})
                        except Exception as e:res.append({'filename':f['filename'],'error':'Suivi prioritaire non importé','detail':str(e)})
                        continue
                    if ext in {'.tsv','.txt'}:
                        try:
                            parsed=parse_priority_source(f['content'],f['filename']);res.append(ingest_priority_tracker(f['filename'],f['content'],parsed=parsed));refresh_comment_intelligence();rebuild_signals()
                        except Exception as e:res.append({'filename':f['filename'],'error':'Tableau de suivi non reconnu','detail':str(e)})
                        continue
                    if ext!='.pdf':res.append({'filename':f['filename'],'error':'Formats supportés : PDF, XLSX/XLSM, TSV/TXT'});continue
                    requested_case=row('SELECT family_id FROM cases WHERE id=?',((assign.get('case_id') or fields.get('case_id') or '').strip(),)) or {}
                    desired_fid=(assign.get('family_id') or requested_case.get('family_id') or '').strip()
                    try:
                        inspectors=_normalize_import_inspectors(assign.get('inspectors'))
                    except ValueError as exc:
                        res.append({'filename':f['filename'],'error':'invalid_inspectors','detail':str(exc)});continue
                    doc_date=str(assign.get('doc_date') or '').strip()
                    if doc_date:
                        try:
                            if date.fromisoformat(doc_date).isoformat()!=doc_date:raise ValueError
                        except ValueError:
                            res.append({'filename':f['filename'],'error':'invalid_document_date','detail':'La date de la pièce doit être une date valide au format AAAA-MM-JJ.'});continue
                    text_limits={'document_type':160,'outcome':40,'region':120,'sie':160,'service':160,'summary':4000}
                    invalid_text=next((key for key,limit in text_limits.items() if len(str(assign.get(key) or '').strip())>limit),None)
                    if invalid_text:
                        res.append({'filename':f['filename'],'error':'field_too_long','detail':f'Le champ {invalid_text} dépasse sa longueur maximale.'});continue
                    allowed_outcomes={'','en_cours','contentieux','favorable','favorable_partiel','defavorable','mixte','non_qualifie'}
                    if str(assign.get('outcome') or '').strip() not in allowed_outcomes:
                        res.append({'filename':f['filename'],'error':'invalid_outcome','detail':'L’issue sélectionnée n’est pas reconnue.'});continue
                    try:event_id=int(assign.get('event_id') or 0)
                    except (ValueError,TypeError):event_id=-1
                    event=row('SELECT * FROM case_events WHERE id=?',(event_id,)) if event_id else None
                    if event_id and (not event or not desired_fid or event['family_id']!=desired_fid):
                        res.append({'filename':f['filename'],'error':'event_assignment_mismatch','detail':'Cette étape ne correspond pas au dossier sélectionné. Choisissez une étape de ce dossier ou retirez son rattachement.'});continue
                    if inspectors and not event_id:
                        res.append({'filename':f['filename'],'error':'inspectors_require_event','detail':'Sélectionnez une étape existante pour affecter les inspecteurs.'});continue
                    if assign.get('family_id') and requested_case.get('family_id') and assign['family_id']!=requested_case['family_id']:
                        res.append({'filename':f['filename'],'error':'case_assignment_mismatch','detail':'Le document et le dossier sélectionnés ne correspondent pas.'});continue
                    sha=sha256_bytes(f['content']);ex=row('SELECT * FROM documents WHERE sha256=?',(sha,))
                    if ex:
                        existing_case=row('SELECT family_id FROM cases WHERE id=?',(ex['case_id'],)) or {}
                        if desired_fid and desired_fid != existing_case.get('family_id'):
                            res.append({'filename':f['filename'],'error':'duplicate_another_family',
                                        'detail':'Cette pièce est déjà rattachée à un autre client. Ouvrez l’affectation du document existant pour arbitrer : aucun dossier n’a été modifié.',
                                        'document_id':ex['id'],'case_id':ex['case_id']});continue
                        if event_id:
                            with db() as con:
                                con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(event_id,ex['id'],'pièce affectée par le consultant'))
                                _attach_import_inspectors(con,event_id,ex['id'],inspectors,f['filename'])
                        res.append({'filename':f['filename'],'duplicate':True,'case_id':ex['case_id'],'document_id':ex['id'],'analysis_status':ex.get('analysis_status') or 'review','analysis_progress':ex.get('analysis_progress') or 100,'view_url':f"/api/documents/{ex['id']}/file"});continue
                    target=DOCS/f'{sha[:16]}_{Path(f["filename"]).name}';target.write_bytes(f['content'])
                    pages,mode,error=extract_pdf(target,allow_ocr=False);meta=guess_metadata(pages,f['filename']) if pages else {'company':Path(f['filename']).stem,'document_type':'PDF importé'}
                    for k in ['company','asset','service','region','sie','inspector','procedure_type','phase','fiscal_years']:
                        if assign.get(k):meta[k]=assign[k]
                        elif fields.get(k):meta[k]=fields[k]
                    requested=(assign.get('case_id') or fields.get('case_id')or'').strip();existing=row('SELECT * FROM cases WHERE id=?',(requested,)) if requested else None
                    if doc_date:meta['doc_date']=doc_date
                    for key in ('document_type','outcome','summary','region','sie'):
                        if assign.get(key):meta[key]=str(assign[key]).strip()
                    if inspectors:meta['inspector']=inspectors[0]
                    if event:
                        meta['phase']=event.get('phase') or event.get('event_type') or meta.get('phase','non_qualifie')
                    requested_fid=(assign.get('family_id') or '').strip()
                    # Never create a new client family silently from a document name.
                    # Existing family is required, except when user expressly requests creation.
                    if not requested_fid and not existing and not assign.get('create_new'):
                        res.append({'filename':f['filename'],'error':'family_assignment_required','detail':'Choisissez un dossier client existant ou confirmez « Créer une nouvelle entité ». Aucun dossier n’a été créé.'})
                        try:target.unlink()
                        except OSError:pass
                        continue
                    assigned_family=row('SELECT * FROM case_families WHERE id=?',(requested_fid,)) if requested_fid else None
                    if requested_fid and not assigned_family:
                        res.append({'filename':f['filename'],'error':'unknown_family','detail':'L’entité sélectionnée n’existe pas.'});continue
                    if assigned_family:meta['company']=assigned_family.get('company_display') or meta.get('company')
                    base=(re.sub(r'[^A-Z0-9]+','_',str(meta.get('company')or'CASE').upper()).strip('_')[:34]+'_'+sha[:12].upper())
                    cid=requested if existing else _unique_case_id(base)
                    try:
                        with db() as con:
                            if existing:
                                updates={'validated':0,'status':'Nouveau document à revoir'}
                                for key in ('doc_date','document_type','outcome','summary','region','sie','inspector','service'):
                                    if assign.get(key) or (key=='doc_date' and doc_date) or (key=='inspector' and inspectors):
                                        updates[key]=meta.get(key,'')
                                set_clause=','.join(f'{key}=?' for key in updates)
                                con.execute(f"UPDATE cases SET {set_clause},updated_at=CURRENT_TIMESTAMP WHERE id=?",(*updates.values(),cid));fid=existing.get('family_id') or ensure_family(con,existing.get('company',''))
                            else:
                                fid=assigned_family.get('id') if assigned_family else ensure_family(con,meta.get('company',''),asset=meta.get('asset',''))
                                con.execute('INSERT INTO cases(id,family_id,company,asset,doc_date,document_type,status,service,region,sie,inspector,summary,fiscal_years,source_file,procedure_type,phase,outcome,source_quality,evidence_weight,validated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)',(cid,fid,meta.get('company',''),meta.get('asset',''),meta.get('doc_date',''),meta.get('document_type','PDF importé'),'Import à revoir',meta.get('service',''),meta.get('region',''),meta.get('sie',''),meta.get('inspector',''),meta.get('summary',''),meta.get('fiscal_years',''),f['filename'],meta.get('procedure_type','non_qualifie'),meta.get('phase','non_qualifie'),str(assign.get('outcome') or '').strip() or 'non_qualifie','imported_unreviewed',0.0))
                            manual_assign=bool(assign.get('family_id') or assign.get('case_id') or assign.get('fiscal_years') or assign.get('procedure_type') or assign.get('phase') or assign.get('event_id') or assign.get('doc_date') or assign.get('document_type') or assign.get('outcome') or assign.get('summary') or assign.get('region') or assign.get('sie') or inspectors)
                            # Sans affectation explicite, la préanalyse reste une proposition à revoir.
                            # Elle ne doit pas être traitée comme une affectation certaine dans les apprentissages.
                            pol=document_assignment_policy(.65,has_family=bool(fid),has_year=bool(meta.get('fiscal_years')),has_procedure=bool(meta.get('procedure_type') and meta.get('procedure_type')!='non_qualifie'),conflicting=False)
                            assignment_status='manual' if manual_assign else pol['status']
                            assignment_source='import_wizard' if manual_assign else 'analysis_proposal'
                            cur=con.execute("INSERT INTO documents(case_id,filename,stored_path,sha256,page_count,extraction_mode,analysis_status,native_text_chars,analysis_progress,analysis_phase,analysis_message,assignment_status,assignment_source,assigned_by,assigned_at) VALUES(?,?,?,?,?,?,?, ?,1,'queued','Enregistré · analyse en attente',?,?,?,CURRENT_TIMESTAMP)",(cid,f['filename'],str(target.relative_to(ROOT)),sha,len(pages),mode,'queued',sum(len(x.get('text','') or '') for x in pages),assignment_status,assignment_source,actor.get('display_name',''))) ;did=cur.lastrowid
                            for pg in pages:con.execute('INSERT INTO document_pages(document_id,page_no,text,extraction_mode) VALUES(?,?,?,?)',(did,pg['page'],pg.get('text',''),pg.get('mode','')))
                            if event_id:
                                con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(event_id,did,'pièce affectée par le consultant'))
                                _attach_import_inspectors(con,event_id,did,inspectors,f['filename'])
                    except sqlite3.IntegrityError:
                        ex=row('SELECT * FROM documents WHERE sha256=?',(sha,))
                        if not ex:raise
                        owner=row('SELECT family_id FROM cases WHERE id=?',(ex['case_id'],)) or {}
                        if owner.get('family_id')!=fid:
                            res.append({'filename':f['filename'],'error':'duplicate_another_family','detail':'Cette pièce vient d’être enregistrée dans un autre dossier. Aucun rattachement créé.'});continue
                        if event_id:
                            with db() as con:
                                con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(event_id,ex['id'],'pièce affectée par le consultant'))
                                _attach_import_inspectors(con,event_id,ex['id'],inspectors,f['filename'])
                        res.append({'filename':f['filename'],'duplicate':True,'case_id':ex['case_id'],'document_id':ex['id'],'analysis_status':ex.get('analysis_status') or 'review','view_url':f"/api/documents/{ex['id']}/file"});continue
                    _start_analysis_job(did,cid,fid,target,f['filename']);log('document_imported','case',cid,{'file':f['filename'],'mode':mode,'analysis_status':'queued'})
                    res.append({'filename':f['filename'],'case_id':cid,'document_id':did,'mode':mode,'metadata':meta,'analysis_status':'queued','analysis_progress':1,'view_url':f'/api/documents/{did}/file'})
                _invalidate_cache();return self.send_json({'results':res,'analysis_async':True})
            m=re.fullmatch(r'/api/events/(\d+)/documents',path)
            if m:
                fields,files=parse_multipart(self);payload,status=_store_pdfs_on_event(int(m.group(1)),fields,files);return self.send_json(payload,status)
            m=re.fullmatch(r'/api/families/([^/]+)/rounds/([^/]+)/documents',path)
            if m:
                fid=urllib.parse.unquote(m.group(1));stage=urllib.parse.unquote(m.group(2));fam=row('SELECT * FROM case_families WHERE id=?',(fid,))
                if not fam:return self.send_json({'error':'family_not_found'},404)
                fields,files=parse_multipart(self)
                # Reuse an existing round when available, otherwise create the missing round first.
                ev=row("SELECT * FROM case_events WHERE family_id=? AND (phase=? OR event_type=?) ORDER BY id DESC LIMIT 1",(fid,stage,stage))
                if not ev:
                    label=(fields.get('round_label') or stage.replace('_',' ').strip()).strip()
                    with db() as con:
                        cur=con.execute("INSERT INTO case_events(family_id,event_date,event_type,phase,actor,summary,source_tier,confidence,procedure_path) VALUES(?,?,?,?,?,?,?,?,?)",
                          (fid,fields.get('event_date') or '',stage,stage,fields.get('actor') or '',label,'user_round_upload',1.0,fields.get('procedure_path') or ''))
                        eid=cur.lastrowid
                else:eid=ev['id']
                payload,status=_store_pdfs_on_event(eid,fields,files);return self.send_json(payload,status)
            m=re.fullmatch(r'/api/documents/(\d+)/assign',path)
            if m:
                did=int(m.group(1));p=self.body_json();actor=_request_actor(self);doc=row("SELECT d.*,c.family_id,c.company FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?",(did,))
                if not doc:return self.send_json({'error':'document_not_found'},404)
                fid=(p.get('family_id') or '').strip();fam=row('SELECT * FROM case_families WHERE id=?',(fid,)) if fid else None
                if fid and not fam:return self.send_json({'error':'unknown_family','detail':'Le dossier sélectionné est introuvable.'},422)
                target_fid=fid or doc.get('family_id')
                try:event_id=int(p.get('event_id') or 0)
                except (ValueError,TypeError):event_id=-1
                event=row('SELECT family_id FROM case_events WHERE id=?',(event_id,)) if event_id else None
                if event_id and (not event or event['family_id']!=target_fid):
                    return self.send_json({'error':'event_assignment_mismatch','detail':'Choisissez une étape appartenant au dossier sélectionné.'},422)
                if target_fid!=doc.get('family_id') and 'event_id' not in p:
                    return self.send_json({'error':'event_assignment_required','detail':'Confirmez aussi l’étape ou son retrait lors du changement de dossier.'},422)
                lane={'controle_fiscal':'CF','dic':'DIC','rpc':'RPC','reclamation_contentieuse':'RPC','contentieux':'CONTENTIEUX'}.get(p.get('procedure_type'))
                create=p.get('create_stage')
                stages={code:label for code,label,_ in PROCESS_DEFS.get(lane,{}).get('stages',[])}
                if create and (create not in stages or event_id or not target_fid):
                    return self.send_json({'detail':'Choisissez un jalon du parcours sélectionné.'},422)
                with db() as con:
                    con.execute('BEGIN IMMEDIATE')
                    if getattr(self,'consultant_identity',None):
                        uid=self.consultant_identity['id']
                        owner=con.execute('SELECT c.family_id FROM cases c JOIN documents d ON d.case_id=c.id WHERE d.id=?',(did,)).fetchone()
                        if not owner or any(not consultant_portal.owns(uid,key) for key in (owner['family_id'],target_fid)):
                            return self.send_json({'detail':'Seul le responsable des dossiers concernés peut affecter la pièce.'},403)
                    if create:
                        linked=con.execute('''SELECT e.id FROM event_documents ed JOIN case_events e ON e.id=ed.event_id
                            WHERE ed.document_id=? AND e.family_id=? AND e.stage_code=? AND e.fiscal_years=? ORDER BY e.id LIMIT 1''',
                            (did,target_fid,create,p.get('fiscal_years') or '')).fetchone()
                        event_id=linked[0] if linked else con.execute('''INSERT INTO case_events
                            (family_id,case_id,event_date,event_type,phase,summary,procedure_path,stage_code,fiscal_years,source_tier,confidence)
                            VALUES(?,?,?,?,?,?,?,?,?,'human_edit',1)''',(target_fid,doc['case_id'],p.get('event_date') or '',
                            create,stages[create],stages[create],{'CF':'control','CONTENTIEUX':'contentieux'}.get(lane,lane.lower()),
                            create,p.get('fiscal_years') or '')).lastrowid
                        p['phase']=stages[create]
                    if fam:
                        con.execute("UPDATE cases SET family_id=?,company=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(fid,fam.get('company_display') or doc.get('company'),doc['case_id']))
                    updates={k:str(p.get(k) or '').strip() for k in ('fiscal_years','procedure_type','phase') if k in p}
                    if updates:
                        sets=','.join(f"{k}=?" for k in updates);con.execute(f"UPDATE cases SET {sets},updated_at=CURRENT_TIMESTAMP WHERE id=?",tuple(updates.values())+(doc['case_id'],))
                    con.execute("UPDATE documents SET assignment_status='manual',assignment_source='consultant_assignment',assigned_by=?,assigned_at=CURRENT_TIMESTAMP WHERE id=?",(actor.get('display_name',''),did))
                    if ('event_id' in p and not p.get('keep_links')) or target_fid!=doc.get('family_id'):
                        con.execute('DELETE FROM event_documents WHERE document_id=?',(did,))
                    if event_id:con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) VALUES(?,?,?)',(event_id,did,'pièce affectée par le consultant'))
                log('document_assigned','document',str(did),{'actor':actor,**p});_invalidate_cache();return self.send_json({'ok':True,'document_id':did,'case_id':doc['case_id'],'event_id':event_id,'family_id':target_fid})
            m=re.fullmatch(r'/api/documents/(\d+)/evidence',path)
            if m:
                did=int(m.group(1));p=self.body_json()
                doc=row("SELECT d.*,c.family_id FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?",(did,))
                if not doc:return self.send_json({'error':'document_not_found'},404)
                category=str(p.get('category') or '').strip()
                if category=='__other__':category=str(p.get('custom_category') or '').strip()
                sub=str(p.get('submotive') or 'À qualifier').strip()
                excerpt=str(p.get('excerpt') or '').strip()
                try:page_no=int(p.get('page_no') or 0)
                except Exception:page_no=0
                if not category:return self.send_json({'error':'category_required','detail':'Choisissez un motif ou saisissez un motif personnalisé.'},400)
                if len(excerpt)<25 or page_no<=0:return self.send_json({'error':'source_passage_required','detail':'Chaque motif doit être rattaché à un passage source du document.'},400)
                if not _passage_belongs_to_page(did,page_no,excerpt):return self.send_json({'error':'source_passage_invalid','detail':'Le passage choisi ne peut pas être rapproché de la page sélectionnée.'},400)
                conf=max(.5,min(.95,float(p.get('confidence') or .72)))
                with db() as con:
                    cur=con.execute("INSERT INTO evidence_proposals(case_id,document_id,page_no,category,submotive,excerpt,confidence,status,reviewer_note) VALUES(?,?,?,?,?,?,?,'proposed',?)",
                      (doc['case_id'],did,page_no,category,sub,excerpt,conf,'Motif ajouté manuellement depuis le document'))
                    eid=cur.lastrowid
                _invalidate_cache();log('evidence_manual_proposed','document',str(did),{'evidence_id':eid,'category':category,'page_no':page_no})
                return self.send_json({'ok':True,'evidence_id':eid,'proposal':row('SELECT * FROM evidence_proposals WHERE id=?',(eid,))})
            m=re.fullmatch(r'/api/source-records/(\d+)/comment-correction',path)
            if m:
                sid=int(m.group(1));src=row('SELECT id,family_id,comments FROM source_records WHERE id=?',(sid,))
                if not src:return self.send_json({'error':'source_not_found'},404)
                payload=self.body_json()
                if 'corrected_comment' not in payload:return self.send_json({'error':'comment_required','detail':'Le commentaire corrigé doit être transmis.'},400)
                corrected=str(payload['corrected_comment'] or '').strip()
                if len(corrected)>5000:return self.send_json({'error':'comment_too_long'},400)
                reviewer=str(self.headers.get('X-IPBox-User') or 'consultant')[:100]
                with db() as con:
                    con.execute('''INSERT INTO source_comment_corrections(source_record_id,corrected_comment,reviewed_by)
                     VALUES(?,?,?) ON CONFLICT(source_record_id) DO UPDATE SET corrected_comment=excluded.corrected_comment,
                     reviewed_by=excluded.reviewed_by,updated_at=CURRENT_TIMESTAMP''',(sid,corrected,reviewer))
                refresh_record_comment_facts(sid)
                _invalidate_cache()
                log('source_comment_corrected','source_record',str(sid),{'family_id':src.get('family_id'),'length':len(corrected),'reviewer':reviewer})
                return self.send_json({'ok':True,'source_record_id':sid,'corrected_comment':corrected,'source_raw_preserved':True})
            if path=='/api/governance/anomalies/batch-review':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Accès Manager/Admin requis.'},403)
                payload=self.body_json()
                if payload.get('decision')!='duplicate_display':return self.send_json({'error':'invalid_decision'},400)
                raw=payload.get('signatures',[])
                if not isinstance(raw,list) or not raw or len(raw)>500:return self.send_json({'error':'invalid_signatures'},400)
                # Bulk display grouping is intentionally limited to exact duplicates.
                # Multi-year recurrence can reflect different legal scopes and must be reviewed separately.
                existing={i['signature']:i for i in governance_anomalies(100000)['items']}
                good=[]
                for sig in dict.fromkeys(str(x) for x in raw):
                    issue=existing.get(sig)
                    if issue is None or issue['kind'] not in {'jalon_identique','commentaire_repete','motif_duplique'}:
                        return self.send_json({'error':'unsafe_batch_item','detail':'Regroupement collectif limité aux doublons stricts ; vérifiez les cas multi-exercices individuellement.'},400)
                    good.append(sig)
                reviewer=str(self.headers.get('X-IPBox-User') or 'manager')[:100]
                note='Affichage regroupé en masse, pièces et sources conservées. Aucun fait fiscal supprimé.'
                with db() as con:
                    con.executemany('''INSERT INTO governance_issue_reviews(signature,decision,note,reviewed_by)
                        VALUES(?,'duplicate_display',?,?)
                        ON CONFLICT(signature) DO UPDATE SET decision=excluded.decision,note=excluded.note,
                        reviewed_by=excluded.reviewed_by,reviewed_at=CURRENT_TIMESTAMP''',[(sig,note,reviewer) for sig in good])
                log('governance_duplicate_batch_grouped','governance','batch',{'count':len(good),'reviewer':reviewer,'preserved_sources':True})
                _invalidate_cache()
                return self.send_json({'ok':True,'updated':len(good),'source_records_deleted':0})
            if path=='/api/governance/anomalies/review':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Accès Manager/Admin requis.'},403)
                payload=self.body_json()
                signature=str(payload.get('signature') or '').strip()
                decision=str(payload.get('decision') or '').strip()
                note=str(payload.get('note') or '').strip()[:1500]
                allowed_decisions={'duplicate_display','legitimate','needs_update','pending'}
                if decision not in allowed_decisions:return self.send_json({'error':'invalid_decision'},400)
                # A signature must correspond to a real observed anomaly.
                existing={i['signature']:i for i in governance_anomalies(100000)['items']}
                if signature not in existing:return self.send_json({'error':'anomaly_not_found'},404)
                reviewer=str(self.headers.get('X-IPBox-User') or 'consultant')[:100]
                with db() as con:
                    con.execute('''INSERT INTO governance_issue_reviews(signature,decision,note,reviewed_by)
                      VALUES(?,?,?,?) ON CONFLICT(signature) DO UPDATE SET decision=excluded.decision,
                      note=excluded.note,reviewed_by=excluded.reviewed_by,reviewed_at=CURRENT_TIMESTAMP''',
                      (signature,decision,note,reviewer))
                log('governance_issue_reviewed','family',existing[signature]['family_id'],
                    {'signature':signature,'decision':decision,'note':note,'record_ids':existing[signature]['record_ids']})
                _invalidate_cache()
                return self.send_json({'ok':True,'signature':signature,'decision':decision})
            m=re.fullmatch(r'/api/documents/(\d+)/validate-info',path)
            if m:
                did=int(m.group(1));p=self.body_json();doc=row("SELECT d.*,c.family_id FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?",(did,))
                if not doc:return self.send_json({'error':'document_not_found'},404)
                fields=p.get('fields') if isinstance(p.get('fields'),dict) else p
                allowed={'doc_date','fiscal_years','service','sie','inspector','phase','outcome'}
                outcome_allowed={'favorable','favorable_partiel','defavorable','contentieux','en_cours','non_qualifie','mixte','a_revoir'}
                if not isinstance(fields,dict):return self.send_json({'error':'fields_required','detail':'Aucun champ transmis. Corrigez les champs avant validation.'},400)
                invalid=set(fields)-allowed
                if invalid:return self.send_json({'error':'unknown_fields','detail':'Champs non modifiables : '+', '.join(sorted(invalid))},400)
                updates={k:str(v if v is not None else '').strip() for k,v in fields.items() if k in allowed}
                if not updates:return self.send_json({'error':'fields_required','detail':'Aucun champ valide à enregistrer.'},400)
                if updates.get('outcome') and updates['outcome'] not in outcome_allowed:return self.send_json({'error':'invalid_outcome'},400)
                if updates.get('doc_date') and not re.fullmatch(r'\d{4}-\d{2}-\d{2}',updates['doc_date']):return self.send_json({'error':'invalid_date','detail':'Date attendue au format AAAA-MM-JJ.'},400)
                if len(updates.get('fiscal_years',''))>120:return self.send_json({'error':'invalid_years','detail':'Liste des exercices trop longue.'},400)
                reviewer=str(self.headers.get('X-IPBox-User') or 'consultant')[:100]
                with db() as con:
                    for key,value in updates.items():
                        con.execute('''INSERT INTO document_field_reviews(document_id,field_key,reviewed_value,reviewed_by)
                            VALUES(?,?,?,?) ON CONFLICT(document_id,field_key)
                            DO UPDATE SET reviewed_value=excluded.reviewed_value,reviewed_by=excluded.reviewed_by,updated_at=CURRENT_TIMESTAMP''',
                            (did,key,value,reviewer))
                    if updates:
                        if 'phase' in updates:
                            updates['procedure_type']=_procedure_from_stage(updates.get('phase'))
                        sets=','.join(f"{k}=?" for k in updates);args=list(updates.values())+[doc['case_id']]
                        con.execute(f"UPDATE cases SET {sets},updated_at=CURRENT_TIMESTAMP WHERE id=?",tuple(args))
                    con.execute("UPDATE document_analysis SET review_status='human_reviewed',updated_at=CURRENT_TIMESTAMP WHERE document_id=?",(did,))
                    c=con.execute('SELECT * FROM cases WHERE id=?',(doc['case_id'],)).fetchone()
                    if c:
                        geo=resolve_admin_geo(service=c['service'],sie=c['sie'],case_id=doc['case_id'])
                        sql="""UPDATE cases SET
                          learning_region=CASE WHEN COALESCE(learning_region,'')='' THEN ? ELSE learning_region END,
                          service_location_region=CASE WHEN COALESCE(service_location_region,'')='' THEN ? ELSE service_location_region END,
                          service_address=CASE WHEN COALESCE(service_address,'')='' THEN ? ELSE service_address END,
                          service_city=CASE WHEN COALESCE(service_city,'')='' THEN ? ELSE service_city END,
                          service_postcode=CASE WHEN COALESCE(service_postcode,'')='' THEN ? ELSE service_postcode END,
                          geo_basis=CASE WHEN COALESCE(geo_basis,'')='' THEN ? ELSE geo_basis END,
                          geo_confidence=MAX(COALESCE(geo_confidence,0),?),
                          geo_source=CASE WHEN COALESCE(geo_source,'')='' THEN ? ELSE geo_source END,
                          geo_status=CASE WHEN COALESCE(geo_status,'') IN ('','unresolved') THEN ? ELSE geo_status END
                          WHERE id=?"""
                        con.execute(sql,(geo.get('learning_region',''),geo.get('location_region',''),geo.get('address',''),geo.get('city',''),geo.get('postcode',''),geo.get('basis',''),float(geo.get('confidence',0)),geo.get('source',''),geo.get('geo_status','unresolved'),doc['case_id']))
                _invalidate_cache();log('document_info_reviewed','document',str(did),{'case_id':doc['case_id'],'fields':updates})
                return self.send_json({'ok':True,'case_id':doc['case_id'],'family_id':doc.get('family_id'),'review_status':'human_reviewed','saved_fields':updates,'case':case_detail(doc['case_id'])})
            m=re.fullmatch(r'/api/evidence/(\d+)/(confirm|reject)',path)
            if m:
                eid=int(m.group(1));action=m.group(2);e=row('SELECT * FROM evidence_proposals WHERE id=?',(eid,))
                if not e:return self.send_json({'error':'not_found'},404)
                payload={}
                if int(self.headers.get('Content-Length','0') or 0):
                    try:payload=self.body_json()
                    except Exception:payload={}
                category=str(payload.get('category') or e.get('category') or '').strip()
                if category=='__other__':category=str(payload.get('custom_category') or '').strip()
                sub=str(payload.get('submotive') or e.get('submotive') or 'À qualifier').strip()
                importance=str(payload.get('importance') or '').strip()
                fact=str(payload.get('fact') or '').strip()
                excerpt=str(payload.get('excerpt') or e.get('excerpt') or '').strip()
                try:page_no=int(payload.get('page_no') or e.get('page_no') or 0)
                except Exception:page_no=0
                if action=='confirm':
                    if importance not in {'Principal','Subsidiaire','Sans motif dominant'}:return self.send_json({'error':'importance_required','detail':'Préciser le poids du motif dans la conclusion : dominant, secondaire ou aucun motif dominant.'},400)
                    if importance=='Principal':
                        existing=row("""SELECT COUNT(*) n FROM motif_observations m
                                        JOIN evidence_proposals ep ON ep.id=m.evidence_id
                                        WHERE ep.document_id=? AND m.importance='Principal' AND m.human_status='confirmed' AND ep.id<>?""",
                                     (e['document_id'],eid))['n']
                        if existing:
                            return self.send_json({'error':'dominant_motif_exists','detail':'Un motif dominant est déjà confirmé sur cette pièce. Écartez-le ou utilisez « Motif secondaire » / « Aucun motif dominant ».'},409)
                    if not category:return self.send_json({'error':'category_required','detail':'Un motif doit être qualifié avant validation.'},400)
                    if len(excerpt)<25 or page_no<=0:return self.send_json({'error':'source_passage_required','detail':'Chaque motif validé doit conserver un passage source précis.'},400)
                    if not _passage_belongs_to_page(e['document_id'],page_no,excerpt):
                        return self.send_json({'error':'source_passage_invalid','detail':'Le passage retenu ne peut pas être rapproché de la page indiquée.'},400)
                    if not fact:fact=excerpt
                with db() as con:
                    con.execute('UPDATE evidence_proposals SET status=?,category=?,submotive=?,page_no=?,excerpt=?,reviewer_note=? WHERE id=?',
                      ('confirmed' if action=='confirm' else 'rejected',category or e.get('category') or '',sub,page_no,excerpt,payload.get('reviewer_note',''),eid))
                    if action=='confirm':
                        c=con.execute('SELECT * FROM cases WHERE id=?',(e['case_id'],)).fetchone()
                        d=con.execute('SELECT filename FROM documents WHERE id=?',(e['document_id'],)).fetchone()
                        con.execute('''INSERT OR IGNORE INTO motif_observations(case_id,evidence_id,category,submotive,importance,impact,fact,pages,service,region,sie,inspector,source_file,source_type,human_status,confidence,evidence_weight)
                                       VALUES(?,?,?,?,?,'À qualifier',?,?,?,?,?,?,?,'human_document_review','confirmed',?,?)''',
                          (e['case_id'],eid,category,sub,importance,fact,f"p.{page_no}",c['service'],c['region'],c['sie'],c['inspector'],d['filename'] if d else '',e['confidence'],min(.9,float(e['confidence']))))
                _invalidate_cache();log('evidence_reviewed','evidence',str(eid),{'action':action,'document_id':e.get('document_id'),'case_id':e.get('case_id'),'category':category,'submotive':sub,'importance':importance,'page_no':page_no})
                try:rebuild_signals()
                except Exception as exc:
                    log('evidence_signal_rebuild_failed','evidence',str(eid),{'error':str(exc)[:500]})
                    _invalidate_cache()
                    return self.send_json({'error':'signals_rebuild_failed','detail':'La revue est enregistrée, mais le recalcul des indicateurs a échoué. Réessayez le recalcul avant de vous fier aux indicateurs.','review_saved':True,'signals_updated':False,'status':action},503)
                _invalidate_cache()
                return self.send_json({'ok':True,'status':action,'review_saved':True,'signals_updated':True})
            m=re.fullmatch(r'/api/families/([^/]+)/assignments',path)
            if m:
                try:
                    fid=urllib.parse.unquote(m.group(1));result=save_assignment(fid,self.body_json(),_request_actor(self));_invalidate_cache()
                    return self.send_json({'family_id':fid,'assignments':result})
                except (ValueError,TypeError) as exc:return self.send_json({'error':'invalid_assignment','detail':str(exc)},400)
            m=re.fullmatch(r'/api/families/([^/]+)/update',path)
            if m:
                fid=urllib.parse.unquote(m.group(1));d=update_family(fid,self.body_json());_invalidate_cache();return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/families/([^/]+)/finance/([^/]+)',path)
            if m:
                fid=urllib.parse.unquote(m.group(1));year=urllib.parse.unquote(m.group(2));p=self.body_json()
                # V8.3 reliability gate: the risk axis is derived from the chosen motif.
                # This prevents a manual classification from producing internally inconsistent BI.
                if p.get('dominant_motif'):
                    p['risk_axis']=_motif_axis(p.get('dominant_motif'),fact=p.get('motif_note') or '')
                    p['motif_status']=p.get('motif_status') or 'confirmed'
                    p['motif_source']=p.get('motif_source') or 'human_finance_qualification'
                allowed=['ipbox_result','eligible_revenue','rd_expenses','nexus_ratio','normal_tax_rate','ipbox_tax_rate','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded','financial_status','issue_outcome','procedure_type','current_stage','amount_note','characteristics','claim_date','decision_date','refund_date','risk_axis','dominant_motif','motif_status','motif_note','motif_source']
                numeric={'ipbox_result','eligible_revenue','rd_expenses','nexus_ratio','normal_tax_rate','ipbox_tax_rate','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded'}
                with db() as con:
                    con.execute("INSERT OR IGNORE INTO case_year_financials(family_id,fiscal_year,source_type,source_quality,source_label,confidence) VALUES(?,?,?,?,?,1.0)",(fid,year,'human_edit','human_validated','Correction utilisateur'))
                    vals={}
                    for k in allowed:
                        if k not in p:continue
                        if k in numeric:
                            try:
                                raw=p[k]
                                vals[k]=None if raw is None or str(raw).strip()=='' else float(str(raw).replace(' ','').replace(',','.'))
                            except (ValueError,TypeError):return self.send_json({'error':'invalid_amount','field':k,'detail':'Montant numérique invalide'},422)
                        else:vals[k]=str(p[k] or '')
                    if vals:
                        sets=','.join(k+'=?' for k in vals)+",source_type='human_edit',source_quality='human_validated',source_label='Correction utilisateur',confidence=1.0,updated_at=CURRENT_TIMESTAMP"
                        con.execute(f'UPDATE case_year_financials SET {sets} WHERE family_id=? AND fiscal_year=?',tuple(vals.values())+(fid,year))
                log('finance_updated','family',fid,{'year':year,**p});_invalidate_cache();d=family_user_detail(fid);d['finance']=family_finance(fid);d['stage_documents']=stage_timeline(fid);return self.send_json(d)
            m=re.fullmatch(r'/api/families/([^/]+)/events',path)
            if m:
                fid=urllib.parse.unquote(m.group(1));result=add_event(fid,self.body_json());_invalidate_cache();return self.send_json(result)
            m=re.fullmatch(r'/api/families/([^/]+)/motifs',path)
            if m:
                fid=urllib.parse.unquote(m.group(1))
                try:return self.send_json(add_manual_motif(fid,self.body_json()))
                except ValueError as e:return self.send_json({'error':'invalid_motif','detail':str(e)},400)
            m=re.fullmatch(r'/api/events/(\d+)/update',path)
            if m:
                try:d=update_event(int(m.group(1)),self.body_json())
                except (ValueError,TypeError) as exc:return self.send_json({'error':'invalid_event','detail':str(exc)},400)
                _invalidate_cache();return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/motifs/(\d+)/update',path)
            if m:
                try:d=update_motif(int(m.group(1)),self.body_json())
                except ValueError as exc:return self.send_json({'error':'invalid_motif','detail':str(exc)},400)
                return self.send_json(d or {'error':'not_found'},200 if d else 404)
            m=re.fullmatch(r'/api/cases/([^/]+)/validate',path)
            if m:
                cid=urllib.parse.unquote(m.group(1));payload=self.body_json();pending=row("SELECT COUNT(*) n FROM evidence_proposals WHERE case_id=? AND status='proposed'",(cid,))['n']
                if pending and not payload.get('force'):return self.send_json({'error':'pending_evidence','detail':f'{pending} proposition(s) restent à traiter avant validation.'},409)
                with db() as con:
                    for k in ['company','asset','service','region','sie','inspector','procedure_type','phase','outcome','summary','validation_note']:
                        if k in payload:con.execute(f'UPDATE cases SET {k}=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(str(payload[k]),cid))
                    c=con.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone();fid=c['family_id'] or ensure_family(con,c['company'],asset=c['asset']);geo=resolve_admin_geo(service=c['service'],sie=c['sie'],case_id=cid)
                    if payload.get('region'):
                        geo={**geo,'learning_region':str(payload['region']),'region':str(payload['region']),'basis':'manual_consultant_override','confidence':1.0,'source':'human','geo_status':'documented'}
                    con.execute('''UPDATE cases SET family_id=?,learning_region=?,service_location_region=?,service_address=?,service_city=?,service_postcode=?,geo_basis=?,geo_confidence=?,geo_source=?,geo_status=?,validated=1,status='Validé',source_quality=CASE WHEN source_quality='imported_unreviewed' THEN 'human_validated_document' ELSE source_quality END,evidence_weight=CASE WHEN evidence_weight=0 THEN .9 ELSE evidence_weight END,updated_at=CURRENT_TIMESTAMP WHERE id=?''',(fid,geo.get('learning_region',''),geo.get('location_region',''),geo.get('address',''),geo.get('city',''),geo.get('postcode',''),geo.get('basis',''),float(geo.get('confidence',0)),geo.get('source',''),geo.get('geo_status','unresolved'),cid))
                rebuild_signals();log('case_validated','case',cid,payload);return self.send_json({'ok':True,'case':case_detail(cid)})
            m=re.fullmatch(r'/api/cases/([^/]+)/update',path)
            if m:
                cid=urllib.parse.unquote(m.group(1));p=self.body_json();allowed=['company','asset','doc_date','document_type','status','service','region','sie','inspector','fiscal_years','procedure_type','phase','outcome','summary','validation_note']
                from .admin_units import form_entity, form_label
                if p.get('sie'):p['sie']=form_label('sie',p['sie'])
                if p.get('service'):p['service']=form_entity('service',p['service'])['name']
                with db() as con:
                    for k in allowed:
                        if k in p:con.execute(f'UPDATE cases SET {k}=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(str(p[k]),cid))
                    c=con.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone()
                    if c:
                        geo=resolve_admin_geo(service=c['service'],sie=c['sie'],case_id=cid)
                        if p.get('region'):
                            geo={**geo,'learning_region':str(p['region']),'region':str(p['region']),'basis':'manual_consultant_override','confidence':1.0,'source':'human','geo_status':'documented'}
                        con.execute('''UPDATE cases SET family_id=?,learning_region=?,service_location_region=?,service_address=?,service_city=?,service_postcode=?,geo_basis=?,geo_confidence=?,geo_source=?,geo_status=? WHERE id=?''',(c['family_id'] or ensure_family(con,c['company'],asset=c['asset']),geo.get('learning_region',''),geo.get('location_region',''),geo.get('address',''),geo.get('city',''),geo.get('postcode',''),geo.get('basis',''),float(geo.get('confidence',0)),geo.get('source',''),geo.get('geo_status','unresolved'),cid))
                rebuild_signals();log('case_updated','case',cid,p);return self.send_json({'ok':True,'case':case_detail(cid)})
            m=re.fullmatch(r'/api/cases/([^/]+)/motifs',path)
            if m:
                cid=urllib.parse.unquote(m.group(1));p=self.body_json();c=row('SELECT * FROM cases WHERE id=?',(cid,))
                if not c:return self.send_json({'error':'not_found'},404)
                execute("""INSERT INTO motif_observations(case_id,category,submotive,importance,impact,fact,pages,service,region,sie,inspector,source_file,source_type,human_status,confidence,evidence_weight) VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'manual','confirmed',1.0,1.0)""",(cid,p.get('category','À qualifier'),p.get('submotive','À qualifier'),p.get('importance','Principal'),p.get('impact','À qualifier'),p.get('fact',''),p.get('pages',''),c.get('service',''),c.get('region',''),c.get('sie',''),c.get('inspector',''),p.get('source_file','')));rebuild_signals();return self.send_json({'ok':True})
            if path=='/api/learning/propose':
                p=self.body_json();actor=_request_actor(self)
                lid=execute("""INSERT INTO learning_candidates(scope_type,scope_value,theme,submotive,candidate_type,statement,action,why_it_matters,support_case_ids,support_family_ids,evidence_score,transferability_score,status,review_note,last_editor) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(p.get('scope_type','global'),p.get('scope_value',''),p.get('theme','À qualifier'),p.get('submotive',''),p.get('candidate_type','human_proposal'),p.get('statement',''),p.get('action',''),p.get('why_it_matters',''),p.get('support_case_ids',''),p.get('support_family_ids',''),float(p.get('evidence_score') or 0),float(p.get('transferability_score') or 0),'draft',p.get('review_note',''),actor.get('display_name','')))
                log('learning_proposed','learning',str(lid),{'actor':actor,**p});return self.send_json({'ok':True,'id':lid,'status':'draft'})
            m=re.fullmatch(r'/api/learning/(\d+)/update',path)
            if m:
                lid=int(m.group(1));p=self.body_json();actor=_request_actor(self);cand=row('SELECT * FROM learning_candidates WHERE id=?',(lid,))
                if not cand:return self.send_json({'error':'not_found'},404)
                if cand.get('status')=='validated' and actor.get('role')=='consultant':return self.send_json({'error':'forbidden','detail':'Un apprentissage validé doit être révisé par un manager.'},403)
                allowed=['theme','submotive','statement','action','why_it_matters','scope_type','scope_value','review_note'];updates={k:str(p.get(k) or '').strip() for k in allowed if k in p}
                with db() as con:
                    if updates:
                        sets=','.join(f"{k}=?" for k in updates);con.execute(f"UPDATE learning_candidates SET {sets},last_editor=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",tuple(updates.values())+(actor.get('display_name',''),lid))
                log('learning_updated','learning',str(lid),{'actor':actor,**updates});return self.send_json({'ok':True,'item':row('SELECT * FROM learning_candidates WHERE id=?',(lid,))})
            m=re.fullmatch(r'/api/learning/(\d+)/submit',path)
            if m:
                lid=int(m.group(1));actor=_request_actor(self);p=self.body_json();cand=row('SELECT * FROM learning_candidates WHERE id=?',(lid,))
                if not cand:return self.send_json({'error':'not_found'},404)
                execute("UPDATE learning_candidates SET status='submitted',submitted_by=?,submitted_at=CURRENT_TIMESTAMP,review_note=?,last_editor=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(actor.get('display_name',''),p.get('review_note',''),actor.get('display_name',''),lid));log('learning_submitted','learning',str(lid),{'actor':actor});return self.send_json({'ok':True,'status':'submitted'})
            m=re.fullmatch(r'/api/learning/(\d+)/(approve|return|reject)',path)
            if m:
                lid=int(m.group(1));action=m.group(2);actor=_request_actor(self);p=self.body_json()
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Validation réservée au manager / administrateur.'},403)
                cand=row('SELECT * FROM learning_candidates WHERE id=?',(lid,))
                if not cand:return self.send_json({'error':'not_found'},404)
                status={'approve':'validated','return':'changes_requested','reject':'rejected'}[action]
                with db() as con:
                    con.execute('UPDATE learning_candidates SET status=?,reviewed_by=?,reviewed_at=CURRENT_TIMESTAMP,manager_note=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(status,actor.get('display_name',''),p.get('manager_note',''),lid))
                    if action=='approve':
                        title=p.get('title') or f"{cand['theme']} - {cand['scope_type']} {cand['scope_value'] or 'global'}"
                        existing=con.execute("SELECT id FROM knowledge_cards WHERE origin=?",(f'candidate:{lid}',)).fetchone()
                        if not existing:con.execute('''INSERT INTO knowledge_cards(scope_type,scope_value,card_type,title,observation,recommendation,applicability,confidence,source_case_ids,validated,origin) VALUES(?,?,?,?,?,?,?,?,?,1,?)''',(cand['scope_type'],cand['scope_value'],'strategy',title,cand['statement'],cand['action'],p.get('applicability',''),'validé par '+actor.get('display_name','manager'),cand['support_case_ids'],f'candidate:{lid}'))
                rebuild_signals();log('learning_manager_review','learning',str(lid),{'actor':actor,'action':action,**p});return self.send_json({'ok':True,'status':status})
            if path=='/api/knowledge':
                actor=_request_actor(self)
                if not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Publication réservée au manager / administrateur.'},403)
                p=self.body_json();kid=execute("""INSERT INTO knowledge_cards(scope_type,scope_value,card_type,title,observation,recommendation,applicability,confidence,source_case_ids,source_juris_codes,validated,origin) VALUES(?,?,?,?,?,?,?,?,?,?,1,?)""",(p.get('scope_type','global'),p.get('scope_value',''),p.get('card_type','strategy'),p.get('title','Apprentissage'),p.get('observation',''),p.get('recommendation',''),p.get('applicability',''),p.get('confidence','human_validated'),p.get('source_case_ids',''),p.get('source_juris_codes',''),f"human:{actor.get('id','manager')}"));log('knowledge_card_created','knowledge',str(kid),{'actor':actor,**p});return self.send_json({'ok':True,'id':kid})
            m=re.fullmatch(r'/api/knowledge/(\d+)/delete',path)
            if m:
                kid=int(m.group(1));card=row('SELECT * FROM knowledge_cards WHERE id=?',(kid,))
                if not card:return self.send_json({'error':'not_found'},404)
                if str(card.get('origin','')).startswith('human_seed'):return self.send_json({'error':'seed_protected','detail':'Apprentissage seed protégé : créer une carte corrective.'},409)
                execute('DELETE FROM knowledge_cards WHERE id=?',(kid,));log('knowledge_card_deleted','knowledge',str(kid),card);return self.send_json({'ok':True})
            m=re.fullmatch(r'/api/source-records/(\d+)/geo',path)
            if m:
                sid=int(m.group(1));p=self.body_json();rec=row('SELECT * FROM source_records WHERE id=?',(sid,))
                if not rec:return self.send_json({'error':'not_found'},404)
                region=(p.get('learning_region') or '').strip(); city=(p.get('service_city') or rec.get('service_city') or '').strip(); address=(p.get('service_address') or rec.get('service_address') or '').strip(); postcode=(p.get('service_postcode') or rec.get('service_postcode') or '').strip()
                if region and region not in REGIONS:return self.send_json({'error':'invalid_region'},400)
                with db() as con:
                    con.execute("UPDATE source_records SET learning_region=?,location_region=CASE WHEN ?<>'' THEN ? ELSE location_region END,service_city=?,service_address=?,service_postcode=?,geo_basis='manual_consultant_override',geo_confidence=1.0,geo_source='human',geo_status=? WHERE id=?",(region,region,region,city,address,postcode,'resolved' if region else 'unresolved',sid))
                    con.execute('UPDATE tracker_theme_mentions SET learning_region=? WHERE source_record_id=?',(region,sid))
                    # Re-evaluate whether this tracker row is covered by a PDF in the same region.
                    con.execute("UPDATE source_records SET document_state=CASE WHEN EXISTS (SELECT 1 FROM cases c JOIN documents d ON d.case_id=c.id WHERE c.family_id=source_records.family_id AND c.validated=1 AND c.learning_region=source_records.learning_region AND c.learning_region<>'') THEN 'documented' ELSE 'tracker_only' END WHERE id=?",(sid,))
                rebuild_signals();return self.send_json({'ok':True,'record':row('SELECT * FROM source_records WHERE id=?',(sid,))})
            m=re.fullmatch(r'/api/learning/(\d+)/(validate|reject|deprecate)',path)
            if m:
                lid=int(m.group(1));action=m.group(2);p=self.body_json();actor=_request_actor(self)
                if action in {'validate','deprecate'} and not _can_review(actor):return self.send_json({'error':'forbidden','detail':'Validation réservée au manager / administrateur.'},403)
                cand=row('SELECT * FROM learning_candidates WHERE id=?',(lid,))
                if not cand:return self.send_json({'error':'not_found'},404)
                status={'validate':'validated','reject':'rejected','deprecate':'deprecated'}[action]
                with db() as con:
                    con.execute('UPDATE learning_candidates SET status=?,review_note=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(status,p.get('review_note',''),lid))
                    if action=='validate':
                        title=p.get('title') or f"{cand['theme']} - {cand['scope_type']} {cand['scope_value'] or 'global'}"
                        existing=con.execute("SELECT id FROM knowledge_cards WHERE origin=? AND title=?",(f'candidate:{lid}',title)).fetchone()
                        if not existing:con.execute('''INSERT INTO knowledge_cards(scope_type,scope_value,card_type,title,observation,recommendation,applicability,confidence,source_case_ids,validated,origin) VALUES(?,?,?,?,?,?,?,?,?,1,?)''',(cand['scope_type'],cand['scope_value'],'strategy',title,cand['statement'],cand['action'],p.get('applicability',''),'validé humainement · sources documentaires à consulter',cand['support_case_ids'],f'candidate:{lid}'))
                log('learning_candidate_reviewed','learning',str(lid),{'action':action,**p});return self.send_json({'ok':True,'status':status})
            if path=='/api/rebuild':rebuild_signals();return self.send_json({'ok':True})
            if path=='/api/backup':
                t=make_backup();return self.send_json({'ok':True,'file':str(t),'name':t.name})
            if path=='/api/diagnostics/self-test':
                rebuild_signals();d=diagnostics();d['self_test']='rebuild_signals_ok';return self.send_json(d)
            return self.send_json({'error':'not_found'},404)
        except Exception as e:return self.send_json({'error':'server_error','detail':str(e)},500)

def serve(host='127.0.0.1',port=8765):
    httpd=ThreadingHTTPServer((host,port),Handler);print(f'IPBox Case Intelligence — http://{host}:{port}',flush=True);httpd.serve_forever()
