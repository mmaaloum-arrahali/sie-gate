import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ipbox import storage
try:
    from ipbox.tracker_sync import preview_sync, apply_sync
except ImportError:
    preview_sync = apply_sync = None


class TrackerSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.patcher=patch.object(storage,'DB_PATH',self.root/'test.db');self.patcher.start();storage.init_db()
        self.record={'source':'ONELAW_TRACKER','source_sheet':'Base OL','source_row':2,'company':'Example',
                     'company_norm':'EXAMPLE','fiscal_years':'2023','device':'IP BOX','status':'DIC',
                     'comments':'Demande reçue','raw_extra':{'NOM DOSSIER':'REF-1'}}
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display,manual_sie) VALUES('A','EXAMPLE','Example','SIE corrigé')")
            con.execute("INSERT INTO source_records(family_id,source_name,source_sheet,source_row,company,company_norm,fiscal_years,status,comments,raw_json) VALUES(?,?,?,?,?,?,?,?,?,?)",('A','ONELAW_TRACKER','Base OL',2,'Example','EXAMPLE','2023','DIC','Demande reçue',json.dumps(self.record)))
            con.execute("INSERT INTO source_comment_corrections(source_record_id,corrected_comment,reviewed_by) VALUES(1,'Correction humaine','Consultant')")

    def tearDown(self):
        self.patcher.stop();self.temp.cleanup()

    def preview(self,items,content=b'new version'):
        return preview_sync('tracker.xlsx',content,parsed={'records':items})

    def test_moved_row_updates_stable_record_and_preserves_corrections(self):
        self.assertTrue(callable(preview_sync))
        changed={**self.record,'source_row':14,'comments':'Réponse reçue'}
        plan=self.preview([changed]);self.assertEqual(plan['summary']['updated'],1)
        self.assertEqual(storage.row('SELECT comments FROM source_records')['comments'],'Demande reçue')
        result=apply_sync('tracker.xlsx',b'new version',plan['token'],{'id':'admin'},parsed={'records':[changed]},source_dir=self.root/'sources')
        self.assertEqual(result['summary']['updated'],1)
        self.assertEqual(storage.row('SELECT id,comments FROM source_records'),{'id':1,'comments':'Réponse reçue'})
        self.assertEqual(storage.row('SELECT corrected_comment FROM source_comment_corrections')['corrected_comment'],'Correction humaine')
        self.assertEqual(storage.row('SELECT manual_sie FROM case_families')['manual_sie'],'SIE corrigé')
        self.assertEqual(storage.row('SELECT count(*) n FROM source_record_versions')['n'],1)
        self.assertEqual(self.preview([changed])['summary']['unchanged'],1)

    def test_ambiguous_rows_block_apply_and_absent_rows_are_retained(self):
        self.assertTrue(callable(preview_sync))
        plan=self.preview([self.record,{**self.record,'source_row':8}])
        self.assertFalse(plan['can_apply'])
        with self.assertRaises(ValueError):
            apply_sync('tracker.xlsx',b'new version',plan['token'],{},parsed={'records':[self.record,{**self.record,'source_row':8}]},source_dir=self.root/'sources')
        self.assertEqual(storage.row('SELECT count(*) n FROM source_records')['n'],1)

    def test_changed_file_or_database_requires_new_preview(self):
        self.assertTrue(callable(preview_sync))
        plan=self.preview([self.record])
        with self.assertRaises(ValueError):
            apply_sync('tracker.xlsx',b'other content',plan['token'],{},parsed={'records':[self.record]},source_dir=self.root/'sources')

    def test_conflicting_siren_cannot_update_a_namesake(self):
        with storage.db() as con:
            con.execute("UPDATE case_families SET siren='111111111' WHERE id='A'")
            con.execute("UPDATE source_records SET siren='111111111' WHERE id=1")
            con.execute("INSERT INTO case_families(id,company_norm,company_display,siren) VALUES('B','EXAMPLE','Example','222222222')")
        plan=self.preview([{**self.record,'siren':'222222222','comments':'Another entity'}])
        self.assertFalse(plan['can_apply'])
        with storage.db() as con:con.execute("DELETE FROM case_families WHERE id='B'")
        plan=self.preview([{**self.record,'raw_extra':{'NOM DOSSIER':'NEW-REF'},'siren':'333333333'}])
        self.assertFalse(plan['can_apply'])

    def test_manual_geography_survives_automatic_reconciliation(self):
        with storage.db() as con:
            con.execute("UPDATE source_records SET learning_region='Occitanie',geo_basis='manual_consultant_override',geo_source='human' WHERE id=1")
        def reconcile(con):
            con.execute("UPDATE source_records SET learning_region='Grand Est',geo_basis='document',geo_source='pdf'")
        plan=self.preview([self.record])
        with patch('ipbox.tracker_sync.reconcile_tracker_geography',side_effect=reconcile):
            apply_sync('tracker.xlsx',b'new version',plan['token'],{},parsed={'records':[self.record]},source_dir=self.root/'sources')
        self.assertEqual(storage.row('SELECT learning_region FROM source_records')['learning_region'],'Occitanie')

    def test_owned_tracker_finance_updates_but_human_arbitration_is_preserved(self):
        with storage.db() as con:
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,is_gain_at_risk,source_type,source_record_id) VALUES('A','2023',100,100,'tracker',1)")
        changed={**self.record,'amount':'250','amount_nature':"Gain d’IS",'issue_outcome':'en_cours'}
        plan=self.preview([changed])
        apply_sync('tracker.xlsx',b'new version',plan['token'],{},parsed={'records':[changed]},source_dir=self.root/'sources')
        self.assertEqual(storage.row('SELECT is_gain_claimed FROM case_year_financials')['is_gain_claimed'],250)
        with storage.db() as con:con.execute("UPDATE case_year_financials SET source_type='human_edit',is_gain_claimed=175,is_gain_at_risk=175")
        changed={**changed,'amount':'350'};plan=self.preview([changed],b'version 2')
        apply_sync('tracker.xlsx',b'version 2',plan['token'],{},parsed={'records':[changed]},source_dir=self.root/'sources')
        self.assertEqual(storage.row('SELECT is_gain_claimed FROM case_year_financials')['is_gain_claimed'],175)

    def test_validated_alias_with_a_conflicting_siren_is_not_reused(self):
        with storage.db() as con:
            con.execute("UPDATE case_families SET siren='111111111' WHERE id='A'")
            con.execute("INSERT INTO entity_aliases(alias_norm,family_id,alias_display) VALUES('EXAMPLE ALIAS','A','Example Alias')")
        incoming={**self.record,'company':'Example Alias','company_norm':'EXAMPLE ALIAS','siren':'222222222','raw_extra':{'NOM DOSSIER':'NEW'}}
        self.assertFalse(self.preview([incoming])['can_apply'])

    def test_financial_refresh_reuses_exact_cross_source_credit_split(self):
        from ipbox.tracker_finance import refresh_finance
        with storage.db() as con:
            con.execute("UPDATE source_records SET amount='36498',amount_nature='Gain IS',device='IP BOX' WHERE id=1")
            con.execute("INSERT INTO source_records(family_id,source_name,source_sheet,source_row,company,fiscal_years,amount,comments,device) VALUES('A','OTHER','split',1,'Example','2023','36498','CIR 2023 23653 EUR remboursement\nIS 2023 12845 EUR remboursement','IP BOX')")
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,source_type,source_record_id) VALUES('A','2023',12845,'tracker',1)")
            item={**self.record,'amount':'36498','amount_nature':'Gain IS'}
            refresh_finance(con,1,'A',item)
        self.assertEqual(storage.row('SELECT is_gain_claimed FROM case_year_financials')['is_gain_claimed'],12845)

    def test_financial_refresh_does_not_duplicate_matching_fiscal_period(self):
        from ipbox.tracker_finance import refresh_finance
        with storage.db() as con:
            con.execute("UPDATE source_records SET fiscal_years='2020',amount='100',amount_nature='Gain IS',device='IP BOX' WHERE id=1")
            sid=con.execute("INSERT INTO source_records(family_id,source_name,source_sheet,source_row,company,fiscal_years,amount,device) VALUES('A','OTHER','period',2,'Example','2019/2020','100','IP BOX')").lastrowid
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,source_type,source_record_id) VALUES('A','2020',100,'tracker',1)")
            refresh_finance(con,sid,'A',{**self.record,'fiscal_years':'2019/2020','amount':'100','amount_nature':'Gain IS'})
        self.assertEqual(storage.row('SELECT SUM(is_gain_claimed) total FROM case_year_financials')['total'],100)

    def test_year_change_requires_review_without_counting_amount_twice(self):
        from ipbox.tracker_finance import refresh_finance
        with storage.db() as con:
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,source_type,source_record_id) VALUES('A','2023',100,'tracker',1)")
            result=refresh_finance(con,1,'A',{**self.record,'fiscal_years':'2024','amount':'100','amount_nature':'Gain IS'})
        self.assertEqual(storage.row('SELECT SUM(is_gain_claimed) total FROM case_year_financials')['total'],100)
        self.assertGreater(result['to_review'],0)
