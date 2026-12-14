from __future__ import annotations

"""Lightweight data-quality migrations for the local IP BOX database.

The application keeps raw tracker rows immutable/auditable, but structured fields used by
process and finance views must not remain empty when the same information already exists in
``raw_json``.  These routines are intentionally cheap enough to run at startup.
"""

import json
import re
from collections import Counter
from typing import Any, Dict

from .storage import db, rows

STRUCTURED_SOURCE_FIELDS = (
    "procedure_type", "stage_code", "issue_outcome",
    "claim_date", "dic_date", "refund_date",
)


def _text(v: Any) -> str:
    return str(v or "").strip()


def hydrate_structured_tracker_metadata() -> Dict[str, int]:
    """Backfill structured tracker columns from their auditable ``raw_json`` payload.

    V8.6 already stored these values in imported JSON but older INSERT statements omitted the
    dedicated columns.  Updating only blank columns makes this migration safe for user edits.
    Related event metadata is then hydrated from the linked source row, again only when blank.
    """
    updated_sources = 0
    updated_events = 0
    with db() as con:
        recs = con.execute(
            "SELECT id,raw_json," + ",".join(STRUCTURED_SOURCE_FIELDS) + " FROM source_records"
        ).fetchall()
        for rec in recs:
            try:
                raw = json.loads(rec["raw_json"] or "{}")
            except Exception:
                raw = {}
            changes = {}
            for field in STRUCTURED_SOURCE_FIELDS:
                if not _text(rec[field]) and _text(raw.get(field)):
                    changes[field] = _text(raw.get(field))
            if changes:
                sets = ",".join(f"{k}=?" for k in changes)
                con.execute(
                    f"UPDATE source_records SET {sets} WHERE id=?",
                    tuple(changes.values()) + (int(rec["id"]),),
                )
                updated_sources += 1

        # V8.9 semantic repairs: only deterministic combinations are normalized.  Raw JSON
        # stays untouched for audit.  We do not infer a procedure from mere name similarity or
        # generic wording.
        semantic_rows = con.execute("SELECT id,status,comments,problematic,tribunal,procedure_type,stage_code,issue_outcome FROM source_records").fetchall()
        for rec in semantic_rows:
            proc=_text(rec["procedure_type"])
            stage=_text(rec["stage_code"])
            txt=(" ".join([_text(rec["status"]),_text(rec["comments"]),_text(rec["problematic"]),_text(rec["tribunal"])])).upper()
            changes={}
            if not proc:
                if "CONTRÔLE FISCAL" in txt or "CONTROLE FISCAL" in txt or stage=="controle_en_cours":
                    changes["procedure_type"]="controle_fiscal"
                    proc="controle_fiscal"
                elif stage=="ta_contentieux" or "SAISINE DU TA" in txt or "CONTENTIEUX EN COURS" in txt:
                    changes["procedure_type"]="contentieux"
                    proc="contentieux"
                elif re.search(r"\bDIC\b",txt) and "RPC" not in txt:
                    changes["procedure_type"]="dic"
                    proc="dic"
            # A debate/request inside an explicit tax audit is a CF round, not a standalone DIC.
            if proc=="controle_fiscal" and stage=="dic_en_cours" and ("DÉBAT" in txt or "DEBAT" in txt or "CONTRÔLE" in txt or "CONTROLE" in txt):
                changes["stage_code"]="controle_en_cours"
            # A named TA saisine is a contentieux stage even when an old parser labelled it suivi.
            if (proc=="contentieux" or "SAISINE DU TA" in txt) and stage=="suivi" and ("TA" in txt or _text(rec["tribunal"])):
                changes["stage_code"]="ta_contentieux"
                if _text(rec["issue_outcome"]) in {"","non_qualifie","en_cours"}: changes["issue_outcome"]="contentieux"
            if changes:
                con.execute("UPDATE source_records SET "+",".join(f"{k}=?" for k in changes)+" WHERE id=?",tuple(changes.values())+(int(rec["id"]),))
                updated_sources += 1

        # Event-level fields are presentation metadata only; they mirror the linked tracker row.
        # Keep procedure_path backward compatible for the old workflow while the canonical journey
        # engine receives the full source procedure via _enrich_raw_events().
        event_rows = con.execute(
            """SELECT e.id,e.fiscal_years,e.stage_code,e.outcome,e.procedure_path,
                      s.fiscal_years sfy,s.stage_code sstage,s.issue_outcome soutcome,s.procedure_type sproc
               FROM case_events e JOIN source_records s ON s.id=e.source_record_id"""
        ).fetchall()
        for e in event_rows:
            proc = _text(e["sproc"])
            legacy_path = "control" if proc == "controle_fiscal" else ("dic" if proc in {"dic", "reclamation_contentieuse"} else "")
            vals = {
                "fiscal_years": _text(e["fiscal_years"]) or _text(e["sfy"]),
                "stage_code": _text(e["stage_code"]) or _text(e["sstage"]),
                "outcome": _text(e["outcome"]) or _text(e["soutcome"]),
                "procedure_path": _text(e["procedure_path"]) or legacy_path,
            }
            old = {k: _text(e[k]) for k in ("fiscal_years", "stage_code", "outcome", "procedure_path")}
            if any(vals[k] != old[k] for k in vals):
                con.execute(
                    "UPDATE case_events SET fiscal_years=?,stage_code=?,outcome=?,procedure_path=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (vals["fiscal_years"], vals["stage_code"], vals["outcome"], vals["procedure_path"], int(e["id"])),
                )
                updated_events += 1
    return {"updated_sources": updated_sources, "updated_events": updated_events}


def structured_coverage() -> Dict[str, Any]:
    """Small diagnostic used by doctors/audit reports without mutating data."""
    out: Dict[str, Any] = {}
    for table, fields in {
        "source_records": STRUCTURED_SOURCE_FIELDS,
        "case_events": ("fiscal_years", "stage_code", "outcome", "procedure_path"),
        "case_year_financials": ("procedure_type", "current_stage", "issue_outcome"),
    }.items():
        total = rows(f"SELECT COUNT(*) n FROM {table}")[0]["n"]
        cov = {"total": total}
        for field in fields:
            filled = rows(f"SELECT COUNT(*) n FROM {table} WHERE COALESCE(TRIM({field}),'')<>''")[0]["n"]
            cov[field] = {"filled": filled, "pct": round(100 * filled / max(1, total), 1)}
        out[table] = cov
    return out



def deduplication_summary() -> Dict[str, Any]:
    """Quantify raw vs canonical rows without deleting the audit trail."""
    from collections import defaultdict
    from .canonical import canonical_source_records, canonicalize_events
    from .journey_engine import classify_event

    src = rows("SELECT * FROM source_records")
    src_canonical = canonical_source_records(src)
    raw_to_group = {}
    for i, sr in enumerate(src_canonical, 1):
        gid = f"src-{i}"
        for rid in sr.get("raw_ids") or []:
            raw_to_group[int(rid)] = gid
    ev = rows("""SELECT e.*,s.fiscal_years sfy,s.problematic source_problematic,s.status source_status,
                        s.administration source_administration,s.procedure_type source_procedure_type,
                        s.stage_code source_stage_code,s.issue_outcome source_issue_outcome
                 FROM case_events e LEFT JOIN source_records s ON s.id=e.source_record_id""")
    by_family = defaultdict(list)
    for e in ev:
        e["fiscal_years"] = e.get("fiscal_years") or e.get("sfy") or ""
        sid = int(e.get("source_record_id") or 0)
        if sid and sid in raw_to_group:
            e["source_group_id"] = raw_to_group[sid]
        by_family[e.get("family_id") or ""].append(e)
    ev_canonical = sum(len(canonicalize_events(items, classify_event)) for items in by_family.values())
    return {
        "source_records": {"raw": len(src), "canonical": len(src_canonical), "collapsed": len(src)-len(src_canonical)},
        "events": {"raw": len(ev), "canonical": ev_canonical, "collapsed": len(ev)-ev_canonical},
    }

def entity_resolution_candidates(limit: int = 40):
    """Return review candidates only; never auto-merge legal entities without a strong key."""
    from difflib import SequenceMatcher
    fams = rows("SELECT id,company_display,company_norm,siren FROM case_families ORDER BY company_display")
    candidates = []
    for i, a in enumerate(fams):
        an = _text(a.get("company_norm"))
        if not an:
            continue
        for b in fams[i + 1:]:
            bn = _text(b.get("company_norm"))
            if not bn:
                continue
            # A shared valid SIREN is deterministic; otherwise only propose high-similarity review.
            asiren = re.sub(r"\D", "", _text(a.get("siren")))
            bsiren = re.sub(r"\D", "", _text(b.get("siren")))
            same_siren = len(asiren) == 9 and asiren == bsiren
            ratio = SequenceMatcher(None, an, bn).ratio()
            atoks = set(re.findall(r'[A-Z0-9]+', an.upper()))
            btoks = set(re.findall(r'[A-Z0-9]+', bn.upper()))
            # Whole-token containment catches brand/legal-name extensions (E-LIBERTY / E-LIBERTY SERVICES)
            # without proposing accidental substrings such as ALOR / VALOREX.
            token_containment = bool(atoks and btoks and (atoks <= btoks or btoks <= atoks) and min(len(an), len(bn)) >= 4)
            if same_siren or ratio >= .90 or token_containment:
                candidates.append({
                    "left_id": a["id"], "left": a["company_display"],
                    "right_id": b["id"], "right": b["company_display"],
                    "same_siren": same_siren, "similarity": round(ratio, 3),
                    "reason": "SIREN identique" if same_siren else ("nom inclus" if token_containment else "nom proche"),
                })
    candidates.sort(key=lambda x: (not x["same_siren"], -x["similarity"], x["left"], x["right"]))
    return candidates[:limit]



def financial_source_integrity() -> Dict[str, Any]:
    """Audit cross-source amount reconciliation without mutating raw tracker rows.

    Three situations are distinguished:
    - ``superseded``: the source explicitly states that its amount is wrong / being corrected;
    - ``period_duplicate``: a multi-year period amount is already represented by an exact annual source;
    - ``amount_conflict``: two live sources disagree for the same canonical fiscal year.

    Only the first two are excluded from KPI seeding. Conflicts stay visible and keep all source
    lineages so a reviewer can arbitrate them later.
    """
    from .finance import _tracker_amount_is_superseded, _period_duplicate_source_ids

    src=rows("""SELECT id,family_id,fiscal_years,amount,amount_nature,status,procedure_type,stage_code,
                       issue_outcome,claim_date,refund_date,source_name,source_quality,raw_json
                FROM source_records WHERE COALESCE(amount,'')<>''""")
    superseded=[r for r in src if _tracker_amount_is_superseded(r.get('raw_json'))]
    period_ids=_period_duplicate_source_ids(src)
    period_dups=[r for r in src if int(r.get('id') or 0) in period_ids]
    conflicts=rows("""SELECT y.id financial_id,y.family_id,f.company_display,y.fiscal_year,
                              y.source_label,y.amount_note,y.characteristics,COUNT(fs.id) source_count
                       FROM case_year_financials y JOIN case_families f ON f.id=y.family_id
                       LEFT JOIN financial_sources fs ON fs.financial_id=y.id
                       WHERE COALESCE(y.characteristics,'') LIKE '%source_amount_conflict%'
                       GROUP BY y.id ORDER BY f.company_display,y.fiscal_year""")
    tracker_fin=rows("SELECT COUNT(*) n FROM case_year_financials WHERE source_type='tracker'")[0]['n']
    tracker_with_lineage=rows("""SELECT COUNT(DISTINCT y.id) n FROM case_year_financials y
                                  JOIN financial_sources fs ON fs.financial_id=y.id AND fs.source_type='tracker'
                                  WHERE y.source_type='tracker'""")[0]['n']
    total_lineage=rows("SELECT COUNT(*) n FROM financial_sources WHERE source_type='tracker'")[0]['n']
    def example(r,reason):
        fam=rows('SELECT company_display FROM case_families WHERE id=?',(r.get('family_id'),))
        return {'source_record_id':r.get('id'),'company':fam[0]['company_display'] if fam else r.get('family_id'),
                'fiscal_years':r.get('fiscal_years') or '','amount':r.get('amount') or '',
                'source':r.get('source_name') or '','reason':reason}
    return {
        'superseded_amounts':{'count':len(superseded),'examples':[example(r,'montant explicitement signalé comme erroné/corrigé dans la source') for r in superseded[:10]]},
        'period_duplicates':{'count':len(period_dups),'examples':[example(r,'période multi-exercices déjà représentée par une source annuelle exacte') for r in period_dups[:10]]},
        'amount_conflicts':{'count':len(conflicts),'examples':[{'company':x.get('company_display'),'fiscal_year':x.get('fiscal_year'),'source_count':x.get('source_count'),'note':x.get('amount_note')} for x in conflicts[:10]]},
        'lineage':{'tracker_financial_lines':tracker_fin,'tracker_lines_with_lineage':tracker_with_lineage,'source_links':total_lineage,
                   'pct':round(100*tracker_with_lineage/max(1,tracker_fin),1)},
        'principle':'Les montants invalidés ou dupliqués restent dans les sources brutes mais ne créent pas un second KPI. Un conflit vivant n’est jamais masqué : toutes ses sources restent liées à la ligne canonique.'
    }

def semantic_reconciliation() -> Dict[str, Any]:
    """Cross-check the *meaning* of process/finance data, not only field completeness.

    This is intentionally read-only.  It verifies that a financial year points to a process
    lane that actually exists in the canonical journey for the same family/year and surfaces
    sparse/ambiguous records instead of silently treating populated columns as "100% linked".
    """
    from collections import Counter, defaultdict
    from .journey_engine import build_family_journeys, bulk_journey_inputs, _valid_iso_date

    proc_map = {
        "dic": "DIC",
        "reclamation_contentieuse": "RPC",
        "controle_fiscal": "CF",
        "contentieux": "CONTENTIEUX",
    }
    preloaded = bulk_journey_inputs()
    fams = rows("SELECT id,company_display FROM case_families ORDER BY company_display")
    finance = rows("SELECT id,family_id,fiscal_year,procedure_type,current_stage,issue_outcome FROM case_year_financials ORDER BY family_id,fiscal_year")
    finance_by_family = defaultdict(list)
    for x in finance:
        finance_by_family[x.get("family_id")].append(x)

    process_instances = 0
    structured_anchors = 0
    financial_anchors = 0
    families_with_process = 0
    yearless = []
    invalid_dates = []
    finance_exact = 0
    finance_reconciled = 0
    finance_missing = []
    multi_process_years = 0
    process_type_counts = Counter()

    for fam in fams:
        fid = fam["id"]
        j = build_family_journeys(fid,preloaded.get(fid,{'recs':[],'docs':[],'events':[],'finance':[]}))
        ps = j.get("processes") or []
        if ps:
            families_with_process += 1
        process_instances += len(ps)
        structured_anchors += int(j.get("stats", {}).get("structured_anchors") or 0)
        financial_anchors += int(j.get("stats", {}).get("financial_anchors") or 0)
        process_type_counts.update(p.get("type") for p in ps if p.get("type"))
        for p in ps:
            if not p.get("years"):
                yearless.append({"family_id": fid, "company": fam.get("company_display") or fid, "process": p.get("short_label") or p.get("type")})
        for e in j.get("canonical_events") or []:
            raw = str(e.get("event_date") or "").strip()
            if raw and not _valid_iso_date(raw):
                invalid_dates.append({"family_id": fid, "company": fam.get("company_display") or fid, "event_id": e.get("id"), "date": raw, "summary": e.get("summary_clean") or e.get("summary") or ""})

        # Count family/year combinations with genuinely parallel lanes.
        by_year = defaultdict(set)
        for p in ps:
            for y in p.get("years") or []:
                by_year[str(y)].add(p.get("type"))
        multi_process_years += sum(1 for v in by_year.values() if len(v) > 1)

        for fr in finance_by_family.get(fid, []):
            want = proc_map.get(str(fr.get("procedure_type") or "").strip().lower())
            year = str(fr.get("fiscal_year") or "").strip()
            if not want:
                finance_missing.append({"family_id": fid, "company": fam.get("company_display") or fid, "year": year, "reason": "procedure financière non qualifiée"})
                continue
            candidates = [p for p in ps if p.get("type") == want and year in {str(x) for x in (p.get("years") or [])}]
            if not candidates:
                finance_missing.append({"family_id": fid, "company": fam.get("company_display") or fid, "year": year, "procedure": want, "reason": "aucun process correspondant sur l'exercice"})
                continue
            # Native link = at least one operational/documentary/tracker event. A lane made
            # only from the finance anchor is still reconciled, but is explicitly labelled.
            native = any(any(not ev.get("financial_anchor") for ev in (p.get("events") or [])) for p in candidates)
            if native:
                finance_exact += 1
            else:
                finance_reconciled += 1

    # Empty shells are useful to distinguish from a failed process parser.
    shells = rows("""SELECT f.id,f.company_display,
                      (SELECT COUNT(*) FROM source_records s WHERE s.family_id=f.id) source_n,
                      (SELECT COUNT(*) FROM case_events e WHERE e.family_id=f.id) event_n,
                      (SELECT COUNT(*) FROM cases c WHERE c.family_id=f.id) case_n,
                      (SELECT COUNT(*) FROM case_year_financials y WHERE y.family_id=f.id) finance_n
               FROM case_families f
               WHERE NOT EXISTS(SELECT 1 FROM source_records s WHERE s.family_id=f.id)
                 AND NOT EXISTS(SELECT 1 FROM case_events e WHERE e.family_id=f.id)
                 AND NOT EXISTS(SELECT 1 FROM cases c WHERE c.family_id=f.id)
                 AND NOT EXISTS(SELECT 1 FROM case_year_financials y WHERE y.family_id=f.id)
               ORDER BY f.company_display""")

    source_total = rows("SELECT COUNT(*) n FROM source_records")[0]["n"]
    source_unknown_proc = rows("SELECT COUNT(*) n FROM source_records WHERE COALESCE(TRIM(procedure_type),'')='' ")[0]["n"]
    fin_total = len(finance)
    linked = finance_exact + finance_reconciled
    without_process_examples=[]
    if families_with_process < len(fams):
        for fam in fams:
            j=build_family_journeys(fam['id'],preloaded.get(fam['id'],{'recs':[],'docs':[],'events':[],'finance':[]}))
            if not (j.get("processes") or []):
                without_process_examples.append({"family_id":fam["id"],"company":fam.get("company_display") or fam["id"]})
                if len(without_process_examples)>=10: break
    return {
        "families": {
            "total": len(fams),
            "with_process": families_with_process,
            "without_process": len(fams) - families_with_process,
            "without_process_examples": without_process_examples,
            "empty_shells": len(shells),
            "empty_shell_examples": [{"family_id": x["id"], "company": x["company_display"]} for x in shells[:10]],
        },
        "processes": {
            "instances": process_instances,
            "by_type": dict(process_type_counts),
            "structured_anchors": structured_anchors,
            "financial_reconciliation_anchors": financial_anchors,
            "yearless": len(yearless),
            "yearless_examples": yearless[:15],
            "multi_process_family_years": multi_process_years,
        },
        "finance_process": {
            "total": fin_total,
            "linked": linked,
            "pct": round(100 * linked / max(1, fin_total), 1),
            "native": finance_exact,
            "reconciled_from_finance": finance_reconciled,
            "missing": len(finance_missing),
            "missing_examples": finance_missing[:15],
        },
        "dates": {
            "invalid": len(invalid_dates),
            "examples": invalid_dates[:15],
        },
        "sources": {
            "total": source_total,
            "procedure_unqualified": source_unknown_proc,
        },
        "principle": "Un champ rempli n'est plus considéré comme lié tant qu'un process canonique du même dossier/exercice ne le porte pas.",
    }



def portfolio_completeness(limit: int = 200) -> Dict[str, Any]:
    """Actionable portfolio-level completeness matrix.

    Reuses the same qualification rules as the dossier UI so the global quality view and the
    dossier never disagree. No raw value is modified here.
    """
    from collections import Counter, defaultdict
    from .analytics import family_worklist

    fams = family_worklist()
    dimension_labels = {
        'administrative': 'Administratif',
        'procedure': 'Parcours',
        'financial': 'Finance',
        'evidence': 'Preuves',
    }
    field_map = {
        'Exercice(s)': ('Exercice', 'procedure'),
        'Région': ('Région', 'administrative'),
        'SIE / service': ('SIE / service', 'administrative'),
        'Inspecteur / contrôleur': ('Inspecteur / contrôleur', 'administrative'),
        'Cohérence SIE': ('Cohérence SIE', 'administrative'),
        'Historique SIE': ('Historique SIE', 'administrative'),
        'Parcours': ('Parcours procédural', 'procedure'),
        'Issue': ('Issue procédurale', 'procedure'),
        'Documentation': ('Documentation', 'evidence'),
        'Décision probante': ('Décision finale', 'evidence'),
        'Preuve adverse': ('Pièce adverse', 'evidence'),
        'Enjeu IS': ('Enjeu financier', 'financial'),
        'Rôles des entités': ('Rôles des entités', 'administrative'),
    }
    gaps = []
    field_counts = Counter()
    dimension_scores = defaultdict(list)
    level_counts = Counter()
    complete = 0
    for f in fams:
        q = f.get('qualification') or {}
        level = q.get('level') or 'À compléter'
        level_counts[level] += 1
        dims = q.get('dimensions') or {}
        for k in dimension_labels:
            dimension_scores[k].append(int(dims.get(k, 0) or 0))
        facts = q.get('facts') or []
        actions = q.get('next_actions') or []
        action_by_tab = defaultdict(list)
        for a in actions:
            action_by_tab[a.get('tab') or 'overview'].append(a)
        row_gaps=[]
        for fact in facts:
            st = fact.get('status')
            if st not in {'missing','to_enrich','conflict'}:
                continue
            label, dim = field_map.get(fact.get('label'), (fact.get('label') or 'Information', 'procedure'))
            priority = 0 if st == 'conflict' else (1 if st == 'missing' else 2)
            action = next((a for a in actions if (dim == 'administrative' and a.get('tab') == 'overview') or (dim in {'procedure','financial'} and a.get('tab') == 'case') or (dim == 'evidence' and a.get('tab') == 'documents')), None)
            g = {
                'field': label, 'dimension': dim, 'dimension_label': dimension_labels.get(dim, dim),
                'status': st, 'priority': priority,
                'value': fact.get('value') or 'À compléter', 'basis': fact.get('basis') or '',
                'action': (action or {}).get('label') or 'Compléter',
                'tab': (action or {}).get('tab') or ('overview' if dim == 'administrative' else ('documents' if dim == 'evidence' else 'case')),
            }
            row_gaps.append(g); field_counts[label] += 1
        if not row_gaps:
            complete += 1
        else:
            row_gaps.sort(key=lambda x:(x['priority'], x['field']))
            gaps.append({
                'family_id': f.get('family_id') or f.get('id'),
                'company': f.get('company') or f.get('company_display') or f.get('family_id') or '',
                'score': int(q.get('score') or 0), 'level': level,
                'region': f.get('region') or '', 'sie': f.get('sie') or '',
                'finance_tracked': float(f.get('finance_tracked') or 0),
                'gap_count': len(row_gaps), 'gaps': row_gaps[:10],
                'next_action': (actions[0] if actions else {'label':'Compléter le dossier','tab':'overview'}),
            })
    gaps.sort(key=lambda x:(min((g['priority'] for g in x['gaps']),default=9), x['score'], -x['gap_count'], x['company']))
    dims_out = {}
    for k,label in dimension_labels.items():
        vals = dimension_scores.get(k) or []
        dims_out[k] = {'label':label, 'avg_score':round(sum(vals)/max(1,len(vals))), 'complete':sum(1 for v in vals if v>=100), 'total':len(vals)}
    total=len(fams)
    return {
        'total_families': total, 'complete_families': complete, 'to_complete_families': total-complete,
        'completeness_pct': round(100*complete/max(1,total),1),
        'levels': dict(level_counts), 'dimensions': dims_out,
        'missing_fields': [{'field':k,'count':v,'pct':round(100*v/max(1,total),1)} for k,v in field_counts.most_common()],
        'queue': gaps[:max(1,int(limit or 200))],
        'principle': 'Chaque manque affiché renvoie à une information précise et à l’écran où la compléter ; les sources brutes ne sont jamais écrasées.',
    }
