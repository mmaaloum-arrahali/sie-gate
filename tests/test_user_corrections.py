import unittest
from ipbox.motif_taxonomy import group_for, group_members
from ipbox.knowledge_engine import knowledge_intelligence
from ipbox.governance_anomalies import governance_anomalies
from ipbox.storage import init_db, rows

class CorrectionContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def test_rd_nexus_group_preserves_distinction(self):
        a=group_for('R&D éligible')
        self.assertEqual(a,group_for('Nexus / lien dépenses-actif'))
        self.assertEqual(len(group_members(a)),2)
        self.assertNotEqual(group_members(a)[0],group_members(a)[1])

    def test_revenues_group_preserves_distinction(self):
        a=group_for('Nature des revenus / concession')
        self.assertEqual(a,group_for('Ventilation des revenus'))
        self.assertEqual(len(group_members(a)),2)

    def test_all_knowledge_counts_are_distinct(self):
        data=knowledge_intelligence()
        for i in data['items']:
            self.assertEqual(i['support_families'],len(set(i['family_ids'])))
            self.assertTrue(all(e.get('source_category') for e in i['evidence']))

    def test_anomaly_signature_stable_and_reviewed(self):
        a=governance_anomalies(100000)
        b=governance_anomalies(100000)
        self.assertEqual([i['signature'] for i in a['items']],[i['signature'] for i in b['items']])
        self.assertTrue(all(len(i['signature'])==64 for i in a['items']))

    def test_non_destructive_tables_exist(self):
        names={r['name'] for r in rows("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({'document_field_reviews','governance_issue_reviews','source_comment_corrections'} <= names)

if __name__=='__main__':unittest.main()
