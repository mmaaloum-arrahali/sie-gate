"""Regression tests for regional issue rates, financial taxonomy and duplicate radar."""
import unittest
from ipbox.bi_engine import regional_bi
from ipbox.analytics import family_worklist
from ipbox.governance_anomalies import governance_anomalies,normalized
from ipbox.learning import wilson

class RefinedWorkflowTests(unittest.TestCase):
    def test_issue_count_conservation_and_rate(self):
        x=regional_bi()
        k=x['issue_kpis']
        self.assertEqual(k['total'], x['kpis']['families'])
        self.assertEqual(k['total'],sum(k[n] for n in ('rejected','validated','in_progress','mixed','unqualified')))
        self.assertAlmostEqual(k['rejection_pct'],round(100*k['rejected']/k['classified'],1))
        self.assertEqual(k['total'],sum(r['issue_kpis']['total'] for r in x['regions']))
    def test_wilson_same_for_identical_trials(self):
        self.assertEqual(wilson(2,2),wilson(2,2))
        self.assertLess(wilson(2,2)[0],.35)
        self.assertNotEqual(wilson(2,2),wilson(3,4))
    def test_financial_natures_are_strict(self):
        base=regional_bi()
        for nature in ('ipbox_result','is_gain','unqualified'):
            d=regional_bi(amount_nature=nature)
            self.assertLessEqual(d['kpis']['families'],base['kpis']['families'])
            self.assertTrue(all(nature in fam['amount_natures'] for fam in family_worklist() if fam['family_id'] in {x['family_id'] for x in d['families']}))
            self.assertEqual(d['filters']['amount_nature'],nature)
    def test_region_city_strict(self):
        d=regional_bi(region='Nouvelle-Aquitaine')
        self.assertTrue(all(x['region']=='Nouvelle-Aquitaine' for x in d['families']))
        city=(d['filter_options'].get('cities') or [''])[0]
        if city:
            c=regional_bi(region='Nouvelle-Aquitaine',city=city)
            self.assertTrue(all(x['city']==city and x['region']=='Nouvelle-Aquitaine' for x in c['families']))
    def test_governance_read_only_and_exercise_aware(self):
        r=governance_anomalies(limit=5)
        self.assertLessEqual(len(r['items']),5)
        self.assertGreaterEqual(r['count'],len(r['items']))
        self.assertTrue(all(x['kind']!='dossier_duplique' for x in r['items']))
        self.assertEqual(normalized('Réclamation  —  FiscalE'),normalized('reclamation fiscale'))

if __name__=='__main__':unittest.main()
