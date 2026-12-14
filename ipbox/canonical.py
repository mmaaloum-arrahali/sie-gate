from __future__ import annotations

"""Canonicalization helpers for noisy tracker/document histories.

Raw source rows and raw events are deliberately preserved in SQLite for auditability.
The functions in this module build a *presentation / analytics layer* that collapses
multiple exports of the same operational fact without deleting anything.
"""

import re
from datetime import date
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Tuple
from .admin_units import form_entity
from .scope_policy import is_ipbox_record, record_scope


def norm_text(value: Any) -> str:
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("’", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def key_text(value: Any) -> str:
    s = norm_text(value)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def year_tokens(value: Any) -> List[str]:
    return sorted(set(re.findall(r"(?<!\d)(20\d{2})(?!\d)", str(value or ""))))


def _valid_iso(year: int, month: int, day: int) -> str:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def parse_date(value: Any) -> str:
    """Première date réelle du texte (AAAA-MM-JJ ou JJ/MM/AAAA). Une suite d'années comme « 2019-20-21 » n'est pas une date."""
    s = str(value or "")
    for m in re.finditer(r"(?<!\d)(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", s):
        iso = _valid_iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if iso:
            return iso
    for m in re.finditer(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})(?!\d)", s):
        iso = _valid_iso(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if iso:
            return iso
    return ""


def clean_comment(value: Any, max_len: int = 280) -> str:
    """Remove tracker noise without changing the underlying source value."""
    s = re.sub(r"\s+", " ", str(value or "")).strip(" -;|\t\n")
    if not s:
        return ""
    # Date prefixes are already displayed in a dedicated date chip.
    s = re.sub(r"^\s*(?:le\s+)?\d{1,2}[-/.]\d{1,2}[-/.]20\d{2}\s*[:;\-–—]\s*", "", s, flags=re.I)
    # Very common tracker prefixes that add no informational value.
    s = re.sub(r"^(?:statut|commentaire|note|suivi|maj|mise à jour)\s*[:;\-–—]\s*", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    # Obvious keyboard/test fillers are tracker noise, not a business problematic.
    k=key_text(s)
    if k in {'azertyuiop','qwertyuiop','asdfghjkl','qsdfghjklm'}:
        return ''
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def clean_label(value: Any, max_len: int = 120) -> str:
    """Normalize a label for display without altering the raw source value.

    This is deliberately conservative: whitespace/punctuation noise and obvious spreadsheet
    artifacts are removed, while business wording is preserved.
    """
    s = str(value or "").replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip(" ;|\t")
    if not s:
        return ""
    s = re.sub(r"^[\-–—:;]+\s*", "", s)
    s = re.sub(r"\s*[|;]+\s*$", "", s)
    # Excel stringified null-like values must never appear as business labels.
    if key_text(s) in {"nan", "none", "null", "n a", "na", "n/a", "0 0"}:
        return ""
    # Keep acronyms intact; only de-shout long all-caps phrases.
    letters = [c for c in s if c.isalpha()]
    if len(letters) >= 12 and s.upper() == s and not re.fullmatch(r"[A-Z0-9 /&+.'’_-]{1,12}", s):
        s = s[:1].upper() + s[1:].lower()
    return s[:max_len].rstrip() + ("…" if len(s) > max_len else "")


def clean_administration(value: Any) -> str:
    s = clean_label(value, 140)
    if not s:
        return ""
    return form_entity('service', value)['name']



def _num_key(value: Any) -> str:
    s = str(value or "").replace("\u00a0", " ").replace(" ", "").replace(",", ".")
    try:
        return f"{float(s):.2f}"
    except Exception:
        return key_text(value)


def canonical_source_records(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collapse exact operational duplicates coming from several tracking exports.

    Identity intentionally includes the fiscal year, status, administration and amount.
    Different comments are merged as source notes rather than shown as duplicate rows.
    """
    groups: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for r0 in records or []:
        r = dict(r0)
        if not is_ipbox_record(r):
            continue
        if r.get('comments_override') is not None:
            r['comments_original']=r.get('comments')
            r['comments']=r['comments_override']
        years = tuple(year_tokens(r.get("fiscal_years")))
        k = (
            r.get("family_id") or "",
            tuple(record_scope(r)['devices'] or ['IP BOX']),
            years,
            key_text(r.get("status")),
            key_text(r.get("administration")),
            _num_key(r.get("amount")),
            key_text(r.get("amount_nature")),
            key_text(r.get("procedure_type")),
            key_text(r.get("stage_code")),
        )
        groups[k].append(r)
    out: List[Dict[str, Any]] = []
    for items in groups.values():
        # Prefer a row with richer comments/problematic and explicit date.
        items = sorted(
            items,
            key=lambda r: (
                int(r.get("is_current") if r.get("is_current") is not None else 1),
                int(r.get("source_priority") or 0),
                bool(r.get("lastdate")),
                len(str(r.get("problematic") or "")),
                len(str(r.get("comments") or "")),
                float(r.get("evidence_weight") or 0),
            ),
            reverse=True,
        )
        base = dict(items[0])
        base["raw_ids"] = [int(x["id"]) for x in items if x.get("id") is not None]
        base["source_count"] = len(items)
        base["source_names"] = sorted({str(x.get("source_name") or "").strip() for x in items if x.get("source_name")})
        comments = []
        probs = []
        for x in items:
            c = clean_comment(x.get("comments"))
            p = clean_comment(x.get("problematic"))
            if c and key_text(c) not in {key_text(v) for v in comments}:
                comments.append(c)
            if p and key_text(p) not in {key_text(v) for v in probs}:
                probs.append(p)
        base["comments_clean"] = " · ".join(comments[:3])
        base["problematic_clean"] = " · ".join(probs[:3])
        base["status_display"] = clean_label(base.get("status") or base.get("stage_code") or base.get("procedure_type") or "Suivi")
        base["administration_display"] = clean_administration(base.get("administration"))
        base["tribunal_display"] = clean_label(base.get("tribunal"))
        out.append(base)
    # V8.9 second pass: trackers often repeat the *same procedural fact* once per fiscal
    # year. Keep annual raw rows for audit/finance, but show one multi-year fact when all
    # non-year semantics are strictly identical. Different amounts/dates/comments/stages stay separate.
    annual_groups: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for r in out:
        sig=(
            r.get("family_id") or "", tuple(record_scope(r)['devices'] or ['IP BOX']),
            key_text(r.get("status")), key_text(r.get("administration")),
            _num_key(r.get("amount")), key_text(r.get("amount_nature")), key_text(r.get("procedure_type")),
            key_text(r.get("stage_code")), key_text(r.get("issue_outcome")), key_text(r.get("tribunal")),
            parse_date(r.get("lastdate")), parse_date(r.get("deadline")), parse_date(r.get("claim_date")),
            parse_date(r.get("refund_date")), key_text(r.get("comments_clean") or r.get("comments")),
            key_text(r.get("problematic_clean") or r.get("problematic")),
        )
        annual_groups[sig].append(r)
    merged=[]
    for items in annual_groups.values():
        base=dict(items[0])
        yrs=sorted({y for x in items for y in year_tokens(x.get("fiscal_years"))})
        rawids=sorted({int(i) for x in items for i in (x.get("raw_ids") or ([x.get("id")] if x.get("id") is not None else []))})
        names=sorted({n for x in items for n in (x.get("source_names") or ([x.get("source_name")] if x.get("source_name") else [])) if n})
        if yrs:
            base["fiscal_years"]=" · ".join(yrs)
            base["fiscal_year_list"]=yrs
        base["raw_ids"]=rawids
        base["source_count"]=len(rawids)
        base["annual_repeat_count"]=max(0,len(items)-1)
        base["source_names"]=names
        merged.append(base)
    merged.sort(key=lambda r: (str(r.get("fiscal_years") or ""), str(r.get("lastdate") or ""), int(r.get("id") or 0)))
    return merged


def _summary_signature(text: Any) -> str:
    s = key_text(clean_comment(text, max_len=800))
    s = re.sub(r"\b(?:20\d{2}|\d{1,2})\b", " ", s)
    s = re.sub(r"\b(?:eur|euros?|k eur|ke|k€)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def text_similarity(a: Any, b: Any) -> float:
    a = _summary_signature(a)
    b = _summary_signature(b)
    if not a or not b:
        return 1.0 if not a and not b else 0.0
    sa, sb = set(a.split()), set(b.split())
    jac = len(sa & sb) / max(1, len(sa | sb))
    seq = SequenceMatcher(None, a, b).ratio()
    return max(jac, seq)


def merge_event_group(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    items = [dict(x) for x in items]
    # Human edits and documented rows are preferred as the visible representative.
    def rank(x):
        return (
            1 if x.get("source_tier") == "human_edit" else 0,
            1 if x.get("documents") else 0,
            bool(x.get("event_date")),
            len(str(x.get("summary") or "")),
            float(x.get("confidence") or 0),
        )
    base = dict(max(items, key=rank))
    raw_ids, source_record_ids, source_group_ids = set(), set(), set()
    dates = set()
    for x in items:
        for rid in (x.get("raw_event_ids") or ([x.get("id")] if x.get("id") is not None else [])):
            if rid is not None: raw_ids.add(int(rid))
        for sid in (x.get("source_record_ids") or ([x.get("source_record_id")] if x.get("source_record_id") else [])):
            if sid: source_record_ids.add(int(sid))
        for sg in (x.get("source_group_ids") or ([x.get("source_group_id")] if x.get("source_group_id") else [])):
            if sg: source_group_ids.add(str(sg))
        for d in (x.get("date_variants") or ([x.get("event_date")] if x.get("event_date") else [])):
            if d: dates.add(str(d))
    ids = sorted(raw_ids)
    base["raw_event_ids"] = ids
    candidates=sorted({c for x in items for c in (x.get("classification_candidates") or [])})
    if candidates:base["classification_candidates"]=candidates
    if any(x.get("classification_review_required") for x in items):base["classification_review_required"]=True
    base["source_record_ids"] = sorted(source_record_ids)
    base["source_group_ids"] = sorted(source_group_ids)
    base["duplicate_count"] = max(0, len(ids) - 1)
    base["source_count"] = len(ids)
    dates = sorted(dates)
    base["date_variants"] = dates
    base["date_conflict"] = len(dates) > 1
    # Union fiscal years and source metadata.
    yrs = set()
    probs, statuses, admins, actors, summaries = [], [], [], [], []
    docs = []
    for x in items:
        yrs.update(year_tokens(x.get("fiscal_years")))
        for field, target in [
            ("source_problematic", probs),
            ("source_status", statuses),
            ("source_administration", admins),
            ("actor", actors),
        ]:
            v = clean_comment(x.get(field))
            if v and key_text(v) not in {key_text(z) for z in target}:
                target.append(v)
        variants=x.get("summary_variants") or [x.get("summary_clean") or x.get("summary")]
        for vv in variants:
            sm = clean_comment(vv)
            if sm and all(text_similarity(sm, z) < 0.86 for z in summaries):
                summaries.append(sm)
        for d in x.get("documents") or []:
            if d.get("id") not in {z.get("id") for z in docs}:
                docs.append(d)
    if yrs:
        base["fiscal_years"] = ", ".join(sorted(yrs))
    base["source_problematic"] = " · ".join(probs[:4])
    base["source_status"] = " · ".join(statuses[:4])
    base["source_administration_variants"] = admins
    base["source_administration"] = " · ".join(admins[:3])
    base["actor"] = actors[0] if actors else base.get("actor") or ""
    base["summary_clean"] = summaries[0] if summaries else clean_comment(base.get("summary"))
    base["summary_variants"] = summaries[:4]
    base["documents"] = docs
    return base


def canonicalize_events(events: Iterable[Dict[str, Any]], classifier=None) -> List[Dict[str, Any]]:
    """Collapse tracker duplicates while retaining repeated legitimate procedural rounds.

    `classifier` may return {process_type, stage_code}. These fields become part of the
    duplicate identity, which prevents e.g. a DIC and an RPC on the same date from being
    collapsed together.
    """
    prepared: List[Dict[str, Any]] = []
    for x0 in events or []:
        x = dict(x0)
        if not x.get("event_date"):
            x["event_date"] = parse_date(" ".join(str(x.get(k) or "") for k in ("summary", "phase", "source_status")))
        if classifier:
            meta = classifier(x) or {}
            x.update({k: v for k, v in meta.items() if v is not None})
        x["summary_clean"] = clean_comment(x.get("summary"))
        prepared.append(x)

    # A physical action can be labelled as « TA » in one tracker and « suivi » in
    # another. Identity therefore precedes the procedural classifier. Never rely on
    # the *source row's phase* to decide whether two identical dated facts differ.
    factual: Dict[Tuple[str,str],List[Dict[str,Any]]] = defaultdict(list)
    for x in prepared:
        dat = parse_date(x.get("event_date"))
        meaning = key_text(x.get("summary_clean") or x.get("summary"))
        if dat and len(meaning) >= 10:
            factual[(dat, meaning)].append(x)
        else:
            factual[(str(x.get("id") or id(x)),"")].append(x)
    canonical_inputs=[]
    for same_fact in factual.values():
        if len(same_fact)==1:
            canonical_inputs.append(same_fact[0]);continue
        combined=merge_event_group(same_fact)
        classifications={(i.get("process_type"),i.get("stage_code_canonical")) for i in same_fact}
        combined["classification_candidates"]=sorted({f"{a}:{b}" for a,b in classifications})
        combined["classification_review_required"]=len(classifications)>1
        if len(classifications)>1 and classifier:
            # Reclassification relies on the fact alone, never on an inherited TA/CF
            # title, source status, or tracker lane.
            neutral={"summary":combined.get("summary_clean") or "", "event_type":"",
                     "phase":"","source_status":"","source_problematic":""}
            combined.update(classifier(neutral))
        canonical_inputs.append(combined)

    # Text similarity rather than mere shared date and stage is required. A single
    # day can legitimately contain a decision AND a request in the same lane.
    buckets: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for x in canonical_inputs:
        k = (x.get("process_type") or key_text(x.get("procedure_path")),
             x.get("stage_code_canonical") or key_text(x.get("event_type")),
             parse_date(x.get("event_date")) or "")
        buckets[k].append(x)

    merged: List[Dict[str, Any]] = []
    for bucket_key, items in buckets.items():
        clusters: List[List[Dict[str, Any]]] = []
        for item in items:
            text=item.get("summary_clean") or item.get("summary") or ""
            placed=False
            for cl in clusters:
                other=cl[0].get("summary_clean") or cl[0].get("summary") or ""
                same_text=key_text(text)==key_text(other)
                if same_text or (text and other and text_similarity(text,other)>=0.91):
                    cl.append(item);placed=True;break
            if not placed: clusters.append([item])
        merged.extend(merge_event_group(cl) if len(cl)>1 else cl[0] for cl in clusters)

    # Second pass: the same operational source can be present in two tracker exports
    # with conflicting update dates. We merge only if the canonical source group overlaps
    # *and* the raw source rows are different. This keeps legitimate repeated rounds from
    # one source row (e.g. OC1 then OC2) as separate occurrences.
    stage_buckets: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for x in merged:
        stage_buckets[(x.get("process_type"), x.get("stage_code_canonical"))].append(x)
    merged2: List[Dict[str, Any]] = []
    for items in stage_buckets.values():
        n=len(items); parent=list(range(n))
        def find(i):
            while parent[i]!=i:
                parent[i]=parent[parent[i]]; i=parent[i]
            return i
        def union(a,b):
            ra,rb=find(a),find(b)
            if ra!=rb: parent[rb]=ra
        for i in range(n):
            ig=set(items[i].get("source_group_ids") or []); ir=set(items[i].get("source_record_ids") or [])
            if not ig: continue
            for j in range(i+1,n):
                jg=set(items[j].get("source_group_ids") or []); jr=set(items[j].get("source_record_ids") or [])
                if not jg or not (ig & jg) or (ir & jr): continue
                a=items[i].get("summary_clean") or items[i].get("summary") or ""
                b=items[j].get("summary_clean") or items[j].get("summary") or ""
                sa,sb=_summary_signature(a),_summary_signature(b)
                if (not sa and not sb) or text_similarity(a,b)>=0.86:
                    union(i,j)
        comps: Dict[int,List[Dict[str,Any]]]=defaultdict(list)
        for i,item in enumerate(items): comps[find(i)].append(item)
        merged2.extend(merge_event_group(cl) for cl in comps.values())
    merged=merged2
    merged.sort(key=lambda x: (x.get("event_date") or "9999-99-99", int(x.get("id") or 0)))
    return merged
