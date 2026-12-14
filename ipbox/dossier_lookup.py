"""Read-only identity check before opening a new dossier.

This deliberately does not call the importer, identity reconciliation, or any
external company directory. A suggestion is never proof of legal identity.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing
from difflib import SequenceMatcher

from . import storage
from .procedure_truth import validated_document_years
from .scope_policy import is_ipbox_record


def _text(value, field: str, limit: int) -> str:
    if value is None:
        return ''
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'Le champ {field} est invalide.')
    return re.sub(r'\s+', ' ', value).strip()


def _name(value: str) -> str:
    # Keep GROUP/GROUPE, parenthetical and composite entity labels. seed.norm_company
    # is an import key and intentionally loses distinctions unsuitable for this check.
    text = unicodedata.normalize('NFKD', value.upper())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r'[^A-Z0-9]+', ' ', text)
    text = re.sub(r'\b(?:SASU|SAS|SARL|EURL|SA|SOCIETE)\b', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def _siren(value: str) -> str:
    return re.sub(r'\D', '', value)


def _query(company, siren, exclude_family_id) -> dict:
    return {'company': _text(company, 'société', 300),
            'siren': _siren(_text(siren, 'SIREN', 50)),
            'exclude_family_id': _text(exclude_family_id, 'dossier', 100)}


def _records(connection, sql: str, params=()) -> list[dict]:
    cursor = connection.execute(sql, params)
    names = [field[0] for field in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _unique(values) -> str:
    items = {str(value or '').strip() for value in values if str(value or '').strip()}
    return next(iter(items)) if len(items) == 1 else ''


def _metadata(connection, matches: list[dict]) -> None:
    if not matches:
        return
    ids = [match['family_id'] for match in matches]
    placeholders = ','.join('?' for _ in ids)
    cases = defaultdict(list)
    sources = defaultdict(list)
    years = defaultdict(set)
    for row in _records(connection, f'''SELECT family_id,fiscal_years,learning_region,sie,validated
                        FROM cases WHERE family_id IN ({placeholders})''', ids):
        cases[row['family_id']].append(row)
        years[row['family_id']].update(validated_document_years(row['fiscal_years']))
    for row in _records(connection, f'''SELECT family_id,fiscal_years,learning_region,administration,
                        is_current,device,raw_json FROM source_records
                        WHERE family_id IN ({placeholders}) AND COALESCE(is_current,1)=1''', ids):
        if is_ipbox_record(row):
            sources[row['family_id']].append(row)
            years[row['family_id']].update(validated_document_years(row['fiscal_years']))
    for table, column in [('case_events', 'fiscal_years'), ('case_year_financials', 'fiscal_year')]:
        for row in _records(connection, f'SELECT family_id,{column} AS years FROM {table} WHERE family_id IN ({placeholders})', ids):
            years[row['family_id']].update(validated_document_years(row['years']))
    for match in matches:
        fid = match['family_id']
        reviewed = [row for row in cases[fid] if row['validated']]
        match['region'] = (match['region'] or _unique(r['learning_region'] for r in reviewed)
                           or ('' if any(r['learning_region'] for r in reviewed)
                               else _unique(r['learning_region'] for r in sources[fid])))
        match['sie'] = (match['sie'] or _unique(r['sie'] for r in reviewed)
                        or ('' if any(r['sie'] for r in reviewed)
                            else _unique(r['administration'] for r in sources[fid])))
        match['years'] = sorted(years[fid])


def _search(connection, query: dict) -> dict:
    name = _name(query['company'])
    siren = query['siren'] if len(query['siren']) == 9 else ''
    result = {'state': 'checked' if len(name.replace(' ', '')) >= 2 or siren else 'needs_input',
              'query': query, 'company': query['company'], 'siren': query['siren'],
              'matches': [], 'exact_count': 0, 'suggestion_count': 0}
    if result['state'] == 'needs_input':
        return result
    families = _records(connection, 'SELECT id,company_display,siren,manual_region,manual_sie FROM case_families ORDER BY company_display,id')
    aliases = defaultdict(list)
    for alias in _records(connection, 'SELECT family_id,alias_norm,alias_display,relation FROM entity_aliases'):
        aliases[alias['family_id']].append(alias)
    scored = []
    for family in families:
        if family['id'] == query['exclude_family_id']:
            continue
        prior_siren = _siren(str(family['siren'] or ''))
        different_sirens = bool(siren and len(prior_siren) == 9 and siren != prior_siren)
        candidate_name = _name(family['company_display'] or '')
        alias_hits = [a for a in aliases[family['id']]
                      if name and name == _name(a['alias_display'] or a['alias_norm'] or '')]
        kind, label, score = '', '', 0.0
        if siren and prior_siren == siren:
            kind, label, score = 'exact_siren', 'SIREN identique', 3.0
        elif name and name == candidate_name and not different_sirens:
            kind, label, score = 'exact_name', 'Nom identique — identité à confirmer', 2.0
        elif any(a['relation'] == 'same_entity' for a in alias_hits) and not different_sirens:
            kind, label, score = 'exact_alias', 'Alias de la même entité documenté — identité à confirmer', 1.5
        else:
            ratio = (SequenceMatcher(None, name, candidate_name, autojunk=False).ratio()
                     if len(name.replace(' ', '')) >= 5 else 0.0)
            if name and name == candidate_name and different_sirens:
                kind, label, score = 'name_suggestion', 'Nom identique, SIREN différent — entité distincte à vérifier', 1.0
            elif alias_hits:
                kind, label, score = 'name_suggestion', 'Libellé lié au dossier — entité fiscale à vérifier', 0.99
                if different_sirens:
                    label = 'Libellé lié, SIREN différent — entité distincte à vérifier'
            elif len(name.replace(' ', '')) >= 3 and f' {name} ' in f' {candidate_name} ':
                # TF1 must find "TF1 (M) - E-TF1" without proving that the mother,
                # operating company or composite dossier is the entered legal entity.
                # Space-delimited normalized tokens exclude TF10 / SATF1 substrings.
                kind, label, score = 'name_suggestion', 'Nom présent dans un libellé composé — entité fiscale à vérifier', 0.95
                if different_sirens:
                    label = 'Nom dans un libellé composé, SIREN différent — entité distincte à vérifier'
            elif ratio >= 0.88:
                kind, label, score = 'name_suggestion', 'Nom proche — identité à vérifier', ratio
                if different_sirens:
                    label = 'Nom proche, SIREN différent — entité distincte à vérifier'
        if kind:
            scored.append((score, {'family_id': family['id'], 'company': family['company_display'],
                                   'siren': prior_siren, 'region': family['manual_region'] or '',
                                   'sie': family['manual_sie'] or '', 'years': [],
                                   'match_kind': kind, 'confidence_label': label}))
    scored.sort(key=lambda item: (-item[0], _name(item[1]['company']), item[1]['family_id']))
    exact = [item for _, item in scored if item['match_kind'].startswith('exact_')]
    suggestions = [item for _, item in scored if item['match_kind'] == 'name_suggestion'][:8]
    result.update(matches=exact + suggestions, exact_count=len(exact), suggestion_count=len(suggestions))
    _metadata(connection, result['matches'])
    return result


def check_existing_dossiers(company='', siren='', exclude_family_id='', *, connection=None) -> dict:
    """Return explicit identity matches and separately labelled suggestions.

    An injected connection supports isolated tests. The default connection opens
    the existing local database in SQLite read-only mode and cannot create it.
    """
    query = _query(company, siren, exclude_family_id)
    if connection is not None:
        return _search(connection, query)
    with closing(sqlite3.connect(storage.DB_PATH.resolve().as_uri() + '?mode=ro', uri=True)) as local:
        return _search(local, query)
