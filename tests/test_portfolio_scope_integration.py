import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ipbox import storage, analytics, sie_gate_core as annual
from ipbox.journey_engine import build_family_journeys


class PortfolioScopeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(storage, 'DB_PATH', Path(self.temp.name) / 'scope.db')
        self.patch.start()
        storage.init_db()
        annual.ensure_schema()
        with storage.db() as con:
            for fid in ('IP', 'CIR', 'MIX', 'LEGACY'):
                con.execute('INSERT INTO case_families(id,company_norm,company_display) VALUES(?,?,?)', (fid, fid, fid))
            for rid, fid, device, raw in ((1, 'IP', 'IP BOX', '{}'), (2, 'CIR', 'CIR', '{}'),
                    (3, 'MIX', 'CIR-IPB', '{}'), (4, 'LEGACY', '', json.dumps({'raw_extra': {'BU/THEME': 'CII-IPB'}}))):
                con.execute('''INSERT INTO source_records(id,family_id,source_name,source_row,company,device,raw_json,
                            fiscal_years,procedure_type,status,stage_code,issue_outcome,problematic)
                            VALUES(?,?,?,? ,?,?,?,'2023','controle_fiscal','Contrôle fiscal','cf_start','en_cours',?)''',
                            (rid, fid, 'TEST', rid, fid, device, raw, 'Dépenses CIR écartées du NEXUS'))
                con.execute('''INSERT INTO case_events(family_id,source_record_id,event_type,event_date,fiscal_years,source_tier,summary,stage_code)
                            VALUES(?,?,'controle_fiscal','2026-01-01','2023','tracker','Contrôle fiscal','cf_start')''', (fid, rid))

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_annual_projection_keeps_mixed_rows_as_ipbox_and_drops_standalone_credit(self):
        result = annual.overview(limit=3000)
        self.assertEqual({x['family_id'] for x in result['records']}, {'IP', 'MIX', 'LEGACY'})
        self.assertEqual({x['device'] for x in result['records']}, {'IP BOX'})
        self.assertTrue(all(any(s['problematic'] == 'Dépenses CIR écartées du NEXUS' for s in x['source_rows']) for x in result['records']))

    def test_worklist_excludes_standalone_credit_and_keeps_cf_context_with_sources(self):
        result = {x['family_id']: x for x in analytics.family_worklist()}
        self.assertEqual(set(result), {'IP', 'MIX', 'LEGACY'})
        self.assertEqual(result['MIX']['cf_related_devices'], ['CIR'])
        self.assertEqual(result['LEGACY']['cf_related_devices'], ['CII'])
        self.assertEqual(result['MIX']['cf_scope_sources'][0]['source_record_id'], 3)

    def test_motive_mentions_cir_do_not_remove_an_ipbox_dossier(self):
        result = analytics.family_user_detail('IP')
        self.assertEqual(result['id'], 'IP')
        self.assertIn('CIR', result['source_records'][0]['problematic'])

    def test_cir_source_does_not_hide_independent_documented_ipbox_case(self):
        with storage.db() as con:
            con.execute("INSERT INTO cases(id,family_id,company,document_type,source_file,source_quality,validated,fiscal_years) VALUES('IPDOC','CIR','CIR','Décision IP BOX','ipbox-decision.pdf','human_validated_document',1,'2023')")
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,source_type,source_case_id,is_gain_claimed) VALUES('CIR','2023','human_preanalysis','IPDOC',100)")
        self.assertIsNotNone(analytics.family_user_detail('CIR'))
        self.assertIn('CIR', {x['family_id'] for x in analytics.family_worklist()})

    def test_cir_geography_does_not_set_ipbox_region_membership(self):
        with storage.db() as con:
            con.execute("UPDATE source_records SET learning_region='Île-de-France',administration='SIE Paris',geo_confidence=.7 WHERE id=1")
            con.execute("INSERT INTO source_records(id,family_id,source_name,source_row,device,fiscal_years,learning_region,administration,geo_confidence) VALUES(5,'IP','TEST',5,'CIR','2023','Occitanie','SIE Toulouse',1)")
        self.assertNotIn('IP', analytics._all_family_ids_for_region('Occitanie'))
        self.assertIn('IP', analytics._all_family_ids_for_region('Île-de-France'))

    def test_standalone_credit_sources_do_not_supply_ipbox_years_or_events(self):
        with storage.db() as con:
            con.execute("INSERT INTO source_records(id,family_id,source_name,source_row,device,fiscal_years,status,procedure_type) VALUES(5,'IP','TEST',5,'CII','2021','Contrôle fiscal','controle_fiscal')")
            con.execute("INSERT INTO case_events(family_id,source_record_id,event_type,fiscal_years,summary) VALUES('IP',5,'controle_fiscal','2021','Contrôle CII seul')")
        journey = build_family_journeys('IP')
        self.assertNotIn(5, {x.get('id') for x in journey['canonical_sources']})
        self.assertNotIn('Contrôle CII seul', json.dumps(journey, ensure_ascii=False))
        self.assertNotIn('2021', analytics.family_operational_snapshot('IP')['years'])

    def test_manual_cir_decision_is_rejected_without_creating_a_tracking_unit(self):
        with self.assertRaisesRegex(ValueError, 'IP BOX'):
            annual.save_decision({'family_id': 'IP', 'fiscal_year': '2023', 'device': 'CIR',
                                  'decision': 'en_cours', 'note': 'Justification de test'})
        self.assertEqual(storage.rows('SELECT * FROM sg_decisions'), [])

    def test_manual_cii_round_is_rejected_without_creating_a_tracking_unit(self):
        with self.assertRaisesRegex(ValueError, 'IP BOX'):
            annual.save_step({'family_id': 'IP', 'fiscal_year': '2023', 'device': 'CII',
                              'procedure_type': 'CF', 'label': 'Contrôle CII'})
        self.assertEqual(storage.rows('SELECT * FROM sg_steps'), [])


if __name__ == '__main__':
    unittest.main()
