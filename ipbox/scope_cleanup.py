"""Inspect and conservatively repair derived IP BOX scope, with an online backup.

This module deliberately does not import storage or initialize the application DB.
Original source records, raw source payloads, document proofs and motifs are kept.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path


AUTO_NOTE = "Montant issu du suivi Excel ; à confirmer par pièce"
SPLIT_TAG = "Périmètre IP BOX : remboursement IS isolé du CIR/CII selon le détail explicite du suivi"
_MONEY = r"\d+(?:[ .\u00a0\u202f]\d{3})*(?:,\d{1,2})?"
_REFUND_LINE = re.compile(
    rf"^\s*[-•*]?\s*(CIR|CII|IS|IP\s*BOX|IPB)\s+(20\d{{2}})\s+({_MONEY})\s*(?:€|EUR)\s*[,;:]?\s*(.*)$",
    re.I,
)


def _plain(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '')) if not unicodedata.combining(c)).lower()


def _amount(value):
    text = str(value or '').strip()
    text = re.sub(r"[€\s\u00a0\u202f]", '', text)
    if not re.fullmatch(r"\d+(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:\.\d{1,2})?", text):
        return None
    if ',' in text:
        text = text.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'\d{1,3}(?:\.\d{3})+', text):
        text = text.replace('.', '')
    try:
        return round(float(text), 2)
    except ValueError:
        return None


def explicit_ipbox_refund_split(record: dict) -> dict | None:
    """Return an exact same-year CIR/CII + IS refund split, or None.

    Input keys: comments, amount, fiscal_years. Original text remains untouched.
    Neither the presence of a CIR word nor an unitemized total is sufficient.
    """
    years = set(re.findall(r'\b20\d{2}\b', str(record.get('fiscal_years') or '')))
    if len(years) != 1:
        return None
    year = next(iter(years))
    entries = []
    for line in str(record.get('comments') or '').splitlines():
        match = _REFUND_LINE.match(line)
        if not match:
            continue
        scheme, stated_year, money, tail = match.groups()
        if stated_year != year or not re.match(r'(?:restitu|rembours)', _plain(tail)):
            return None
        value = _amount(money)
        if value is None or value <= 0:
            return None
        entries.append((scheme.upper().replace(' ', ''), value))
    credits = [x for x in entries if x[0] in ('CIR', 'CII')]
    ipbox = [x for x in entries if x[0] not in ('CIR', 'CII')]
    total = _amount(record.get('amount'))
    if len(credits) != 1 or len(ipbox) != 1 or total is None:
        return None
    if round(credits[0][1] + ipbox[0][1], 2) != total:
        return None
    return {'fiscal_year': year, 'total_amount': total, 'ipbox_amount': ipbox[0][1],
            'excluded_credit_amount': credits[0][1], 'excluded_credit_scheme': credits[0][0]}


def _dbpath(dbpath=None):
    return Path(dbpath or Path(__file__).resolve().parents[1] / 'data' / 'ipbox.db').resolve()


def _readonly(dbpath):
    con = sqlite3.connect(_dbpath(dbpath).as_uri() + '?mode=ro', uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def _rows(con, sql, params=()):
    return [dict(x) for x in con.execute(sql, params)]


def _auto_finance(record, note_key):
    return (record.get('source_type') == 'tracker'
            and record.get(note_key) == AUTO_NOTE
            and not record.get('source_case_id') and not record.get('document_id')
            and float(record.get('confidence') or 0) <= .65)


def _inspect(con):
    sources = _rows(con, 'SELECT * FROM source_records')
    by_id = {r['id']: r for r in sources}
    human_edits = set()
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'").fetchone():
        for audit in _rows(con, "SELECT entity_id,payload_json FROM audit_log WHERE event_type='financial_updated'"):
            try:
                payload = json.loads(audit.get('payload_json') or '{}')
                human_edits.add((audit['entity_id'], str(payload.get('year') or '')))
            except (ValueError, TypeError, AttributeError):
                continue
    devices = []
    splits = {}
    for source in sources:
        try:
            raw = json.loads(source.get('raw_json') or '{}')
        except (TypeError, ValueError):
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        extra = raw.get('raw_extra') or {}
        if not isinstance(extra, dict):
            extra = {}
        scheme = str(raw.get('device') or extra.get('BU/THEME') or extra.get('Dispositif') or extra.get('Thème') or '').strip()
        if not source.get('device') and re.search(r'\b(?:CIR|CII)\b', scheme, re.I) and re.search(r'\b(?:IPB|IP\s*BOX)\b', scheme, re.I):
            devices.append({'source_record_id': source['id'], 'device': scheme})
        split = explicit_ipbox_refund_split(source)
        if split:
            key = (source.get('family_id'), split['fiscal_year'])
            splits.setdefault(key, []).append({**split, 'evidence_source_record_id': source['id']})
    finance_splits = []
    for line in _rows(con, 'SELECT * FROM case_year_financials'):
        if (line['family_id'], line['fiscal_year']) in human_edits:
            continue
        candidates = splits.get((line['family_id'], line['fiscal_year']), [])
        if not candidates or not _auto_finance(line, 'amount_note'):
            continue
        unique = {(x['total_amount'], x['ipbox_amount'], x['excluded_credit_amount']) for x in candidates}
        if len(unique) != 1:
            continue
        split = candidates[0]
        total = split['total_amount']
        fields = ('is_gain_claimed', 'is_gain_accepted', 'is_gain_refunded')
        if any(float(line.get(k) or 0) != total for k in fields):
            continue
        if any(float(line.get(k) or 0) != 0 for k in ('is_gain_at_risk', 'is_gain_redressed')):
            continue
        refs = _rows(con, 'SELECT * FROM financial_sources WHERE financial_id=?', (line['id'],))
        if not refs or any(not _auto_finance(r, 'notes') or float(r.get('amount') or 0) != total for r in refs):
            continue
        pointer_ids = {r.get('source_record_id') for r in refs} | {line.get('source_record_id')}
        pointer_sources = [by_id.get(sid) for sid in pointer_ids]
        if any(not source or source['family_id'] != line['family_id']
               or set(re.findall(r'\b20\d{2}\b', str(source.get('fiscal_years') or ''))) != {line['fiscal_year']}
               or _amount(source.get('amount')) != total for source in pointer_sources):
            continue
        finance_splits.append({**split, 'financial_id': line['id'], 'family_id': line['family_id'],
                               'financial_source_ids': [r['id'] for r in refs],
                               'source_record_ids': sorted(pointer_ids)})
    return {'counts': {'legacy_devices': len(devices), 'finance_splits': len(finance_splits)},
            'legacy_devices': devices, 'finance_splits': finance_splits,
            'deletions': 0}


def inspect_cleanup(dbpath=None):
    """Read-only plan. Never initialize or migrate an application database."""
    with closing(_readonly(dbpath)) as con:
        con.execute('BEGIN')
        return _inspect(con)


def apply_cleanup(dbpath, backup_dir):
    """Apply a fresh guarded plan atomically, after a consistent SQLite backup."""
    dbpath = _dbpath(dbpath)
    con = sqlite3.connect(dbpath.as_uri() + '?mode=rw', uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    audit_path = None
    try:
        con.execute('BEGIN IMMEDIATE')
        report = _inspect(con)
        if not any(report['counts'].values()):
            con.rollback()
            return {**report, 'backup_path': None, 'audit_path': None, 'applied': False}
        destination = Path(backup_dir).resolve()
        destination.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup_path = destination / f'ipbox_before_scope_cleanup_{stamp}.db'
        audit_path = destination / f'scope_cleanup_{stamp}.json'
        with closing(_readonly(dbpath)) as original, closing(sqlite3.connect(backup_path)) as backup:
            original.backup(backup)
        before = {'source_records': [], 'case_year_financials': [], 'financial_sources': []}
        for device in report['legacy_devices']:
            sid = device['source_record_id']
            before['source_records'] += _rows(con, 'SELECT * FROM source_records WHERE id=?', (sid,))
            changed = con.execute("UPDATE source_records SET device=? WHERE id=? AND COALESCE(device,'')=''", (device['device'], sid)).rowcount
            if changed != 1:
                raise RuntimeError('Legacy device changed during scope cleanup')
        for split in report['finance_splits']:
            fid, total, amount = split['financial_id'], split['total_amount'], split['ipbox_amount']
            before['case_year_financials'] += _rows(con, 'SELECT * FROM case_year_financials WHERE id=?', (fid,))
            before['financial_sources'] += _rows(con, 'SELECT * FROM financial_sources WHERE financial_id=?', (fid,))
            note = f"{AUTO_NOTE}. {SPLIT_TAG} (suivi #{split['evidence_source_record_id']}; CIR/CII exclu : {split['excluded_credit_amount']:g} €)."
            changed = con.execute('''UPDATE case_year_financials SET is_gain_claimed=?,is_gain_accepted=?,is_gain_refunded=?,amount_note=?,updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND is_gain_claimed=? AND is_gain_accepted=? AND is_gain_refunded=? AND amount_note=?''',
                (amount, amount, amount, note, fid, total, total, total, AUTO_NOTE)).rowcount
            if changed != 1:
                raise RuntimeError('Financial values changed during scope cleanup')
            for fsid in split['financial_source_ids']:
                changed = con.execute('UPDATE financial_sources SET amount=?,notes=? WHERE id=? AND financial_id=? AND amount=? AND notes=?',
                                      (amount, note, fsid, fid, total, AUTO_NOTE)).rowcount
                if changed != 1:
                    raise RuntimeError('Financial source changed during scope cleanup')
        audit = {'applied_at_utc': dt.datetime.now(dt.timezone.utc).isoformat(), 'database': str(dbpath),
                 'backup_path': str(backup_path), 'backup_sha256': hashlib.sha256(backup_path.read_bytes()).hexdigest(),
                 'report': report, 'before': before}
        audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'").fetchone():
            con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('ipbox_scope_cleanup','database','scope',?)",
                        (json.dumps({'report': report, 'backup_path': str(backup_path), 'audit_path': str(audit_path)}, ensure_ascii=False),))
        con.commit()
        return {**report, 'backup_path': str(backup_path), 'audit_path': str(audit_path), 'applied': True}
    except BaseException:
        con.rollback()
        if audit_path and audit_path.exists():
            audit_path.unlink()
        raise
    finally:
        con.close()
