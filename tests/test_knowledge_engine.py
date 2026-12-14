"""Exécuter : python -m unittest discover -s tests -v"""
import unittest
from ipbox.knowledge_engine import knowledge_intelligence, _valid_final

class KnowledgeContracts(unittest.TestCase):
    def test_pr_never_terminal(self):
        self.assertFalse(_valid_final({'document_type':'Proposition de rectification', 'source_quality':'decision_admin'}))
    def test_rpc_rejection_is_administrative_decision(self):
        self.assertTrue(_valid_final({'document_type':'Décision de rejet de réclamation', 'source_quality':'decision_admin'}))
    def test_tracker_is_never_final(self):
        self.assertFalse(_valid_final({'document_type':'Décision de rejet de réclamation', 'source_quality':'tracker_operational'}))
    def test_procedure_is_not_automatically_final(self):
        self.assertFalse(_valid_final({'document_type':'Saisine du tribunal administratif', 'source_quality':'procedure_admin'}))
    def test_one_family_per_theme(self):
        data = knowledge_intelligence()
        for x in data['items']:
            self.assertEqual(len(x['family_ids']),len(set(x['family_ids'])))
            self.assertEqual(x['support_families'],len(x['family_ids']))
            self.assertLessEqual(x['final_families'],x['support_families'])
            self.assertFalse(x['can_publish_automatically'])
            self.assertTrue(x['requires_manager_validation'])
    def test_scope_and_sources(self):
        data = knowledge_intelligence('global','')
        self.assertEqual(data['scope_type'],'global')
        for t in data['items']:
            for e in t['evidence']:
                self.assertTrue(e['family_id'])
                self.assertTrue(e['case_id'])
                self.assertTrue(e['stage'])
                self.assertIn(e['family_id'],t['family_ids'])
    def test_unknown_scope_is_safe(self):
        data=knowledge_intelligence('invalid','foo')
        self.assertEqual(data['scope_type'],'global')
    def test_no_sie_direction_confusion(self):
        data = knowledge_intelligence('sie','DVNI')
        self.assertEqual(data['scope_value'],'')
        self.assertFalse(any(e.get('service','').upper()=='DVNI' for t in data['items'] for e in t['evidence']))
    def test_bundle_not_independent(self):
        data=knowledge_intelligence()
        for b in data['cooccurrences']:
            self.assertGreaterEqual(b['shared_families'],3)
            self.assertLessEqual(b['shared_families'],b['union_families'])

if __name__=='__main__':unittest.main()
