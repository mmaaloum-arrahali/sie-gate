"""Discovery choices and crossed counts on an isolated family cohort."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import local_context, storage
from ipbox.activity import classify, save_activity
from ipbox.analytics import family_worklist
from ipbox.server import Handler
from ipbox.workspace_intake import create_intake


class DiscoveryOptionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        database = patch.object(storage, 'DB_PATH', Path(self.tmp.name) / 'discovery.db')
        database.start()
        self.addCleanup(database.stop)
        storage.init_db()
        self.families = []
        self.worklist = patch('ipbox.local_context.family_worklist', side_effect=lambda: self.families)
        self.worklist.start()
        self.addCleanup(self.worklist.stop)

    def family(self, fid, *, region='Grand Est', sie='SIE Nancy', code='62.01Z',
               version='NAFRev2', lanes=('RPC',), manual_city=''):
        with storage.db() as con:
            con.execute('''INSERT INTO case_families(id,company_norm,company_display,manual_city)
                           VALUES(?,?,?,?)''', (fid, fid, fid, manual_city))
        self.families.append({'family_id': fid, 'company': fid, 'region': region, 'sie': sie,
                              'years': ['2020', '2023'], 'process_lanes': list(lanes),
                              'activity': classify(code, version) if code else None})

    def document(self, cid, fid, *, procedure='RPC', year='2023', city='Nancy', validated=1):
        with storage.db() as con:
            con.execute('''INSERT INTO cases(id,family_id,company,procedure_type,fiscal_years,
                           service_city,validated) VALUES(?,?,?,?,?,?,?)''',
                        (cid, fid, fid, procedure, year, city, validated))
            con.execute('INSERT INTO documents(case_id,filename) VALUES(?,?)', (cid, cid + '.pdf'))

    def options(self, **filters):
        self.assertTrue(callable(getattr(local_context, 'discovery_options', None)),
                        'the cohort discovery service must exist')
        return local_context.discovery_options(**filters)

    def counts(self, data, facet):
        entries = data['facets'][facet]
        self.assertTrue(all(item['count'] > 0 and item['label'] for item in entries))
        return {item['value']: item['count'] for item in entries}

    def test_counts_use_all_distinct_families_beyond_the_fifty_card_limit(self):
        for number in range(55):
            fid = 'F' + str(number).zfill(2)
            self.family(fid)
            self.document(fid + 'a', fid)
            self.document(fid + 'b', fid)
        data = self.options(procedure='RPC', year='2023', exclude='F00')
        self.assertEqual(data['total'], 54)
        self.assertEqual(self.counts(data, 'regions'), {'Grand Est': 54})
        self.assertEqual(self.counts(data, 'cities'), {'Nancy': 54})
        self.assertEqual(self.counts(data, 'activities'), {'NAFRev2:62.01Z': 54})
        self.assertEqual(data['filters']['exclude'], 'F00')

    def test_procedure_and_year_require_the_same_canonical_annual_link(self):
        self.family('A', lanes=('CF', 'RPC'))
        self.document('CF2020', 'A', procedure='CF', year='2020')
        self.document('RPC2023', 'A', city='Metz')
        data = self.options(procedure='CF', year='2023')
        self.assertEqual(data['total'], 0)
        self.assertTrue(all(not entries for entries in data['facets'].values()))
        data = self.options(procedure='reclamation_contentieuse', year='2023')
        self.assertEqual((data['procedure'], data['year'], data['total']), ('RPC', '2023', 1))
        self.assertEqual(self.counts(data, 'cities'), {'Metz': 1})

    def test_new_intake_annual_membership_is_counted_without_fabricated_city(self):
        self.family('A')
        self.families[0]['years'] = []
        create_intake({'request_id': 'discovery-intake', 'family_id': 'A', 'procedure': 'RPC',
                       'fiscal_years': '2023', 'stage_code': 'rpc_preparation'}, {'id': 'consultant'})
        data = self.options(procedure='RPC', year='2023')
        self.assertEqual(data['total'], 1)
        self.assertEqual(self.counts(data, 'regions'), {'Grand Est': 1})
        self.assertEqual(self.counts(data, 'cities'), {})

    def test_city_requires_a_reviewed_case_in_the_selected_process_and_year(self):
        self.family('A', lanes=('CF', 'RPC'))
        self.document('CF2020', 'A', procedure='CF', year='2020')
        self.document('RPC2023', 'A', city='Metz')
        self.document('DraftRPC2023', 'A', city='Toul', validated=0)
        self.document('ProseRPC', 'A', year='2019; courrier reçu en 2023', city='Verdun')
        data = self.options(procedure='RPC', year='2023', city='Nancy')
        self.assertEqual(data['total'], 0)
        self.assertEqual(self.counts(data, 'cities'), {'Metz': 1})
        self.assertEqual(self.counts(data, 'sies'), {})

    def test_manual_city_overrides_document_cities_and_deduplicates_accents(self):
        self.family('A', manual_city='Épinal')
        self.family('B', manual_city='Epinal')
        self.document('AMetz', 'A', city='Metz')
        self.document('BNancy', 'B')
        data = self.options(procedure='RPC', year='2023', city='Epinal')
        self.assertEqual(data['total'], 2)
        self.assertEqual(len(data['facets']['cities']), 1)
        self.assertEqual(data['facets']['cities'][0]['count'], 2)
        self.assertEqual(self.counts(data, 'cities').get('Metz'), None)

    def test_real_worklist_manual_region_sie_and_activity_corrections_feed_facets(self):
        self.family('A')
        self.document('AReviewed', 'A')
        with storage.db() as con:
            con.execute("UPDATE cases SET learning_region='Grand Est',sie='SIE Nancy' WHERE id='AReviewed'")
            con.execute("""UPDATE case_families SET manual_region='Occitanie',manual_sie='SIE Albi',
                           manual_city='Albi' WHERE id='A'""")
        save_activity('A', {'code': '62.02A', 'version': 'NAFRev2'}, {'id': 'consultant'})
        with patch('ipbox.local_context.family_worklist', side_effect=family_worklist):
            data = self.options(procedure='RPC', year='2023')
        self.assertEqual(data['total'], 1)
        self.assertEqual(self.counts(data, 'regions'), {'Occitanie': 1})
        self.assertEqual(self.counts(data, 'cities'), {'Albi': 1})
        self.assertEqual(self.counts(data, 'sies'), {'SIE Albi': 1})
        self.assertEqual(self.counts(data, 'activities'), {'NAFRev2:62.02A': 1})

    def test_territory_facets_keep_activity_filters_and_ignore_their_descendants(self):
        fixtures = [('A', 'Grand Est', 'Nancy', 'SIE Nancy', '62.01Z'),
                    ('B', 'Grand Est', 'Metz', 'SIE Metz', '62.01Z'),
                    ('C', 'Occitanie', 'Toulouse', 'SIE Toulouse', '62.01Z'),
                    ('D', 'Grand Est', 'Nancy', 'SIE Nancy', '71.12B'),
                    ('E', 'Grand Est', 'Nancy', 'SIE Toul', '62.01Z')]
        for fid, region, city, sie, code in fixtures:
            self.family(fid, region=region, sie=sie, code=code)
            self.document(fid + 'doc', fid, city=city)
        data = self.options(procedure='RPC', year='2023', region='Grand Est', city='Nancy',
                            sie='SIE Nancy', sector='NAFRev2:62', activity='NAFRev2:62.01Z')
        self.assertEqual(data['total'], 1)
        self.assertEqual(self.counts(data, 'regions'), {'Grand Est': 3, 'Occitanie': 1})
        self.assertEqual(self.counts(data, 'cities'), {'Metz': 1, 'Nancy': 2})
        self.assertEqual(self.counts(data, 'sies'), {'SIE Nancy': 1, 'SIE Toul': 1})
        self.assertEqual(self.counts(data, 'sectors'), {'NAFRev2:62': 1, 'NAFRev2:71': 1})
        self.assertEqual(self.counts(data, 'activities'), {'NAFRev2:62.01Z': 1})

    def test_activity_facet_ignores_only_activity_and_keeps_sector_and_territory(self):
        for fid, code in [('A', '62.01Z'), ('B', '62.02A'), ('C', '71.12B')]:
            self.family(fid, code=code)
            self.document(fid + 'doc', fid)
        data = self.options(region='Grand Est', sector='NAFRev2:62', activity='NAFRev2:62.01Z')
        self.assertEqual(data['total'], 1)
        self.assertEqual(self.counts(data, 'activities'), {'NAFRev2:62.01Z': 1, 'NAFRev2:62.02A': 1})
        self.assertEqual(self.counts(data, 'sectors'), {'NAFRev2:62': 2, 'NAFRev2:71': 1})

    def test_missing_activity_is_counted_without_inventing_a_catalogue_choice(self):
        self.family('A')
        self.family('B', code='')
        self.family('C', region='Occitanie', code='')
        data = self.options(region='Grand Est')
        self.assertEqual(data['total'], 2)
        self.assertEqual(data['unclassified'], {'activity': 1})
        self.assertEqual(self.counts(data, 'activities'), {'NAFRev2:62.01Z': 1})
        self.assertEqual(self.counts(data, 'sectors'), {'NAFRev2:62': 1})
        empty = self.options(region='Missing')
        self.assertEqual(empty['total'], 0)
        self.assertEqual(empty['unclassified'], {'activity': 0})
        self.assertEqual(self.counts(empty, 'activities'), {})

    def test_naf_versions_remain_distinct_and_exclusion_applies_to_every_facet(self):
        self.family('A')
        self.family('B', version='NAF2025', code='62.10Y')
        self.family('C', code='')
        data = self.options(exclude='A', naf_version='NAF2025')
        self.assertEqual(data['total'], 1)
        self.assertEqual(self.counts(data, 'activities'), {'NAF2025:62.10Y': 1})
        self.assertEqual(self.counts(data, 'sectors'), {'NAF2025:62': 1})
        self.assertEqual(self.counts(data, 'regions'), {'Grand Est': 1})

    def test_invalid_filters_raise_explicit_validation_errors(self):
        for filters in ({'procedure': 'UNKNOWN'}, {'year': '23'}, {'year': '202x'},
                        {'sector': '62'}, {'sector': 'NAFRev2:00'},
                        {'activity': '62.01Z'}, {'activity': 'NAFRev2:00.00Z'},
                        {'activity': 'UNKNOWN:62.01Z'}, {'naf_version': 'UNKNOWN'}):
            with self.subTest(filters=filters), self.assertRaises(ValueError):
                self.options(**filters)

    def test_http_endpoint_applies_all_query_filters_to_the_real_service(self):
        self.family('A')
        self.family('B')
        self.document('AReviewed', 'A')
        self.document('BReviewed', 'B')
        handler = object.__new__(Handler)
        handler.path = ('/api/local-context/options?procedure=rpc&year=2023&region=Grand%20Est'
                        '&city=Nancy&sie=SIE%20Nancy&sector=NAFRev2%3A62'
                        '&activity=NAFRev2%3A62.01Z&naf_version=NAFRev2&exclude=A')
        handler.send_json = lambda data, status=200: (data, status)
        data, status = handler.do_GET()
        self.assertEqual((status, data['procedure'], data['year'], data['total']), (200, 'RPC', '2023', 1))
        self.assertEqual(data['filters'], {'region': 'Grand Est', 'city': 'Nancy', 'sie': 'SIE Nancy',
                                          'sector': 'NAFRev2:62', 'activity': 'NAFRev2:62.01Z',
                                          'naf_version': 'NAFRev2', 'exclude': 'A'})
        self.assertEqual(self.counts(data, 'regions'), {'Grand Est': 1})


class DiscoveryOptionsHttpTests(unittest.TestCase):
    @patch('ipbox.consultant_portal.enabled', return_value=False)
    def test_endpoint_returns_service_validation_as_a_four_hundred(self, _mode):
        handler = object.__new__(Handler)
        handler.send_json = lambda data, status=200: (data, status)
        for query in ('procedure=UNKNOWN', 'year=23', 'activity=NAFRev2%3A00.00Z'):
            with self.subTest(query=query):
                handler.path = '/api/local-context/options?' + query
                data, status = handler.do_GET()
                self.assertEqual(status, 400)
                self.assertEqual(data['error'], 'invalid_scope')


if __name__ == '__main__':
    unittest.main()
