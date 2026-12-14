"""The active portfolio tracks IP BOX; CIR/CII can be contextual subjects only."""
import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.sax.saxutils import escape

from ipbox.canonical import canonical_source_records
from ipbox.priority_tracker import REQUIRED_HEADERS, parse_priority_tsv


class IPBoxScopeTests(unittest.TestCase):
    @staticmethod
    def workbook(headers, records):
        buf = io.BytesIO()
        rows = [headers] + [[r.get(h, '') for h in headers] for r in records]
        xml = []
        for n, values in enumerate(rows, 1):
            cells = ''.join(f'<c r="{chr(65+i)}{n}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>' for i, value in enumerate(values))
            xml.append(f'<row r="{n}">{cells}</row>')
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Suivi" sheetId="1" r:id="rId1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join(xml)+'</sheetData></worksheet>')
        return buf.getvalue()

    def test_priority_import_recognizes_variants_without_standalone_cir(self):
        buf = io.StringIO(newline='')
        headers = sorted(REQUIRED_HEADERS)
        writer = csv.DictWriter(buf, fieldnames=headers, delimiter='\t')
        writer.writeheader()
        for i, device in enumerate(('IPB', 'IP BOX', 'ipbox', 'CIR-IPB', 'IP BOX / CII', '', 'CIR', 'CII', 'CIR/CII')):
            data = dict.fromkeys(headers, '')
            data.update({'NOM DOSSIER': f'Societe {i}', 'BU/THEME': device,
                         'EXERCICES CONCERNES': '2024', 'PROBLEMATIQUE DOSSIER': 'CIR R&D / Nexus'})
            writer.writerow(data)
        records = parse_priority_tsv(buf.getvalue().encode('utf8'))['records']
        self.assertEqual([x['company'] for x in records], [f'Societe {i}' for i in range(6)])
        self.assertEqual(records[3]['device'], 'CIR-IPB')
        self.assertEqual(records[4]['device'], 'IP BOX / CII')

    def test_canonical_sources_do_not_mix_different_related_devices(self):
        base = {'family_id': 'f1', 'fiscal_years': '2024', 'status': 'Contrôle fiscal'}
        data = [{**base, 'id': 1, 'device': 'IPB'},
                {**base, 'id': 2, 'device': 'CIR-IPB'},
                {**base, 'id': 3, 'device': 'CII-IPB'},
                {**base, 'id': 4, 'device': 'CIR'}]
        canonical = canonical_source_records(data)
        self.assertEqual(len(canonical), 3)
        self.assertEqual({tuple(x['raw_ids']) for x in canonical}, {(1,), (2,), (3,)})

    def test_classification_excludes_only_explicit_standalone_cir_cii(self):
        from ipbox.scope_policy import classify_device
        for device in ('CIR', 'CII', 'CIR / CII', 'crédit impôt recherche', "crédit d'impôt innovation"):
            with self.subTest(device=device):
                self.assertFalse(classify_device(device)['in_scope'])
        for device in ('IPB', 'ip-box', 'IPBOX', 'IP_BOX', 'CIR-IPB', 'IP BOX + CII', '', None, 'Autre'):
            with self.subTest(device=device):
                scope = classify_device(device)
                self.assertTrue(scope['in_scope'])
                self.assertEqual(scope['device'], 'IP BOX')

    def test_record_scope_recovers_legacy_metadata(self):
        from ipbox.scope_policy import is_ipbox_record, record_scope
        for container in ({'raw_extra': {'BU/THEME': 'CIR'}}, {'device': 'CII'}, {'raw_extra': {'Dispositif': 'CIR / CII'}}):
            self.assertFalse(is_ipbox_record({'device': '', 'raw_json': json.dumps(container)}))
        mixed = {'id': 12, 'device': '', 'raw_json': json.dumps({'raw_extra': {'BU/THEME': 'CIR-IPB'}})}
        self.assertEqual(record_scope(mixed)['related_devices'], ['CIR'])
        self.assertTrue(is_ipbox_record(mixed))

    def test_problematic_is_never_device_classification(self):
        from ipbox.scope_policy import is_ipbox_record, related_cf_devices
        rec = {'procedure_type': 'controle_fiscal', 'problematic': 'Rejet CIR/R&D et Nexus',
               'comments': 'Antériorité CIR contestée', 'status': 'Contrôle fiscal'}
        self.assertTrue(is_ipbox_record(rec))
        self.assertEqual(related_cf_devices(rec), [])

    def test_token_boundaries_do_not_match_other_words(self):
        from ipbox.scope_policy import classify_device
        for word in ('circulaire', 'circulation', 'IPbusiness', 'CIItech'):
            scope = classify_device(word)
            self.assertEqual(scope['devices'], [])
            self.assertTrue(scope['in_scope'])

    def test_cf_context_requires_cf_and_preserves_provenance(self):
        from ipbox.scope_policy import cf_scope_context, related_cf_devices
        rec = {'id': 17, 'source_name': 'Tracker', 'device': 'CIR-IPB / CII', 'procedure_type': 'dic'}
        self.assertEqual(related_cf_devices(rec), [])
        rec['procedure_type'] = 'controle_fiscal'
        self.assertEqual(related_cf_devices(rec), ['CIR', 'CII'])
        context = cf_scope_context(rec)
        self.assertEqual(context['source_record_id'], 17)
        self.assertEqual(context['source_name'], 'Tracker')
        self.assertEqual(context['devices'], ['CIR', 'CII'])
        self.assertEqual(context['raw_device'], 'CIR-IPB / CII')

    def test_bad_raw_json_keeps_legacy_ipbox(self):
        from ipbox.scope_policy import is_ipbox_record
        self.assertTrue(is_ipbox_record({'device': '', 'raw_json': '{bad'}))

    def test_known_device_does_not_normalize_unrelated_source_columns(self):
        from ipbox import scope_policy as policy
        record = {f'unrelated_{i}': 'Free-form source information' for i in range(60)}
        record['device'] = 'CIR-IPB'
        with patch.object(policy, '_key', wraps=policy._key) as normalized:
            self.assertTrue(policy.is_ipbox_record(record))
        self.assertFalse(any(str(call.args[0]).startswith('unrelated_') for call in normalized.call_args_list))

    def test_cached_json_extraction_refreshes_when_source_text_changes(self):
        from ipbox import scope_policy as policy
        policy._json_device_value.cache_clear()
        cir = json.dumps({'profile_test': 'refresh', 'raw_extra': {'BU/THEME': 'CIR'}})
        mixed = json.dumps({'profile_test': 'refresh', 'raw_extra': {'BU/THEME': 'CIR-IPB'}})
        record = {'raw_json': cir}
        with patch.object(policy.json, 'loads', wraps=json.loads) as parsed:
            self.assertFalse(policy.is_ipbox_record(record))
            self.assertFalse(policy.is_ipbox_record(record))
            record['raw_json'] = mixed
            self.assertTrue(policy.is_ipbox_record(record))
        self.assertEqual(parsed.call_count, 2)

    def test_unusual_case_precedence_and_mutable_results_remain_fresh(self):
        from ipbox import scope_policy as policy
        self.assertEqual(policy.record_scope({'DeViCe': 'CIR-IPB'})['related_devices'], ['CIR'])
        self.assertFalse(policy.is_ipbox_record({'device': '', 'DeViCe': 'CII', 'Dispositif': 'IP BOX'}))
        first = policy.classify_device('IPB/CIR')
        first['devices'].append('CII')
        first['related_devices'].clear()
        self.assertEqual(policy.classify_device('IPB/CIR')['related_devices'], ['CIR'])
        self.assertEqual(policy.classify_device('IPB/CIR')['devices'], ['IP BOX', 'CIR'])
        record = {'raw_json': {'raw_extra': {'Bu/Thème': 'CIR-IPB'}}, 'procedure_type': 'dic'}
        self.assertEqual(policy.related_cf_devices(record), [])
        record['procedure_type'] = 'controle_fiscal'
        self.assertEqual(policy.related_cf_devices(record), ['CIR'])
        record['raw_json']['raw_extra']['Bu/Thème'] = 'CII-IPB'
        self.assertEqual(policy.related_cf_devices(record), ['CII'])

    def test_general_xlsx_preserves_mixed_device_and_recognizes_ip_box(self):
        from ipbox.xlsx_engine import extract_source_records
        records = [{'NOM DOSSIER': 'Suivi', 'SOCIETE': f'Societe {i}', 'BU/THEME': device}
                   for i, device in enumerate(('IP BOX', 'CIR-IPB', 'CII', 'CIR'))]
        data = self.workbook(['NOM DOSSIER', 'SOCIETE', 'BU/THEME'], records)
        out = extract_source_records(data)['records']
        self.assertEqual([x['company'] for x in out], ['Societe 0', 'Societe 1'])
        self.assertEqual(out[1]['device'], 'CIR-IPB')
        self.assertEqual(out[1]['raw_extra']['BU/THEME'], 'CIR-IPB')

    def test_priority_xlsx_uses_same_scope_as_tsv(self):
        from ipbox.priority_tracker import parse_priority_xlsx
        records = [{'NOM DOSSIER': f'Societe {i}', 'BU/THEME': device}
                   for i, device in enumerate(('IP BOX', 'IPB/CIR', 'CII', 'CIR'))]
        data = self.workbook(sorted(REQUIRED_HEADERS), records)
        out = parse_priority_xlsx(data)['records']
        self.assertEqual([x['company'] for x in out], ['Societe 0', 'Societe 1'])


class IsolatedScopeIngestionTests(unittest.TestCase):
    def setUp(self):
        from ipbox import storage, priority_tracker, seed
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sources = self.root / 'data' / 'sources'
        self.docs = self.root / 'data' / 'documents'
        self.seed_dir = self.root / 'seed'
        for p in (self.sources, self.docs, self.seed_dir):
            p.mkdir(parents=True, exist_ok=True)
        for owner, name, value in ((storage, 'DB_PATH', self.root / 'test.db'),
                                   (priority_tracker, 'ROOT', self.root),
                                   (priority_tracker, 'SOURCES', self.sources),
                                   (seed, 'ROOT', self.root), (seed, 'SOURCES', self.sources),
                                   (seed, 'DOCS', self.docs), (seed, 'SEED', self.seed_dir)):
            patcher = patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        storage.init_db()

    def test_legacy_seed_excludes_standalone_and_retains_device_metadata(self):
        from ipbox import seed, storage
        records = [{'source': 'Test', 'source_sheet': 'Suivi', 'source_row': i,
                    'company': f'Societe {i}', 'fiscal_years': '2024',
                    'raw_extra': {'BU/THEME': device}, 'problematic': 'CIR/R&D / Nexus'}
                   for i, device in enumerate(('CIR', 'CII', 'CIR-IPB'))]
        (self.seed_dir / 'tracker_records_seed.json').write_text(json.dumps(records), encoding='utf8')
        seed.seed_if_needed()
        out = storage.rows('SELECT * FROM source_records')
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['device'], 'CIR-IPB')
        self.assertEqual(out[0]['problematic'], 'CIR/R&D / Nexus')
        self.assertEqual(json.loads(out[0]['raw_json']), records[2])
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM case_families')['n'], 1)

    def test_preparsed_priority_import_cannot_bypass_scope(self):
        from ipbox import priority_tracker, storage
        records = [priority_tracker._record_from_dict({'NOM DOSSIER': f'Societe {i}', 'BU/THEME': device}, 'Suivi', i+2)
                   for i, device in enumerate(('CIR', 'CII', 'CIR-IPB'))]
        result = priority_tracker.ingest_priority_tracker('test.tsv', b'archived source', parsed={'records': records})
        self.assertEqual(result['records'], 1)
        self.assertEqual(storage.rows('SELECT device FROM source_records'), [{'device': 'CIR-IPB'}])
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM case_families')['n'], 1)

    def test_scope_udf_and_registry_refresh_after_actual_database_edits(self):
        from ipbox import storage
        from ipbox.portfolio_scope import scope_registry
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('fresh','FRESH','Fresh')")
            con.execute("INSERT INTO source_records(id,family_id,device,raw_json,procedure_type,source_name) VALUES(1,?,?,?,?,'Test')",
                        ('fresh', '', json.dumps({'raw_extra': {'BU/THEME': 'CIR'}}), 'dic'))
        self.assertEqual(storage.row('SELECT ipbox_tracking_scope(device,raw_json) eligible FROM source_records')['eligible'], 0)
        self.assertEqual(scope_registry()['excluded_family_ids'], {'fresh'})
        with storage.db() as con:
            con.execute('UPDATE source_records SET raw_json=?,procedure_type=? WHERE id=1',
                        (json.dumps({'raw_extra': {'BU/THEME': 'CIR-IPB'}}), 'controle_fiscal'))
        self.assertEqual(storage.row('SELECT ipbox_tracking_scope(device,raw_json) eligible FROM source_records')['eligible'], 1)
        self.assertEqual(scope_registry()['excluded_family_ids'], set())
        self.assertEqual(scope_registry()['cf_context_by_family']['fresh'][0]['devices'], ['CIR'])

    def test_export_without_ipbox_does_not_leave_old_priority_rows_current(self):
        from ipbox import priority_tracker, storage
        ipbox = priority_tracker._record_from_dict({'NOM DOSSIER': 'Dossier IPBOX', 'BU/THEME': 'IPB'}, 'Suivi', 2)
        priority_tracker.ingest_priority_tracker('before.tsv', b'before', parsed={'records': [ipbox]})
        cir = priority_tracker._record_from_dict({'NOM DOSSIER': 'Dossier CIR', 'BU/THEME': 'CIR'}, 'Suivi', 2)
        priority_tracker.ingest_priority_tracker('after.tsv', b'after', parsed={'records': [cir]})
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM source_records WHERE is_current=1')['n'], 0)
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM source_records')['n'], 1)

    def seed_mixed_family(self):
        from ipbox import storage
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F1','MIXED','Mixed')")
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F2','CIR ONLY','CIR Only')")
            for sid, fid, device, year, procedure, stage, city, motif in (
                (1, 'F1', 'CIR', '2022', 'controle_fiscal', 'cf_start', 'Incorrect', 'Option CIR refusée'),
                (2, 'F1', 'IPB', '2024', 'dic', 'dic_request', 'Paris', ''),
                (3, 'F1', 'CIR-IPB', '2025', 'controle_fiscal', 'cf_request', 'Paris', 'CIR R&D / Nexus'),
                (4, 'F2', 'CII', '2022', 'controle_fiscal', 'cf_start', 'Incorrect', 'Option CII refusée')):
                con.execute('INSERT INTO source_records(id,source_name,source_sheet,source_row,family_id,company,device,fiscal_years,procedure_type,stage_code,service_city,problematic) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                            (sid, 'Test', 'Scope', sid, fid, fid, device, year, procedure, stage, city, motif))
                con.execute('INSERT INTO case_events(id,family_id,source_record_id,event_type,event_date,fiscal_years,procedure_path,stage_code) VALUES(?,?,?,?,?,?,?,?)',
                            (sid, fid, sid, 'cf_start' if procedure == 'controle_fiscal' else 'dic_request', f'{year}-03-01', year, 'control' if procedure == 'controle_fiscal' else 'dic', stage))
                if sid != 3:
                    con.execute('INSERT INTO case_year_financials(family_id,fiscal_year,source_type,source_record_id,procedure_type,current_stage) VALUES(?,?,?,?,?,?)',
                                (fid, year, 'tracker', sid, procedure, stage))

    def test_journey_bulk_and_single_exclude_standalone_source_events_and_finance(self):
        from ipbox.journey_engine import bulk_journey_inputs, build_family_journeys, bulk_family_process_types
        self.seed_mixed_family()
        prefetched = bulk_journey_inputs()
        self.assertEqual({r['id'] for r in prefetched['F1']['recs']}, {2, 3})
        self.assertEqual({r['id'] for r in prefetched['F1']['events']}, {2, 3})
        for journey in (build_family_journeys('F1'), build_family_journeys('F1', prefetched=prefetched['F1'])):
            self.assertEqual({r['id'] for r in journey['canonical_sources']}, {2, 3})
            self.assertFalse(any('2022' in p.get('years', []) for p in journey['processes']))
        types = bulk_family_process_types()
        self.assertEqual(set(types['F1']), {'DIC', 'CF'})
        self.assertNotIn('F2', types)

    def test_bi_geography_and_tracker_themes_use_eligible_sources(self):
        from ipbox.bi_engine import _family_context, _perimeter_evidence_signals
        from ipbox import storage
        self.seed_mixed_family()
        with storage.db() as con:
            con.execute("UPDATE source_records SET administration='DIRCOFI Sud-Ouest',tribunal='TA Bordeaux' WHERE id=1")
        ctx = _family_context()
        self.assertNotIn('F2', ctx)
        self.assertEqual(ctx['F1']['city'], 'Paris')
        self.assertEqual(ctx['F1']['control_direction'], '')
        self.assertEqual(ctx['F1']['tribunal'], '')
        signals = _perimeter_evidence_signals(['F1'], '', {'F1': {'outcome': 'en_cours'}}, ctx, {})
        self.assertEqual({x['key'] for x in signals['tracker_themes']}, {'rd_nexus'})

    def test_bi_timeline_ignores_cir_manual_rounds(self):
        from ipbox.bi_timeline import aggregate_timeline, build_timeline
        from ipbox import storage
        self.seed_mixed_family()
        manual = [{'family_id': 'F1', 'fiscal_year': '2024', 'procedure_type': 'CF', 'device': 'CIR'}]
        timeline = aggregate_timeline({'F1': {'processes': []}}, '2024', manual)
        self.assertEqual(next(x for x in timeline['lanes'] if x['type'] == 'CF')['count'], 0)
        with storage.db() as con:
            con.execute('CREATE TABLE sg_steps(id INTEGER PRIMARY KEY,family_id TEXT,fiscal_year TEXT,procedure_type TEXT,device TEXT)')
            con.execute("INSERT INTO sg_steps(family_id,fiscal_year,procedure_type,device) VALUES('F1','2024','CF','CIR')")
        built = build_timeline(['F1'], '2024')
        self.assertEqual(next(x for x in built['lanes'] if x['type'] == 'CF')['count'], 0)


if __name__ == '__main__':
    unittest.main()
