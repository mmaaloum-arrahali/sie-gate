import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ipbox import storage
try:
    from ipbox.activity import catalogue, save_activity, activity_map, lookup_siren
except ImportError:
    catalogue = save_activity = activity_map = lookup_siren = None


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(storage, 'DB_PATH', Path(self.temp.name)/'test.db')
        self.patcher.start()
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('A','A','A')")

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def test_official_catalogue_contains_subclasses_and_distinct_versions(self):
        self.assertTrue(callable(catalogue))
        rev2 = catalogue('NAFRev2')
        self.assertEqual(len(rev2['activities']), 732)
        item = next(x for x in rev2['activities'] if x['code'] == '62.01Z')
        self.assertEqual(item['division'], '62')
        self.assertIn('Programmation', item['label'])
        self.assertGreater(len(catalogue('NAF2025')['activities']), 600)

    def test_manual_correction_persists_without_inference_and_can_be_cleared(self):
        self.assertTrue(callable(save_activity))
        self.assertNotIn('A', activity_map())
        saved = save_activity('A', {'code': '6201z', 'version': 'NAFRev2'}, {'id': 'consultant'})
        self.assertEqual(saved['code'], '62.01Z')
        self.assertEqual(activity_map()['A']['division'], '62')
        with self.assertRaises(ValueError):
            save_activity('A', {'code': '00.00Z', 'version': 'NAFRev2'}, {})
        save_activity('A', {'code': '', 'version': 'NAFRev2'}, {})
        self.assertNotIn('A', activity_map())

    def test_siren_lookup_rejects_name_queries_without_network(self):
        self.assertTrue(callable(lookup_siren))
        with self.assertRaises(ValueError):
            lookup_siren('TF1')

    def test_activity_and_its_version_survive_both_merge_paths(self):
        self.assertTrue(callable(save_activity))
        code=catalogue('NAF2025')['activities'][0]['code']
        save_activity('A',{'code':code,'version':'NAF2025'},{})
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('B','B','B')")
        from ipbox.family_governance import merge_families
        merge_families('A','B',{'id':'manager','role':'manager'},'Test merge activity')
        self.assertEqual(activity_map()['B']['version'],'NAF2025')
        from ipbox.identity import _merge_family
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('C','C','C')")
            _merge_family(con,con.execute("SELECT * FROM case_families WHERE id='B'").fetchone(),con.execute("SELECT * FROM case_families WHERE id='C'").fetchone(),'Test alias')
        self.assertEqual(activity_map()['C']['version'],'NAF2025')
