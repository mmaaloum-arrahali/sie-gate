from __future__ import annotations
import hashlib,json,re
from pathlib import Path
from shutil import copy2
from .storage import ROOT,db,log
from .geo import resolve_admin_geo
from .learning import TRACKER_THEME_RULES
from .scope_policy import is_ipbox_record, record_scope
SEED=ROOT/'seed'; DOCS=ROOT/'data'/'documents'; SOURCES=ROOT/'data'/'sources'; DOCS.mkdir(parents=True,exist_ok=True); SOURCES.mkdir(parents=True,exist_ok=True)

def _load(name,default=None):
    p=SEED/name
    if not p.exists(): return [] if default is None else default
    return json.loads(p.read_text(encoding='utf-8'))

def norm_company(s:str)->str:
    raw=(s or '').upper().strip()
    if raw in {'','#VALUE!','#N/A','#REF!','N/A','NA','-'}: return ''
    # Canonical aliases observed in the supplied PDFs/trackers.  The purpose is only
    # to merge an exact legal entity expressed under a long label/brand; it is not fuzzy matching.
    if 'AUTOMATISMES COMMANDES NUMERIQUES SYSTEM' in raw or re.search(r'\bACNS\b',raw): return 'ACNS'
    if 'CAFEYN' in raw and ('GROUP' in raw or 'GROUPE' in raw): return 'CAFEYN'
    if 'TELECOM DESIGN' in raw: return 'TELECOM DESIGN'
    raw=raw.split('/',1)[0]
    # Parenthetical acronyms are normally discarded, except canonical aliases handled above.
    raw=re.sub(r'\([^)]*\)',' ',raw)
    raw=re.sub(r'\b(SAS|SARL|SA|SASU|SOCIETE|SOCIÉTÉ|GROUPE|GROUP)\b',' ',raw)
    raw=raw.replace('INVESTISSEMENTS','INVESTISSEMENT')
    raw=re.sub(r'[^A-Z0-9]+',' ',raw)
    return re.sub(r'\s+',' ',raw).strip()

def family_id(company:str)->str:
    n=norm_company(company) or (company or 'INCONNU').upper()
    return 'FAM_'+hashlib.sha1(n.encode('utf-8')).hexdigest()[:12].upper()

def ensure_family(con,company,siren='',asset=''):
    n=norm_company(company)
    if not n: return None
    siren=re.sub(r'\D','',str(siren or ''))
    # A SIREN is the strongest deterministic cross-workbook key available.
    existing=None
    alias_hit=False
    siren_hit=False
    if len(siren)==9:
        existing=con.execute("SELECT id,company_norm,company_display FROM case_families WHERE REPLACE(REPLACE(COALESCE(siren,''),' ',''),'.','')=? LIMIT 1",(siren,)).fetchone()
        siren_hit=bool(existing)
    if not existing:
        # V8.9+: a previously validated alias must resolve to the canonical legal family on
        # every future import. This prevents the same duplicate from being recreated.
        try:
            existing=con.execute('SELECT e.family_id,f.company_norm,f.company_display FROM entity_aliases e JOIN case_families f ON f.id=e.family_id WHERE e.alias_norm=? LIMIT 1',(n,)).fetchone()
            alias_hit=bool(existing)
        except Exception:
            existing=None
    if not existing:
        existing=con.execute('SELECT id,company_norm,company_display FROM case_families WHERE company_norm=? LIMIT 1',(n,)).fetchone()
    fid=existing[0] if existing else family_id(n)
    con.execute('''INSERT OR IGNORE INTO case_families(id,company_norm,company_display,siren,asset) VALUES(?,?,?,?,?)''',(fid,n,company,siren or '',asset or ''))
    if siren: con.execute("UPDATE case_families SET siren=CASE WHEN COALESCE(siren,'')='' THEN ? ELSE siren END,updated_at=CURRENT_TIMESTAMP WHERE id=?",(siren,fid))
    if asset: con.execute("UPDATE case_families SET asset=CASE WHEN COALESCE(asset,'')='' THEN ? ELSE asset END,updated_at=CURRENT_TIMESTAMP WHERE id=?",(asset,fid))
    # Critical identity rule: a shared SIREN resolves the incoming label to the existing legal
    # family, but must NEVER rename the canonical family.  The previous implementation could
    # turn SEA DEV into a family keyed SEA TPI simply because a later workbook used that account
    # label with the same SIREN.  Preserve the canonical identity and register the incoming name
    # as an auditable same-SIREN alias instead.
    if siren_hit:
        current_norm=str(existing['company_norm'] or '') if hasattr(existing,'keys') else ''
        if n and current_norm and n!=current_norm:
            try:
                con.execute('INSERT OR REPLACE INTO entity_aliases(alias_norm,family_id,alias_display,relation,confidence,evidence) VALUES(?,?,?,?,?,?)',
                            (n,fid,company,'same_siren_alias',1.0,f'SIREN identique {siren}; libellé source conservé comme alias'))
            except Exception:
                pass
        con.execute("UPDATE case_families SET company_display=CASE WHEN COALESCE(company_display,'')='' OR company_display LIKE '#%' THEN ? ELSE company_display END WHERE id=?",(company,fid))
    elif alias_hit:
        con.execute("UPDATE case_families SET company_display=CASE WHEN COALESCE(company_display,'')='' OR company_display LIKE '#%' THEN ? ELSE company_display END WHERE id=?",(company,fid))
    else:
        con.execute("UPDATE case_families SET company_norm=?,company_display=CASE WHEN COALESCE(company_display,'')='' OR company_display LIKE '#%' THEN ? ELSE company_display END WHERE id=?",(n,company,fid))
    return fid

def infer_event_type(text,status=''):
    """Classify one factual tracker line without letting a generic row status win.

    The operational trackers mix DIC, RPC, tax-audit and litigation facts in the same
    cell.  Specific procedural acts therefore have priority over the row-level status.
    """
    x=((text or '')+' '+(status or '')).upper().replace('’',"'")
    factual=(text or '').upper().replace('’',"'")
    has=lambda *parts:any(p in factual for p in parts)
    code=lambda c:bool(re.search(rf'(?<![A-Z0-9]){re.escape(c)}(?![A-Z0-9])',factual))
    if has('MISE EN DEMEURE'): return 'mise_en_demeure'
    if has('RESCRIT'): return 'rescrit'
    if code('RIA') or has("REQUÊTE INTRODUCTIVE D'APPEL",'REQUETE INTRODUCTIVE D APPEL','SAISINE CAA','COUR ADMINISTRATIVE'): return 'appel_caa'
    if has('CONSEIL D\'ETAT','CONSEIL D ETAT'): return 'pourvoi_ce'
    if has('JUGEMENT'): return 'jugement_ta'
    if has('ORDONNANCE DE CLÔTURE','ORDONNANCE DE CLOTURE','REPORT DE CLOTURE','REPORT DE CLÔTURE','CLOTURE AU','CLÔTURE AU'): return 'ordonnance_cloture'
    if has('AUDIENCE'): return 'audience'
    if has('MÉMOIRE EN DÉFENSE','MEMOIRE EN DEFENSE') or code('MED'): return 'memoire_administration'
    if has('MÉMOIRE EN RÉPLIQUE','MEMOIRE EN REPLIQUE','MÉMOIRE EN DUPLIQUE','MEMOIRE EN DUPLIQUE','MÉMOIRE EN RÉPONSE','MEMOIRE EN REPONSE','MÉMOIRE DE MAINTIEN','MEMOIRE DE MAINTIEN','MÉMOIRE RÉCAPITULATIF','MEMOIRE RECAPITULATIF'): return 'memoire_contribuable'
    if has('MÉMOIRE','MEMOIRE'): return 'memoire_contentieux'
    if code('RII') or has('REQUÊTE TA','REQUETE TA','SAISINE TA','SAISINE DU TA','DÉPÔT DE LA REQUÊTE','DEPOT DE LA REQUETE','RECOURS TA'): return 'requete_introductive'
    if code('RH2'): return 'recours_hierarchique_2'
    if code('RH1'): return 'recours_hierarchique_1'
    if has('RECOURS HIÉRARCHIQUE','RECOURS HIERARCHIQUE'): return 'recours_hierarchique'
    if code('ROC') or has('RÉPONSE AUX OBSERVATIONS','REPONSE AUX OBSERVATIONS'): return 'admin_response'
    if code('AMR') and (code('RPC') or has('RÉCLAMATION','RECLAMATION','RC SUR AMR')): return 'reclamation'
    if code('OC') or has('OBSERVATIONS DU CONTRIBUABLE'): return 'taxpayer_observations'
    if has('PROPOSITION DE RECTIFICATION') or code('PR'): return 'proposition_rectification'
    if code('AMR') or has('AVIS DE MISE EN RECOUVREMENT','MISE EN RECOUVREMENT'): return 'amr'
    if has('AVIS DE VÉRIFICATION','AVIS DE VERIFICATION','VÉRIFICATION DE COMPTABILITÉ','VERIFICATION DE COMPTABILITE','CONTRÔLE FISCAL','CONTROLE FISCAL'): return 'controle_fiscal'
    if has('RÉPONSE DIC','REPONSE DIC','RÉPONSE À DIC','REPONSE A DIC'): return 'reponse_dic'
    if code('DIC') or has("DEMANDE D'INFORMATION",'DEMANDE D INFORMATION'): return 'demande_information'
    if has('REJET RPC','REJET DE LA RÉCLAMATION','REJET DE LA RECLAMATION','COURRIER DE REJET','REJET RÉCLAMATION','REJET RECLAMATION'): return 'rejet_rpc'
    if has('DÉCISION SUR RÉCLAMATION','DECISION SUR RECLAMATION'): return 'decision_reclamation'
    if code('RPC') or has('RÉCLAMATION CONTENTIEUSE','RECLAMATION CONTENTIEUSE','RÉCLAMATION CONSERVATOIRE','RECLAMATION CONSERVATOIRE','ENVOI RÉCLAMATION','ENVOI RECLAMATION','NOUVELLE RÉCLAMATION','NOUVELLE RECLAMATION'): return 'reclamation'
    if has('DÉGRÈV','DEGREV'): return 'degrevement'
    if has('REMBOURS'): return 'remboursement'
    if has('RELANCE'): return 'relance'
    if 'RESCRIT' in x:return 'rescrit'
    return 'suivi'


def _tracker_date(text):
    """Return the first valid date found in a tracker sentence as ISO YYYY-MM-DD."""
    raw=str(text or '')
    patterns=[
        re.compile(r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})(?!\d)'),
        re.compile(r'(?<!\d)(20\d{2})[./-](\d{1,2})[./-](\d{1,2})(?!\d)'),
    ]
    from datetime import datetime
    for pi,pat in enumerate(patterns):
        for m in pat.finditer(raw):
            try:
                if pi==0:
                    d,mn,y=m.groups();y=('20'+y) if len(y)==2 else y
                else:
                    y,mn,d=m.groups()
                dt=datetime(int(y),int(mn),int(d))
                if 1990<=dt.year<=2100:return dt.strftime('%Y-%m-%d')
            except Exception:
                continue
    return ''


def extract_tracker_events(comments:str,lastdate:str,status:str):
    """Extract current-source events while preserving real repeated rounds.

    LASTDATE is parsed as a factual source too (not only as a fallback), because the
    updated operational tracker often carries the newest 2026 milestone there while the
    comments cell retains the longer historical chronology.
    """
    out=[];seen=set()
    blocks=[]
    for origin,text in [('comments',comments),('lastdate',lastdate)]:
        for raw in str(text or '').splitlines():
            line=re.sub(r'\s+',' ',raw).strip(' -;\t')
            if line:blocks.append((origin,line))
    for origin,line in blocks:
        iso=_tracker_date(line)
        if not iso:continue
        et=infer_event_type(line,status)
        key=(iso,et,re.sub(r'\s+',' ',line).strip().lower())
        if key in seen:continue
        seen.add(key);out.append((iso,et,line))
    if not out and str(lastdate or '').strip():
        line=re.sub(r'\s+',' ',str(lastdate)).strip()
        out.append((_tracker_date(line),infer_event_type(line,status),line))
    return out



def reconcile_tracker_geography(con=None):
    """Propagate geography only when independent Excel rows for the same family agree.

    This is useful for RPC trackers that contain a SIREN/company but no SIE: if another
    integrated workbook contains the same family with one unique resolved region, the blank
    row inherits that region as *cross-source enrichment*. This never creates legal evidence.
    Ambiguous families remain unresolved.
    """
    owns_connection = con is None
    ctx = db() if owns_connection else None
    if owns_connection:
        con = ctx.__enter__()
    try:
        fams=[r[0] for r in con.execute("SELECT DISTINCT family_id FROM source_records WHERE family_id IS NOT NULL").fetchall()]
        for fid in fams:
            # Highest-priority enrichment: if the same family has validated PDF cases and all
            # those documents agree on one learning region, that document-backed region wins
            # over a contradictory/blank tracker label. The raw Excel fields remain untouched.
            doc_regions=sorted({r[0] for r in con.execute("""SELECT DISTINCT c.learning_region FROM cases c JOIN documents d ON d.case_id=c.id
                WHERE c.family_id=? AND c.validated=1 AND COALESCE(c.learning_region,'')<>''""",(fid,)).fetchall() if r[0]})
            if len(doc_regions)==1:
                dreg=doc_regions[0]
                c=con.execute("""SELECT c.service_address,c.service_city,c.service_postcode,c.id FROM cases c JOIN documents d ON d.case_id=c.id
                    WHERE c.family_id=? AND c.validated=1 AND c.learning_region=? ORDER BY c.geo_confidence DESC,c.doc_date DESC LIMIT 1""",(fid,dreg)).fetchone()
                if c:
                    con.execute("""UPDATE source_records SET learning_region=?,location_region=?,
                        service_address=CASE WHEN COALESCE(service_address,'')='' THEN ? ELSE service_address END,
                        service_city=CASE WHEN COALESCE(service_city,'')='' THEN ? ELSE service_city END,
                        service_postcode=CASE WHEN COALESCE(service_postcode,'')='' THEN ? ELSE service_postcode END,
                        geo_basis='family_document_anchor',geo_confidence=1.0,geo_source='PDF validé du même dossier/famille',geo_status='resolved'
                        WHERE family_id=?""",(dreg,dreg,c['service_address'] or '',c['service_city'] or '',c['service_postcode'] or '',fid))
                    continue
            # Second priority: cross-source Excel consensus when there is no document anchor.
            resolved=[dict(r) for r in con.execute("SELECT * FROM source_records WHERE family_id=? AND COALESCE(learning_region,'')<>'' ORDER BY geo_confidence DESC,id",(fid,)).fetchall()]
            regions=sorted({r.get('learning_region') for r in resolved if r.get('learning_region')})
            if len(regions)!=1:
                continue
            region=regions[0]
            best=next((r for r in resolved if r.get('service_city') or r.get('service_address')),resolved[0] if resolved else None)
            if not best: continue
            con.execute("""UPDATE source_records SET learning_region=?,location_region=CASE WHEN COALESCE(location_region,'')='' THEN ? ELSE location_region END,
                service_address=CASE WHEN COALESCE(service_address,'')='' THEN ? ELSE service_address END,
                service_city=CASE WHEN COALESCE(service_city,'')='' THEN ? ELSE service_city END,
                service_postcode=CASE WHEN COALESCE(service_postcode,'')='' THEN ? ELSE service_postcode END,
                geo_basis='family_cross_source_consensus',geo_confidence=.88,geo_source='croisement des fichiers Excel intégrés',geo_status='resolved'
                WHERE family_id=? AND COALESCE(learning_region,'')='' AND geo_status IN ('unresolved','multi_regional')""",
                (region,region,best.get('service_address',''),best.get('service_city',''),best.get('service_postcode',''),fid))
        con.execute("""UPDATE tracker_theme_mentions SET learning_region=COALESCE((SELECT s.learning_region FROM source_records s WHERE s.id=tracker_theme_mentions.source_record_id),'')""")
    finally:
        if owns_connection:
            ctx.__exit__(None,None,None)

def seed_if_needed(force=False):
    with db() as con:
        n=con.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
        src=con.execute('SELECT COUNT(*) FROM source_records').fetchone()[0]
        if n and src and not force:
            return {'seeded':False,'cases':n,'source_records':src,'families':con.execute('SELECT COUNT(*) FROM case_families').fetchone()[0]}
        if force:
            # Full demo reset: remove every user-derived analytical child before rebuilding the seed.
            # This avoids stale uploads, OCR contacts or financial lines surviving a reset.
            for t in [
                'audit_log','event_documents','financial_sources','case_issues','case_year_financials',
                'document_contacts','document_analysis','document_pages','evidence_proposals','motif_observations',
                'learning_candidates','learning_signals','tracker_theme_mentions','argument_nodes','case_events',
                'source_records','documents','source_files','knowledge_cards','cases','case_families','jurisprudence'
            ]:
                con.execute(f'DELETE FROM {t}')
        
    if force:
        # Keep only the deterministic seed files on disk as well. The database reset above is not
        # sufficient if an old uploaded PDF is still physically present in data/documents.
        for folder in (DOCS,SOURCES):
            for child in folder.iterdir():
                if child.is_file():
                    try: child.unlink()
                    except OSError: pass

    cases=_load('cases_seed.json')+_load('cases_additions.json')
    source_to_case={}
    with db() as con:
        for d in cases:
            cid=d['ID']; company=d.get('Société',''); fid=ensure_family(con,company,asset=d.get('Actif',''))
            source_to_case[d.get('Source','')]=cid
            status=d.get('Statut','')
            proc=d.get('procedure_type') or ('controle_fiscal' if 'proposition' in status.lower() else 'reclamation_contentieuse')
            phase=d.get('phase') or ('proposition_rectification' if 'proposition' in status.lower() else 'rejet_rpc')
            outcome=d.get('outcome') or ('defavorable' if 'rejet' in status.lower() or 'proposition' in status.lower() else 'en_cours')
            sq=d.get('source_quality') or ('decision_admin' if 'rejet' in status.lower() else 'administration')
            ew=float(d.get('evidence_weight',1.0))
            geo=resolve_admin_geo(service=d.get('Direction / service',''),sie=d.get('SIE / poste comptable',''),region_hint=d.get('Région',''),case_id=cid)
            con.execute('''INSERT OR REPLACE INTO cases(id,family_id,company,asset,doc_date,document_type,status,service,region,sie,inspector,inspector_function,signatory,fiscal_years,amounts,amount_nature,summary,key_pages,source_file,procedure_type,phase,outcome,source_quality,evidence_weight,learning_region,service_location_region,service_address,service_city,service_postcode,geo_basis,geo_confidence,geo_source,geo_status,validated)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)''',(cid,fid,company,d.get('Actif',''),d.get('Date',''),d.get('Type de document',''),status,d.get('Direction / service',''),d.get('Région',''),d.get('SIE / poste comptable',''),d.get('Agent principal',''),d.get('Fonction',''),d.get('Signataire',''),d.get('Exercices',''),d.get('Montants IP BOX mentionnés',''),d.get('Nature du montant',''),d.get('Synthèse des motifs',''),d.get('Pages clés',''),d.get('Source',''),proc,phase,outcome,sq,ew,geo.get('learning_region',''),geo.get('location_region',''),geo.get('address',''),geo.get('city',''),geo.get('postcode',''),geo.get('basis',''),float(geo.get('confidence',0)),geo.get('source',''),geo.get('geo_status','unresolved')))

        motifs=_load('motifs_seed.json')+_load('motifs_additions.json')
        case_weights={r['id']:r['evidence_weight'] for r in con.execute('SELECT id,evidence_weight FROM cases').fetchall()}
        for d in motifs:
            cid=d.get('ID dossier',''); ew=float(case_weights.get(cid,1.0) or 1.0)
            con.execute('''INSERT INTO motif_observations(case_id,category,submotive,importance,impact,fact,pages,service,region,sie,inspector,source_file,reading_note,source_type,human_status,confidence,evidence_weight)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'human_seed','confirmed',1.0,?)''',(cid,d.get('Catégorie',''),d.get('Sous-motif',''),d.get('Importance',''),d.get('Impact',''),d.get('Élément factuel retenu',''),d.get('Pages',''),d.get('Direction / service',''),d.get('Région',''),d.get('SIE',''),d.get('Agent',''),d.get('Source',''),d.get('Note de lecture',''),ew))

        for d in _load('knowledge_seed.json'):
            title=d.get('Thème',''); scope_type='global'; scope_value=''
            if 'Pierre REVERDY' in title: scope_type,scope_value='inspector','Pierre REVERDY'
            elif 'DIRCOFI Sud-Est' in title: scope_type,scope_value='service','DIRCOFI Sud-Est-Outre-Mer'
            blob=' '.join([title,d.get('Constat issu des documents',''),d.get('Apprentissage opérationnel','')]).upper(); src=[]
            for token,cid in [('DIXDATA','DIXDATA_2026'),('ONAYA','ONAYA_2024'),(' ONA ','ONAYA_2024'),('COMPUTER','COMPUTER_2026'),('MAGIC','COMPUTER_2026'),('SOFILU','SOFILU_2025'),('ANG','ANG_2025'),('SIRAP','SIRAP_2025')]:
                if token in blob and cid not in src:src.append(cid)
            con.execute('''INSERT INTO knowledge_cards(scope_type,scope_value,card_type,title,observation,recommendation,applicability,confidence,source_case_ids,origin,validated)
            VALUES(?,?, 'strategy',?,?,?,?,?,?,'human_seed',1)''',(scope_type,scope_value,title,d.get('Constat issu des documents',''),d.get('Apprentissage opérationnel',''),d.get('Niveau de généralisation',''),'validé humainement',','.join(src)))
        for d in _load('knowledge_additions.json'):
            con.execute('''INSERT INTO knowledge_cards(scope_type,scope_value,card_type,title,observation,recommendation,applicability,confidence,source_case_ids,source_juris_codes,origin,validated)
            VALUES(?,?,?,?,?,?,?,?,?,?,'human_seed',1)''',(d.get('scope_type','global'),d.get('scope_value',''),d.get('card_type','strategy'),d.get('title',''),d.get('observation',''),d.get('recommendation',''),d.get('applicability',''),d.get('confidence','human_validated'),d.get('source_case_ids',''),d.get('source_juris_codes','')))

        # Operational source registries are preserved separately from legal evidence.
        for r in _load('tracker_records_seed.json'):
            if not is_ipbox_record(r) or not norm_company(r.get('company','')):
                continue
            fid=ensure_family(con,r.get('company',''),r.get('siren',''))
            if not fid:
                continue
            raw=json.dumps(r,ensure_ascii=False)
            geo=resolve_admin_geo(administration=r.get('administration',''),tribunal=r.get('tribunal',''))
            cur=con.execute('''INSERT OR IGNORE INTO source_records(source_name,source_sheet,source_row,source_key,family_id,company,company_norm,siren,fiscal_years,status,administration,tribunal,problematic,comments,lastdate,deadline,amount,amount_nature,evidence_weight,source_quality,raw_json,learning_region,location_region,service_address,service_city,service_postcode,geo_basis,geo_confidence,geo_source,geo_status,document_state,procedure_type,stage_code,issue_outcome,claim_date,dic_date,refund_date,device)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(r.get('source'),r.get('source_sheet'),r.get('source_row'),r.get('opportunity',''),fid,r.get('company'),r.get('company_norm'),r.get('siren',''),r.get('fiscal_years',''),r.get('status',''),r.get('administration',''),r.get('tribunal',''),r.get('problematic',''),r.get('comments',''),r.get('lastdate',''),r.get('deadline',''),str(r.get('amount','') or ''),r.get('amount_nature',''),float(r.get('evidence_weight',.35)),r.get('source_quality','tracker_operational'),raw,geo.get('learning_region',''),geo.get('location_region',''),geo.get('address',''),geo.get('city',''),geo.get('postcode',''),geo.get('basis',''),float(geo.get('confidence',0)),geo.get('source',''),geo.get('geo_status','unresolved'),'tracker_only',r.get('procedure_type',''),r.get('stage_code',''),r.get('issue_outcome',''),r.get('claim_date',''),r.get('dic_date',''),r.get('refund_date',''),record_scope(r)['raw_device']))
            sid=cur.lastrowid
            if sid:
                for ev_date,ev_type,summary in extract_tracker_events(r.get('comments',''),r.get('lastdate',''),r.get('status','')):
                    proc=r.get('procedure_type','');legacy_path='control' if proc=='controle_fiscal' else ('dic' if proc in {'dic','reclamation_contentieuse'} else '')
                    con.execute('''INSERT INTO case_events(family_id,event_date,event_type,phase,actor,summary,source_record_id,source_tier,confidence,fiscal_years,outcome,procedure_path,stage_code)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(fid,ev_date,ev_type,r.get('status',''),r.get('administration',''),summary,sid,r.get('source_quality','tracker_operational'),float(r.get('evidence_weight',.35)),r.get('fiscal_years',''),r.get('issue_outcome',''),legacy_path,r.get('stage_code','')))
                # Tracker mentions are research leads only. They never become motif observations.
                blob=((r.get('problematic') or '')+' '+(r.get('comments') or '')).lower()
                for theme,keys in TRACKER_THEME_RULES:
                    if any(k in blob for k in keys):
                        mention=(r.get('problematic') or r.get('comments') or '')[:900]
                        con.execute('''INSERT OR IGNORE INTO tracker_theme_mentions(source_record_id,family_id,theme,mention_text,learning_region,source_name,confidence) VALUES(?,?,?,?,?,?,?)''',(sid,fid,theme,mention,geo.get('learning_region',''),r.get('source',''),float(r.get('evidence_weight',.35))))

        # Enrich blank/multi-regional tracker rows from another integrated Excel source only
        # when all resolved rows for the same family agree on one region.
        reconcile_tracker_geography(con)

        # Explicit event and argument graph from source documents.
        for e in _load('events_seed.json'):
            c=con.execute('SELECT family_id FROM cases WHERE id=?',(e.get('case_id'),)).fetchone(); fid=c[0] if c else None
            con.execute('''INSERT INTO case_events(family_id,case_id,event_date,event_type,phase,actor,summary,source_file,source_tier,confidence)
            VALUES(?,?,?,?,?,?,?,?,?,?)''',(fid,e.get('case_id'),e.get('event_date',''),e.get('event_type',''),e.get('phase',''),e.get('actor',''),e.get('summary',''),e.get('source_file',''),e.get('source_tier','document'),float(e.get('confidence',1))))
        arg_ids=[]
        for a in _load('arguments_seed.json'):
            c=con.execute('SELECT family_id FROM cases WHERE id=?',(a.get('case_id'),)).fetchone(); fid=c[0] if c else None
            aid=con.execute('''INSERT INTO argument_nodes(family_id,case_id,side,issue_category,thesis,source_file,pages,outcome,confidence)
            VALUES(?,?,?,?,?,?,?,?,?)''',(fid,a.get('case_id'),a.get('side'),a.get('issue_category'),a.get('thesis'),a.get('source_file'),a.get('pages'),a.get('outcome'),float(a.get('confidence',.8)))).lastrowid
            arg_ids.append(aid)
        # Link the CAFEYN administrative rebuttal to the taxpayer thesis when both are present.
        if len(arg_ids)>=2: con.execute('UPDATE argument_nodes SET response_to_id=? WHERE id=?',(arg_ids[0],arg_ids[1]))

    # Register the original operational trackers themselves, including an empty/template workbook.
    # This makes the provenance visible in the UI even when a workbook contains zero usable records.
    for xlsx in (SEED/'sources').glob('*.xlsx'):
        b=xlsx.read_bytes(); sha=hashlib.sha256(b).hexdigest(); target=SOURCES/f'seed_{sha[:12]}_{xlsx.name}'
        if not target.exists(): copy2(xlsx,target)
        with db() as con:
            upper=xlsx.name.upper()
            labels=[]
            if 'ETAT DE SUIVI OL ET LEYTON' in upper: labels=['ONELAW_TRACKER','LEYTON_TRACKER']
            elif 'RPC 23' in upper: labels=['RPC_2023_TRACKER']
            elif 'SUIVI RCP' in upper or 'SUIVI RPC' in upper: labels=['RPC_2025_TRACKER']
            if labels:
                qm=','.join('?'*len(labels))
                count=con.execute(f'SELECT COUNT(*) FROM source_records WHERE source_name IN ({qm})',tuple(labels)).fetchone()[0]
            else:
                count=0
            con.execute('INSERT OR REPLACE INTO source_files(filename,stored_path,sha256,record_count,source_type) VALUES(?,?,?,?,?)',(xlsx.name,str(target.relative_to(ROOT)),sha,count,'xlsx_seed'))

    # Register the consultant's pre-analysed workbook as an auditable human-analysis source.
    # The 12 cards imported from knowledge_seed.json are treated as already reviewed/justified,
    # but the original workbook remains clickable in the source library.
    analysis_xlsx=SEED/'Analyse_rejets_IP_BOX.xlsx'
    if analysis_xlsx.exists():
        b=analysis_xlsx.read_bytes(); sha=hashlib.sha256(b).hexdigest(); target=SOURCES/f'seed_{sha[:12]}_{analysis_xlsx.name}'
        if not target.exists(): copy2(analysis_xlsx,target)
        with db() as con:
            human_count=con.execute("SELECT COUNT(*) FROM knowledge_cards WHERE origin='human_seed'").fetchone()[0]
            con.execute('INSERT OR REPLACE INTO source_files(filename,stored_path,sha256,record_count,source_type) VALUES(?,?,?,?,?)',
                (analysis_xlsx.name,str(target.relative_to(ROOT)),sha,human_count,'human_analysis_seed'))

    # Link all seed PDFs to their exact case when known; preserve unlinked source documents too.
    pdf_items=[(p.name,p) for p in (SEED/'rejets').glob('*.pdf')]
    if not pdf_items and (SEED/'rejets_manifest.json').exists():
        # Distribution compacte : mêmes octets dans data/documents, sans second
        # exemplaire de chaque PDF dans seed/rejets. Works also after DB reset.
        for entry in json.loads((SEED/'rejets_manifest.json').read_text(encoding='utf-8')):
            candidate=ROOT/entry['source_path']
            if candidate.is_file() and hashlib.sha256(candidate.read_bytes()).hexdigest()==entry['sha256']:
                pdf_items.append((entry['name'],candidate))
    for pdf_name,pdf in pdf_items:
        b=pdf.read_bytes();sha=hashlib.sha256(b).hexdigest();target=DOCS/f'seed_{sha[:12]}_{pdf_name}'
        if not target.exists():copy2(pdf,target)
        linked=source_to_case.get(pdf_name)
        if not linked and 'SOFILU' in pdf_name.upper():linked='SOFILU_2025'
        with db() as con:con.execute("INSERT OR IGNORE INTO documents(case_id,filename,stored_path,sha256,page_count,extraction_mode,analysis_status) VALUES(?,?,?,?,0,'seed_link','ready')",(linked,pdf_name,str(target.relative_to(ROOT)),sha))

    # Now that linked PDFs exist, re-run geography reconciliation so a validated document
    # can override contradictory/blank tracker geography for the SAME family. Raw Excel
    # administration/tribunal fields are preserved for audit; only the learning geography
    # is anchored to the document.
    with db() as con:
        reconcile_tracker_geography(con)

    # Mark tracker records whose family has at least one linked PDF. Red tracker-only signals remain visibly non-probative.
    with db() as con:
        con.execute("UPDATE source_records SET document_state='tracker_only'")
        con.execute("""UPDATE source_records AS s SET document_state='documented' WHERE EXISTS (
            SELECT 1 FROM cases c JOIN documents d ON d.case_id=c.id
            WHERE c.family_id=s.family_id AND c.family_id IS NOT NULL AND c.validated=1
              AND COALESCE(c.learning_region,'')<>'' AND c.learning_region=COALESCE(s.learning_region,''))""")

    corpus=_load('jurisprudence.json')
    with db() as con:
        for j in corpus:
            con.execute('''INSERT OR REPLACE INTO jurisprudence(code,court,location,chamber,decision_date,number,title,idea,taxpayer,question,solution,scope_note,consequence,status,side,reach,themes_json,refs_json,motive_codes_json)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(j.get('code'),j.get('court'),j.get('location'),j.get('chamber'),j.get('date'),j.get('number'),j.get('title'),j.get('ideeDirectrice'),j.get('contribuable'),j.get('question'),j.get('solution'),j.get('portee_note'),j.get('consequence'),j.get('statut'),j.get('side'),j.get('portee'),json.dumps(j.get('themes',[]),ensure_ascii=False),json.dumps(j.get('references',[]),ensure_ascii=False),json.dumps(j.get('motiveCodes',[]),ensure_ascii=False)))
    with db() as con:
        counts={'cases':con.execute('SELECT COUNT(*) FROM cases').fetchone()[0],'source_records':con.execute('SELECT COUNT(*) FROM source_records').fetchone()[0],'families':con.execute('SELECT COUNT(*) FROM case_families').fetchone()[0],'events':con.execute('SELECT COUNT(*) FROM case_events').fetchone()[0],'arguments':con.execute('SELECT COUNT(*) FROM argument_nodes').fetchone()[0]}
    log('seed_completed',payload=counts);return {'seeded':True,**counts}
