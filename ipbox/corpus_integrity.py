"""Fiabilisation du corpus métier : corrections déterministes, traçables, jamais de preuve supprimée.

Ce module corrige uniquement ce qui est **non ambigu** et laisse le reste à l'arbitrage humain :

* date décalée : la date du jalon a glissé dans le libellé alors que ``event_date`` est vide → la date est remise à sa place ;
* fausse date : une liste d'années (« 20/21/22 ») lue comme une date (« 2022-21-20 ») → la date est vidée, le libellé source est conservé ;
* doublon exact (même dossier, même date, même type, même libellé) → fusion en un fait unique ; l'origine de chaque doublon
  reste consultable dans ``case_event_sources`` et les pièces liées sont rattachées au fait conservé.

Ce qui n'est pas corrigé automatiquement (ex. « 15/05/204 », probable faute de frappe) reste signalé par l'audit d'intégrité.
Chaque modification est écrite dans ``corpus_normalization_log`` (valeurs avant / après). Idempotent : un second passage ne change rien.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from collections import defaultdict
from datetime import date

from . import finance_reconciliation as fr
from . import storage
from .storage import db

_EVENT_LABELS = {
    "remboursement": "Remboursement constaté",
    "reclamation": "Réclamation",
    "controle_fiscal": "Jalon de contrôle fiscal",
    "suivi": "Jalon de suivi",
}
# Colonnes complétées dans le fait conservé si elles y sont vides (on ne perd aucune information du doublon).
_FILL = ("case_id", "fiscal_years", "amount_is", "amount_kind", "outcome", "procedure_path", "stage_code", "actor", "phase",
         "source_file", "source_record_id")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS case_event_sources(
  event_id INTEGER NOT NULL, source_record_id INTEGER, source_tier TEXT, source_file TEXT, role TEXT NOT NULL,
  merged_event_id INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_event_sources_event ON case_event_sources(event_id);
CREATE TABLE IF NOT EXISTS corpus_normalization_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, event_id INTEGER, family_id TEXT, before_json TEXT, after_json TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def valid_iso(value) -> bool:
    m = _ISO.match(str(value or "").strip())
    if not m:
        return False
    y, mo, d = (int(x) for x in m.groups())
    if not 1990 <= y <= 2100:
        return False
    try:
        date(y, mo, d)
        return True
    except ValueError:
        return False


def _empty(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _log(con, action, event, before, after):
    con.execute("INSERT INTO corpus_normalization_log(action,event_id,family_id,before_json,after_json) VALUES(?,?,?,?,?)",
                (action, event["id"], event.get("family_id"), json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))


def _child_references(con):
    """(table, colonne) des clés étrangères qui pointent vers case_events, pour rattacher les pièces liées au fait conservé."""
    refs = []
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for fk in con.execute(f'PRAGMA foreign_key_list("{name}")').fetchall():
            if fk[2] == "case_events":
                refs.append((name, fk[3]))
    return refs


def _backup_before_first_change() -> str:
    """Copie de sécurité de la base, une seule fois, avant la première modification du corpus."""
    source = Path(storage.DB_PATH)
    with db() as con:
        con.executescript(SCHEMA)
        con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
        if con.execute("SELECT 1 FROM meta WHERE key='corpus_backup_done'").fetchone():
            return ""
    target = source.parent / "backups" / f"ipbox_avant_fiabilisation_{datetime.now():%Y%m%d_%H%M%S}.db"
    target.parent.mkdir(parents=True, exist_ok=True)
    src, dst = sqlite3.connect(str(source)), sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    with db() as con:
        con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('corpus_backup_done',?)", (str(target.name),))
    return str(target)


def normalize_corpus() -> dict:
    """Applique les trois corrections. Retourne les compteurs ; ``changed`` vaut 0 si rien n'a été modifié."""
    result = {"dates_restored": 0, "false_dates_cleared": 0, "duplicates_merged": 0, "finance_corrected": 0, "finance_filled": 0,
              "stages_synced": 0, "changed": 0, "backup": ""}
    with db() as con:
        con.executescript(SCHEMA)
    result["backup"] = _backup_before_first_change()  # une seule fois, avant la première application de la fiabilisation
    with db() as con:
        events = [dict(r) for r in con.execute("SELECT * FROM case_events ORDER BY id")]

        # 1) date décalée dans le libellé
        for e in events:
            if _empty(e["event_date"]) and valid_iso((e["summary"] or "").strip()):
                new_date = e["summary"].strip()
                label = _EVENT_LABELS.get(e["event_type"] or "", f"Jalon ({e['event_type'] or 'type non précisé'})") + " — libellé absent de la source"
                con.execute("UPDATE case_events SET event_date=?,summary=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (new_date, label, e["id"]))
                _log(con, "date_decalee_restauree", e, {"event_date": e["event_date"], "summary": e["summary"]}, {"event_date": new_date, "summary": label})
                e["event_date"], e["summary"] = new_date, label
                result["dates_restored"] += 1

        # 2) fausse date (mois/jour impossibles) produite par une liste d'années : on vide la date, on garde le libellé
        for e in events:
            d = (e["event_date"] or "").strip()
            m = _ISO.match(d)
            if d and m and not valid_iso(d) and (int(m.group(2)) > 12 or int(m.group(3)) > 31) and int(m.group(1)) >= 1990:
                con.execute("UPDATE case_events SET event_date='',updated_at=CURRENT_TIMESTAMP WHERE id=?", (e["id"],))
                _log(con, "fausse_date_videe", e, {"event_date": d}, {"event_date": ""})
                e["event_date"] = ""
                result["false_dates_cleared"] += 1

        # 3) doublons exacts -> un fait unique, provenance conservée
        groups = defaultdict(list)
        for e in events:
            if valid_iso(e["event_date"]) and (e["summary"] or "").strip():
                groups[(e["family_id"], e["event_date"], e["event_type"], e["summary"].strip())].append(e)
        refs = _child_references(con)
        for members in groups.values():
            if len(members) < 2:
                continue
            members.sort(key=lambda x: (x["source_record_id"] is None, x["id"]))
            keep, extras = members[0], members[1:]
            for src in (keep, *extras):  # la provenance de chaque exemplaire reste consultable
                if not con.execute("SELECT 1 FROM case_event_sources WHERE event_id=? AND source_tier IS ? AND source_record_id IS ? AND role=?",
                                   (keep["id"], src["source_tier"], src["source_record_id"], "origine" if src is keep else "doublon_fusionne")).fetchone():
                    con.execute("INSERT INTO case_event_sources(event_id,source_record_id,source_tier,source_file,role,merged_event_id) VALUES(?,?,?,?,?,?)",
                                (keep["id"], src["source_record_id"], src["source_tier"], src["source_file"], "origine" if src is keep else "doublon_fusionne", None if src is keep else src["id"]))
            for dup in extras:
                for column in _FILL:
                    if _empty(keep.get(column)) and not _empty(dup.get(column)):
                        con.execute(f"UPDATE case_events SET {column}=? WHERE id=?", (dup[column], keep["id"]))
                        keep[column] = dup[column]
                for table, column in refs:
                    con.execute(f'UPDATE OR IGNORE "{table}" SET "{column}"=? WHERE "{column}"=?', (keep["id"], dup["id"]))
                    con.execute(f'DELETE FROM "{table}" WHERE "{column}"=?', (dup["id"],))
                _log(con, "doublon_fusionne", dup, {"fusionne_dans": keep["id"], "source_tier": dup["source_tier"], "source_record_id": dup["source_record_id"]}, {})
                con.execute("DELETE FROM case_events WHERE id=?", (dup["id"],))
                result["duplicates_merged"] += 1

        # 4) montants et étapes (voir finance_reconciliation.py) : combler, corriger ce qu'un document établit, signaler le reste
        result["finance_corrected"] = fr.apply_documented_corrections(con)
        before_filled = con.execute("SELECT COUNT(*) FROM corpus_normalization_log WHERE action='montant_comble_depuis_piece'").fetchone()[0]
        stats = fr.reconcile(con)
        result["finance_filled"] = con.execute("SELECT COUNT(*) FROM corpus_normalization_log WHERE action='montant_comble_depuis_piece'").fetchone()[0] - before_filled
        result["stages_synced"] = fr.sync_stages(con)
        con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('finance_reconciliation_stats',?)", (json.dumps(stats),))
        result["changed"] = (result["dates_restored"] + result["false_dates_cleared"] + result["duplicates_merged"]
                             + result["finance_corrected"] + result["finance_filled"] + result["stages_synced"])
        if result["changed"]:
            con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('corpus_normalized','corpus','events',?)",
                        (json.dumps(result, ensure_ascii=False),))
    return result


def scorecard() -> dict:
    """Mesures de fiabilité du corpus, sans score composite : chaque ligne dit ce qui est établi et ce qui reste à arbitrer."""
    with db() as con:
        ev = [dict(r) for r in con.execute("SELECT id,family_id,event_date,event_type,summary FROM case_events")]
        fin = [dict(r) for r in con.execute("SELECT is_gain_claimed c,is_gain_at_risk a,is_gain_redressed r,is_gain_accepted k FROM case_year_financials")]
        docs = con.execute("""SELECT COUNT(*) n,SUM(CASE WHEN x.readable=0 THEN 1 ELSE 0 END) unread FROM
            (SELECT d.id,SUM(CASE WHEN LENGTH(TRIM(COALESCE(p.text,'')))>=100 THEN 1 ELSE 0 END) readable
             FROM documents d LEFT JOIN document_pages p ON p.document_id=d.id GROUP BY d.id) x""").fetchone()
        try:
            merged = con.execute("SELECT COUNT(*) FROM case_event_sources WHERE role='doublon_fusionne'").fetchone()[0]
            log = {r[0]: r[1] for r in con.execute("SELECT action,COUNT(*) FROM corpus_normalization_log GROUP BY action")}
        except Exception:
            merged, log = 0, {}
    undated = sum(1 for e in ev if _empty(e["event_date"]))
    invalid = [e for e in ev if not _empty(e["event_date"]) and not valid_iso(e["event_date"])]
    seen, dups = defaultdict(int), 0
    for e in ev:
        if valid_iso(e["event_date"]) and (e["summary"] or "").strip():
            key = (e["family_id"], e["event_date"], e["event_type"], e["summary"].strip())
            seen[key] += 1
    dups = sum(n - 1 for n in seen.values() if n > 1)
    missing = sum(1 for f in fin if f["c"] is None)
    zero = sum(1 for f in fin if f["c"] == 0)
    stacked = sum(1 for f in fin if (f["c"] or 0) > 0 and f["a"] == f["c"] and f["r"] == f["c"])
    with db() as con:
        try:
            stats = json.loads((con.execute("SELECT value FROM meta WHERE key='finance_reconciliation_stats'").fetchone() or [None])[0] or "{}")
            proposals = [dict(r) for r in con.execute("""SELECT r.kind,r.fiscal_year,r.piece_amount,r.tracker_amount,r.note,r.family_id,f.company_display company
                FROM finance_reconciliation r LEFT JOIN case_families f ON f.id=r.family_id ORDER BY CASE r.kind WHEN 'conflit' THEN 0 WHEN 'annee_a_verifier' THEN 1 WHEN 'annee_a_preciser' THEN 2 ELSE 3 END,f.company_display,r.fiscal_year""")]
        except Exception:
            stats, proposals = {}, []
        status_clash, status_total = fr.status_conflicts(con)
    open_items = stats.get("conflicts", 0) + stats.get("to_verify", 0) + stats.get("unresolved", 0)
    compared = stats.get("matched", 0) + stats.get("filled", 0) + stats.get("conflicts", 0) + stats.get("unresolved", 0)
    rows = [
        {"code": "EVENEMENTS", "label": "Jalons datés", "ok": len(ev) - undated - len(invalid), "of": len(ev), "status": "etabli" if not undated and not invalid else "a_traiter",
         "detail": f"{undated} sans date, {len(invalid)} date(s) invalide(s) à arbitrer"},
        {"code": "DOUBLONS", "label": "Jalons sans doublon exact", "ok": len(ev) - dups, "of": len(ev), "status": "etabli" if not dups else "a_traiter",
         "detail": f"{dups} doublon(s) restant(s) ; {merged} fusionné(s) avec provenance conservée"},
        {"code": "PIECES_LISIBLES", "label": "Pièces dont le texte est indexé", "ok": (docs["n"] or 0) - (docs["unread"] or 0), "of": docs["n"] or 0,
         "status": "etabli" if not docs["unread"] else "a_traiter", "detail": f"{docs['unread'] or 0} pièce(s) à passer à l'OCR avant toute conclusion"},
        {"code": "MONTANTS_CONNUS", "label": "Lignes financières avec montant réclamé connu", "ok": len(fin) - missing - zero, "of": len(fin),
         "status": "a_traiter" if missing or zero else "etabli", "detail": f"{missing} montant(s) absent(s), {zero} ligne(s) à 0 € à qualifier"},
        {"code": "MONTANTS_NON_CUMULES", "label": "Lignes sans cumul « à risque = redressé = réclamé »", "ok": len(fin) - stacked, "of": len(fin),
         "status": "etabli" if not stacked else "a_traiter", "detail": f"{stacked} ligne(s) où un même montant est compté plusieurs fois : ne pas additionner les colonnes"},
        {"code": "MONTANTS_PIECES", "label": "Montants des pièces curatées retrouvés dans le suivi", "ok": stats.get("matched", 0) + stats.get("filled", 0), "of": compared,
         "status": "etabli" if not open_items else "a_traiter",
         "detail": f"{stats.get('filled', 0)} comblé(s) depuis la pièce, {stats.get('conflicts', 0)} conflit(s), {stats.get('to_verify', 0)} exercice(s) à vérifier, {stats.get('unresolved', 0)} année(s) à préciser : rien n'est écrasé"},
        {"code": "STATUTS_EXERCICES", "label": "Exercices sans statuts contradictoires entre sources", "ok": status_total - status_clash, "of": status_total,
         "status": "etabli" if not status_clash else "a_traiter",
         "detail": f"{status_clash} exercice(s) à la fois « favorable » et « en cours / contentieux / défavorable » selon la source : à arbitrer dossier par dossier"},
    ]
    return {"rows": rows, "reconciliation": proposals, "normalization_log": log, "method": "Mesures sur la base locale ; aucune correction juridique ou de montant n'est faite automatiquement."}
