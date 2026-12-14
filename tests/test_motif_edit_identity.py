"""Corrections from learning retain the exact source observation after grouping."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import analytics, storage
from ipbox.learning_insights import learning_insights


class MotifEditIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        override = patch.object(storage, 'DB_PATH', Path(self.temp.name) / 'motifs.db')
        override.start()
        self.addCleanup(override.stop)
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('DUP','DUP','Duplicate fixture')")
            for case_id, dated, motive_id in [('CASE1', '2024-01-01', 101), ('CASE2', '2024-02-01', 102)]:
                con.execute("""INSERT INTO cases(id,family_id,company,validated,outcome,source_quality,doc_date,fiscal_years,document_type,source_file)
                    VALUES(?,'DUP','Duplicate fixture',1,'defavorable','decision_admin',?,'2023','IP BOX','ipbox.pdf')""", (case_id, dated))
                con.execute("""INSERT INTO motif_observations(id,case_id,category,submotive,importance,fact,human_status)
                    VALUES(?,?,'Nexus','Depenses','Principal','Meme fait documente pour le Nexus','confirmed')""", (motive_id, case_id))

    def test_each_learning_correction_has_its_exact_source_row_despite_canonical_grouping(self):
        learning = learning_insights()
        edit_ids = {item['motive_id'] for group in learning['insights'] for item in group['evidence']}
        self.assertEqual(edit_ids, {101, 102})
        workspace = analytics.family_user_detail('DUP')
        self.assertEqual([item['id'] for item in workspace['motifs']], [102])
        self.assertEqual({item['id'] for item in workspace['raw_motifs']}, edit_ids)
        self.assertEqual(next(item for item in workspace['raw_motifs'] if item['id'] == 101)['case_id'], 'CASE1')

    def test_editing_hidden_source_changes_only_the_clicked_observation(self):
        workspace = analytics.update_motif(101, {'reading_note': 'Correction of first source only'})
        source_rows = {item['id']: item for item in workspace['raw_motifs']}
        self.assertEqual(source_rows[101]['reading_note'], 'Correction of first source only')
        self.assertEqual(source_rows[101]['case_id'], 'CASE1')
        self.assertIsNone(source_rows[102]['reading_note'])
        self.assertEqual(source_rows[102]['case_id'], 'CASE2')
        self.assertEqual([item['id'] for item in workspace['motifs']], [102])


if __name__ == '__main__':
    unittest.main()
