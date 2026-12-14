"""Vérifications nouvelles règles de synthèse BI, sans altérer les données."""
import unittest
from ipbox.bi_engine import regional_bi
from ipbox.governance_anomalies import governance_anomalies

class CockpitUnifieTests(unittest.TestCase):
    def test_signals_separate_tracker_and_confirmed(self):
        res=regional_bi(); s=res['evidence_signals']
        self.assertIn('tracker_themes',s)
        self.assertIn('document_motifs',s)
        self.assertIn('outcomes',s)
        self.assertTrue(all(x['families']<=s['tracker_families'] for x in s['tracker_themes']))
        self.assertEqual(sum(s['outcomes'].values()),res['kpis']['families'])
    def test_narrow_scope_consistent(self):
        d=regional_bi(region='Pays de la Loire',year='2021')
        s=d['evidence_signals']
        self.assertEqual(sum(s['outcomes'].values()),len(d['families']))
        for theme in s['tracker_themes']:
            self.assertEqual(theme['families'],len({x['family_id'] for x in theme['cases']}))
            self.assertTrue(all(any(c['family_id']==x['family_id'] for c in d['families']) for x in theme['cases']))
    def test_batch_only_strict_kinds_exist(self):
        a=governance_anomalies(100000)
        self.assertEqual(a['count'],len(a['items']))
        assert 'source_records_deleted' not in a  # pure read-only radar

if __name__=='__main__': unittest.main()
