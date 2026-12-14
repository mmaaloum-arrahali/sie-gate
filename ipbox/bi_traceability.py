"""Scope, indicator definitions and self-contained BI exports."""
import csv
from datetime import datetime, timezone
import io
import json

from .storage import db, rows


BI_FILTER_KEYS = ('region', 'city', 'sie', 'inspector', 'control_direction', 'tribunal',
                  'year', 'procedure', 'outcome', 'axis', 'motif', 'q', 'amount_nature',
                  'sector', 'activity', 'naf_version')

DEFINITIONS = {
    'families': 'Dossiers distincts du périmètre commun ; un dossier peut relever de plusieurs voies.',
    'identified_lanes': 'Dossiers distincts associés à cette voie, y compris sans jalon détaillé. Dénominateur : dossiers du périmètre. Clic : liste des dossiers de la voie.',
    'observed_milestones': 'Dossiers distincts ayant une trace non synthétique de ce jalon ; ce n’est pas leur étape actuelle. Dénominateur : dossiers de la voie. Clic : liste des dossiers ayant cette trace. Rounds manuels à qualifier séparés.',
    'annual_decisions': 'Couples dossier × exercice × dispositif après critères locaux. Les compteurs gardent le même dénominateur avant sélection d’une catégorie. À fiabiliser recoupe les catégories et ne s’y additionne pas.',
    'tracked': 'Enjeu IS suivi en euros = actif + sécurisé + refusé/redressé, sur les filtres communs et l’exercice choisi. Clic : détail financier du périmètre.',
    'active': 'Enjeu IS encore actif, sous-ensemble de l’enjeu suivi. Clic : détail des montants actifs.',
    'secured': 'Enjeu IS sécurisé, incluant les remboursements ; sous-ensemble de l’enjeu suivi. Clic : détail des montants sécurisés.',
    'adverse': 'Enjeu IS refusé/redressé, incluant le contentieux ; sous-ensemble de l’enjeu suivi. Clic : détail des montants défavorables.',
    'motif_coverage': 'Part de l’enjeu refusé/redressé attribuée à un motif fiable ; dénominateur : montant refusé/redressé, pas nombre de dossiers.',
    'unqualified': 'Montant refusé/redressé restant à qualifier ; inclus dans le refusé/redressé. Dénominateur : montant refusé/redressé.',
    'proof': 'Pièce, correction humaine et suivi restent des origines distinctes. Une pièce référencée ne signifie pas que le fait a été validé. Une date de courrier ne vaut pas exercice fiscal.',
    'export_rows': 'Une ligne par dossier et ligne financière annuelle ; les totaux de dossier répétés ne doivent pas être additionnés entre exercices. Les références couvrent les pièces des dossiers sélectionnés, avec leurs exercices déclarés.',
}


def _iso_utc(value):
    if not value:
        return ''
    try:
        date = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return date.replace(tzinfo=date.tzinfo or timezone.utc).astimezone(timezone.utc).isoformat(timespec='seconds')
    except ValueError:
        return ''


def known_data_update():
    """Latest recorded portfolio write, independent of view computation time."""
    tables = ('case_families', 'cases', 'documents', 'source_records', 'case_events',
              'case_year_financials', 'audit_log', 'document_analysis',
              'source_comment_corrections', 'sg_decisions', 'sg_steps')
    timestamps = []
    with db() as con:
        for table in tables:
            columns = {x[1] for x in con.execute(f'PRAGMA table_info({table})')}
            column = next((x for x in ('updated_at', 'imported_at', 'created_at') if x in columns), None)
            if column:
                value = con.execute(f'SELECT MAX({column}) FROM {table}').fetchone()[0]
                normalized = _iso_utc(value)
                if normalized:
                    timestamps.append(normalized)
    return max(timestamps, default='')


def scope_metadata(filters, families):
    return {
        'filters': {k: filters.get(k) or '' for k in BI_FILTER_KEYS},
        'family_count': len({fid for x in families if (fid := x.get('family_id') or x.get('id'))}),
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'data_updated_at': known_data_update(),
        'data_update_basis': 'Dernière modification horodatée connue du portefeuille (UTC), indépendante du calcul de cette vue.',
        'definitions': dict(DEFINITIONS),
    }


def document_references(family_ids):
    ids = set(family_ids)
    if not ids:
        return {}
    result = {}
    # One bulk read avoids SQLite's bound-variable limit for large portfolios.
    for item in rows('''SELECT c.family_id,d.id document_id,d.filename,c.fiscal_years
                        FROM documents d JOIN cases c ON c.id=d.case_id ORDER BY d.id'''):
        if item['family_id'] not in ids:
            continue
        result.setdefault(item['family_id'], []).append({
            'document_id': item['document_id'], 'filename': item['filename'],
            'fiscal_years': item['fiscal_years'] or '',
            'url': f"/api/documents/{item['document_id']}/file",
        })
    return result


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def financial_source_references(data):
    """Resolve exact tracker/document references for each exported monetary row."""
    by_id = {x['id']: x for x in rows('SELECT id,source_name,source_sheet,source_row FROM source_records')}
    selected = {x.get('financial_id') for x in data if x.get('financial_id')}
    links = {}
    for source in rows('SELECT financial_id,source_record_id,source_case_id,document_id,source_label,amount,amount_kind FROM financial_sources ORDER BY id'):
        if source['financial_id'] in selected:
            links.setdefault(source['financial_id'], []).append(source)
    result = {}
    for item in data:
        fid = item.get('financial_id')
        if not fid or fid in result:
            continue
        references, seen = [], set()
        primary = {k: item.get(k) for k in ('source_record_id', 'source_case_id', 'document_id', 'page_ref', 'source_label')}
        for source in [primary, *links.get(fid, [])]:
            record_id, document_id = source.get('source_record_id'), source.get('document_id')
            key = (record_id, source.get('source_case_id'), document_id, source.get('amount_kind'))
            if key in seen or not any(key[:3]):
                continue
            seen.add(key)
            tracker = by_id.get(record_id, {})
            references.append({**source, 'source_name': tracker.get('source_name', ''),
                               'source_sheet': tracker.get('source_sheet', ''),
                               'source_row': tracker.get('source_row', ''),
                               'source_url': f'/api/source-records/{record_id}' if record_id else '',
                               'source_file_url': f'/api/source-records/{record_id}/file' if record_id else '',
                               'document_url': f'/api/documents/{document_id}/file' if document_id else ''})
        result[fid] = references
    return result


EXPORT_COLUMNS = [
    'record_type', 'family_id', 'company', 'naf_code', 'naf_version', 'sector_code', 'sector', 'activity',
    'region', 'city', 'sie', 'inspector', 'control_direction',
    'tribunal', 'fiscal_year', 'processes', 'current_stage', 'outcome', 'amount_basis', 'ipbox_result',
    'is_gain_claimed', 'is_gain_at_risk', 'is_gain_redressed', 'is_gain_accepted', 'is_gain_refunded',
    'tracked', 'active', 'secured', 'adverse', 'contested', 'amount_note', 'source_label', 'source_quality',
    'manual_region', 'manual_city', 'manual_sie', 'manual_inspector', 'manual_control_direction',
    'manual_tribunal', 'manual_stage', 'manual_outcome', 'user_comments',
    'scope_filters', 'scope_family_count', 'generated_at_utc', 'data_updated_at_utc',
    'indicator_definitions', 'document_references', 'financial_id', 'source_record_id',
    'source_case_id', 'document_id', 'page_ref', 'financial_source_references',
]


def csv_export(metadata, data, include_sources=True):
    refs = document_references({x.get('family_id') for x in data if x.get('family_id')})
    financial_refs = financial_source_references(data)
    if not include_sources:
        from .provenance import public_payload
        data=public_payload(data)
        financial_refs=public_payload(financial_refs)
    common = {
        'scope_filters': json.dumps(metadata['filters'], ensure_ascii=False),
        'scope_family_count': metadata['family_count'],
        'generated_at_utc': metadata['generated_at'],
        'data_updated_at_utc': metadata['data_updated_at'],
        'indicator_definitions': json.dumps(metadata['definitions'], ensure_ascii=False),
    }
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=EXPORT_COLUMNS, extrasaction='ignore', delimiter=';')
    writer.writeheader()
    for item in data or [{'record_type': 'scope_metadata'}]:
        record = {**item, **common, 'record_type': item.get('record_type', 'family_financial'),
                  'document_references': json.dumps(refs.get(item.get('family_id'), []), ensure_ascii=False),
                  'financial_source_references': json.dumps(financial_refs.get(item.get('financial_id'), []), ensure_ascii=False)}
        writer.writerow({k: safe_cell(v) for k, v in record.items()})
    return output.getvalue()
