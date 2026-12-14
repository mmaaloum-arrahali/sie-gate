from __future__ import annotations

"""Procedural journey engine (V9.0).

Goals:
- DIC, RPC and tax audits are independent process families.
- Litigation is a branch attached to the most plausible originating process.
- Repeated homogeneous rounds are preserved as occurrences (DIC x2, OC x3, memoirs x4…).
- Tracker duplicates are collapsed only in the canonical presentation layer.
- One process can cover several fiscal years; the same process is not repeated once per year.

This module does not overwrite raw database rows. It builds a deterministic view model.
"""

import re
import json
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .canonical import canonicalize_events, canonical_source_records, clean_comment, key_text, parse_date, year_tokens
from .storage import rows, row, db
from .admin_units import administration_parts, form_entity
from .scope_policy import is_ipbox_record
from .portfolio_scope import scope_registry


PROCESS_DEFS: Dict[str, Dict[str, Any]] = {
    "RESCRIT": {
        "label": "Rescrit · sécurisation préalable",
        "short": "RESCRIT",
        "start": {"rescrit_preparation", "rescrit_filed", "rescrit_instruction"},
        "terminal": {"rescrit_decision"},
        "stages": [
            ("rescrit_preparation", "Demande d’avis en préparation · non déposée", True),
            ("rescrit_filed", "Demande de rescrit déposée", True),
            ("rescrit_instruction", "Instruction du rescrit", True),
            ("rescrit_decision", "Décision / réponse au rescrit", False),
        ],
    },
    "DIC": {
        "label": "Demande d’informations (DIC)",
        "short": "DIC",
        "start": {"dic_request"},
        "terminal": {"dic_decision"},
        "stages": [
            ("dic_request", "DIC reçue / demande d'information", True),
            ("dic_response", "Réponse DIC", True),
            ("dic_exchange", "Compléments / échanges", True),
            ("dic_project_rejection", "Projet de rejet", True),
            ("dic_project_response", "Réponse au projet de rejet", True),
            ("dic_decision", "Suite administrative à vérifier", False),
        ],
    },
    "RPC": {
        "label": "RPC · réclamation contentieuse",
        "short": "RPC",
        "start": {"rpc_preparation", "rpc_filed"},
        "terminal": {"rpc_decision"},
        "stages": [
            ("rpc_preparation", "RPC en préparation · non déposée", True),
            ("rpc_filed", "RPC déposée", True),
            ("rpc_instruction", "Instruction / échanges RPC", True),
            ("rpc_decision", "Décision sur RPC", False),
        ],
    },
    "CF": {
        "label": "Contrôle fiscal",
        "short": "CF",
        "start": {"cf_start"},
        "terminal": {"cf_final", "cf_collection", "cf_collection_notice"},
        "stages": [
            ("cf_start", "Engagement du contrôle", False),
            ("cf_request", "Demandes / échanges", True),
            ("cf_proposal", "Proposition de rectification (PR)", True),
            ("cf_observations", "Observations contribuable (OC)", True),
            ("cf_admin_response", "Réponse administration (ROC)", True),
            ("cf_rh1", "Recours hiérarchique RH1", True),
            ("cf_rh2", "Recours hiérarchique RH2", True),
            ("cf_hierarchical", "Recours hiérarchique", True),
            ("cf_interlocutor", "Interlocuteur", True),
            ("cf_commission", "Commission", True),
            ("cf_final", "Position finale du contrôle", False),
            ("cf_collection", "Avis de mise en recouvrement (AMR)", True),
            ("cf_collection_notice", "Mise en demeure de payer", True),
        ],
    },
    "CONTENTIEUX": {
        "label": "Contentieux",
        "short": "TA / CAA",
        "start": {"ta_filing", "ta_registration", "caa_filing"},
        "terminal": {"ta_judgment", "caa_decision", "ce_decision", "execution"},
        "stages": [
            ("ta_filing", "Saisine / requête TA", True),
            ("ta_registration", "Enregistrement / instruction TA", True),
            ("ta_memoir", "Mémoires TA", True),
            ("ta_closure_order", "Ordonnance de clôture / report", True),
            ("ta_hearing", "Audience TA", True),
            ("ta_judgment", "Jugement TA", False),
            ("caa_filing", "Appel / saisine CAA", True),
            ("caa_memoir", "Mémoires CAA", True),
            ("caa_hearing", "Audience CAA", True),
            ("caa_decision", "Décision CAA", False),
            ("ce", "Conseil d'État", True),
            ("ce_decision", "Décision Conseil d'État", False),
            ("execution", "Exécution / remboursement", True),
        ],
    },
}

STAGE_LABELS = {code: label for p in PROCESS_DEFS.values() for code, label, _ in p["stages"]}
STAGE_REPEATABLE = {code: repeat for p in PROCESS_DEFS.values() for code, _, repeat in p["stages"]}
STAGE_INDEX = {ptype: {code: i for i, (code, _, _) in enumerate(defn["stages"])} for ptype, defn in PROCESS_DEFS.items()}


def future_stages(process_type: str, current_code: str) -> List[Dict[str, Any]]:
    """Return the unobserved, non-presumptive continuation of a process."""
    definition = PROCESS_DEFS.get(process_type)
    if not definition:
        return []
    stages = definition["stages"]
    index = next((i for i, (code, _, _) in enumerate(stages) if code == current_code), -1)
    if index < 0 or current_code in definition["terminal"]:
        return []
    return [
        {"code": code, "label": label, "conditional": True, "repeatable": repeatable}
        for code, label, repeatable in stages[index + 1:]
    ]

# Structured stages emitted by the Excel parser. They are used only after the event text
# itself has been inspected, so a precise dated fact still beats a generic tracker status.
STRUCTURED_STAGE_MAP = {
    ("rescrit", "rescrit_filed"): ("RESCRIT", "rescrit_filed"),
    ("rescrit", "rescrit_instruction"): ("RESCRIT", "rescrit_instruction"),
    ("rescrit", "rescrit_decision"): ("RESCRIT", "rescrit_decision"),
    ("controle_fiscal", "controle_en_cours"): ("CF", "cf_start"),
    ("controle_fiscal", "dic_en_cours"): ("CF", "cf_request"),
    ("controle_fiscal", "suivi"): ("CF", "cf_request"),
    ("controle_fiscal", "proposition_rectification"): ("CF", "cf_proposal"),
    ("controle_fiscal", "recours_hierarchique"): ("CF", "cf_hierarchical"),
    ("controle_fiscal", "cf_rh1"): ("CF", "cf_rh1"),
    ("controle_fiscal", "cf_rh2"): ("CF", "cf_rh2"),
    ("controle_fiscal", "cf_observations"): ("CF", "cf_observations"),
    ("controle_fiscal", "cf_admin_response"): ("CF", "cf_admin_response"),
    ("controle_fiscal", "cf_collection"): ("CF", "cf_collection"),
    ("controle_fiscal", "cf_collection_notice"): ("CF", "cf_collection_notice"),
    ("controle_fiscal", "clos_accepte"): ("CF", "cf_final"),
    ("dic", "dic_en_cours"): ("DIC", "dic_request"),
    ("dic", "dic_response"): ("DIC", "dic_response"),
    ("dic", "instruction"): ("DIC", "dic_exchange"),
    ("dic", "suivi"): ("DIC", "dic_exchange"),
    ("dic", "clos_accepte"): ("DIC", "dic_decision"),
    ("reclamation_contentieuse", "rpc_deposee"): ("RPC", "rpc_filed"),
    ("reclamation_contentieuse", "rpc_filed"): ("RPC", "rpc_filed"),
    ("reclamation_contentieuse", "rpc_instruction"): ("RPC", "rpc_instruction"),
    ("reclamation_contentieuse", "instruction"): ("RPC", "rpc_instruction"),
    ("reclamation_contentieuse", "suivi"): ("RPC", "rpc_instruction"),
    ("reclamation_contentieuse", "clos_accepte"): ("RPC", "rpc_decision"),
    ("contentieux", "ta_contentieux"): ("CONTENTIEUX", "ta_registration"),
    ("contentieux", "ta_filing"): ("CONTENTIEUX", "ta_filing"),
    ("contentieux", "ta_registration"): ("CONTENTIEUX", "ta_registration"),
    ("contentieux", "ta_memoir"): ("CONTENTIEUX", "ta_memoir"),
    ("contentieux", "ta_closure_order"): ("CONTENTIEUX", "ta_closure_order"),
    ("contentieux", "ta_hearing"): ("CONTENTIEUX", "ta_hearing"),
    ("contentieux", "caa_filing"): ("CONTENTIEUX", "caa_filing"),
    ("contentieux", "caa_memoir"): ("CONTENTIEUX", "caa_memoir"),
    ("contentieux", "instruction"): ("CONTENTIEUX", "ta_registration"),
    ("contentieux", "suivi"): ("CONTENTIEUX", "ta_registration"),
}



def _up(v: Any) -> str:
    s = str(v or "").upper().replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


def _has_code(text: str, code: str) -> bool:
    return bool(re.search(rf"(?<![A-Z0-9]){re.escape(code.upper())}(?![A-Z0-9])", _up(text)))


def _event_blob(e: Dict[str, Any]) -> str:
    return " ".join(_up(e.get(k)) for k in ("event_type", "phase", "summary", "source_status", "source_problematic"))


def classify_event(e: Dict[str, Any]) -> Dict[str, str]:
    """Classify one fact into a procedural lane/stage without flattening parallel routes."""
    # Intake saves a validated path/stage pair; its narrative may mention another lane.
    if e.get('source_tier')=='human_edit':
        lane={'control':'CF','dic':'DIC','rpc':'RPC','rescrit':'RESCRIT','contentieux':'CONTENTIEUX'}.get(e.get('procedure_path'))
        stage=e.get('stage_code')
        if lane and any(code==stage for code,_,_ in PROCESS_DEFS[lane]['stages']):
            return {'process_type':lane,'stage_code_canonical':stage}
    et = key_text(e.get("event_type"))
    summary = _up(e.get("summary")); phase = _up(e.get("phase")); status = _up(e.get("source_status"))
    problem = _up(e.get("source_problematic")); factual = " ".join(x for x in (summary, et.upper()) if x).strip()
    context = " ".join(x for x in (phase, status, problem) if x).strip(); blob = f"{factual} {context}".strip()
    def has(txt: str, *parts: str) -> bool: return any(p in txt for p in parts)

    # Rescrit is an autonomous preventive route, not a RPC or a tax audit.
    if et == "rescrit" or "RESCRIT" in factual or "RESCRIT" in context:
        if has(factual, "DECISION", "DÉCISION", "REPONSE", "RÉPONSE", "ACCORD", "REFUS"):
            return {"process_type":"RESCRIT","stage_code_canonical":"rescrit_decision"}
        if has(factual, "DEPOT", "DÉPÔT", "DEPOSE", "DÉPOSÉE"):
            return {"process_type":"RESCRIT","stage_code_canonical":"rescrit_filed"}
        return {"process_type":"RESCRIT","stage_code_canonical":"rescrit_instruction"}

    # Judicial acts. Closure orders must be checked BEFORE generic ordonnance/judgment.
    if et in {"ordonnance cloture","ordonnance_cloture"} or has(factual,"ORDONNANCE DE CLÔTURE","ORDONNANCE DE CLOTURE","REPORT DE CLÔTURE","REPORT DE CLOTURE"):
        return {"process_type":"CONTENTIEUX","stage_code_canonical":"ta_closure_order"}
    if et in {"appel caa","appel_caa"} or _has_code(factual,"RIA") or "COUR ADMINISTRATIVE D'APPEL" in factual or _has_code(factual,"CAA"):
        return {"process_type":"CONTENTIEUX","stage_code_canonical":"caa_filing"}
    if et in {"pourvoi ce","pourvoi_ce"} or has(factual,"CONSEIL D'ÉTAT","CONSEIL D ETAT"):
        return {"process_type":"CONTENTIEUX","stage_code_canonical":"ce"}
    if et in {"jugement ta","jugement_ta"} or has(factual,"JUGEMENT"):
        return {"process_type":"CONTENTIEUX","stage_code_canonical":"ta_judgment"}
    if et in {"memoire contentieux","memoire_contentieux","memoire administration","memoire_administration","memoire contribuable","memoire_contribuable"} or has(factual,"MÉMOIRE","MEMOIRE"):
        stage="caa_memoir" if ("CTX-CAA" in context or _has_code(context,"CAA")) else "ta_memoir"
        return {"process_type":"CONTENTIEUX","stage_code_canonical":stage}
    if has(factual,"AUDIENCE"):
        stage="caa_hearing" if ("CTX-CAA" in context or _has_code(context,"CAA")) else "ta_hearing"
        return {"process_type":"CONTENTIEUX","stage_code_canonical":stage}
    if has(factual,"REQUÊTE INTRODUCTIVE","REQUETE INTRODUCTIVE","SAISINE DU TA","SAISINE TA") or et in {"requete introductive","requete_introductive","saisine ta","saisine_ta","saisine ta office","saisine_ta_office"}:
        return {"process_type":"CONTENTIEUX","stage_code_canonical":"ta_filing"}

    # An audit notice is a distinct act even if the summary mentions an earlier DIC or RPC.
    if et in {"controle fiscal", "controle_fiscal"} and has(
        summary, "AVIS DE VÉRIFICATION", "AVIS DE VERIFICATION", "AVIS DE CONTRÔLE", "AVIS DE CONTROLE",
    ):
        return {"process_type":"CF","stage_code_canonical":"cf_start"}

    explicit_dic = (_has_code(factual,"DIC") or et in {"demande information","demande_information","reponse dic","reponse_dic"}
                    or "DEMANDE D'INFORMATION" in factual or "DEMANDE D’INFORMATION" in factual
                    or "ENVOI ÉLÉMENTS COMPLÉMENTAIRES" in factual or "INFORMATIONS ENVOYÉES" in factual
                    or "INFORMATIONS ENVOYEES" in factual)
    # A typed RPC decision or filing can quote information requests from an earlier round.
    rpc_event = et in {"rejet rpc", "rejet_rpc", "decision reclamation", "decision_reclamation",
                       "rpc deposee", "rpc_deposee", "reclamation"}
    if explicit_dic and not rpc_event:
        if et in {"reponse dic","reponse_dic"} or has(factual,"RÉPONSE DIC","REPONSE DIC","RÉPONSE À DIC","REPONSE A DIC"):
            return {"process_type":"DIC","stage_code_canonical":"dic_response"}
        if has(factual,"PROJET DE REJET","PROPOSITION DE REJET"): return {"process_type":"DIC","stage_code_canonical":"dic_project_rejection"}
        if has(factual,"RÉPONSE AU PROJET","REPONSE AU PROJET"): return {"process_type":"DIC","stage_code_canonical":"dic_project_response"}
        if has(factual,"COMPLÉMENT","COMPLEMENT","INFORMATIONS ENVOYÉES","INFORMATIONS ENVOYEES"): return {"process_type":"DIC","stage_code_canonical":"dic_exchange"}
        return {"process_type":"DIC","stage_code_canonical":"dic_request"}

    if et in {"rejet rpc","rejet_rpc","decision reclamation","decision_reclamation"} or has(factual,"REJET RPC","DÉCISION SUR RÉCLAMATION","DECISION SUR RECLAMATION"):
        return {"process_type":"RPC","stage_code_canonical":"rpc_decision"}
    explicit_rpc = et in {"rpc deposee","rpc_deposee","reclamation"} or _has_code(factual,"RPC") or has(factual,"RÉCLAMATION CONTENTIEUSE","RECLAMATION CONTENTIEUSE","DÉPÔT DE RÉCLAMATION","DEPOT DE RECLAMATION")
    if explicit_rpc:
        return {"process_type":"RPC","stage_code_canonical":"rpc_filed" if (has(factual,"DÉPOS","DEPOS") or et in {"rpc deposee","rpc_deposee","reclamation"}) else "rpc_instruction"}

    # Tax audit: granular 2026 vocabulary.
    if et in {"mise en demeure","mise_en_demeure"} or "MISE EN DEMEURE" in factual:
        return {"process_type":"CF","stage_code_canonical":"cf_collection_notice"}
    if et == "amr" or _has_code(factual,"AMR") or "MISE EN RECOUVREMENT" in factual:
        return {"process_type":"CF","stage_code_canonical":"cf_collection"}
    if et in {"admin response","admin_response"} or _has_code(factual,"ROC") or has(factual,"RÉPONSE AUX OBSERVATIONS","REPONSE AUX OBSERVATIONS"):
        return {"process_type":"CF","stage_code_canonical":"cf_admin_response"}
    if et in {"recours hierarchique 2","recours_hierarchique_2"} or _has_code(factual,"RH2"):
        return {"process_type":"CF","stage_code_canonical":"cf_rh2"}
    if et in {"recours hierarchique 1","recours_hierarchique_1"} or _has_code(factual,"RH1"):
        return {"process_type":"CF","stage_code_canonical":"cf_rh1"}
    if has(factual,"RECOURS HIÉRARCHIQUE","RECOURS HIERARCHIQUE") or re.search(r"(?<![A-Z0-9])RH(?![A-Z0-9])", factual):
        return {"process_type":"CF","stage_code_canonical":"cf_hierarchical"}
    if "INTERLOCUTEUR" in factual: return {"process_type":"CF","stage_code_canonical":"cf_interlocutor"}
    if "COMMISSION" in factual: return {"process_type":"CF","stage_code_canonical":"cf_commission"}
    if "ABANDON" in factual and "RECTIFICATION" in factual: return {"process_type":"CF","stage_code_canonical":"cf_final"}
    if et in {"taxpayer observations","taxpayer_observations"} or _has_code(factual,"OC") or has(factual,"OBSERVATIONS DU CONTRIBUABLE"):
        return {"process_type":"CF","stage_code_canonical":"cf_observations"}
    if et in {"proposition rectification","proposition_rectification"} or "PROPOSITION DE RECTIFICATION" in factual or _has_code(factual,"PR"):
        return {"process_type":"CF","stage_code_canonical":"cf_proposal"}
    if e.get("dic_only_source") and not e.get("documents"):
        return {"process_type":"DIC","stage_code_canonical":"dic_request"}
    if et in {"controle fiscal","controle_fiscal"} or has(factual,"CONTRÔLE FISCAL","CONTROLE FISCAL","VÉRIFICATION DE COMPTABILITÉ","VERIFICATION DE COMPTABILITE","AVIS DE VÉRIFICATION","AVIS DE VERIFICATION"):
        return {"process_type":"CF","stage_code_canonical":"cf_request" if has(factual,"DEMANDE","PROROGATION","ENVOI","TRANSMIS","TRANSMISE","ÉCHANGE","ECHANGE","RÉUNION","REUNION") else "cf_start"}

    if et in {"remboursement","execution","degrevement"} or has(factual,"REMBOURS","DÉGRÈV","DEGREV","ADMISSION"):
        return {"process_type":"OUTCOME","stage_code_canonical":"execution"}

    sproc=str(e.get("source_procedure_type") or "").strip().lower(); sstage=str(e.get("source_stage_code") or e.get("stage_code") or "").strip().lower()
    mapped=STRUCTURED_STAGE_MAP.get((sproc,sstage))
    if mapped: return {"process_type":mapped[0],"stage_code_canonical":mapped[1]}
    if sproc=="rescrit": return {"process_type":"RESCRIT","stage_code_canonical":"rescrit_instruction"}
    if sproc=="reclamation_contentieuse": return {"process_type":"RPC","stage_code_canonical":"rpc_instruction"}
    if sproc=="dic": return {"process_type":"DIC","stage_code_canonical":"dic_request"}
    if sproc=="controle_fiscal": return {"process_type":"CF","stage_code_canonical":"cf_start"}
    if sproc=="contentieux": return {"process_type":"CONTENTIEUX","stage_code_canonical":"ta_registration"}

    if _has_code(context,"RPC") and not _has_code(context,"DIC"): return {"process_type":"RPC","stage_code_canonical":"rpc_instruction"}
    if _has_code(context,"DIC") or "RPC-DIC" in context: return {"process_type":"DIC","stage_code_canonical":"dic_request"}
    if "CONTRÔLE FISCAL" in context or "CONTROLE FISCAL" in context: return {"process_type":"CF","stage_code_canonical":"cf_start"}
    if "CTX-CAA" in context: return {"process_type":"CONTENTIEUX","stage_code_canonical":"caa_filing"}
    if "CTX-TA" in context or "CONTENTIEUX" in context or "TRIBUNAL ADMINISTRATIF" in context: return {"process_type":"CONTENTIEUX","stage_code_canonical":"ta_registration"}
    return {"process_type":"UNCLASSIFIED","stage_code_canonical":"unclassified"}


def bulk_journey_inputs():
    """Prélit le corpus une fois par audit qualité (pas de requête par famille)."""
    scope = scope_registry()
    grouped = defaultdict(lambda: {'recs':[], 'docs':[], 'events':[], 'finance':[], 'corrections':[], '_scope':scope})
    queries = (
      ('recs', "SELECT s.*,cc.corrected_comment comments_override FROM source_records s LEFT JOIN source_comment_corrections cc ON cc.source_record_id=s.id WHERE NOT (s.source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND COALESCE(s.is_current,1)=0) ORDER BY s.family_id,s.source_priority DESC,s.source_name,s.source_row,s.id"),
      ('docs', "SELECT ed.event_id,e.family_id,d.id,d.filename,d.case_id,d.analysis_status,d.extraction_mode,d.page_count,c.document_type,c.doc_date,c.fiscal_years FROM event_documents ed JOIN documents d ON d.id=ed.document_id LEFT JOIN cases c ON c.id=d.case_id JOIN case_events e ON e.id=ed.event_id ORDER BY e.family_id,d.id"),
      ('events', "SELECT e.* FROM case_events e LEFT JOIN source_records sr ON sr.id=e.source_record_id WHERE NOT (sr.source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND COALESCE(sr.is_current,1)=0) ORDER BY e.family_id,CASE WHEN COALESCE(e.event_date,'')='' THEN 1 ELSE 0 END,e.event_date,e.id"),
      ('finance', "SELECT id,family_id,fiscal_year,procedure_type,current_stage,issue_outcome,financial_status,source_record_id FROM case_year_financials ORDER BY family_id,fiscal_year,id"),
      ('corrections', "SELECT entity_id family_id,payload_json FROM audit_log WHERE event_type='event_updated' AND entity_type='family'"),
    )
    with db() as con:
        for key,sql in queries:
            for rec in con.execute(sql):
                d = dict(rec)
                if d['family_id'] in scope['excluded_family_ids']:
                    continue
                if key == 'recs' and not is_ipbox_record(d):
                    continue
                if d.get('source_record_id') in scope['excluded_record_ids']:
                    continue
                grouped[d['family_id']][key].append(d)
    return grouped


def reconcile_dic_sources(records):
    """Resolve a bare operational CF label against qualified DIC evidence for the same years."""
    documented = defaultdict(set)
    for record in records:
        if (record.get('source_name') == 'RECENSEMENT_CF_DIC' and record.get('procedure_type') == 'dic'
                and record.get('is_current') != 0 and is_ipbox_record(record)):
            documented[record['family_id']].update(year_tokens(record.get('fiscal_years')))
    for record in records:
        years = set(year_tokens(record.get('fiscal_years')))
        if (record.get('source_name') == 'LEYTON_TRACKER' and record.get('procedure_type') == 'controle_fiscal'
                and record.get('stage_code') == 'controle_en_cours' and not str(record.get('comments') or '').strip()
                and not record.get('problematic') and years and years <= documented[record['family_id']]):
            yield {**record, 'procedure_type':'dic', 'stage_code':'dic_en_cours'}
        else:
            yield record


def _enrich_raw_events(fid: str, prefetched=None, scope=None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    scope = scope if scope is not None else (prefetched.get('_scope') if prefetched is not None else None)
    scope = scope if scope is not None else scope_registry()
    if fid in scope['excluded_family_ids']:
        return [], []
    recs = [dict(r) for r in (prefetched["recs"] if prefetched is not None else rows("SELECT s.*,cc.corrected_comment comments_override FROM source_records s LEFT JOIN source_comment_corrections cc ON cc.source_record_id=s.id WHERE s.family_id=? AND NOT (s.source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND COALESCE(s.is_current,1)=0) ORDER BY s.source_priority DESC,s.source_name,s.source_row,s.id", (fid,)))]
    recs = list(reconcile_dic_sources([r for r in recs if is_ipbox_record(r)]))
    src_by = {int(r["id"]): r for r in recs if r.get("id") is not None}
    docs_by_event = defaultdict(list)
    for d in (prefetched["docs"] if prefetched is not None else rows("""SELECT ed.event_id,d.id,d.filename,d.case_id,d.analysis_status,d.extraction_mode,d.page_count,c.document_type,c.doc_date,c.fiscal_years
                    FROM event_documents ed JOIN documents d ON d.id=ed.document_id LEFT JOIN cases c ON c.id=d.case_id
                    JOIN case_events e ON e.id=ed.event_id WHERE e.family_id=? ORDER BY d.id""", (fid,))):
        docs_by_event[int(d["event_id"])].append(dict(d))
    events = [dict(e) for e in (prefetched["events"] if prefetched is not None else rows("""SELECT e.* FROM case_events e LEFT JOIN source_records sr ON sr.id=e.source_record_id WHERE e.family_id=? AND NOT (sr.source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND COALESCE(sr.is_current,1)=0) ORDER BY CASE WHEN COALESCE(e.event_date,'')='' THEN 1 ELSE 0 END,e.event_date,e.id""", (fid,)))]
    events = [e for e in events if e.get('source_record_id') not in scope['excluded_record_ids']]
    for event in events:
        try:
            participants = json.loads(event.get('participants_json') or '{}')
        except (TypeError, ValueError):
            participants = {}
        if isinstance(participants, dict):
            if participants.get('entities'):
                canonical=[]
                for entry in participants['entities']:
                    if isinstance(entry,dict) and entry.get('name'):
                        unit=form_entity(entry.get('kind') or 'service',entry['name'])
                        parts=administration_parts(unit['kind'],unit['name'])
                        if parts['units']:unit['authority']=parts
                        if unit not in canonical:canonical.append(unit)
                participants['entities']=canonical
            event['participants'] = participants
    corrections = (prefetched.get('corrections',[]) if prefetched is not None else
                   rows("SELECT payload_json FROM audit_log WHERE event_type='event_updated' AND entity_type='family' AND entity_id=?",(fid,)))
    corrected_ids=set()
    for correction in corrections:
        try:
            corrected_ids.add(int(json.loads(correction.get('payload_json') or '{}').get('event_id')))
        except (ValueError, TypeError, AttributeError):
            continue
    for e in events:
        # A correction augments provenance; the original tracker/document tier is retained.
        e['human_corrected']=e.get('source_tier')=='human_edit' or e.get('id') in corrected_ids
        src = src_by.get(int(e.get("source_record_id") or 0)) if e.get("source_record_id") else None
        if src:
            e["fiscal_years"] = e.get("fiscal_years") or src.get("fiscal_years") or ""
            e["source_problematic"] = src.get("problematic") or ""
            e["source_status"] = src.get("status") or ""
            e["source_administration"] = src.get("administration") or ""
            e["source_procedure_type"] = src.get("procedure_type") or ""
            e["source_stage_code"] = src.get("stage_code") or ""
            e["source_issue_outcome"] = src.get("issue_outcome") or ""
            e["source_claim_date"] = src.get("claim_date") or ""
            e["source_dic_date"] = src.get("dic_date") or ""
            e["source_refund_date"] = src.get("refund_date") or ""
        if src and not e.get('case_id') and not e['human_corrected']:
            e['dic_only_source'] = {kind for kind,_ in _structured_source_processes(src)} == {'DIC'}
        e["documents"] = docs_by_event.get(int(e.get("id") or 0), [])
    return events, recs


def _valid_iso_date(v: Any) -> str:
    """Return a trustworthy ISO date, otherwise an empty string.

    Tracker typos such as ``0204-05-15`` must never become the first/last event of a
    process simply because they sort lexicographically. The raw value remains available
    for audit and is surfaced by the data-quality diagnostics.
    """
    raw = str(v or "").strip()[:10]
    if not re.fullmatch(r"(?:19|20|21)\d{2}-\d{2}-\d{2}", raw):
        return ""
    try:
        d = datetime.fromisoformat(raw)
        return raw if 1990 <= d.year <= 2100 else ""
    except Exception:
        return ""


def _date_ord(v: str) -> int:
    valid = _valid_iso_date(v)
    return datetime.fromisoformat(valid).toordinal() if valid else 0


def _event_sort_key(e: Dict[str, Any]) -> Tuple[int, int, int]:
    d = _date_ord(e.get("event_date") or "")
    # Dated events first, then undated structured anchors.
    return (0 if d else 1, d if d else 9_999_999, int(e.get("id") or 0))


def _yearset(e: Dict[str, Any]) -> set[str]:
    ys = set(year_tokens(e.get("fiscal_years")))
    if not ys:
        # Only explicit "exercice YYYY" mentions are treated as fiscal years here;
        # the event date itself must not create a fake fiscal year.
        text = " ".join(str(e.get(k) or "") for k in ("summary", "source_status", "source_problematic"))
        ys.update(re.findall(r"(?:EXERCICE|EXO|IS)\s*(20\d{2})", _up(text)))
    return ys


def _compatible_years(a: set[str], b: set[str]) -> bool:
    return not a or not b or bool(a & b)


def _event_admin_keys(e: Dict[str, Any]) -> set[str]:
    """Administrative fingerprints used only to detect a multi-year procedural campaign."""
    vals = [e.get("source_administration"), e.get("actor")]
    return {key_text(v) for v in vals if key_text(v)}


def _same_multi_year_campaign(e: Dict[str, Any], cluster: List[Dict[str, Any]], ptype: str) -> bool:
    """Allow distinct fiscal years to share one *procedural* instance when evidence converges.

    Fiscal years remain autonomous for finance/outcome (BR05).  This helper only answers a
    different question: do two annual facts belong to the same administrative campaign?
    The rule is intentionally conservative and never applies to judicial contentieux, where
    the source usually already carries the joined fiscal-year perimeter explicitly.
    """
    if not cluster or ptype not in {"CF", "DIC", "RPC", "RESCRIT"}:
        return False
    ey = _yearset(e)
    cy = set().union(*(_yearset(x) for x in cluster)) if cluster else set()
    if not ey or not cy or ey & cy:
        return False

    code = e.get("stage_code_canonical")
    # Cross-year stitching requires the same procedural stage.  In practice this captures
    # annual tracker rows for the same audit/DIC/RPC without swallowing later independent rounds.
    peers = [x for x in cluster if x.get("stage_code_canonical") == code]
    if not peers:
        return False

    ed = _date_ord(e.get("event_date") or "")
    dated = [(x, _date_ord(x.get("event_date") or "")) for x in peers]
    dated = [(x, d) for x, d in dated if d and ed]
    # No date = no automatic cross-year fusion.  Ambiguity must remain visible.
    if not dated:
        return False
    nearest, nearest_d = min(dated, key=lambda xd: abs(ed - xd[1]))
    gap = abs(ed - nearest_d)
    max_gap = 120 if ptype == "CF" else 75
    if gap > max_gap:
        return False

    a = _event_admin_keys(e)
    b = _event_admin_keys(nearest)
    # A shared SIE/service/actor is the strongest operational signal.  When neither side
    # carries an actor, require a very tight date window and identical source status/phase.
    if a and b and a & b:
        return True
    if not a and not b and gap <= 30:
        sig_e = key_text(e.get("source_status") or e.get("phase"))
        sig_b = key_text(nearest.get("source_status") or nearest.get("phase"))
        return bool(sig_e and sig_e == sig_b)
    return False


def _split_process_instances(events: List[Dict[str, Any]], ptype: str) -> List[List[Dict[str, Any]]]:
    """Split same-type events into process instances while preserving repeated rounds.

    A process may cover several fiscal years.  Distinct annual rows are therefore stitched
    when they describe the same stage, occur in a tight window and share the same
    administration/actor.  The annual financial state remains separate downstream.
    """
    if not events:
        return []
    events = sorted(events, key=_event_sort_key)
    start_codes = PROCESS_DEFS[ptype]["start"]
    terminal_codes = PROCESS_DEFS[ptype]["terminal"]
    clusters: List[List[Dict[str, Any]]] = []
    for e in events:
        ey = _yearset(e)
        chosen: Optional[List[Dict[str, Any]]] = None
        # Prefer the latest compatible process.
        for cl in reversed(clusters):
            cy = set().union(*(_yearset(x) for x in cl)) if cl else set()
            if not _compatible_years(ey, cy) and not _same_multi_year_campaign(e, cl, ptype):
                continue
            last = cl[-1]
            last_stage = last.get("stage_code_canonical")
            gap = abs(_date_ord(e.get("event_date") or "") - _date_ord(last.get("event_date") or "")) if e.get("event_date") and last.get("event_date") else 0
            # A fresh start after a terminal stage is a new homogeneous process instance.
            if e.get("stage_code_canonical") in start_codes and last_stage in terminal_codes and gap > 30:
                continue
            chosen = cl
            break
        if chosen is None:
            chosen = []
            clusters.append(chosen)
        chosen.append(e)
    return clusters


def _stage_summary(ptype: str, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by = defaultdict(list)
    for e in events:
        by[e.get("stage_code_canonical") or "unclassified"].append(e)
    out = []
    for code, label, repeatable in PROCESS_DEFS[ptype]["stages"]:
        vals = by.get(code, [])
        if not vals:
            continue
        out.append({
            "code": code,
            "label": label,
            "repeatable": repeatable,
            "count": len(vals),
            "dates": [x.get("event_date") for x in vals if x.get("event_date")],
            "documented": any(x.get("documents") for x in vals),
            "events": vals,
        })
    # Any genuinely unclassified events stay visible but do not contaminate the stage model.
    if by.get("unclassified"):
        out.append({"code": "unclassified", "label": "Étape à qualifier", "repeatable": True, "count": len(by["unclassified"]), "dates": [], "documented": False, "events": by["unclassified"]})
    return out


def _current_and_next(ptype: str, events: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    if not events:
        return {}, None
    indexed = STAGE_INDEX[ptype]
    ranked = [e for e in events if e.get("stage_code_canonical") in indexed]
    if not ranked:
        return {}, None
    # Date is primary; index breaks same-date ties in procedural order.
    cur_e = max(ranked, key=lambda e: (_date_ord(e.get("event_date") or ""), indexed.get(e.get("stage_code_canonical"), -1), int(e.get("id") or 0)))
    cur_code = cur_e.get("stage_code_canonical")
    cur = {"code": cur_code, "label": STAGE_LABELS.get(cur_code, cur_code), "date": _valid_iso_date(cur_e.get("event_date"))}
    idx = indexed.get(cur_code, -1)
    nxt = None
    if idx >= 0 and idx + 1 < len(PROCESS_DEFS[ptype]["stages"]):
        code, label, _ = PROCESS_DEFS[ptype]["stages"][idx + 1]
        nxt = {"code": code, "label": label}
    return cur, nxt


def _process_instance(ptype: str, seq: List[Dict[str, Any]], number: int) -> Dict[str, Any]:
    years = sorted(set().union(*(_yearset(e) for e in seq))) if seq else []
    current, nxt = _current_and_next(ptype, seq)
    dates = [_valid_iso_date(e.get("event_date")) for e in seq if _valid_iso_date(e.get("event_date"))]
    docs = {d.get("id") for e in seq for d in (e.get("documents") or []) if d.get("id") is not None}
    inspectors = sorted({str(e.get("actor") or "").strip() for e in seq if e.get("actor")})
    administrations = sorted({a["name"] for e in seq for a in e.get("administration_entities", [])})
    context_blob = " ".join(_up(e.get("phase")) + " " + _up(e.get("source_status")) for e in seq)
    origin_hint = "CF" if ("CONTRÔLE FISCAL" in context_blob or "CONTROLE FISCAL" in context_blob) else ("DIC" if _has_code(context_blob, "DIC") else "")
    base_label=PROCESS_DEFS[ptype]["label"]; short_label=PROCESS_DEFS[ptype]["short"]
    if ptype=="CONTENTIEUX":
        codes={e.get("stage_code_canonical") for e in seq}
        if any(str(c or "").startswith("caa_") for c in codes): base_label="Contentieux · Cour administrative d'appel";short_label="CAA"
        elif any(str(c or "").startswith("ce") for c in codes): base_label="Contentieux · Conseil d'État";short_label="CE"
        else: base_label="Contentieux · Tribunal administratif";short_label="TA"
    return {
        "id": f"{ptype.lower()}-{number}",
        "type": ptype,
        "label": base_label + (f" #{number}" if number > 1 else ""),
        "short_label": short_label + (f" #{number}" if number > 1 else ""),
        "years": years,
        "date_start": min(dates) if dates else "",
        "date_end": max(dates) if dates else "",
        "current": current,
        "next": nxt,
        "future_stages": future_stages(ptype, current.get("code") or ""),
        "stage_groups": _stage_summary(ptype, seq),
        "events": seq,
        "event_count": len(seq),
        "document_count": len(docs),
        "inspectors": inspectors,
        "administrations": administrations,
        "origin_process_id": "",
        "origin_label": "",
        "origin_type_hint": origin_hint,
    }


def _attach_outcomes(instances: List[Dict[str, Any]], outcomes: List[Dict[str, Any]]) -> list:
    pending = []
    for event in outcomes:
        fiscal = _yearset(event)
        date = _valid_iso_date(event.get('event_date'))
        docs = {d['id'] for d in event.get('documents') or []}
        candidates, linked = [], []
        for process in instances:
            if process['type'] not in {'DIC','CF','RPC','CONTENTIEUX'}:
                continue
            years = set(process.get('years') or [])
            if fiscal and years and not fiscal & years:
                continue
            start = _valid_iso_date(process.get('date_start'))
            if date and start and start > date:
                continue
            if any((event.get('source_record_id') and e.get('source_record_id') == event['source_record_id'])
                   or any(d['id'] in docs for d in e.get('documents') or [])
                   for e in process.get('events') or []):
                linked.append(process)
            elif fiscal & years and date and start:
                candidates.append(process)
        choices = linked or candidates
        if len(choices) == 1:
            choices[0].setdefault('outcomes', []).append(event)
        else:
            pending.append(event)
    return pending


def _attach_rpc_origins(instances: List[Dict[str, Any]]) -> None:
    """Only a documented prior tax audit can originate a subsequent RPC.

    A DIC is not an autonomous adverse act giving rise to a claim.  In
    particular, chronological proximity NEVER creates DIC -> RPC.
    """
    audits=[p for p in instances if p['type']=='CF']
    for rpc in [p for p in instances if p['type']=='RPC']:
        years=set(rpc.get('years') or [])
        # Do not infer a control origin merely because the two appear in Excel.
        explicit=any((any(re.search(r'\bCONTR[ÔO]LE FISCAL\b', _up(e.get(k)))
                          for k in ('phase','source_status')) or
                      _up(e.get('source_procedure_type'))=='CONTROLE_FISCAL')
                     for e in rpc.get('events') or [])
        if not explicit:continue
        date=_date_ord(rpc.get('date_start') or '')
        candidates=[]
        for cf in audits:
            if years and cf.get('years') and not (years&set(cf['years'])):continue
            start=_date_ord(cf.get('date_start') or '')
            if date and start and start>date:continue
            candidates.append((abs(date-start) if date and start else 10000,cf))
        if candidates:
            cf=min(candidates,key=lambda item:item[0])[1]
            rpc['origin_process_id']=cf['id']
            rpc['origin_label']=cf['label']
            rpc['origin_evidence']='mention explicite de contrôle dans la source de la réclamation'
            cf.setdefault('rpc_ids',[]).append(rpc['id'])


def _attach_dic_origins(instances: List[Dict[str, Any]]) -> None:
    """A DIC is a request *inside* the claim/audit instruction, not a parent.

    Requires a recognizable contextual association, and consistent known dates.
    Otherwise both processes stay separate and the relation is to be reviewed.
    """
    claims=[p for p in instances if p['type']=='RPC']
    audits=[p for p in instances if p['type']=='CF']
    for dic in [p for p in instances if p['type']=='DIC']:
        fields = [_up(e.get(k)) for e in dic.get('events') or []
                  for k in ('source_status','phase','source_procedure_type','summary')]
        rpc_pattern = r'\bRPC\s*[-/]\s*DIC\b|\bDIC\s*[-/]\s*RPC\b|\bR[ÉE]CLAMATION[^.]{0,90}\bDIC\b|\bDIC[^.]{0,90}\bR[ÉE]CLAMATION\b'
        cf_pattern = r'\bCONTR[OÔ]LE FISCAL\b[^.]{0,90}\bDIC\b|\bDIC\b[^.]{0,90}\bCONTR[OÔ]LE FISCAL\b'
        explicit_rpc = any(re.search(rpc_pattern, field) for field in fields)
        explicit_cf = any(re.search(cf_pattern, field) for field in fields)
        if explicit_rpc and explicit_cf:
            dic['relationship_review']='RPC et contrôle fiscal mentionnés, vérifier la pièce portant la demande'
            continue
        if not (explicit_rpc or explicit_cf):
            dic['relationship_review']='Demande à rattacher à une RPC ou à un contrôle, pièce à vérifier'
            continue
        parents=claims if explicit_rpc else audits
        dy=set(dic.get('years') or [])
        dd=_date_ord(dic.get('date_start') or '')
        candidates=[]
        for p in parents:
            py=set(p.get('years') or [])
            if dy and py and not(dy&py):continue
            pd=_date_ord(p.get('date_start') or '')
            if dd and pd and pd>dd:continue  # cannot file RPC after its DIC
            candidates.append((abs(dd-pd) if dd and pd else 3650,p))
        if not candidates:
            dic['relationship_review']='Rattachement suggéré par le suivi mais dates ou exercices incohérents : à vérifier'
            continue
        if len(candidates) > 1:
            dic['relationship_review']='Plusieurs parcours compatibles avec cette demande, vérifier la pièce source'
            continue
        parent=candidates[0][1]
        # A DIC is a child of its procedural origin, never vice versa.
        dic['origin_process_id']=parent['id']
        dic['origin_label']=parent['label']
        dic['origin_evidence']='mention explicite RPC-DIC dans le suivi' if explicit_rpc else 'mention explicite contrôle/DIC'
        parent.setdefault('dic_ids',[]).append(dic['id'])


def _attach_litigation(instances: List[Dict[str, Any]]) -> None:
    bases = [x for x in instances if x["type"] in {"RPC", "CF"}]
    litigation = [x for x in instances if x["type"] == "CONTENTIEUX"]
    for lit in litigation:
        ly = set(lit.get("years") or [])
        ld = _date_ord(lit.get("date_start") or lit.get("date_end") or "")
        candidates = []
        for p in bases:
            py = set(p.get("years") or [])
            if ly and py and not (ly & py):
                continue
            pd = _date_ord(p.get("date_start") or "")
            # RPC is the most direct administrative precursor, then CF, then DIC.
            type_bonus = {"RPC": -30, "CF": -20, "DIC": -10}.get(p["type"], 0)
            # The challenged administrative proceeding cannot begin after
            # its own TA filing. An inconsistent pairing remains two separate
            # processes until the dates/origin have been checked by a human.
            if ld and pd and pd > ld:
                continue
            distance = abs(ld - pd) if ld and pd else 3650
            candidates.append((distance + type_bonus, p))
        if candidates:
            origin = min(candidates, key=lambda x: x[0])[1]
            lit["origin_process_id"] = origin["id"]
            lit["origin_label"] = origin["label"]
            origin.setdefault("contentieux_ids", []).append(lit["id"])


def _build_process_threads(instances: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build parent/continuation chains without flattening the underlying lanes.

    Example: CF -> RPC -> TA is one *thread* in the UI/decision view, while CF, RPC and
    CONTENTIEUX remain distinct process objects for BI, controls and auditability.
    """
    if not instances:
        return []
    idx = {p.get("id"): p for p in instances if p.get("id")}

    def root_id(p: Dict[str, Any]) -> str:
        seen = set()
        cur = p
        while cur.get("origin_process_id") and cur.get("origin_process_id") in idx:
            oid = cur.get("origin_process_id")
            if oid in seen:
                break
            seen.add(oid)
            cur = idx[oid]
        return str(cur.get("id") or p.get("id") or "")

    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in instances:
        grouped[root_id(p)].append(p)

    type_order = {"RESCRIT": 0, "CF": 1, "RPC": 2, "DIC": 3, "CONTENTIEUX": 4}
    short_name = {"RESCRIT": "Rescrit", "DIC": "DIC", "CF": "Contrôle fiscal", "RPC": "RPC", "CONTENTIEUX": "Contentieux"}
    out = []
    for n, (rid, phases) in enumerate(sorted(grouped.items(), key=lambda kv: min((x.get("date_start") or "9999-99-99") for x in kv[1])), 1):
        # Within a VERIFIED continuation chain the causal parent must precede
        # its appeal, even if the tracker recorded a later follow-up date for
        # the origin. Dates remain unchanged in each underlying process.
        phase_ids={x.get("id") for x in phases}
        ordered=[]
        remaining=list(phases)
        while remaining:
            ready=[p for p in remaining if not p.get("origin_process_id") or p.get("origin_process_id") not in phase_ids or p.get("origin_process_id") in {x.get("id") for x in ordered}]
            if not ready: ready=remaining[:1]  # invalid cycle: deterministic fallback, no data loss
            nxt=min(ready,key=lambda p:(type_order.get(p.get("type"),9),p.get("date_start") or "9999-99-99",p.get("id") or ""))
            ordered.append(nxt);remaining.remove(nxt)
        phases=ordered
        years = sorted({str(y) for p in phases for y in (p.get("years") or []) if str(y)})
        dates = [d for p in phases for d in (p.get("date_start"), p.get("date_end")) if _valid_iso_date(d)]
        current_phase = max(phases, key=lambda p: (_date_ord((p.get("current") or {}).get("date") or p.get("date_end") or p.get("date_start") or ""), type_order.get(p.get("type"), 0)))
        phase_labels = []
        for p in phases:
            if p.get("type") == "CONTENTIEUX":
                label = p.get("short_label") or "TA / CAA"
            else:
                label = short_name.get(p.get("type"), p.get("short_label") or p.get("type") or "Processus")
            if label not in phase_labels:
                phase_labels.append(label)
        # An instruction request is not a remedy against a prior decision.
        # Do not visually display RPC -> DIC as a causal appeal chain.
        chain_parts=[]
        for phase in phases:
            typ=phase.get('type')
            if typ=='DIC' and chain_parts and phases[phases.index(phase)].get('origin_process_id'):
                chain_parts[-1]+=' · demande d’informations'
            else:
                chain_parts.append('TA / CAA' if typ=='CONTENTIEUX' else short_name.get(typ,typ))
        chain_label=' → '.join(chain_parts)
        thread_id = f"thread-{n}"
        for pos, p in enumerate(phases, 1):
            p["thread_id"] = thread_id
            p["thread_root_id"] = rid
            p["thread_position"] = pos
            p["is_continuation"] = pos > 1
        docs = {d.get("id") for p in phases for e in (p.get("events") or []) for d in (e.get("documents") or []) if d.get("id") is not None}
        out.append({
            "id": thread_id,
            "root_process_id": rid,
            "process_ids": [p.get("id") for p in phases],
            "process_types": [p.get("type") for p in phases],
            "link_evidence": [p.get("origin_evidence") or "" for p in phases if p.get("origin_process_id")],
            "phase_labels": phase_labels,
            "label": chain_label or "Processus à qualifier",
            "years": years,
            "date_start": min(dates) if dates else "",
            "date_end": max(dates) if dates else "",
            "current_process_id": current_phase.get("id"),
            "current": current_phase.get("current") or {},
            "document_count": len(docs),
            "multi_year": len(years) > 1,
            "is_continuation_chain": len(phases) > 1,
        })
    return out


def _timeline_threads(threads, processes):
    """Group single-lane timelines across distinct fiscal years for display only."""
    by_id = {p['id']: p for p in processes}
    buckets = defaultdict(list)
    for thread in threads:
        if len(thread['process_ids']) != 1 or not thread['years']:
            continue
        process = by_id[thread['process_ids'][0]]
        lane = re.sub(r' #\d+$', '', process['short_label'])
        buckets[(process['type'], lane)].append(thread)

    replacements, hidden = {}, set()
    for (_, lane), members in buckets.items():
        if len(members) < 2:
            continue
        years = [str(y) for member in members for y in member['years']]
        if len(years) != len(set(years)):
            continue
        latest = max(members, key=lambda t: t['current'].get('date') or t['date_end'] or '')
        first = members[0]
        replacements[first['id']] = {
            **first, 'label':lane, 'years':sorted(years), 'multi_year':True,
            'grouped_by_year':True, 'process_ids':[t['process_ids'][0] for t in members],
            'current_process_id':latest['current_process_id'], 'current':latest['current'],
            'date_start':min((t['date_start'] for t in members if t['date_start']), default=''),
            'date_end':max(t['date_end'] for t in members),
            'document_count':len({d['id'] for t in members for e in by_id[t['process_ids'][0]]['events']
                                  for d in e.get('documents') or [] if d.get('id') is not None}),
        }
        hidden.update(t['id'] for t in members[1:])
    return [replacements.get(t['id'],t) for t in threads if t['id'] not in hidden]


def _structured_source_processes(sr: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Translate one current tracker row into one or more non-destructive process anchors."""
    proc=str(sr.get("procedure_type") or "").strip().lower(); stage=str(sr.get("stage_code") or "").strip().lower(); out=[]
    from .xlsx_engine import explicitly_without_dic
    no_dic = explicitly_without_dic(sr.get("comments"))
    mapped=STRUCTURED_STAGE_MAP.get((proc,stage))
    if proc=="controle_fiscal":
        text=_up(" ".join(str(sr.get(k) or "") for k in ("status","comments","problematic","tribunal")))
        comments=_up(str(sr.get("comments") or "")+" "+str(sr.get("problematic") or "")+" "+str(sr.get("tribunal") or "") )
        cf_markers=("ENGAGEMENT DU CONTRÔLE","VÉRIFICATION","VERIFICATION","PROPOSITION DE RECTIFICATION",
                    "OBSERVATIONS DU CONTRIBUABLE","RÉPONSE AUX OBSERVATIONS","REPONSE AUX OBSERVATIONS",
                    "AVIS DE CONTRÔLE","AVIS DE CONTROLE","AVIS DE VÉRIFICATION","AVIS DE VERIFICATION",
                    "CONTRÔLE ENGAGÉ","CONTROLE ENGAGE","DÉBAT ORAL","DEBAT ORAL")
        dic_markers=("DEMANDE D'INFORMATION","DEMANDE D’INFORMATION","DEMANDE DE JUSTIFICATIFS",
                     "RÉPONSE DIC","REPONSE DIC","ENVOI À L'AF","ENVOI A L'AF")
        dic_marker=(stage == "dic_en_cours" or _has_code(text,"DIC") or
                    any(m in text for m in dic_markers))
        cf_marker=stage in {"proposition_rectification","recours_hierarchique","cf_proposal","cf_observations","cf_admin_response",
                            "cf_rh1","cf_rh2","cf_hierarchical","cf_interlocutor","cf_commission",
                            "cf_final","cf_collection","cf_collection_notice"} or any(m in comments for m in cf_markers if m not in {"VÉRIFICATION","VERIFICATION"})
        if dic_marker and not cf_marker and not no_dic:
            out.append(("DIC","dic_request"))
            return out
        if mapped:
            out.append(mapped)
        elif not out:
            out.append(("CF", stage if stage in STAGE_LABELS else "cf_start"))
    elif mapped:
        out.append(mapped)
    elif proc=="rescrit": out.append(("RESCRIT", stage if stage in STAGE_LABELS else "rescrit_instruction"))
    elif proc=="controle_fiscal": out.append(("CF", stage if stage in STAGE_LABELS else "cf_start"))
    elif proc=="dic": out.append(("DIC", stage if stage in STAGE_LABELS else "dic_request"))
    elif proc=="reclamation_contentieuse": out.append(("RPC", stage if stage in STAGE_LABELS else "rpc_instruction"))
    elif proc=="contentieux": out.append(("CONTENTIEUX", stage if stage in STAGE_LABELS else "ta_registration"))
    elif not proc:
        status_blob=_up(" ".join(str(sr.get(k) or "") for k in ("status","comments","problematic","tribunal")))
        if "RESCRIT" in status_blob: out.append(("RESCRIT","rescrit_instruction"))
        elif "CTX-CAA" in status_blob: out.append(("CONTENTIEUX","caa_filing"))
        elif "SAISINE DU TA" in status_blob or "SAISINE TA" in status_blob or "CTX-TA" in status_blob: out.append(("CONTENTIEUX","ta_registration"))
        elif "CONTRÔLE FISCAL" in status_blob or "CONTROLE FISCAL" in status_blob: out.append(("CF","cf_start"))
        elif _has_code(status_blob,"RPC") or "RÉCLAMATION" in status_blob or "RECLAMATION" in status_blob: out.append(("RPC","rpc_instruction"))
        elif _has_code(status_blob,"DIC"): out.append(("DIC","dic_request"))
    if stage=="ta_contentieux" and proc in {"controle_fiscal","reclamation_contentieuse","dic"}:
        base={"controle_fiscal":("CF","cf_final"),"reclamation_contentieuse":("RPC","rpc_decision"),"dic":("DIC","dic_decision")}[proc]
        if base not in out: out.insert(0,base)
        if ("CONTENTIEUX","ta_registration") not in out: out.append(("CONTENTIEUX","ta_registration"))
    return [anchor for anchor in out if not (no_dic and anchor[0] == "DIC")]


def _anchor_date(sr: Dict[str, Any], ptype: str, stage: str) -> str:
    preferred: List[Any] = []
    if ptype == "RPC" and stage == "rpc_filed":
        preferred.append(sr.get("claim_date"))
    if ptype == "DIC" and stage == "dic_request":
        preferred.append(sr.get("dic_date"))
    if stage in {"rpc_decision", "dic_decision", "cf_final", "execution"}:
        preferred.append(sr.get("refund_date"))
    preferred.extend([sr.get("lastdate"), sr.get("deadline")])
    for value in preferred:
        d = _valid_iso_date(value) or _valid_iso_date(parse_date(value))
        if d:
            return d
    # Dates embedded in comments/status are useful only when unambiguous.
    text = " ".join(str(sr.get(k) or "") for k in ("status", "comments", "problematic"))
    return _valid_iso_date(parse_date(text))


def _collapse_structured_anchors(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge tracker anchors that are identical facts repeated once per fiscal year.

    The merge is deliberately strict: same lane, stage, status, comments, problematic,
    administration and date.  Years are then unioned, which turns three duplicated annual
    tracker lines into one multi-year process fact without hiding genuinely different rounds.
    """
    groups: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for a in items:
        key = (
            a.get("process_type"), a.get("stage_code_canonical"),
            key_text(a.get("source_status")), key_text(a.get("source_comments")),
            key_text(a.get("source_problematic")), key_text(a.get("source_administration")),
            a.get("event_date") or "",
        )
        groups[key].append(a)
    out: List[Dict[str, Any]] = []
    for vals in groups.values():
        base = dict(vals[0])
        yrs = sorted({y for x in vals for y in year_tokens(x.get("fiscal_years"))})
        base["fiscal_years"] = ", ".join(yrs)
        base["source_record_ids"] = sorted({int(i) for x in vals for i in (x.get("source_record_ids") or []) if i is not None})
        base["source_group_ids"] = sorted({str(i) for x in vals for i in (x.get("source_group_ids") or []) if i})
        base["source_count"] = sum(int(x.get("source_count") or 1) for x in vals)
        base["anchor_merge_count"] = len(vals)
        out.append(base)
    return sorted(out, key=_event_sort_key)


def _structured_anchors(canonical_sources: List[Dict[str, Any]], canonical_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Create in-memory process facts when structured tracker metadata has no event row.

    Raw rows stay untouched. These anchors fix the previous blind spot where a valid
    procedure/stage existed in ``source_records`` but the journey engine returned no process.
    """
    existing: List[Tuple[str, str, set[str], set[str]]] = []
    for e in canonical_events:
        pt = e.get("process_type") or ""
        st = e.get("stage_code_canonical") or ""
        if pt in PROCESS_DEFS:
            existing.append((pt, st, _yearset(e), set(e.get("source_group_ids") or ([e.get("source_group_id")] if e.get("source_group_id") else []))))
    anchors: List[Dict[str, Any]] = []
    seq = 0
    for sr in canonical_sources:
        years = set(year_tokens(sr.get("fiscal_years")))
        gid = str(sr.get("source_group_id") or "")
        for ptype, stage in _structured_source_processes(sr):
            # Any same-lane fact on the same source group/year is enough to prove that the
            # process already exists; stage-specific events remain visible as normal rounds.
            covered = False
            for ept, est, eyears, egroups in existing:
                same_source = bool(gid and gid in egroups)
                same_year = bool(years and eyears and years & eyears)
                if ept == ptype and (same_source or same_year) and (est == stage or same_source):
                    covered = True
                    break
            if covered:
                continue
            seq += 1
            raw_ids = [int(x) for x in (sr.get("raw_ids") or []) if x is not None]
            sid = raw_ids[0] if raw_ids else int(sr.get("id") or 0)
            aid = -1_000_000 - (sid * 10 + seq)
            date = _anchor_date(sr, ptype, stage)
            label = STAGE_LABELS.get(stage, stage)
            anchor = {
                "id": aid,
                "family_id": sr.get("family_id"),
                "source_record_id": sid or None,
                "source_record_ids": raw_ids,
                "source_group_id": gid,
                "source_group_ids": [gid] if gid else [],
                "event_type": "structured_anchor",
                "phase": sr.get("status") or "",
                "summary": f"{label} · jalon issu du suivi structuré",
                "summary_clean": f"{label} · jalon issu du suivi structuré",
                "event_date": date,
                "fiscal_years": sr.get("fiscal_years") or "",
                "actor": "",
                "confidence": 0.72,
                "source_tier": "tracker_structured",
                "source_problematic": sr.get("problematic") or "",
                "source_status": sr.get("status") or "",
                "source_comments": (sr.get("comments_override") if sr.get("comments_override") is not None else sr.get("comments")) or "",
                "source_administration": sr.get("administration") or "",
                "source_procedure_type": sr.get("procedure_type") or "",
                "source_stage_code": sr.get("stage_code") or "",
                "source_issue_outcome": sr.get("issue_outcome") or "",
                "process_type": ptype,
                "stage_code_canonical": stage,
                "synthetic_anchor": True,
                "documents": [],
                "duplicate_count": 0,
                "source_count": len(raw_ids) or 1,
                "raw_event_ids": [],
            }
            anchors.append(anchor)
            existing.append((ptype, stage, years, {gid} if gid else set()))
    return _collapse_structured_anchors(anchors)


def _financial_process_anchors(fid: str, processes: List[Dict[str, Any]], prefetched=None, scope=None, dic_sources=()) -> List[Dict[str, Any]]:
    """Bridge financial year lines to a process lane when the operational tracker is sparse.

    This does not invent money or overwrite procedure history. It only exposes an explicit
    ``procedure_type/current_stage`` already stored on the financial year line as a low-priority
    reconciliation anchor, so figures cannot float without a visible procedural reference.
    """
    existing = [(p.get("type"), set(p.get("years") or [])) for p in processes]
    scope = scope if scope is not None else (prefetched.get('_scope') if prefetched is not None else None)
    scope = scope if scope is not None else scope_registry()
    if fid in scope['excluded_family_ids']:
        return []
    out: List[Dict[str, Any]] = []
    proc_map = {"rescrit":"RESCRIT", "dic": "DIC", "reclamation_contentieuse": "RPC", "controle_fiscal": "CF", "contentieux": "CONTENTIEUX"}
    for fr in (prefetched["finance"] if prefetched is not None else rows("SELECT id,fiscal_year,procedure_type,current_stage,issue_outcome,financial_status,source_record_id FROM case_year_financials WHERE family_id=? ORDER BY fiscal_year,id", (fid,))):
        if fr.get('source_record_id') in scope['excluded_record_ids']:
            continue
        ptype = proc_map.get(str(fr.get("procedure_type") or "").strip().lower())
        if ptype=="CF" and fr.get("source_record_id") in dic_sources:
            ptype="DIC"
        year = str(fr.get("fiscal_year") or "").strip()
        if not ptype or not year or any(t == ptype and year in ys for t, ys in existing):
            continue
        stage_raw = str(fr.get("current_stage") or "").strip().lower()
        if ptype == "RPC":
            stage = "rpc_decision" if any(k in stage_raw for k in ("rejet", "decision", "décision", "clos")) else ("rpc_filed" if "depos" in stage_raw or "dépos" in stage_raw else "rpc_instruction")
        elif ptype == "DIC":
            stage = "dic_decision" if any(k in stage_raw for k in ("rejet", "decision", "décision", "clos")) else "dic_request"
        elif ptype == "CF":
            stage = "cf_proposal" if "proposition" in stage_raw else ("cf_final" if any(k in stage_raw for k in ("final", "clos", "rejet")) else "cf_start")
        else:
            stage = "ta_judgment" if "jugement" in stage_raw else "ta_registration"
        rid = int(fr.get("id") or 0)
        out.append({
            "id": -2_000_000-rid,
            "family_id": fid,
            "source_record_id": None,
            "source_record_ids": [],
            "source_group_ids": [],
            "event_type": "financial_process_link",
            "phase": fr.get("financial_status") or "",
            "summary": f"{STAGE_LABELS.get(stage, stage)} · liaison issue du suivi financier {year}",
            "event_date": "",
            "fiscal_years": year,
            "actor": "",
            "confidence": 0.55,
            "source_tier": "financial_reconciliation",
            "source_problematic": "",
            "source_status": fr.get("financial_status") or "",
            "source_administration": "",
            "source_procedure_type": fr.get("procedure_type") or "",
            "source_stage_code": fr.get("current_stage") or "",
            "source_issue_outcome": fr.get("issue_outcome") or "",
            "process_type": ptype,
            "stage_code_canonical": stage,
            "synthetic_anchor": True,
            "financial_anchor": True,
            "documents": [],
            "duplicate_count": 0,
            "source_count": 1,
            "raw_event_ids": [],
        })
        existing.append((ptype, {year}))
    return out


def bulk_family_process_types(fids: Optional[Iterable[str]] = None, *, years_by_family=None, appeal_years=None) -> Dict[str, List[str]]:
    """Fast portfolio-level process classification using the same V9.0 rules as journeys.

    Full journey construction needs dates, documents and process instances. Lists/filters only
    need the lanes that exist. Loading all source/event/finance facts in three queries avoids the
    former situation where the portfolio used a separate heuristic engine.
    """
    wanted = set(fids or []) if fids is not None else None
    scope = scope_registry()
    out: Dict[str, set[str]] = defaultdict(set)
    entered_lanes = defaultdict(set)
    source_types = {}
    process_years = defaultdict(lambda: defaultdict(set))
    for sr in reconcile_dic_sources(rows("SELECT * FROM source_records WHERE family_id IS NOT NULL AND NOT (source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND COALESCE(is_current,1)=0)")):
        fid = sr.get("family_id")
        if not is_ipbox_record(sr) or fid in scope['excluded_family_ids']:
            continue
        if wanted is not None and fid not in wanted:
            continue
        for ptype, _stage in _structured_source_processes(sr):
            if ptype in PROCESS_DEFS:
                if appeal_years is not None and _stage in ("cf_rh1","cf_rh2"):
                    appeal_years.setdefault(fid,{}).setdefault(_stage[-3:].upper(),set()).update(year_tokens(sr.get('fiscal_years')))
                out[fid].add(ptype)
                source_types.setdefault(sr["id"], set()).add(ptype)
                process_years[fid][ptype].update(year_tokens(sr.get("fiscal_years")))
    for e in rows("""SELECT e.*,s.fiscal_years sfy,s.problematic source_problematic,s.status source_status,
                              s.administration source_administration,s.procedure_type source_procedure_type,
                              s.stage_code source_stage_code,s.issue_outcome source_issue_outcome
                       FROM case_events e LEFT JOIN source_records s ON s.id=e.source_record_id
                       WHERE e.family_id IS NOT NULL AND NOT (s.source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND COALESCE(s.is_current,1)=0)"""):
        fid = e.get("family_id")
        if fid in scope['excluded_family_ids'] or e.get('source_record_id') in scope['excluded_record_ids']:
            continue
        if wanted is not None and fid not in wanted:
            continue
        e["fiscal_years"] = e.get("fiscal_years") or e.get("sfy") or ""
        e["dic_only_source"] = not e.get("case_id") and e.get("source_tier")!="human_edit" and source_types.get(e.get("source_record_id"))=={"DIC"}
        meta = classify_event(e)
        ptype = meta.get("process_type")
        if e.get("source_tier")=="human_edit" and ptype in PROCESS_DEFS:
            entered_lanes[fid].add(ptype)
        if ptype in PROCESS_DEFS:
            if appeal_years is not None and meta.get("stage_code_canonical") in ("cf_rh1","cf_rh2"):
                appeal_years.setdefault(fid,{}).setdefault(meta.get("stage_code_canonical")[-3:].upper(),set()).update(year_tokens(e.get('fiscal_years')))
            out[fid].add(ptype)
            source_id = e.get("source_record_id")
            if not source_id or ptype in source_types.get(source_id, ()):
                process_years[fid][ptype].update(year_tokens(e.get("fiscal_years")))
    fmap = {"rescrit":"RESCRIT", "dic": "DIC", "reclamation_contentieuse": "RPC", "controle_fiscal": "CF", "contentieux": "CONTENTIEUX"}
    for fr in rows("SELECT family_id,procedure_type,source_record_id,fiscal_year,characteristics FROM case_year_financials WHERE family_id IS NOT NULL"):
        fid = fr.get("family_id")
        if fid in scope['excluded_family_ids'] or fr.get('source_record_id') in scope['excluded_record_ids']:
            continue
        if wanted is not None and fid not in wanted:
            continue
        ptype = fmap.get(str(fr.get("procedure_type") or "").strip().lower())
        if ptype=="CF" and source_types.get(fr.get("source_record_id"))=={"DIC"}:
            ptype="DIC"
        if ptype:
            out[fid].add(ptype)
            source_id = fr.get("source_record_id")
            if ("multi_year_unallocated" not in str(fr.get("characteristics") or "")
                    and (not source_id or ptype in source_types.get(source_id, ()))):
                process_years[fid][ptype].update(year_tokens(fr.get("fiscal_year")))
    ids = wanted if wanted is not None else {r["id"] for r in rows("SELECT id FROM case_families")}
    ids -= scope['excluded_family_ids']
    manual_map = {r["id"]: str(r.get("manual_procedure") or "").strip().lower()
                  for r in rows("SELECT id,manual_procedure FROM case_families")}
    fmap_manual = {"rescrit":"RESCRIT", "dic":"DIC", "reclamation_contentieuse":"RPC",
                   "controle_fiscal":"CF", "contentieux":"CONTENTIEUX"}
    for fid in ids:
        manual = fmap_manual.get(manual_map.get(fid, ""), "")
        if manual:
            out[fid] = {manual} | entered_lanes[fid]
    if rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sg_steps'"):
        for step in rows("SELECT family_id,fiscal_year,procedure_type FROM sg_steps WHERE device='IP BOX'"):
            fid, kind = step["family_id"], step["procedure_type"]
            if fid in ids and kind in {"CF", "DIC", "RPC"}:
                out[fid].add(kind)
                process_years[fid][kind].update(year_tokens(step["fiscal_year"]))
    order = {"RESCRIT":0, "CF": 1, "RPC": 2, "DIC": 3, "CONTENTIEUX": 4}
    if years_by_family is not None:
        years_by_family.update({
            fid: {kind: sorted(process_years[fid][kind]) for kind in sorted(out[fid])}
            for fid in ids
        })
    return {fid: sorted(out.get(fid, set()), key=lambda x: order.get(x, 9)) for fid in ids}


def build_family_journeys(fid: str, prefetched=None, *, origins_only=False) -> Dict[str, Any]:
    scope = prefetched.get('_scope') if prefetched is not None else None
    scope = scope if scope is not None else scope_registry(rows('SELECT * FROM source_records WHERE family_id=?',(fid,)))
    raw_events, raw_recs = _enrich_raw_events(fid,prefetched,scope)
    canonical_sources = canonical_source_records(raw_recs)
    raw_to_group = {}
    for i, sr in enumerate(canonical_sources, 1):
        gid = f"src-{i}"
        sr["source_group_id"] = gid
        for rid in sr.get("raw_ids") or []:
            raw_to_group[int(rid)] = gid
    for e in raw_events:
        sid = int(e.get("source_record_id") or 0)
        if sid and sid in raw_to_group:
            e["source_group_id"] = raw_to_group[sid]
    # Canonicalise only physical events first. Structured anchors are then added in-memory
    # so they do not distort the raw→canonical duplicate metric.
    physical_canonical_events = canonicalize_events(raw_events, classifier=classify_event)
    corrected_ids={e['id'] for e in raw_events if e.get('human_corrected')}
    assignments = {e["id"]: e["participants"] for e in raw_events if e.get("participants")}
    for event in physical_canonical_events:
        event["participant_assignments"] = [{"event_id": i, "participants": assignments[i]}
            for i in event.get("raw_event_ids") or [event.get("id")] if i in assignments]
        event['human_corrected']=bool(corrected_ids.intersection(event.get('raw_event_ids') or [event.get('id')]))
    anchors = _structured_anchors(canonical_sources, physical_canonical_events)
    canonical_events = sorted(physical_canonical_events + anchors, key=_event_sort_key)

    by_type = defaultdict(list)
    outcomes = []
    unclassified = []
    for e in canonical_events:
        authorities = {}
        for raw in e.get('source_administration_variants') or [e.get('source_administration')]:
            if not raw:
                continue
            parts = administration_parts('service', raw)
            key = (parts['kind'], key_text(parts['name']))
            entry = authorities.setdefault(key, {**parts,'units':[]})
            entry['units'].extend(u for u in parts['units'] if u not in entry['units'])
        if authorities:
            e['administration_entities'] = list(authorities.values())
            e['administration_display'] = ' / '.join(' · '.join([x['name'], *x['units']]) for x in authorities.values())
            if len(authorities) == 1:
                e['administration_kind'] = next(iter(authorities.values()))['kind']
        p = e.get("process_type")
        if p == "OUTCOME":
            outcomes.append(e)
        elif p in PROCESS_DEFS:
            by_type[p].append(e)
        else:
            unclassified.append(e)

    instances: List[Dict[str, Any]] = []
    for ptype in ("RESCRIT", "DIC", "RPC", "CF", "CONTENTIEUX"):
        clusters = _split_process_instances(by_type.get(ptype, []), ptype)
        for i, seq in enumerate(clusters, 1):
            instances.append(_process_instance(ptype, seq, i))

    # A financial year can carry an explicit procedure even when its operational tracker
    # row is absent/older. Add a low-priority lane anchor only for the missing year/type.
    financial_anchors = _financial_process_anchors(fid, instances, prefetched,scope, {r.get("id") for r in raw_recs if {kind for kind,_ in _structured_source_processes(r)}=={"DIC"}})
    if financial_anchors:
        for ptype in ("RESCRIT", "DIC", "RPC", "CF", "CONTENTIEUX"):
            seqs = _split_process_instances([x for x in financial_anchors if x.get("process_type") == ptype], ptype)
            start_no = 1 + max([int(str(x.get("id") or "").split("-")[-1]) for x in instances if x.get("type") == ptype and str(x.get("id") or "").split("-")[-1].isdigit()] or [0])
            for offset, seq in enumerate(seqs):
                instances.append(_process_instance(ptype, seq, start_no + offset))
        canonical_events = sorted(canonical_events + financial_anchors, key=_event_sort_key)
    unassigned_outcomes = _attach_outcomes(instances, outcomes)
    _attach_rpc_origins(instances)
    _attach_dic_origins(instances)
    _attach_litigation(instances)
    # Process sort: start date first, otherwise business order.
    porder = {"RESCRIT":0, "CF": 1, "RPC": 2, "DIC": 3, "CONTENTIEUX": 4}
    instances.sort(key=lambda x: (x.get("date_start") or "9999-99-99", porder.get(x["type"], 9), x["id"]))
    if origins_only:
        return {"processes":instances}
    try:
        annotations = rows('''SELECT fiscal_year,device,procedure_type,role,name,note,id
            FROM sg_process_participants WHERE family_id=? ORDER BY fiscal_year,procedure_type,id''',(fid,))
    except Exception:
        annotations = []
    paths_by_scope = defaultdict(list)
    for process in instances:
        process['participants'] = []
        procedure = process['short_label'].split(' #')[0] if process['type']=='CONTENTIEUX' else process['type']
        for year in process['years']:
            paths_by_scope[(procedure, str(year))].append(process)
    unassigned_participants = []
    for participant in annotations:
        if not is_ipbox_record(participant):
            continue
        if participant.get('role') != 'inspecteur':
            authority = administration_parts(participant['role'], participant['name'])
            participant = {**participant, 'name':authority['name'], 'role':authority['kind'], 'units':authority['units']}
        matches = paths_by_scope[(participant['procedure_type'], str(participant['fiscal_year']))]
        if len(matches)==1:
            matches[0]['participants'].append(participant)
        else:
            unassigned_participants.append(participant)

    threads = _build_process_threads(instances)

    all_years = sorted({y for p in instances for y in p.get("years") or []} | {y for r in canonical_sources for y in year_tokens(r.get("fiscal_years"))})
    year_map: Dict[str, Dict[str, Any]] = {y: {"process_ids": [], "events": [], "motif_candidates": []} for y in all_years}
    common_events = []
    for e in canonical_events:
        ys = _yearset(e)
        if ys:
            for y in ys:
                year_map.setdefault(y, {"process_ids": [], "events": [], "motif_candidates": []})["events"].append(e)
        else:
            common_events.append(e)
    for p in instances:
        if p.get("years"):
            for y in p["years"]:
                year_map.setdefault(y, {"process_ids": [], "events": [], "motif_candidates": []})["process_ids"].append(p["id"])
    for y, entry in year_map.items():
        tids=[]
        for pid in entry.get("process_ids") or []:
            p=next((x for x in instances if x.get("id")==pid),None)
            tid=(p or {}).get("thread_id")
            if tid and tid not in tids:tids.append(tid)
        entry["thread_ids"]=tids

    # Compact quality controls exposed to UI/test suite.
    collapsed_events = max(0, len(raw_events) - len(physical_canonical_events))
    collapsed_sources = max(0, len(raw_recs) - len(canonical_sources))
    duplicate_groups = sum(1 for e in canonical_events if int(e.get("duplicate_count") or 0) > 0)

    # Chronological succession is independent of procedural origin/appeal threads.
    from .control_followups import family_control_followups
    control_followups = family_control_followups(
        fid, instances, pages=prefetched.get('_followup_pages') if prefetched is not None else None)

    return {
        "version": "9.2",
        "family_id": fid,
        "processes": instances,
        "threads": threads,
        "timeline_threads": _timeline_threads(threads, instances),
        "unassigned_participants": unassigned_participants,
        "unassigned_outcomes": unassigned_outcomes,
        "control_followups": control_followups,
        "canonical_events": canonical_events,
        "common_events": common_events,
        "year_map": year_map,
        "canonical_sources": canonical_sources,
        "unclassified_events": unclassified,
        "stats": {
            "raw_events": len(raw_events),
            "canonical_events": len(physical_canonical_events),
            "process_events": len(canonical_events),
            "structured_anchors": len(anchors),
            "financial_anchors": len(financial_anchors),
            "collapsed_events": collapsed_events,
            "duplicate_event_groups": duplicate_groups,
            "raw_sources": len(raw_recs),
            "canonical_sources": len(canonical_sources),
            "collapsed_sources": collapsed_sources,
            "process_instances": len(instances),
            "process_threads": len(threads),
        },
        "principles": [
            "La DIC est une demande à rattacher à la RPC ou au contrôle selon les sources ; elle ne fonde pas une chaîne DIC → RPC présumée.",
            "Une RPC post-contrôle reste une RPC, reliée au contrôle fiscal mais non fusionnée avec lui.",
            "Les rounds homogènes répétés restent visibles comme occurrences, sans créer de faux doublons.",
            "Le contentieux est rattaché à son processus d'origine lorsqu'il est identifiable et affiché comme sa continuité.",
            "Un même processus administratif peut couvrir plusieurs exercices sans fusionner leurs montants ni leurs issues.",
            "Les exports Excel dupliqués sont consolidés dans la vue sans supprimer les sources brutes.",
        ],
    }


def self_test() -> Dict[str, Any]:
    checks = []
    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})

    # Pure classification guardrails.
    add("Rejet RPC classé RPC, jamais DIC", classify_event({"event_type": "rejet_rpc", "phase": "Rejet RPC (TA)"})["process_type"] == "RPC")
    add("DIC reste distincte de la RPC", classify_event({"event_type": "demande_information", "phase": "RPC-DIC"})["process_type"] == "DIC")
    add("OC classée contrôle fiscal", classify_event({"event_type": "controle_fiscal", "summary": "08/11/2024 : OC"})["stage_code_canonical"] == "cf_observations")
    add("ROC classée contrôle fiscal", classify_event({"event_type": "controle_fiscal", "summary": "26/09/2025 : Réception ROC"})["stage_code_canonical"] == "cf_admin_response")
    add("Mémoire classé contentieux", classify_event({"event_type": "memoire_administration", "phase": "CTX-TA"})["process_type"] == "CONTENTIEUX")
    add("Ordonnance de clôture ≠ jugement", classify_event({"event_type":"ordonnance_cloture","summary":"Ordonnance de clôture au 12/10/2026"})["stage_code_canonical"] == "ta_closure_order")
    add("RH2 distingué de RH1", classify_event({"event_type":"recours_hierarchique_2","summary":"RDV RH2"})["stage_code_canonical"] == "cf_rh2")
    add("Mise en demeure après AMR", classify_event({"event_type":"mise_en_demeure","summary":"Mise en demeure de payer"})["stage_code_canonical"] == "cf_collection_notice")
    add("Appel CAA distinct du TA", classify_event({"event_type":"appel_caa","summary":"RIA saisine CAA"})["stage_code_canonical"] == "caa_filing")
    add("Rescrit autonome", classify_event({"event_type":"rescrit","phase":"RESCRIT"})["process_type"] == "RESCRIT")
    cf_campaign=_split_process_instances([
        {"event_date":"2023-06-27","stage_code_canonical":"cf_start","fiscal_years":"2020","actor":"VERSAILLES"},
        {"event_date":"2023-07-26","stage_code_canonical":"cf_start","fiscal_years":"2019","actor":"VERSAILLES"},
    ],"CF")
    add("Même contrôle multi-exercices regroupé", len(cf_campaign)==1 and {"2019","2020"}==set().union(*(_yearset(x) for x in cf_campaign[0])), f"{len(cf_campaign)} instance(s)")
    chain=[{'id':key,'type':typ,'label':typ,'years':['2019','2020'],
            'date_start':date,'events':[{'phase':phase}],'current':{}}
           for key,typ,date,phase in [('cf-test','CF','2020-01-01',''),
                                     ('rpc-test','RPC','2021-01-01','Réclamation après contrôle fiscal'),
                                     ('ta-test','CONTENTIEUX','2022-01-01','')]]
    _attach_rpc_origins(chain)
    _attach_litigation(chain)
    add("CF → RPC → TA reliés lorsque l'origine est explicite",
        chain[1].get('origin_process_id')=='cf-test' and chain[2].get('origin_process_id')=='rpc-test')

    # Corpus-level duplicate reduction and process separation.
    fids = [r["id"] for r in rows("SELECT id FROM case_families ORDER BY id")]
    total_raw = total_can = total_collapsed = multi = separate = 0
    for fid in fids:
        j = build_family_journeys(fid)
        total_raw += j["stats"]["raw_events"]
        total_can += j["stats"]["canonical_events"]
        total_collapsed += j["stats"]["collapsed_events"]
        types = {p["type"] for p in j["processes"]}
        if len(j["processes"]) > 1:
            multi += 1
        if "DIC" in types and "RPC" in types:
            separate += 1
    add("Doublons tracker réellement consolidés", total_collapsed > 0 and total_can < total_raw, f"{total_raw} bruts → {total_can} canoniques · {total_collapsed} masqués")
    add("DIC et RPC coexistent comme processus distincts", separate > 0, f"{separate} dossier(s) avec DIC + RPC distinctes")
    add("Plusieurs instances homogènes supportées", any(len([p for p in build_family_journeys(fid)["processes"] if p["type"] == "CF"]) > 1 for fid in fids), "au moins un dossier contient plusieurs CF structurés")
    add("Corpus multi-processus structuré", multi > 0, f"{multi} dossier(s) avec plusieurs processus")
    av=row("SELECT id FROM case_families WHERE upper(company_display) LIKE '%AVANTEAM%' LIMIT 1")
    if av:
        aj=build_family_journeys(av["id"]); cf=[p for p in aj["processes"] if p["type"]=="CF" and {"2019","2020"}.issubset(set(p.get("years") or []))]
        # PDF 317 establishes a claim filed in November 2022. The tracker CF
        # milestones start in June/July 2023 and do not prove this claim's origin.
        linked=[t for t in aj.get("threads") or [] if {"2019","2020"}.issubset(set(t.get("years") or [])) and
                {"RPC","CONTENTIEUX"}<=set(t.get("process_types") or []) and "CF" not in (t.get("process_types") or [])]
        add("AVANTEAM 2019-2020 = un contrôle multi-exercices", bool(cf), str([(p.get("id"),p.get("years")) for p in aj["processes"] if p["type"]=="CF"]))
        add("AVANTEAM : RPC → TA documenté, origine CF non établie", bool(linked), str([(t.get("label"),t.get("years")) for t in aj.get("threads") or []]))

    return {"ok": all(x["ok"] for x in checks), "version": "9.2", "passed": sum(x["ok"] for x in checks), "total": len(checks), "checks": checks}
