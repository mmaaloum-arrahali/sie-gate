import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ipbox import storage, server, sie_gate_core
from ipbox import bi_traceability as trace


class TraceabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous = storage.DB_PATH
        storage.DB_PATH = Path(self.tmp.name) / 'test.db'
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display,updated_at) VALUES('A','a','Alpha','2026-10-10 08:00:00')")
            con.execute("INSERT INTO cases(id,family_id,company,fiscal_years,updated_at) VALUES('C','A','Alpha','2023','2026-10-11 09:00:00')")
            con.execute("INSERT INTO documents(id,case_id,filename,stored_path,imported_at) VALUES(7,'C','preuve.pdf','C:/private/preuve.pdf','2026-10-12 10:00:00')")

    def tearDown(self):
        storage.DB_PATH = self.previous
        self.tmp.cleanup()

    def test_financial_nature_is_forwarded_to_the_same_bi_selection(self):
        with patch.object(server, 'regional_bi', return_value={'families': []}) as selected:
            server._filtered_bi_export({'amount_nature': ['is_gain'], 'year': ['2023']})
        self.assertEqual(selected.call_args.kwargs['amount_nature'], 'is_gain')
        self.assertEqual(selected.call_args.kwargs['year'], '2023')

    def test_metadata_separates_compute_time_and_known_data_update(self):
        meta = trace.scope_metadata({'year': '2023'}, [{'family_id': 'A'}])
        self.assertEqual(meta['family_count'], 1)
        self.assertEqual(meta['data_updated_at'], '2026-10-12T10:00:00+00:00')
        self.assertNotEqual(meta['generated_at'], meta['data_updated_at'])
        self.assertIn('identified_lanes', meta['definitions'])
        self.assertIn('observed_milestones', meta['definitions'])

    def test_document_references_exclude_local_paths_and_respect_families(self):
        refs = trace.document_references(['A'])
        self.assertEqual(refs['A'][0]['document_id'], 7)
        self.assertEqual(refs['A'][0]['url'], '/api/documents/7/file')
        self.assertNotIn('private', json.dumps(refs))
        self.assertEqual(trace.document_references([]), {})

    def test_annual_record_retains_human_evidence_and_documentary_finance_sources(self):
        with storage.db() as con:
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,document_id,page_ref,source_label,source_quality) VALUES('A','2023',7,'p. 2','preuve.pdf','human_validated')")
        record = sie_gate_core.save_decision({'family_id': 'A', 'fiscal_year': '2023', 'device': 'IP BOX',
            'decision': 'en_cours', 'note': 'Analyse humaine du courrier', 'evidence': 'preuve.pdf p. 2'}, 'Test')
        self.assertEqual(record['manual_evidence'], 'preuve.pdf p. 2')
        self.assertEqual(record['finance_sources'][0]['document_url'], '/api/documents/7/file')
        self.assertEqual(record['finance_sources'][0]['page_ref'], 'p. 2')

    def test_empty_export_still_contains_filters_and_definitions(self):
        meta = trace.scope_metadata({'year': '2030', 'region': 'Test'}, [])
        result = list(csv.DictReader(io.StringIO(trace.csv_export(meta, [])), delimiter=';'))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['record_type'], 'scope_metadata')
        self.assertEqual(json.loads(result[0]['scope_filters'])['year'], '2030')
        self.assertEqual(result[0]['scope_family_count'], '0')
        self.assertIn('observed_milestones', json.loads(result[0]['indicator_definitions']))

    def test_tracker_only_financial_amount_keeps_exact_workbook_row_reference(self):
        with storage.db() as con:
            con.execute("INSERT INTO source_records(id,family_id,source_name,source_sheet,source_row) VALUES(90,'A','Suivi.xlsx','Feuille test',4)")
            con.execute("INSERT INTO case_year_financials(id,family_id,fiscal_year,source_record_id) VALUES(80,'A','2023',90)")
            con.execute("INSERT INTO financial_sources(financial_id,source_record_id,amount,amount_kind) VALUES(80,90,100,'gain_is')")
        meta = trace.scope_metadata({'year': '2023'}, [{'family_id': 'A'}])
        result = list(csv.DictReader(io.StringIO(trace.csv_export(meta, [
            {'family_id': 'A', 'financial_id': 80, 'source_record_id': 90, 'fiscal_year': '2023'}
        ])), delimiter=';'))
        ref = json.loads(result[0]['financial_source_references'])[0]
        self.assertEqual(ref['source_record_id'], 90)
        self.assertEqual(ref['source_sheet'], 'Feuille test')
        self.assertEqual(ref['source_row'], 4)
        self.assertEqual(ref['source_url'], '/api/source-records/90')

    def test_csv_escapes_formulas_and_preserves_multiline_values(self):
        meta = trace.scope_metadata({}, [{'family_id': 'A'}])
        result = list(csv.DictReader(io.StringIO(trace.csv_export(meta, [
            {'family_id': 'A', 'company': '  =HYPERLINK("bad")', 'user_comments': 'ligne 1\nligne 2', 'tracked': -12.5}
        ])), delimiter=';'))
        self.assertEqual(result[0]['company'], '\'  =HYPERLINK("bad")')
        self.assertEqual(result[0]['user_comments'], 'ligne 1\nligne 2')
        self.assertEqual(result[0]['tracked'], '-12.5')
        self.assertEqual(json.loads(result[0]['document_references'])[0]['document_id'], 7)

    def activity_export_fixture(self):
        with storage.db() as con:
            con.execute("UPDATE case_families SET naf_code='62.01Z',naf_version='NAFRev2' WHERE id='A'")
            for fid, code in [('B', '58.29A'), ('U', ''), ('X', '00.00Z')]:
                con.execute('''INSERT INTO case_families(id,company_norm,company_display,naf_code,
                               naf_version) VALUES(?,?,?,?,'NAFRev2')''', (fid, fid, fid, code))
            for fid in ['A', 'B', 'U', 'X']:
                con.execute('''INSERT INTO source_records(source_name,family_id,device,fiscal_years,
                               procedure_type) VALUES('fixture',?,'IPB','2022;2023','reclamation_contentieuse')''', (fid,))
            for fid, year, amount in [('A', '2022', 22), ('A', '2023', 111), ('B', '2023', 333)]:
                con.execute('''INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,
                               is_gain_at_risk,issue_outcome) VALUES(?,?,?,?,'en_cours')''',
                            (fid, year, amount, amount))

    def export_csv(self, query):
        filters, data = server._filtered_bi_export(query)
        metadata = trace.scope_metadata(filters, data)
        return data, list(csv.DictReader(io.StringIO(trace.csv_export(metadata, data)), delimiter=';'))

    def test_activity_matching_follows_each_exported_dossier_across_financial_years(self):
        self.activity_export_fixture()
        data, csv_rows = self.export_csv({})
        a_rows = [row for row in csv_rows if row['family_id'] == 'A']
        self.assertEqual({row['fiscal_year'] for row in a_rows}, {'2022', '2023'})
        self.assertEqual(len(a_rows), 2)
        for row in a_rows:
            self.assertEqual(tuple(row.get(key) for key in ('naf_code', 'naf_version', 'sector_code', 'sector', 'activity')),
                             ('62.01Z', 'NAFRev2', '62', 'Programmation, conseil et autres activités informatiques',
                              'Programmation informatique'))
        b_row = next(row for row in csv_rows if row['family_id'] == 'B')
        self.assertEqual(tuple(b_row.get(key) for key in ('naf_code', 'naf_version', 'sector_code', 'sector', 'activity')),
                         ('58.29A', 'NAFRev2', '58', 'Édition', 'Édition de logiciels système et de réseau'))
        self.assertEqual({row['family_id'] for row in data}, {'A', 'B', 'U', 'X'})

    def test_sector_activity_and_version_filters_reach_csv_metadata_and_exact_annual_rows(self):
        self.activity_export_fixture()
        query = {'sector': ['NAFRev2:62'], 'activity': ['NAFRev2:62.01Z'],
                 'naf_version': ['NAFRev2'], 'year': ['2023']}
        data, csv_rows = self.export_csv(query)
        self.assertEqual([(row['family_id'], row['fiscal_year'], row['tracked']) for row in data], [('A', '2023', 111)])
        self.assertEqual(len(csv_rows), 1)
        self.assertEqual(csv_rows[0].get('naf_code'), '62.01Z')
        filters = json.loads(csv_rows[0]['scope_filters'])
        self.assertEqual({key: filters[key] for key in query},
                         {'sector': 'NAFRev2:62', 'activity': 'NAFRev2:62.01Z', 'naf_version': 'NAFRev2', 'year': '2023'})
        self.assertEqual(csv_rows[0]['scope_family_count'], '1')

    def test_missing_or_invalid_activity_remains_blank_in_unknown_sector_export(self):
        self.activity_export_fixture()
        data, csv_rows = self.export_csv({'sector': ['__unclassified__']})
        self.assertEqual({row['family_id'] for row in data}, {'U', 'X'})
        self.assertEqual(len(csv_rows), 2)
        for row in csv_rows:
            self.assertEqual(tuple(row.get(key) for key in ('naf_code', 'naf_version', 'sector_code', 'sector', 'activity')),
                             ('', '', '', '', ''))
            self.assertEqual(json.loads(row['scope_filters'])['sector'], '__unclassified__')


if __name__ == '__main__':
    unittest.main()
