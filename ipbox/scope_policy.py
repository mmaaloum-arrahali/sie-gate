"""Shared IP BOX portfolio perimeter, independent from motive classification.

Only structured fiscal-device fields establish a standalone CIR/CII dossier. Words in
problematic, comments or rejection motives never remove an IP BOX dossier or create
a second fiscal procedure. Original fields remain available for source traceability.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from functools import lru_cache
from typing import Any


def _key(value: Any) -> str:
    return _string_key(str(value or ''))


@lru_cache(maxsize=4096)
def _string_key(value: str) -> str:
    text = unicodedata.normalize('NFKD', value).lower()
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', text).strip()


@lru_cache(maxsize=2048)
def _device_classification(value: str) -> tuple:
    """Cache immutable string-derived facts; never cache a source/database row."""
    text = _key(value)
    devices = []
    if re.search(r'\b(?:ipb|ip\s*box)\b', text):
        devices.append('IP BOX')
    if re.search(r'\bcir\b|\bcredit\s+(?:d\s+)?impot\s+(?:a\s+la\s+)?recherche\b', text):
        devices.append('CIR')
    if re.search(r'\bcii\b|\bcredit\s+(?:d\s+)?impot\s+(?:a\s+l\s+)?innovation\b', text):
        devices.append('CII')
    in_scope = 'IP BOX' in devices or not devices
    return (in_scope, 'IP BOX' if in_scope else ' / '.join(devices), tuple(devices),
            tuple(d for d in devices if d != 'IP BOX'))


def classify_device(value: Any) -> dict:
    """Classify an explicit device label; absent legacy labels default to IP BOX."""
    value = str(value or '').strip()
    in_scope, device, devices, related = _device_classification(value)
    return {
        'in_scope': in_scope,
        'device': device,
        'devices': list(devices),
        'related_devices': list(related),
        'explicit': bool(devices),
        'raw_device': value,
    }


_DEVICE_FIELDS = ('device', 'dispositif', 'fiscal scheme', 'bu theme')
_FIELD_ALIASES = {'device':'device', 'dispositif':'dispositif',
                  'fiscal_scheme':'fiscal scheme', 'fiscal scheme':'fiscal scheme',
                  'BU/THEME':'bu theme', 'BU/THÈME':'bu theme', 'Dispositif':'dispositif'}


@lru_cache(maxsize=256)
def _device_field_keys(keys: tuple) -> tuple:
    """Resolve a source's column layout once while retaining last-alias precedence."""
    found = {}
    for key in keys:
        field = _FIELD_ALIASES.get(key)
        if field is None:
            if isinstance(key, str) and key.isascii():
                field = re.sub(r'[^a-z0-9]+', ' ', key.lower()).strip()
            else:
                field = _key(key)
        if field in _DEVICE_FIELDS:
            found[field] = key
    return tuple(found[field] for field in _DEVICE_FIELDS if field in found)


def _device_value(record: Mapping) -> str:
    for key in _device_field_keys(tuple(record)):
        value = record[key]
        if value is not None and str(value).strip():
            return str(value).strip()
    return ''


@lru_cache(maxsize=1024)
def _json_device_value(raw_json: str) -> str:
    try:
        raw = json.loads(raw_json)
    except (ValueError, TypeError):
        return ''
    return _raw_device_value(raw)


def _raw_device_value(raw: Any) -> str:
    if not isinstance(raw, Mapping):
        return ''
    value = _device_value(raw)
    extra = raw.get('raw_extra')
    return value or (_device_value(extra) if isinstance(extra, Mapping) else '')


def _record_device_value(record: Mapping) -> str:
    value = _device_value(record)
    if not value:
        raw = record.get('raw_json') or {}
        value = _json_device_value(raw) if isinstance(raw, str) else _raw_device_value(raw)
    if not value and isinstance(record.get('raw_extra'), Mapping):
        value = _device_value(record['raw_extra'])
    return value


def record_scope(record: Mapping | None) -> dict:
    """Recover the source's device even when old imports kept it only in raw_json."""
    record = record if isinstance(record, dict) else dict(record or {})
    return classify_device(_record_device_value(record))


def is_ipbox_record(record: Mapping | None) -> bool:
    record = record if isinstance(record, dict) else dict(record or {})
    return _device_classification(_record_device_value(record))[0]


def _is_cf_record(record: Mapping) -> bool:
    procedure = _key(record.get('procedure_type') or record.get('procedure_path'))
    if procedure in {'cf', 'controle fiscal', 'control', 'controle'}:
        return True
    if _key(record.get('stage_code')).startswith('cf '):
        return True
    return bool(re.search(r'\bcontrole fiscal\b|^cf\b', _key(record.get('status'))))


def related_cf_devices(record: Mapping | None) -> list[str]:
    """Related schemes are CF context only, never independent procedure lanes."""
    record = record if isinstance(record, dict) else dict(record or {})
    scope = _device_classification(_record_device_value(record))
    return list(scope[3]) if scope[0] and scope[3] and _is_cf_record(record) else []


def cf_scope_context(record: Mapping | None) -> dict:
    record = record if isinstance(record, dict) else dict(record or {})
    value = _record_device_value(record)
    scope = _device_classification(value)
    return {
        'devices': list(scope[3]) if scope[0] and scope[3] and _is_cf_record(record) else [],
        'source_record_id': record.get('id') or record.get('source_record_id'),
        'source_name': record.get('source_name') or record.get('source') or '',
        'raw_device': value,
    }
