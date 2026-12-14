"""Regression checks for tracker-only fiscal years and traceable comment editing."""
import os, sqlite3, tempfile, shutil, unittest
from pathlib import Path
from unittest.mock import patch
from ipbox import storage
from ipbox.workspace_editor import get_editor, save_note, delete_note

class TestEditorYears(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='ipbox-year-edit-')
        self.old=storage.DB_PATH
        storage.DB_PATH=Path(self.tmp.name)/'ipbox.db'
        shutil.copy2(self.old, storage.DB_PATH)
        self.fid='FAM_70A660EFC5F9'  # ALCUIN, tracker-only 2023
    def tearDown(self):
        storage.DB_PATH=self.old
        self.tmp.cleanup()
    def test_tracker_year_editable_without_financial_row(self):
        data=get_editor(self.fid)
        year=next((x for x in data['years'] if x['fiscal_year']=='2023'),None)
        self.assertIsNotNone(year)
        self.assertIsNone(year['is_gain_claimed'])
        self.assertIsNone(year['ipbox_result'])
        self.assertFalse(year['has_financial_row'])
        self.assertIn('suivi',year['origins'])
        self.assertIn('chronologie',year['origins'])
        # Simulate saving 2023 financials through the financial endpoint.
        with storage.db() as c:
            c.execute("INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,source_type,source_quality,source_label) VALUES(?, ?, ?, 'human_edit','human_validated','Correction utilisateur')",(self.fid,'2023',7400.00))
        self.assertEqual(get_editor(self.fid)['years'][0]['is_gain_claimed'],7400)
    def test_note_survives_reopen_and_can_be_archived(self):
        data=save_note(self.fid, {'text':'Dossier 2023 à clarifier','fiscal_year':'2023'})
        self.assertEqual(data['notes'][0]['text'],'Dossier 2023 à clarifier')
        id=data['notes'][0]['id']
        self.assertEqual(get_editor(self.fid)['notes'][0]['id'],id)
        save_note(self.fid,{'text':'Commentaire 2023 corrigé','fiscal_year':'2023'},note_id=id)
        self.assertEqual(get_editor(self.fid)['notes'][0]['text'],'Commentaire 2023 corrigé')
        delete_note(self.fid,id)
        self.assertFalse(get_editor(self.fid)['notes'])
    def test_corrected_source_comment_is_displayed_but_raw_unchanged(self):
        with storage.db() as c:
            c.execute("UPDATE source_records SET comments='Texte historique' WHERE family_id=?",(self.fid,))
            sid=c.execute("SELECT id FROM source_records WHERE family_id=?",(self.fid,)).fetchone()['id']
            c.execute("INSERT OR REPLACE INTO source_comment_corrections(source_record_id,corrected_comment,reviewed_by) VALUES(?, 'Texte corrigé', 'Consultant')",(sid,))
        d=get_editor(self.fid)
        item=next(x for x in d['source_comments'] if x['id']==sid)
        self.assertEqual(item['display_comment'],'Texte corrigé')
        self.assertEqual(item['comments'],'Texte historique')

if __name__=='__main__':unittest.main()
