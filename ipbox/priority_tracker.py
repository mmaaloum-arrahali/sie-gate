from __future__ import annotations

"""Priority operational tracker synchronization.

The updated operational follow-up is a *current-state source*, not a new dataset to append
on every export.  This module therefore upserts one logical tracker row, archives the
superseded snapshot, rebuilds only the tracker-derived events for that logical row and
keeps the legal/documentary evidence tables untouched.
"""

import csv
import hashlib
import io
import json
import re
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from .storage import ROOT, db, log
from .seed import ensure_family, norm_company, extract_tracker_events, infer_event_type, reconcile_tracker_geography
from .geo import resolve_admin_geo
from .learning import TRACKER_THEME_RULES
from .canonical import year_tokens, key_text
from .scope_policy import is_ipbox_record

PRIORITY_SOURCE = "SUIVI_OPERATIONNEL_PRIORITAIRE"
PRIORITY_QUALITY = "tracker_operational_priority"
PRIORITY_WEIGHT = 0.35  # operational truth, never legal evidence by itself
PRIORITY_LEVEL = 100
SOURCES = ROOT / "data" / "sources"
SOURCES.mkdir(parents=True, exist_ok=True)

REQUIRED_HEADERS = {
    "NOM DOSSIER", "BU/THEME", "STATUT DU DOSSIER", "TACHES A REALISER",
    "EXERCICES CONCERNES", "LASTDATE", "DEADLINE", "COMMENTAIRES DL",
    "PROBLEMATIQUE DOSSIER", "COMMENTAIRES",
}


def _ascii(value: Any) -> str:
    s = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(c for c in s if not unicodedata.combining(c))


def _header(value: Any) -> str:
    s = _ascii(value).upper().replace("’", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _case_parts(label: str) -> Tuple[str, str]:
    raw = str(label or "").strip()
    m = re.match(r"^\s*(\d{3,6})\s*-\s*(.+)$", raw)
    if m:
        return m.group(1), m.group(2).strip()
    return "", raw


def _entity_variants(label: str) -> List[str]:
    _, clean = _case_parts(label)
    vals: List[str] = [clean]
    # Explicit previous-name marker is strong identity evidence.
    for m in re.finditer(r"\bANC\.?\s+([^\)]+)", clean, flags=re.I):
        vals.append(m.group(1).strip())
    # Group/member display conventions used in the operational tracker.
    m = re.match(r"^(.*?)\s*\(M\)\s*-\s*(.+)$", clean, flags=re.I)
    if m:
        vals.extend([m.group(1).strip(), m.group(2).strip()])
    m = re.match(r"^(.*?)\s*\((?:GROUPE|GROUP)\s+([^\)]+)\)", clean, flags=re.I)
    if m:
        vals.extend([m.group(1).strip(), m.group(2).strip()])
    # A tracker family prefix can precede a legal entity, e.g. SKILLIANCE GROUP-SELECT' UP.
    if "-" in clean:
        vals.extend(x.strip() for x in clean.split("-") if len(x.strip()) >= 3)
    # Preserve order while de-duplicating.
    out: List[str] = []
    seen = set()
    for v in vals:
        k = _header(v)
        if v and k not in seen:
            seen.add(k)
            out.append(v)
    return out


def _token_similarity(a: str, b: str) -> float:
    aa, bb = set(a.split()), set(b.split())
    jac = len(aa & bb) / max(1, len(aa | bb))
    seq = SequenceMatcher(None, a, b).ratio()
    return max(jac, seq)


def resolve_priority_family(con, dossier_label: str) -> Tuple[str, str, bool, str]:
    """Return (family_id, display_company, created, resolution_basis).

    Resolution is deterministic first (canonical name / alias / previous name), then a
    deliberately high similarity threshold.  Low-confidence similarities create a new
    family instead of silently merging unrelated legal entities.
    """
    _ref, clean = _case_parts(dossier_label)
    variants = _entity_variants(dossier_label)
    aliases = [dict(r) for r in con.execute(
        "SELECT e.alias_norm,e.family_id,e.alias_display,f.company_norm,f.company_display "
        "FROM entity_aliases e JOIN case_families f ON f.id=e.family_id"
    ).fetchall()]
    fams = [dict(r) for r in con.execute("SELECT id,company_norm,company_display FROM case_families").fetchall()]

    exact: Dict[str, Tuple[str, str]] = {}
    for f in fams:
        exact[norm_company(f.get("company_display") or f.get("company_norm") or "")] = (f["id"], f["company_display"])
        exact[str(f.get("company_norm") or "")] = (f["id"], f["company_display"])
    for a in aliases:
        exact[str(a.get("alias_norm") or "")] = (a["family_id"], a["company_display"])
        exact[norm_company(a.get("alias_display") or "")] = (a["family_id"], a["company_display"])

    for v in variants:
        nv = norm_company(v)
        if nv and nv in exact:
            fid, disp = exact[nv]
            _register_tracker_alias(con, fid, clean, "priority_tracker_alias")
            return fid, disp, False, f"exact:{v}"

    # High-confidence token match only. Member suffixes after ``(M) -`` are *not*
    # fuzzy-matched: SEA VORIAN (M) - RTSYS must not be silently merged into RTSYS.
    # Exact aliases above remain allowed, while fuzzy matching stays anchored on the
    # dossier/legal-entity label itself and, for member notation, its left-hand entity.
    fuzzy_variants = list(variants)
    member = re.match(r"^(.*?)\s*\(M\)\s*-\s*(.+)$", clean, flags=re.I)
    if member:
        fuzzy_variants = [clean, member.group(1).strip()]
    best = (0.0, None, None, None)
    for v in fuzzy_variants:
        nv = norm_company(v)
        if len(nv) < 4:
            continue
        for f in fams:
            nf = str(f.get("company_norm") or norm_company(f.get("company_display") or ""))
            if not nf:
                continue
            score = _token_similarity(nv, nf)
            # Containment of a distinctive legal name is stronger than generic sequence similarity.
            if (nv in nf or nf in nv) and min(len(nv), len(nf)) >= 5:
                score = max(score, 0.94)
            if score > best[0]:
                best = (score, f["id"], f["company_display"], v)
    if best[0] >= 0.91 and best[1]:
        _register_tracker_alias(con, best[1], clean, "priority_tracker_alias")
        return str(best[1]), str(best[2]), False, f"similarity:{best[0]:.2f}:{best[3]}"

    # Truly new dossier/entity: create once and then future exports resolve through alias.
    fid = ensure_family(con, clean)
    _register_tracker_alias(con, fid, clean, "priority_tracker_new")
    return fid, clean, True, "new_family"


def _register_tracker_alias(con, fid: str, alias_display: str, relation: str) -> None:
    n = norm_company(alias_display)
    if not fid or not n:
        return
    hit = con.execute("SELECT family_id FROM entity_aliases WHERE alias_norm=?", (n,)).fetchone()
    if hit and hit[0] != fid:
        return
    con.execute(
        "INSERT OR IGNORE INTO entity_aliases(alias_norm,family_id,alias_display,relation,confidence,evidence) VALUES(?,?,?,?,?,?)",
        (n, fid, alias_display, relation, 1.0, "libellé du suivi opérationnel prioritaire"),
    )


def _stage_from_operational(status: str, task: str, lastdate: str, comments: str) -> Tuple[str, str, str, str]:
    """Return procedure_type, stage_code, outcome, origin."""
    su = _header(status)
    tu = _header(task)
    lu = _header(lastdate)
    cu = _header(comments)
    blob = " ".join([tu, lu, cu, su])

    # Explicit current task wins over broad row family.
    if "RESCRIT" in su or "RESCRIT" in tu:
        if any(x in blob for x in ("DECISION", "REPONSE", "ACCORD", "REFUS")):
            return "rescrit", "rescrit_decision", "non_qualifie", ""
        return "rescrit", "rescrit_instruction", "en_cours", ""
    if "CTX-CAA" in su or "CAA" in tu or re.search(r"(?<![A-Z0-9])RIA(?![A-Z0-9])", blob):
        return "contentieux", "caa_filing", "contentieux", "TA"
    if "RC SUR AMR" in tu or "RPC-AMR" in su:
        return "reclamation_contentieuse", "rpc_filed", "en_cours", "AMR"
    if "RC (NOUVELLE DR" in tu or "NOUVELLE DR" in tu:
        return "reclamation_contentieuse", "rpc_filed", "en_cours", "DIC"
    if re.search(r"(?<![A-Z0-9])RH2(?![A-Z0-9])", tu):
        return "controle_fiscal", "cf_rh2", "en_cours", ""
    if re.search(r"(?<![A-Z0-9])RH1(?![A-Z0-9])", tu):
        return "controle_fiscal", "cf_rh1", "en_cours", ""
    if "OBSERVATIONS" in tu:
        return "controle_fiscal", "cf_observations", "en_cours", ""
    if "REPONSE DIC" in tu or "RÉPONSE DIC" in tu:
        return "dic", "dic_response", "en_cours", ""
    # A reclamation being drafted or submitted is RPC even if a historic DIC
    # is mentioned as its origin. Never classify it as a DIC round.
    if any(k in tu for k in ("RECLAMATION EN COURS", "RECLAMATION A FINALISER", "RECLAMATION A ENVOYER", "REDACTION RPC", "FINALISER RPC", "ENVOI RPC", "DEPOT RPC")):
        stage = "rpc_filed" if any(k in tu for k in ("ENVOI", "DEPOT")) else "rpc_preparation"
        return "reclamation_contentieuse", stage, "en_cours", ""
    if any(k in tu for k in ("RECLAMATION", "RPC", "RC ")) and any(k in tu for k in ("REDACTION", "FINALISATION", "PREPARATION", "PROJET")):
        return "reclamation_contentieuse", "rpc_preparation", "en_cours", ""
    if "REDACTION MEMOIRE" in tu or "MEMOIRE" in tu:
        return "contentieux", "ta_memoir", "contentieux", ""

    if "CTX-TA" in su:
        return "contentieux", "ta_registration", "contentieux", ""
    if "CONTRÔLE FISCAL" in su or "CONTROLE FISCAL" in su:
        # Preserve the most recent audit stage when task is empty.
        if re.search(r"(?<![A-Z0-9])RH2(?![A-Z0-9])", blob): return "controle_fiscal", "cf_rh2", "en_cours", ""
        if re.search(r"(?<![A-Z0-9])RH1(?![A-Z0-9])", blob): return "controle_fiscal", "cf_rh1", "en_cours", ""
        if "MISE EN DEMEURE" in lu: return "controle_fiscal", "cf_collection_notice", "en_cours", ""
        if re.search(r"(?<![A-Z0-9])AMR(?![A-Z0-9])", lu): return "controle_fiscal", "cf_collection", "en_cours", ""
        if re.search(r"(?<![A-Z0-9])ROC(?![A-Z0-9])", lu): return "controle_fiscal", "cf_admin_response", "en_cours", ""
        if re.search(r"(?<![A-Z0-9])OC(?![A-Z0-9])", lu): return "controle_fiscal", "cf_observations", "en_cours", ""
        if "PROPOSITION DE RECTIFICATION" in lu or re.search(r"(?<![A-Z0-9])PR(?![A-Z0-9])", lu): return "controle_fiscal", "cf_proposal", "en_cours", ""
        return "controle_fiscal", "cf_request", "en_cours", ""
    if "RPC-AMR" in su:
        return "reclamation_contentieuse", "rpc_instruction", "en_cours", "AMR"
    if "RPC-DIC" in su:
        # Combined source label is not a combined process. Infer the live lane only;
        # dated events still reconstruct both DIC and RPC separately.
        if "RPC" in lu or "RECLAM" in lu or "RC " in lu or "RC(" in lu:
            return "reclamation_contentieuse", "rpc_instruction", "en_cours", "DIC"
        if "DIC" in lu or "DIC" in cu:
            return "dic", "dic_exchange", "en_cours", ""
        return "reclamation_contentieuse", "rpc_instruction", "en_cours", "DIC"
    return "", "suivi", "non_qualifie", ""


def _explicit_administration(*values: Any) -> str:
    """Extract only explicit administration labels from tracker free text.

    No SIE is inferred from a city alone: the extractor requires a typed label such as
    SIE or DIRCOFI so regional BI is enriched without fabricating an administrative unit.
    """
    for raw in values:
        for line in str(raw or '').splitlines():
            line=re.sub(r'\s+',' ',line).strip()
            for pattern in (
                r"\b(SIE\s+[A-ZÀ-ÖØ-Ý0-9][A-ZÀ-ÖØ-Ýa-zà-öø-ÿ0-9' .-]{1,38}?)(?=\s*(?:[-–—,.;:]|$))",
                r"\b(DIRCOFI\s+[A-ZÀ-ÖØ-Ý0-9][A-ZÀ-ÖØ-Ýa-zà-öø-ÿ0-9' .-]{1,38}?)(?=\s*(?:[,.;:]|$))",
            ):
                m=re.search(pattern,line,flags=re.I)
                if m:
                    return re.sub(r'\s+',' ',m.group(1)).strip(' -')
    return ''


def _explicit_tribunal(*values: Any) -> str:
    for raw in values:
        for line in str(raw or '').splitlines():
            line=re.sub(r'\s+',' ',line).strip()
            m=re.search(r"\bTA\s+(?:DE\s+)?(VERSAILLES|MARSEILLE|PARIS|BORDEAUX|TOULOUSE|RENNES|NANTES|LILLE|LYON|GRENOBLE|MONTPELLIER|NICE|STRASBOURG|ORL[ÉE]ANS|ROUEN|DIJON|AMIENS|POITIERS|CLERMONT(?:-FERRAND)?)\b",line,flags=re.I)
            if m:return 'TA '+m.group(1).title()
    return ''


def _deadline_kind(value: str) -> str:
    u = _header(value)
    if "IMPERATIVE" in u: return "imperative"
    if "INDICATIVE" in u: return "indicative"
    return ""


def _clean_years(value: str) -> str:
    ys = year_tokens(value)
    return " ".join(ys) if ys else _text(value)


def _business_key(rec: Dict[str, Any]) -> str:
    raw = "|".join([
        _header(rec.get("dossier_label") or rec.get("company") or rec.get("tracker_case_ref")),
        _header(rec.get("device")),
        ",".join(year_tokens(rec.get("fiscal_years"))),
    ])
    return "PTR_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20].upper()


def _content_hash(rec: Dict[str, Any]) -> str:
    fields = [
        "tracker_case_ref", "company", "device", "status", "task_current", "fiscal_years",
        "lastdate", "deadline", "deadline_kind", "problematic", "comments", "procedure_type",
        "stage_code", "issue_outcome", "procedure_origin",
    ]
    payload = {k: rec.get(k, "") for k in fields}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _record_from_dict(raw: Dict[str, Any], sheet: str, row_no: int) -> Dict[str, Any]:
    n = {_header(k): v for k, v in raw.items()}
    dossier = _text(n.get("NOM DOSSIER"))
    ref, clean = _case_parts(dossier)
    device = _text(n.get("BU/THEME"))
    status = _text(n.get("STATUT DU DOSSIER"))
    task = _text(n.get("TACHES A REALISER"))
    fiscal_years = _clean_years(str(n.get("EXERCICES CONCERNES") or ""))
    lastdate = str(n.get("LASTDATE") or "").strip()
    deadline = _text(n.get("DEADLINE"))
    deadline_note = _text(n.get("COMMENTAIRES DL"))
    problematic = str(n.get("PROBLEMATIQUE DOSSIER") or "").strip()
    comments = str(n.get("COMMENTAIRES") or "").strip()
    proc, stage, outcome, origin = _stage_from_operational(status, task, lastdate, comments)
    rec = {
        "source": PRIORITY_SOURCE, "source_sheet": sheet, "source_row_actual": row_no,
        "tracker_case_ref": ref or dossier, "dossier_label": dossier, "company": clean,
        "company_norm": norm_company(clean), "device": device, "fiscal_years": fiscal_years,
        "status": status, "task_current": task,
        "administration": _explicit_administration(lastdate, comments, problematic),
        "tribunal": _explicit_tribunal(lastdate, comments, problematic),
        "problematic": problematic, "comments": comments, "lastdate": lastdate,
        "deadline": deadline, "deadline_kind": _deadline_kind(deadline_note),
        "deadline_note": deadline_note, "amount": "", "amount_nature": "Gain IS / enjeu",
        "procedure_type": proc, "stage_code": stage, "issue_outcome": outcome,
        "procedure_origin": origin, "source_quality": PRIORITY_QUALITY,
        "evidence_weight": PRIORITY_WEIGHT, "source_priority": PRIORITY_LEVEL,
        "raw_extra": {str(k): str(v or "") for k, v in raw.items()},
    }
    rec["business_key"] = _business_key(rec)
    rec["content_hash"] = _content_hash(rec)
    return rec


def parse_priority_tsv(data: bytes, filename: str = "suivi.tsv") -> Dict[str, Any]:
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter="\t", quotechar='"')
    headers = {_header(h) for h in (reader.fieldnames or [])}
    if not REQUIRED_HEADERS.issubset(headers):
        missing = sorted(REQUIRED_HEADERS - headers)
        raise ValueError("Tableau de suivi prioritaire non reconnu. Colonnes manquantes : " + ", ".join(missing))
    records = []
    for i, raw in enumerate(reader, start=2):
        if not any(str(v or "").strip() for v in raw.values()):
            continue
        rec = _record_from_dict(raw, "Suivi actualisé", i)
        if rec["company"] and is_ipbox_record(rec):
            records.append(rec)
    return {"records": records, "recognized": [{"sheet": "Suivi actualisé", "kind": "PRIORITY_TRACKER"}], "sheets": 1, "priority": True}


def parse_priority_xlsx(data: bytes, filename: str = "suivi.xlsx") -> Dict[str, Any]:
    from .xlsx_engine import workbook_rows
    sheets = workbook_rows(data, max_cols=60, max_rows=30000)
    records = []
    recognized = []
    for sname, rr in sheets.items():
        if not rr:
            continue
        headers = [_header(x) for x in rr[0]]
        if not REQUIRED_HEADERS.issubset(set(headers)):
            continue
        recognized.append({"sheet": sname, "kind": "PRIORITY_TRACKER"})
        for ridx, row in enumerate(rr[1:], start=2):
            if not any(str(x or "").strip() for x in row):
                continue
            raw = {headers[i]: row[i] for i in range(min(len(headers), len(row))) if headers[i]}
            rec = _record_from_dict(raw, sname, ridx)
            if rec["company"] and is_ipbox_record(rec):
                records.append(rec)
    if not recognized:
        raise ValueError("Aucun onglet ne correspond au format de suivi opérationnel prioritaire.")
    return {"records": records, "recognized": recognized, "sheets": len(sheets), "priority": True}


def parse_priority_source(data: bytes, filename: str) -> Dict[str, Any]:
    ext = Path(filename).suffix.lower()
    if ext in {".txt", ".tsv"}:
        return parse_priority_tsv(data, filename)
    if ext in {".xlsx", ".xlsm"}:
        return parse_priority_xlsx(data, filename)
    raise ValueError("Formats du suivi prioritaire : XLSX, XLSM, TSV ou TXT tabulé.")


def _year_set(value: str) -> set[str]:
    return set(year_tokens(value))


def _find_existing_priority(con, rec: Dict[str, Any], used_ids: set[int]) -> Any:
    exact = con.execute(
        "SELECT * FROM source_records WHERE business_key=? AND source_name=? AND is_current=1 LIMIT 1",
        (rec["business_key"], PRIORITY_SOURCE),
    ).fetchone()
    if exact and int(exact["id"]) not in used_ids:
        return exact
    # Conservative lineage fallback: status/stage are deliberately excluded because they
    # evolve over time. Family + device + fiscal scope represent the logical follow-up line.
    candidates = con.execute(
        "SELECT * FROM source_records WHERE source_name=? AND is_current=1 AND family_id=? AND device=? ORDER BY id",
        (PRIORITY_SOURCE, rec.get("family_id"), rec["device"]),
    ).fetchall()
    target_years = _year_set(rec.get("fiscal_years") or "")
    scored = []
    for x in candidates:
        if int(x["id"]) in used_ids:
            continue
        ys = _year_set(x["fiscal_years"] or "")
        if not target_years and not ys:
            scored.append((1.0, x)); continue
        inter = len(target_years & ys); union = len(target_years | ys)
        score = inter / max(1, union)
        if score >= 0.5:
            scored.append((score, x))
    if scored:
        scored.sort(key=lambda z: (z[0], int(z[1]["id"])), reverse=True)
        if len(scored) == 1 or scored[0][0] > scored[1][0]:
            return scored[0][1]
    return None


def _archive_row(con, old, source_file_id: int | None) -> None:
    payload = {k: old[k] for k in old.keys()}
    con.execute(
        "INSERT INTO source_record_versions(source_record_id,source_file_id,business_key,content_hash,payload_json) VALUES(?,?,?,?,?)",
        (old["id"], old["source_file_id"] or source_file_id, old["business_key"] or "", old["content_hash"] or "", json.dumps(payload, ensure_ascii=False, default=str)),
    )


def _insert_priority_events(con, sid: int, fid: str, rec: Dict[str, Any], filename: str) -> int:
    count = 0
    for ev_date, ev_type, summary in extract_tracker_events(rec.get("comments", ""), rec.get("lastdate", ""), rec.get("status", "")):
        legacy_path = "control" if rec.get("procedure_type") == "controle_fiscal" else ("dic" if rec.get("procedure_type") in {"dic", "reclamation_contentieuse"} else "")
        con.execute(
            """INSERT INTO case_events(family_id,event_date,event_type,phase,actor,summary,source_file,source_record_id,source_tier,confidence,fiscal_years,outcome,procedure_path,stage_code)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (fid, ev_date, ev_type, rec.get("status", ""), rec.get("administration", ""), summary, filename, sid,
             "tracker_priority", PRIORITY_WEIGHT, rec.get("fiscal_years", ""), rec.get("issue_outcome", ""), legacy_path, rec.get("stage_code", "")),
        )
        count += 1
    return count


def _refresh_mentions(con, sid: int, fid: str, rec: Dict[str, Any], region: str) -> None:
    con.execute("DELETE FROM tracker_theme_mentions WHERE source_record_id=?", (sid,))
    blob = ((rec.get("problematic") or "") + " " + (rec.get("comments") or "")).lower()
    for theme, keys in TRACKER_THEME_RULES:
        if any(k in blob for k in keys):
            mention = (rec.get("problematic") or rec.get("comments") or "")[:900]
            con.execute(
                "INSERT OR IGNORE INTO tracker_theme_mentions(source_record_id,family_id,theme,mention_text,learning_region,source_name,confidence) VALUES(?,?,?,?,?,?,?)",
                (sid, fid, theme, mention, region, PRIORITY_SOURCE, PRIORITY_WEIGHT),
            )


def ingest_priority_tracker(filename: str, content: bytes, *, parsed: Dict[str, Any] | None = None) -> Dict[str, Any]:
    parsed = parsed or parse_priority_source(content, filename)
    # Apply the perimeter even to pre-parsed callers. An import can never activate
    # standalone CIR/CII follow-up; the original uploaded bytes remain archived.
    parsed = {**parsed, 'records': [r for r in parsed['records'] if is_ipbox_record(r)]}
    sha = hashlib.sha256(content).hexdigest()
    target = SOURCES / f"priority_{sha[:12]}_{Path(filename).name}"
    if not target.exists():
        target.write_bytes(content)

    inserted = updated = unchanged = new_families = events = 0
    resolutions: Dict[str, int] = {}
    used_ids: set[int] = set()
    with db() as con:
        sf = con.execute("SELECT * FROM source_files WHERE sha256=?", (sha,)).fetchone()
        if sf:
            # Same current export already synchronized. This is a true idempotent no-op.
            return {"filename": filename, "duplicate": True, "source_file_id": sf["id"], "records": sf["record_count"], "priority": True,
                    "inserted": 0, "updated": 0, "unchanged": int(sf["record_count"] or 0), "new_families": 0}
        sfid = con.execute(
            "INSERT INTO source_files(filename,stored_path,sha256,record_count,source_type) VALUES(?,?,?,?,?)",
            (filename, str(target.relative_to(ROOT)), sha, 0, "priority_tracker"),
        ).lastrowid

        for pos, rec in enumerate(parsed["records"], start=1):
            fid, display, created, basis = resolve_priority_family(con, rec["dossier_label"])
            new_families += int(created)
            resolutions[basis.split(":", 1)[0]] = resolutions.get(basis.split(":", 1)[0], 0) + 1
            rec["company"] = display
            rec["company_norm"] = norm_company(display)
            rec["family_id"] = fid
            geo = resolve_admin_geo(administration=rec.get("administration", ""), tribunal=rec.get("tribunal", ""))
            old = _find_existing_priority(con, rec, used_ids)
            # Stable pseudo-sheet avoids legacy row-coordinate uniqueness collisions after reorder.
            pseudo_sheet = "Suivi prioritaire/" + rec["business_key"][-8:]
            payload_json = json.dumps(rec, ensure_ascii=False)
            if old:
                sid = int(old["id"]); used_ids.add(sid)
                if (old["content_hash"] or "") == rec["content_hash"] and old["family_id"] == fid:
                    con.execute("UPDATE source_records SET last_seen_at=CURRENT_TIMESTAMP,source_file_id=?,is_current=1 WHERE id=?", (sfid, sid))
                    unchanged += 1
                    continue
                _archive_row(con, old, sfid)
                con.execute(
                    """UPDATE source_records SET source_sheet=?,source_key=?,family_id=?,company=?,company_norm=?,fiscal_years=?,status=?,administration=?,tribunal=?,problematic=?,comments=?,lastdate=?,deadline=?,amount=?,amount_nature=?,evidence_weight=?,source_quality=?,raw_json=?,
                       learning_region=CASE WHEN COALESCE(learning_region,'')='' THEN ? ELSE learning_region END,
                       location_region=CASE WHEN COALESCE(location_region,'')='' THEN ? ELSE location_region END,
                       service_address=CASE WHEN COALESCE(service_address,'')='' THEN ? ELSE service_address END,
                       service_city=CASE WHEN COALESCE(service_city,'')='' THEN ? ELSE service_city END,
                       service_postcode=CASE WHEN COALESCE(service_postcode,'')='' THEN ? ELSE service_postcode END,
                       geo_basis=CASE WHEN COALESCE(geo_basis,'')='' THEN ? ELSE geo_basis END,geo_confidence=MAX(COALESCE(geo_confidence,0),?),
                       geo_source=CASE WHEN COALESCE(geo_source,'')='' THEN ? ELSE geo_source END,geo_status=CASE WHEN COALESCE(geo_status,'')='' OR geo_status='unresolved' THEN ? ELSE geo_status END,
                       document_state='tracker_only',procedure_type=?,stage_code=?,issue_outcome=?,business_key=?,tracker_case_ref=?,device=?,task_current=?,deadline_kind=?,procedure_origin=?,source_priority=?,is_current=1,source_file_id=?,content_hash=?,last_seen_at=CURRENT_TIMESTAMP
                       WHERE id=?""",
                    (pseudo_sheet, rec["business_key"], fid, display, rec["company_norm"], rec["fiscal_years"], rec["status"], rec.get("administration", ""), rec.get("tribunal", ""), rec["problematic"], rec["comments"], rec["lastdate"], rec["deadline"], rec["amount"], rec["amount_nature"], PRIORITY_WEIGHT, PRIORITY_QUALITY, payload_json,
                     geo.get("learning_region", ""), geo.get("location_region", ""), geo.get("address", ""), geo.get("city", ""), geo.get("postcode", ""), geo.get("basis", ""), float(geo.get("confidence", 0)), geo.get("source", ""), geo.get("geo_status", "unresolved"),
                     rec["procedure_type"], rec["stage_code"], rec["issue_outcome"], rec["business_key"], rec["tracker_case_ref"], rec["device"], rec["task_current"], rec["deadline_kind"], rec["procedure_origin"], PRIORITY_LEVEL, sfid, rec["content_hash"], sid),
                )
                # Current analytical path is rebuilt from the latest snapshot. The archived
                # source version remains available for audit/history.
                con.execute("DELETE FROM case_events WHERE source_record_id=? AND source_tier='tracker_priority'", (sid,))
                events += _insert_priority_events(con, sid, fid, rec, filename)
                _refresh_mentions(con, sid, fid, rec, geo.get("learning_region", ""))
                updated += 1
            else:
                # Keep source_row unique in the legacy schema; the real row number stays in raw_json.
                source_row = pos
                while con.execute("SELECT 1 FROM source_records WHERE source_name=? AND source_sheet=? AND source_row=?", (PRIORITY_SOURCE, pseudo_sheet, source_row)).fetchone():
                    source_row += 1
                cur = con.execute(
                    """INSERT INTO source_records(source_name,source_sheet,source_row,source_key,family_id,company,company_norm,siren,fiscal_years,status,administration,tribunal,problematic,comments,lastdate,deadline,amount,amount_nature,evidence_weight,source_quality,raw_json,learning_region,location_region,service_address,service_city,service_postcode,geo_basis,geo_confidence,geo_source,geo_status,document_state,procedure_type,stage_code,issue_outcome,claim_date,dic_date,refund_date,
                       business_key,tracker_case_ref,device,task_current,deadline_kind,procedure_origin,source_priority,is_current,source_file_id,content_hash,first_seen_at,last_seen_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                    (PRIORITY_SOURCE, pseudo_sheet, source_row, rec["business_key"], fid, display, rec["company_norm"], "", rec["fiscal_years"], rec["status"], rec.get("administration", ""), rec.get("tribunal", ""), rec["problematic"], rec["comments"], rec["lastdate"], rec["deadline"], rec["amount"], rec["amount_nature"], PRIORITY_WEIGHT, PRIORITY_QUALITY, payload_json,
                     geo.get("learning_region", ""), geo.get("location_region", ""), geo.get("address", ""), geo.get("city", ""), geo.get("postcode", ""), geo.get("basis", ""), float(geo.get("confidence", 0)), geo.get("source", ""), geo.get("geo_status", "unresolved"), "tracker_only", rec["procedure_type"], rec["stage_code"], rec["issue_outcome"], "", "", "",
                     rec["business_key"], rec["tracker_case_ref"], rec["device"], rec["task_current"], rec["deadline_kind"], rec["procedure_origin"], PRIORITY_LEVEL, 1, sfid, rec["content_hash"]),
                )
                sid = int(cur.lastrowid); used_ids.add(sid)
                events += _insert_priority_events(con, sid, fid, rec, filename)
                _refresh_mentions(con, sid, fid, rec, geo.get("learning_region", ""))
                inserted += 1

        # Rows absent from the new current export are not deleted. They remain auditable but
        # cease to be current operational instructions.
        placeholders = ",".join("?" for _ in used_ids) if used_ids else ""
        if used_ids:
            con.execute(f"UPDATE source_records SET is_current=0 WHERE source_name=? AND id NOT IN ({placeholders})", (PRIORITY_SOURCE, *sorted(used_ids)))
        else:
            con.execute("UPDATE source_records SET is_current=0 WHERE source_name=?", (PRIORITY_SOURCE,))

        reconcile_tracker_geography(con)
        con.execute("""UPDATE source_records AS s SET document_state='documented' WHERE source_name=? AND EXISTS (
            SELECT 1 FROM cases c JOIN documents d ON d.case_id=c.id
            WHERE c.family_id=s.family_id AND c.family_id IS NOT NULL AND c.validated=1
              AND (COALESCE(s.learning_region,'')='' OR c.learning_region=COALESCE(s.learning_region,'')))""", (PRIORITY_SOURCE,))
        con.execute("UPDATE source_files SET record_count=? WHERE id=?", (len(parsed["records"]), sfid))

    log("priority_tracker_synced", "source_file", str(sfid), {
        "filename": filename, "records": len(parsed["records"]), "inserted": inserted, "updated": updated,
        "unchanged": unchanged, "new_families": new_families, "events": events, "resolutions": resolutions,
    })
    return {
        "filename": filename, "source_file_id": sfid, "records": len(parsed["records"]), "priority": True,
        "inserted": inserted, "updated": updated, "unchanged": unchanged, "new_families": new_families,
        "events": events, "recognized": parsed.get("recognized", []), "sheets": parsed.get("sheets", 1),
        "resolutions": resolutions,
    }


def sync_seed_priority_tracker() -> Dict[str, Any]:
    path = ROOT / "seed" / "Suivi_operationnel_prioritaire.tsv"
    if not path.exists():
        return {"synced": False, "reason": "seed_missing"}
    result = ingest_priority_tracker(path.name, path.read_bytes())
    return {"synced": True, **result}


def priority_history(fid: str) -> List[Dict[str, Any]]:
    """Compact archived history for the dossier workspace."""
    with db() as con:
        items = [dict(r) for r in con.execute(
            """SELECT v.id,v.source_record_id,v.business_key,v.content_hash,v.archived_at,v.payload_json,s.tracker_case_ref,s.device
               FROM source_record_versions v JOIN source_records s ON s.id=v.source_record_id
               WHERE s.family_id=? ORDER BY v.archived_at DESC,v.id DESC LIMIT 100""", (fid,)
        ).fetchall()]
    out = []
    for x in items:
        try: payload = json.loads(x.pop("payload_json") or "{}")
        except Exception: payload = {}
        x["snapshot"] = payload
        out.append(x)
    return out
