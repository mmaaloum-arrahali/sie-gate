from __future__ import annotations
import json, sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'; DATA.mkdir(parents=True,exist_ok=True)
DB_PATH=DATA/'ipbox.db'
SCHEMA_VERSION=19

SCHEMA=r'''
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS workspace_users(
 id TEXT PRIMARY KEY, display_name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'consultant', active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS case_families(
 id TEXT PRIMARY KEY, company_norm TEXT NOT NULL, company_display TEXT NOT NULL, siren TEXT DEFAULT '', asset TEXT DEFAULT '',
 notes TEXT DEFAULT '', manual_procedure TEXT DEFAULT '', manual_stage TEXT DEFAULT '', manual_outcome TEXT DEFAULT '', manual_region TEXT DEFAULT '', manual_city TEXT DEFAULT '', manual_sie TEXT DEFAULT '', manual_inspector TEXT DEFAULT '', inspector_affiliation TEXT DEFAULT '', manual_control_direction TEXT DEFAULT '', manual_tribunal TEXT DEFAULT '', user_comments TEXT DEFAULT '', acceptance_characteristics TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS entity_aliases(
 alias_norm TEXT PRIMARY KEY, family_id TEXT NOT NULL REFERENCES case_families(id) ON DELETE CASCADE,
 alias_display TEXT DEFAULT '', relation TEXT DEFAULT 'alias', confidence REAL DEFAULT 1.0, evidence TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS entity_groups(
 id TEXT PRIMARY KEY, name TEXT NOT NULL, notes TEXT DEFAULT '', structure_type TEXT DEFAULT 'economic_group', structure_status TEXT DEFAULT 'documented', parent_label TEXT DEFAULT '', operating_label TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS entity_group_members(
 id INTEGER PRIMARY KEY AUTOINCREMENT, group_id TEXT NOT NULL REFERENCES entity_groups(id) ON DELETE CASCADE,
 family_id TEXT REFERENCES case_families(id) ON DELETE CASCADE, member_label TEXT NOT NULL DEFAULT '', role TEXT DEFAULT 'membre',
 relation TEXT DEFAULT 'groupe', confidence REAL DEFAULT 1.0, source TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(group_id,family_id,member_label));
CREATE INDEX IF NOT EXISTS idx_alias_family ON entity_aliases(family_id);
CREATE TABLE IF NOT EXISTS consultant_assignments(
 id INTEGER PRIMARY KEY AUTOINCREMENT,family_id TEXT NOT NULL REFERENCES case_families(id) ON DELETE CASCADE,
 scope_type TEXT NOT NULL CHECK(scope_type IN ('family','process','event')),scope_key TEXT NOT NULL DEFAULT '',
 consultant_name TEXT NOT NULL,consultant_id TEXT DEFAULT '',note TEXT DEFAULT '',updated_by TEXT NOT NULL,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(family_id,scope_type,scope_key));
CREATE INDEX IF NOT EXISTS idx_group_members_family ON entity_group_members(family_id);

CREATE TABLE IF NOT EXISTS cases(
 id TEXT PRIMARY KEY, family_id TEXT REFERENCES case_families(id) ON DELETE SET NULL,
 company TEXT NOT NULL, asset TEXT, doc_date TEXT, document_type TEXT,status TEXT,
 service TEXT,region TEXT,sie TEXT,inspector TEXT,inspector_function TEXT,signatory TEXT,fiscal_years TEXT,amounts TEXT,amount_nature TEXT,
 summary TEXT,key_pages TEXT,source_file TEXT,procedure_type TEXT DEFAULT 'non_qualifie',phase TEXT DEFAULT 'non_qualifie',outcome TEXT DEFAULT 'defavorable',
 source_quality TEXT DEFAULT 'decision_admin', evidence_weight REAL DEFAULT 1.0,
 learning_region TEXT DEFAULT '',service_location_region TEXT DEFAULT '',service_address TEXT DEFAULT '',service_city TEXT DEFAULT '',service_postcode TEXT DEFAULT '',
 geo_basis TEXT DEFAULT '',geo_confidence REAL DEFAULT 0,geo_source TEXT DEFAULT '',geo_status TEXT DEFAULT 'unresolved',
 validated INTEGER NOT NULL DEFAULT 0,validation_note TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS documents(
 id INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT REFERENCES cases(id) ON DELETE CASCADE,filename TEXT,stored_path TEXT,sha256 TEXT UNIQUE,page_count INTEGER DEFAULT 0,
 extraction_mode TEXT DEFAULT 'pending',analysis_status TEXT DEFAULT 'pending',native_text_chars INTEGER DEFAULT 0,
 assignment_status TEXT DEFAULT 'automatic',assignment_source TEXT DEFAULT '',assigned_by TEXT DEFAULT '',assigned_at TEXT DEFAULT '',imported_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS document_pages(id INTEGER PRIMARY KEY AUTOINCREMENT,document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,page_no INTEGER,text TEXT,extraction_mode TEXT,UNIQUE(document_id,page_no));

CREATE TABLE IF NOT EXISTS document_analysis(
 document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
 overall_outcome TEXT DEFAULT 'non_qualifie',procedure_type TEXT DEFAULT '',stage_code TEXT DEFAULT '',
 fiscal_years TEXT DEFAULT '',company_detected TEXT DEFAULT '',service_detected TEXT DEFAULT '',sie_detected TEXT DEFAULT '',
 inspector_detected TEXT DEFAULT '',decision_date TEXT DEFAULT '',claim_date TEXT DEFAULT '',case_number TEXT DEFAULT '',
 structured_json TEXT DEFAULT '{}',confidence REAL DEFAULT .5,review_status TEXT DEFAULT 'auto',updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS document_contacts(
 id INTEGER PRIMARY KEY AUTOINCREMENT,document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 name TEXT NOT NULL,role TEXT DEFAULT '',email TEXT DEFAULT '',phone TEXT DEFAULT '',page_no INTEGER DEFAULT 0,confidence REAL DEFAULT .7,
 UNIQUE(document_id,name,role,page_no));
CREATE INDEX IF NOT EXISTS idx_doc_contacts_name ON document_contacts(name);
CREATE TABLE IF NOT EXISTS evidence_proposals(
 id INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT REFERENCES cases(id) ON DELETE CASCADE,document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,page_no INTEGER,
 category TEXT,submotive TEXT,excerpt TEXT,confidence REAL DEFAULT .5,status TEXT DEFAULT 'proposed',reviewer_note TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS motif_observations(
 id INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT REFERENCES cases(id) ON DELETE CASCADE,evidence_id INTEGER UNIQUE REFERENCES evidence_proposals(id) ON DELETE SET NULL,
 category TEXT NOT NULL,submotive TEXT NOT NULL,importance TEXT,impact TEXT,fact TEXT,pages TEXT,service TEXT,region TEXT,sie TEXT,inspector TEXT,source_file TEXT,
 reading_note TEXT,rejection_axis TEXT DEFAULT '',source_type TEXT DEFAULT 'human_seed',human_status TEXT DEFAULT 'confirmed',confidence REAL DEFAULT 1.0,evidence_weight REAL DEFAULT 1.0,created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS knowledge_cards(
 id INTEGER PRIMARY KEY AUTOINCREMENT,scope_type TEXT NOT NULL DEFAULT 'global',scope_value TEXT DEFAULT '',card_type TEXT NOT NULL DEFAULT 'strategy',title TEXT NOT NULL,
 observation TEXT NOT NULL,recommendation TEXT NOT NULL,applicability TEXT DEFAULT '',confidence TEXT DEFAULT 'human_validated',source_case_ids TEXT DEFAULT '',source_juris_codes TEXT DEFAULT '',
 validated INTEGER DEFAULT 1,origin TEXT DEFAULT 'human',created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS source_files(
 id INTEGER PRIMARY KEY AUTOINCREMENT,filename TEXT,stored_path TEXT,sha256 TEXT UNIQUE,record_count INTEGER DEFAULT 0,source_type TEXT DEFAULT 'xlsx',imported_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS source_records(
 id INTEGER PRIMARY KEY AUTOINCREMENT,source_name TEXT NOT NULL,source_sheet TEXT,source_row INTEGER,source_key TEXT,
 family_id TEXT REFERENCES case_families(id) ON DELETE SET NULL,company TEXT,company_norm TEXT,siren TEXT,fiscal_years TEXT,status TEXT,administration TEXT,tribunal TEXT,
 problematic TEXT,comments TEXT,lastdate TEXT,deadline TEXT,amount TEXT,amount_nature TEXT,evidence_weight REAL DEFAULT .35,source_quality TEXT DEFAULT 'tracker_operational',raw_json TEXT,
 learning_region TEXT DEFAULT '',location_region TEXT DEFAULT '',service_address TEXT DEFAULT '',service_city TEXT DEFAULT '',service_postcode TEXT DEFAULT '',
 geo_basis TEXT DEFAULT '',geo_confidence REAL DEFAULT 0,geo_source TEXT DEFAULT '',geo_status TEXT DEFAULT 'unresolved',document_state TEXT DEFAULT 'tracker_only',
 procedure_type TEXT DEFAULT '',stage_code TEXT DEFAULT '',issue_outcome TEXT DEFAULT '',claim_date TEXT DEFAULT '',dic_date TEXT DEFAULT '',refund_date TEXT DEFAULT '',
 business_key TEXT DEFAULT '',tracker_case_ref TEXT DEFAULT '',device TEXT DEFAULT '',task_current TEXT DEFAULT '',deadline_kind TEXT DEFAULT '',procedure_origin TEXT DEFAULT '',
 source_priority INTEGER DEFAULT 0,is_current INTEGER DEFAULT 1,source_file_id INTEGER REFERENCES source_files(id) ON DELETE SET NULL,content_hash TEXT DEFAULT '',
 first_seen_at TEXT DEFAULT CURRENT_TIMESTAMP,last_seen_at TEXT DEFAULT CURRENT_TIMESTAMP,
 imported_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(source_name,source_sheet,source_row));
CREATE TABLE IF NOT EXISTS source_record_versions(
 id INTEGER PRIMARY KEY AUTOINCREMENT,source_record_id INTEGER NOT NULL REFERENCES source_records(id) ON DELETE CASCADE,source_file_id INTEGER REFERENCES source_files(id) ON DELETE SET NULL,
 business_key TEXT DEFAULT '',content_hash TEXT DEFAULT '',payload_json TEXT NOT NULL,archived_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_source_versions_record ON source_record_versions(source_record_id,archived_at);
CREATE TABLE IF NOT EXISTS source_comment_facts(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 source_record_id INTEGER NOT NULL REFERENCES source_records(id) ON DELETE CASCADE,
 family_id TEXT REFERENCES case_families(id) ON DELETE SET NULL,
 ordinal INTEGER NOT NULL DEFAULT 0,
 fact_kind TEXT NOT NULL DEFAULT 'context',
 event_date TEXT DEFAULT '',
 event_type TEXT DEFAULT '',
 action_state TEXT DEFAULT '',
 label TEXT DEFAULT '',
 excerpt TEXT NOT NULL DEFAULT '',
 is_current_action INTEGER NOT NULL DEFAULT 0,
 confidence REAL DEFAULT .5,
 quality_flag TEXT DEFAULT '',
 metadata_json TEXT DEFAULT '{}',
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(source_record_id,ordinal,fact_kind));
CREATE INDEX IF NOT EXISTS idx_comment_facts_record ON source_comment_facts(source_record_id,ordinal);
CREATE INDEX IF NOT EXISTS idx_comment_facts_family ON source_comment_facts(family_id,fact_kind,event_date);
CREATE TABLE IF NOT EXISTS directory_lookup_cache(
 query_key TEXT PRIMARY KEY, query_text TEXT NOT NULL, payload_json TEXT NOT NULL, fetched_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS tracker_theme_mentions(
 id INTEGER PRIMARY KEY AUTOINCREMENT,source_record_id INTEGER REFERENCES source_records(id) ON DELETE CASCADE,family_id TEXT REFERENCES case_families(id) ON DELETE SET NULL,
 theme TEXT NOT NULL,mention_text TEXT DEFAULT '',learning_region TEXT DEFAULT '',source_name TEXT DEFAULT '',confidence REAL DEFAULT .35,created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(source_record_id,theme));
CREATE TABLE IF NOT EXISTS case_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT,family_id TEXT REFERENCES case_families(id) ON DELETE CASCADE,case_id TEXT REFERENCES cases(id) ON DELETE SET NULL,
 event_date TEXT,event_type TEXT,phase TEXT,actor TEXT,summary TEXT,source_file TEXT,source_record_id INTEGER REFERENCES source_records(id) ON DELETE SET NULL,
 source_tier TEXT DEFAULT 'tracker',confidence REAL DEFAULT .5,participants_json TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS argument_nodes(
 id INTEGER PRIMARY KEY AUTOINCREMENT,family_id TEXT REFERENCES case_families(id) ON DELETE CASCADE,case_id TEXT REFERENCES cases(id) ON DELETE SET NULL,
 side TEXT NOT NULL,issue_category TEXT,thesis TEXT NOT NULL,response_to_id INTEGER REFERENCES argument_nodes(id) ON DELETE SET NULL,source_file TEXT,pages TEXT,
 outcome TEXT,confidence REAL DEFAULT .7,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS procedure_reviews(
 family_id TEXT NOT NULL REFERENCES case_families(id), lane TEXT NOT NULL, fiscal_year TEXT NOT NULL,
 outcome TEXT NOT NULL, note TEXT NOT NULL, actor TEXT NOT NULL, PRIMARY KEY(family_id,lane,fiscal_year)
);
CREATE TABLE IF NOT EXISTS digibot_document_facts(
 document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,page INTEGER NOT NULL,
 category TEXT NOT NULL,quote TEXT NOT NULL,observation TEXT NOT NULL,PRIMARY KEY(document_id,page,category,quote,observation));
CREATE TABLE IF NOT EXISTS calendar_tasks(
 family_id TEXT NOT NULL REFERENCES case_families(id), task_key TEXT NOT NULL,
 task TEXT NOT NULL, due_date TEXT NOT NULL, owner TEXT NOT NULL, done INTEGER NOT NULL,
 version INTEGER NOT NULL, PRIMARY KEY(family_id,task_key)
);
CREATE TABLE IF NOT EXISTS mission_deliverables(
 event_id INTEGER PRIMARY KEY REFERENCES case_events(id) ON DELETE CASCADE,
 task TEXT NOT NULL, due_date TEXT NOT NULL, due_kind TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspace_intakes(
 request_id TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,
 family_id TEXT NOT NULL REFERENCES case_families(id) ON DELETE CASCADE,
 event_id INTEGER NOT NULL REFERENCES case_events(id) ON DELETE CASCADE,
 created_by TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS learning_signals(
 id INTEGER PRIMARY KEY AUTOINCREMENT,scope_type TEXT NOT NULL,scope_value TEXT DEFAULT '',theme TEXT NOT NULL,
 support_cases INTEGER NOT NULL DEFAULT 0,scope_cases INTEGER NOT NULL DEFAULT 0,support_families INTEGER NOT NULL DEFAULT 0,scope_families INTEGER NOT NULL DEFAULT 0,
 weighted_support REAL NOT NULL DEFAULT 0,weighted_exposure REAL NOT NULL DEFAULT 0,prevalence REAL NOT NULL DEFAULT 0,posterior_rate REAL NOT NULL DEFAULT 0,
 peer_cases INTEGER NOT NULL DEFAULT 0,peer_support INTEGER NOT NULL DEFAULT 0,peer_families INTEGER NOT NULL DEFAULT 0,peer_support_families INTEGER NOT NULL DEFAULT 0,
 peer_prevalence REAL NOT NULL DEFAULT 0,peer_posterior_rate REAL NOT NULL DEFAULT 0,uplift REAL NOT NULL DEFAULT 0,primary_cases INTEGER NOT NULL DEFAULT 0,
 latest_date TEXT,first_date TEXT,confidence TEXT,specificity TEXT,score REAL DEFAULT 0,transferability REAL DEFAULT 0,source_diversity INTEGER DEFAULT 0,counterexample_families INTEGER DEFAULT 0,
 wilson_low REAL DEFAULT 0,wilson_high REAL DEFAULT 0,peer_wilson_low REAL DEFAULT 0,peer_wilson_high REAL DEFAULT 0,evidence_tier TEXT DEFAULT '',specificity_label TEXT DEFAULT '',
 tracker_support_families INTEGER DEFAULT 0,tracker_only_families INTEGER DEFAULT 0,coverage_ratio REAL DEFAULT 0,p_value REAL,service_diversity INTEGER DEFAULT 0,inspector_diversity INTEGER DEFAULT 0,
 source_case_ids TEXT,source_family_ids TEXT,computed_at TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(scope_type,scope_value,theme));
CREATE TABLE IF NOT EXISTS learning_candidates(
 id INTEGER PRIMARY KEY AUTOINCREMENT,scope_type TEXT NOT NULL,scope_value TEXT DEFAULT '',theme TEXT NOT NULL,submotive TEXT DEFAULT '',candidate_type TEXT DEFAULT 'signal',
 statement TEXT NOT NULL,action TEXT NOT NULL,why_it_matters TEXT DEFAULT '',support_case_ids TEXT DEFAULT '',support_family_ids TEXT DEFAULT '',counter_case_ids TEXT DEFAULT '',
 evidence_score REAL DEFAULT 0,transferability_score REAL DEFAULT 0,status TEXT DEFAULT 'candidate',review_note TEXT DEFAULT '',
 submitted_by TEXT DEFAULT '',submitted_at TEXT DEFAULT '',reviewed_by TEXT DEFAULT '',reviewed_at TEXT DEFAULT '',manager_note TEXT DEFAULT '',last_editor TEXT DEFAULT '',
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(scope_type,scope_value,theme,submotive,candidate_type));
CREATE TABLE IF NOT EXISTS jurisprudence(
 code TEXT PRIMARY KEY,court TEXT,location TEXT,chamber TEXT,decision_date TEXT,number TEXT,title TEXT NOT NULL,idea TEXT,taxpayer TEXT,question TEXT,solution TEXT,scope_note TEXT,consequence TEXT,status TEXT,side TEXT,reach TEXT,themes_json TEXT,refs_json TEXT,motive_codes_json TEXT,source_label TEXT DEFAULT 'corpus fourni');
CREATE TABLE IF NOT EXISTS case_year_financials(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 family_id TEXT NOT NULL REFERENCES case_families(id) ON DELETE CASCADE,
 fiscal_year TEXT NOT NULL,
 ipbox_result REAL,
 eligible_revenue REAL,
 rd_expenses REAL,
 nexus_ratio REAL,
 normal_tax_rate REAL,
 ipbox_tax_rate REAL DEFAULT 10.0,
 is_gain_claimed REAL DEFAULT 0,
 is_gain_at_risk REAL DEFAULT 0,
 is_gain_redressed REAL DEFAULT 0,
 is_gain_accepted REAL DEFAULT 0,
 is_gain_refunded REAL DEFAULT 0,
 financial_status TEXT DEFAULT 'non_qualifie',
 issue_outcome TEXT DEFAULT 'non_qualifie',
 procedure_type TEXT DEFAULT '',
 current_stage TEXT DEFAULT '',
 source_type TEXT DEFAULT 'tracker',
 source_quality TEXT DEFAULT 'operational',
 source_label TEXT DEFAULT '',
 source_record_id INTEGER REFERENCES source_records(id) ON DELETE SET NULL,
 source_case_id TEXT REFERENCES cases(id) ON DELETE SET NULL,
 document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
 page_ref TEXT DEFAULT '',
 amount_note TEXT DEFAULT '',
 characteristics TEXT DEFAULT '',
 claim_date TEXT DEFAULT '',
 decision_date TEXT DEFAULT '',
 refund_date TEXT DEFAULT '',
 confidence REAL DEFAULT .5,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(family_id,fiscal_year));
CREATE TABLE IF NOT EXISTS financial_sources(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 financial_id INTEGER NOT NULL REFERENCES case_year_financials(id) ON DELETE CASCADE,
 source_type TEXT,source_label TEXT,source_file TEXT,source_record_id INTEGER,source_case_id TEXT,document_id INTEGER,
 amount REAL DEFAULT 0,amount_kind TEXT DEFAULT '',outcome TEXT DEFAULT '',notes TEXT DEFAULT '',confidence REAL DEFAULT .5,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS case_issues(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 family_id TEXT NOT NULL REFERENCES case_families(id) ON DELETE CASCADE,
 fiscal_year TEXT DEFAULT '',issue_code TEXT NOT NULL DEFAULT 'IP_BOX',issue_label TEXT DEFAULT 'IP BOX',
 outcome TEXT DEFAULT 'non_qualifie',amount_is REAL DEFAULT 0,amount_kind TEXT DEFAULT 'gain_is',stage TEXT DEFAULT '',
 source_case_id TEXT REFERENCES cases(id) ON DELETE SET NULL,document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
 source_label TEXT DEFAULT '',analysis_note TEXT DEFAULT '',confidence REAL DEFAULT .7,created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS event_documents(
 event_id INTEGER NOT NULL REFERENCES case_events(id) ON DELETE CASCADE,
 document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 role TEXT DEFAULT 'pièce de l’étape',
 PRIMARY KEY(event_id,document_id));
CREATE TABLE IF NOT EXISTS document_question_reviews (
 signature TEXT PRIMARY KEY,document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 family_id TEXT NOT NULL REFERENCES case_families(id) ON DELETE CASCADE,
 page_no INTEGER NOT NULL,theme TEXT NOT NULL,scheme TEXT NOT NULL,passage TEXT NOT NULL,
 verdict TEXT NOT NULL,reviewer TEXT DEFAULT '',reviewer_note TEXT DEFAULT '',reviewed_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_question_review_doc ON document_question_reviews(document_id,verdict);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT,event_type TEXT,entity_type TEXT,entity_id TEXT,payload_json TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS family_governance_actions(
 id INTEGER PRIMARY KEY AUTOINCREMENT,action_type TEXT NOT NULL,source_family_id TEXT DEFAULT '',target_family_id TEXT DEFAULT '',
 source_label TEXT DEFAULT '',target_label TEXT DEFAULT '',actor_id TEXT DEFAULT '',actor_role TEXT DEFAULT '',reason TEXT DEFAULT '',impact_json TEXT DEFAULT '{}',
 created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_family_governance_created ON family_governance_actions(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cases_family ON cases(family_id); CREATE INDEX IF NOT EXISTS idx_cases_inspector ON cases(inspector); CREATE INDEX IF NOT EXISTS idx_cases_sie ON cases(sie); CREATE INDEX IF NOT EXISTS idx_cases_service ON cases(service); CREATE INDEX IF NOT EXISTS idx_cases_lregion ON cases(learning_region);
CREATE INDEX IF NOT EXISTS idx_obs_case ON motif_observations(case_id); CREATE INDEX IF NOT EXISTS idx_obs_cat ON motif_observations(category); CREATE INDEX IF NOT EXISTS idx_sig_scope ON learning_signals(scope_type,scope_value);
CREATE INDEX IF NOT EXISTS idx_src_family ON source_records(family_id); CREATE INDEX IF NOT EXISTS idx_src_lregion ON source_records(learning_region); CREATE INDEX IF NOT EXISTS idx_ttm_region ON tracker_theme_mentions(learning_region,theme);
CREATE INDEX IF NOT EXISTS idx_events_family ON case_events(family_id,event_date); CREATE INDEX IF NOT EXISTS idx_args_family ON argument_nodes(family_id);
CREATE INDEX IF NOT EXISTS idx_fin_family_year ON case_year_financials(family_id,fiscal_year); CREATE INDEX IF NOT EXISTS idx_fin_status ON case_year_financials(financial_status,issue_outcome); CREATE INDEX IF NOT EXISTS idx_issue_family ON case_issues(family_id,issue_code,fiscal_year);
CREATE INDEX IF NOT EXISTS idx_documents_case ON documents(case_id); CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(analysis_status);
CREATE INDEX IF NOT EXISTS idx_event_docs_doc ON event_documents(document_id); CREATE INDEX IF NOT EXISTS idx_cases_outcome ON cases(validated,outcome,learning_region);
CREATE INDEX IF NOT EXISTS idx_source_admin ON source_records(family_id,administration,learning_region); CREATE INDEX IF NOT EXISTS idx_fin_doc ON case_year_financials(document_id);
'''

def connect():
    con=sqlite3.connect(DB_PATH,timeout=30); con.row_factory=sqlite3.Row
    from .scope_policy import is_ipbox_record
    con.create_function('ipbox_tracking_scope',2,lambda device,raw:is_ipbox_record({'device':device,'raw_json':raw}),deterministic=True)
    con.execute('PRAGMA foreign_keys=ON'); con.execute('PRAGMA busy_timeout=5000')
    con.execute('PRAGMA synchronous=NORMAL'); con.execute('PRAGMA temp_store=MEMORY')
    con.execute('PRAGMA cache_size=-32768'); con.execute('PRAGMA mmap_size=134217728')
    return con

@contextmanager
def db():
    con=connect()
    try: yield con; con.commit()
    except Exception: con.rollback(); raise
    finally: con.close()

def _ensure_column(con,table,col,ddl):
    cols={r[1] for r in con.execute(f'PRAGMA table_info({table})').fetchall()}
    if col not in cols: con.execute(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}')

def init_db():
    with db() as con:
        con.executescript(SCHEMA)
        # Clean contact rows produced by older permissive OCR parsers.  This is
        # deterministic and does not remove manually confirmed human records.
        try:
            from .document_intelligence import clean_contact_name
            for row_id,name in con.execute("SELECT id,name FROM document_contacts").fetchall():
                cleaned=clean_contact_name(str(name or ''))
                if cleaned:
                    if cleaned != name:
                        con.execute("UPDATE document_contacts SET name=? WHERE id=?",(cleaned,row_id))
                else:
                    con.execute("DELETE FROM document_contacts WHERE id=?",(row_id,))
        except Exception:
            pass
        # Forward-compatible columns for users updating an existing local database.
        _ensure_column(con,'learning_signals','tracker_only_families','INTEGER DEFAULT 0')
        _ensure_column(con,'learning_signals','p_value','REAL')
        _ensure_column(con,'learning_signals','service_diversity','INTEGER DEFAULT 0')
        _ensure_column(con,'learning_signals','inspector_diversity','INTEGER DEFAULT 0')
        for col,ddl in [('structure_type',"TEXT DEFAULT 'economic_group'"),('structure_status',"TEXT DEFAULT 'documented'"),('parent_label',"TEXT DEFAULT ''"),('operating_label',"TEXT DEFAULT ''")]:
            _ensure_column(con,'entity_groups',col,ddl)
        for col,ddl in [
            ('naf_code',"TEXT DEFAULT ''"),('naf_version',"TEXT DEFAULT 'NAFRev2'"),
            ('manual_procedure',"TEXT DEFAULT ''"),('manual_stage',"TEXT DEFAULT ''"),('manual_outcome',"TEXT DEFAULT ''"),
            ('manual_region',"TEXT DEFAULT ''"),('manual_city',"TEXT DEFAULT ''"),('manual_sie',"TEXT DEFAULT ''"),('manual_inspector',"TEXT DEFAULT ''"),
            ('inspector_affiliation',"TEXT DEFAULT ''"),('manual_control_direction',"TEXT DEFAULT ''"),('manual_tribunal',"TEXT DEFAULT ''"),
            ('user_comments',"TEXT DEFAULT ''"),('acceptance_characteristics',"TEXT DEFAULT ''")]:
            _ensure_column(con,'case_families',col,ddl)
        _ensure_column(con,'case_events','updated_at',"TEXT DEFAULT ''")
        for col,ddl in [('fiscal_years',"TEXT DEFAULT ''"),('amount_is',"REAL DEFAULT 0"),('amount_kind',"TEXT DEFAULT ''"),('outcome',"TEXT DEFAULT ''"),('procedure_path',"TEXT DEFAULT ''"),('stage_code',"TEXT DEFAULT ''")]:
            _ensure_column(con,'case_events',col,ddl)
        _ensure_column(con,'case_events','participants_json',"TEXT DEFAULT ''")
        _ensure_column(con,'motif_observations','updated_at',"TEXT DEFAULT ''")
        _ensure_column(con,'motif_observations','rejection_axis',"TEXT DEFAULT ''")
        for col,ddl in [('analysis_progress','INTEGER DEFAULT 0'),('analysis_phase',"TEXT DEFAULT 'pending'"),('analysis_message',"TEXT DEFAULT ''"),('analysis_started_at',"TEXT DEFAULT ''"),('analysis_finished_at',"TEXT DEFAULT ''")]:
            _ensure_column(con,'documents',col,ddl)
        for col,ddl in [('procedure_type',"TEXT DEFAULT ''"),('stage_code',"TEXT DEFAULT ''"),('issue_outcome',"TEXT DEFAULT ''"),('claim_date',"TEXT DEFAULT ''"),('dic_date',"TEXT DEFAULT ''"),('refund_date',"TEXT DEFAULT ''"),
                        ('business_key',"TEXT DEFAULT ''"),('tracker_case_ref',"TEXT DEFAULT ''"),('device',"TEXT DEFAULT ''"),('task_current',"TEXT DEFAULT ''"),('deadline_kind',"TEXT DEFAULT ''"),('procedure_origin',"TEXT DEFAULT ''"),
                        ('source_priority','INTEGER DEFAULT 0'),('is_current','INTEGER DEFAULT 1'),('source_file_id','INTEGER'),('content_hash',"TEXT DEFAULT ''"),
                        ('first_seen_at',"TEXT DEFAULT ''"),('last_seen_at',"TEXT DEFAULT ''")]:
            _ensure_column(con,'source_records',col,ddl)
        con.execute('''CREATE TABLE IF NOT EXISTS source_record_versions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,source_record_id INTEGER NOT NULL REFERENCES source_records(id) ON DELETE CASCADE,source_file_id INTEGER REFERENCES source_files(id) ON DELETE SET NULL,
            business_key TEXT DEFAULT '',content_hash TEXT DEFAULT '',payload_json TEXT NOT NULL,archived_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        con.execute('CREATE INDEX IF NOT EXISTS idx_source_versions_record ON source_record_versions(source_record_id,archived_at)')
        con.execute('''CREATE TABLE IF NOT EXISTS source_comment_facts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,source_record_id INTEGER NOT NULL REFERENCES source_records(id) ON DELETE CASCADE,
            family_id TEXT REFERENCES case_families(id) ON DELETE SET NULL,ordinal INTEGER NOT NULL DEFAULT 0,
            fact_kind TEXT NOT NULL DEFAULT 'context',event_date TEXT DEFAULT '',event_type TEXT DEFAULT '',action_state TEXT DEFAULT '',
            label TEXT DEFAULT '',excerpt TEXT NOT NULL DEFAULT '',is_current_action INTEGER NOT NULL DEFAULT 0,confidence REAL DEFAULT .5,
            quality_flag TEXT DEFAULT '',metadata_json TEXT DEFAULT '{}',created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source_record_id,ordinal,fact_kind))''')
        con.execute('CREATE INDEX IF NOT EXISTS idx_comment_facts_record ON source_comment_facts(source_record_id,ordinal)')
        con.execute('CREATE INDEX IF NOT EXISTS idx_comment_facts_family ON source_comment_facts(family_id,fact_kind,event_date)')
        con.execute('''CREATE TABLE IF NOT EXISTS directory_lookup_cache(
            query_key TEXT PRIMARY KEY,query_text TEXT NOT NULL,payload_json TEXT NOT NULL,fetched_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        con.execute('CREATE INDEX IF NOT EXISTS idx_source_business_key ON source_records(business_key,is_current,source_priority)')
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_priority_business_current ON source_records(business_key) WHERE source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND is_current=1 AND business_key<>''")
        # V8.3 — explicit qualification of financial risk.  A large tracked amount must
        # never be silently turned into a "motif non qualifié" in the BI.  The
        # user can qualify the line; until then it stays in a separate backlog.
        for col,ddl in [
            ('risk_axis',"TEXT DEFAULT ''"),('dominant_motif',"TEXT DEFAULT ''"),
            ('motif_status',"TEXT DEFAULT 'unqualified'"),('motif_note',"TEXT DEFAULT ''"),
            ('motif_source',"TEXT DEFAULT ''")]:
            _ensure_column(con,'case_year_financials',col,ddl)
        for col,ddl in [('assignment_status',"TEXT DEFAULT 'automatic'"),('assignment_source',"TEXT DEFAULT ''"),('assigned_by',"TEXT DEFAULT ''"),('assigned_at',"TEXT DEFAULT ''")]:
            _ensure_column(con,'documents',col,ddl)
        for col,ddl in [('submitted_by',"TEXT DEFAULT ''"),('submitted_at',"TEXT DEFAULT ''"),('reviewed_by',"TEXT DEFAULT ''"),('reviewed_at',"TEXT DEFAULT ''"),('manager_note',"TEXT DEFAULT ''"),('last_editor',"TEXT DEFAULT ''")]:
            _ensure_column(con,'learning_candidates',col,ddl)
        con.execute("""CREATE TABLE IF NOT EXISTS family_governance_actions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,action_type TEXT NOT NULL,source_family_id TEXT DEFAULT '',target_family_id TEXT DEFAULT '',
            source_label TEXT DEFAULT '',target_label TEXT DEFAULT '',actor_id TEXT DEFAULT '',actor_role TEXT DEFAULT '',reason TEXT DEFAULT '',impact_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute('CREATE INDEX IF NOT EXISTS idx_family_governance_created ON family_governance_actions(created_at DESC)')
        con.execute("""CREATE TABLE IF NOT EXISTS document_field_reviews(
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            field_key TEXT NOT NULL, reviewed_value TEXT NOT NULL,
            reviewed_by TEXT NOT NULL DEFAULT 'consultant',updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(document_id,field_key))""")
        con.execute("""CREATE TABLE IF NOT EXISTS source_comment_corrections(
            source_record_id INTEGER PRIMARY KEY REFERENCES source_records(id) ON DELETE CASCADE,
            corrected_comment TEXT NOT NULL,
            reviewed_by TEXT NOT NULL DEFAULT 'consultant',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS governance_issue_reviews(
            signature TEXT PRIMARY KEY, decision TEXT NOT NULL, note TEXT DEFAULT '',
            reviewed_by TEXT NOT NULL DEFAULT 'consultant',reviewed_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("INSERT OR IGNORE INTO workspace_users(id,display_name,role,active) VALUES('consultant','Consultant','consultant',1)")
        con.execute("INSERT OR IGNORE INTO workspace_users(id,display_name,role,active) VALUES('manager','Manager','manager',1)")
        con.execute("INSERT OR IGNORE INTO workspace_users(id,display_name,role,active) VALUES('admin','Administrateur','admin',1)")
        con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version',?)",(str(SCHEMA_VERSION),))

def rows(sql:str,params:tuple[Any,...]=()):
    with db() as con: return [dict(r) for r in con.execute(sql,params).fetchall()]

def row(sql:str,params:tuple[Any,...]=()):
    with db() as con:
        r=con.execute(sql,params).fetchone(); return dict(r) if r else None

def execute(sql:str,params:tuple[Any,...]=()):
    with db() as con: return int(con.execute(sql,params).lastrowid or 0)

def log(event_type,entity_type=None,entity_id=None,payload=None):
    execute('INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES(?,?,?,?)',(event_type,entity_type,entity_id,json.dumps(payload or {},ensure_ascii=False)))
