"""Direct DB contract tests against isolated copy: never mutate the deliverable."""
import sqlite3, tempfile, unittest
from pathlib import Path
from ipbox import storage, workspace_editor
from ipbox.digibot_session import DigiBotSession

class WorkspaceEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='ipbox_workspace_test_')
        cls.original=storage.DB_PATH
        target=Path(cls.temp.name)/'test.db'
        src=sqlite3.connect(str(cls.original));dst=sqlite3.connect(str(target));src.backup(dst);src.close();dst.close()
        storage.DB_PATH=target
        cls.fid=storage.row('SELECT id FROM case_families WHERE company_display=?',('NETILUM',))['id']
    @classmethod
    def tearDownClass(cls):
        storage.DB_PATH=cls.original;cls.temp.cleanup()
    def test_01_notes_edit_delete_are_independent_of_raw_sources(self):
        old=storage.row('SELECT COUNT(*) n FROM source_records')['n']
        a=workspace_editor.save_note(self.fid,{'text':'Compte rendu de test','fiscal_year':'2022'})
        item=next(n for n in a['notes'] if n['text']=='Compte rendu de test')
        b=workspace_editor.save_note(self.fid,{'text':'Texte revu','fiscal_year':'2022'},note_id=item['id'])
        self.assertEqual(next(n['text'] for n in b['notes'] if n['id']==item['id']),'Texte revu')
        self.assertNotIn(item['id'],[n['id'] for n in workspace_editor.delete_note(self.fid,item['id'])['notes']])
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM source_records')['n'],old)
    def test_02_year_add_no_default_zero(self):
        workspace_editor.add_year(self.fid,{'year':'2097'});
        r=storage.row('SELECT ipbox_result,is_gain_claimed FROM case_year_financials WHERE family_id=? AND fiscal_year=?',(self.fid,'2097'))
        self.assertIsNone(r['ipbox_result'])
        self.assertIsNone(r['is_gain_claimed']) # absent is not a confirmed zero
        workspace_editor.delete_year(self.fid,'2097')
    def test_03_source_year_can_be_hidden_and_restored(self):
        x=storage.row("SELECT family_id,fiscal_year FROM case_year_financials WHERE source_type!='human_edit' LIMIT 1")
        self.assertIsNotNone(x)
        fid, year = x['family_id'], x['fiscal_year']
        query = 'SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?'
        original = storage.rows(query, (fid, year))
        hidden = workspace_editor.delete_year(fid, year)
        self.assertNotIn(year, [entry['fiscal_year'] for entry in hidden['years']])
        self.assertEqual(storage.rows(query, (fid, year)), original)
        restored = workspace_editor.add_year(fid, {'year': year})
        self.assertIn(year, [entry['fiscal_year'] for entry in restored['years']])
        self.assertEqual(storage.rows(query, (fid, year)), original)
    def test_04_known_alias_matches_existing_client(self):
        r=workspace_editor.rank_document('Réclamation ACNS IPBOX ex 31032023.pdf')
        self.assertTrue(any('ACNS' in c['company'] for c in r['candidates']))
    def test_05_ambiguous_document_not_auto_assigned(self):
        r=workspace_editor.rank_document('UNMATCHED_CLIENT_5129.pdf')
        self.assertTrue(r['needs_user_confirmation'])
        self.assertEqual(r['candidates'],[])
    def test_06_digibot_requires_explicit_login_session(self):
        client=DigiBotSession();self.assertEqual(client.snapshot()['state'],'not_started')
        self.assertEqual(client.enqueue('send',prompt='x',file_path='/nonexistent')['error'],'session_not_started')

if __name__=='__main__':unittest.main()
