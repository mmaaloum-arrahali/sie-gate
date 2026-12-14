"""Regressions for issues vs TA, RPC vs DIC, PR and direct edit/navigation."""
import unittest
from pathlib import Path
from ipbox.bi_engine import regional_bi
from ipbox.finance import kpi_detail
from ipbox.priority_tracker import _stage_from_operational
from ipbox.procedure_readout import procedure_readout
ROOT=Path(__file__).resolve().parents[1]

class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.bi=regional_bi()
    def test_preliminary_rejection_separate_from_current_outcome(self):
        b=self.bi; p=b['procedure_indicators']; assert p['counts']['ta']>=b['issue_kpis']['rejected']
        self.assertEqual(set(p['family_ids']['ta']),set(p['family_ids']['ta_inferred_prior_refusal']))
        self.assertEqual(p['counts']['ta'],len(set(p['family_ids']['ta'])))
        self.assertNotEqual(p['counts']['ta'],b['issue_kpis']['rejected'])
        self.assertEqual(b['issue_kpis']['in_progress'],sum(1 for x in b['families'] if x['outcome'] in ('en_cours','contentieux')))
    def test_every_procedure_drills_to_visible_family(self):
        visible={x['family_id'] for x in self.bi['families']}
        for name,fids in self.bi['procedure_indicators']['family_ids'].items():
            with self.subTest(name=name):self.assertTrue(set(fids).issubset(visible))
    def test_region_subset(self):
        b=self.bi;r=next(x for x in b['regions'] if x['region']=='Île-de-France')
        selected={x['family_id'] for x in b['families'] if x['region']=='Île-de-France'}
        for fids in r['procedure_indicators']['family_ids'].values():self.assertTrue(set(fids).issubset(selected))
    def test_finance_wording_and_procedure(self):
        d=kpi_detail('secured');self.assertEqual(d['label'],'Remboursement / admission')
        self.assertFalse(any(x['label']=='reclamation_contentieuse' for x in d['by_procedure']))
    def test_rpc_in_preparation_not_dic(self):
        p,st,_,_=_stage_from_operational('RPC-DIC','Rédaction RPC en cours','','Ancienne DIC')
        self.assertEqual((p,st),('reclamation_contentieuse','rpc_preparation'))
        p,st,_,_=_stage_from_operational('RPC-DIC','Réponse DIC','','')
        self.assertEqual((p,st),('dic','dic_response'))
    def test_pr_is_a_proposal_even_without_normalized_stage(self):
        r=procedure_readout('FAM_D6CF3518C8A6')
        cf=next(x for x in r['processes'] if x['type']=='CF')
        self.assertTrue(cf['pr']);self.assertIn('proposée',cf['pr_nature'])
        self.assertFalse(cf['closed_documented'])
        self.assertTrue(cf['rounds']>1)
        self.assertIn('À déterminer',cf['request_theme'])
    def test_direct_edit_button_wired(self):
        js=(ROOT/'frontend/js/app.js').read_text()
        self.assertIn('data-bucket="qualification"',js)
        self.assertIn('if(bucket===\'qualification\')',js)
        self.assertIn('data-action="edit-family"',js)
        self.assertIn("if(act==='edit-family')return await editFamily(a.dataset.id)",js)
    def test_rendered_breakdown_clicks_drilldown(self):
        js=(ROOT/'frontend/js/app.js').read_text();nav=(ROOT/'frontend/js/feedback_navigation.js').read_text()
        self.assertIn('data-action="finance-slice"',js)
        self.assertIn("if(act==='finance-slice')return financeSlice",nav)
        self.assertIn("if(act==='bi-show-procedure'",nav)
    def test_annual_cf_2021_2023_unchanged(self):
        from ipbox.procedure_truth import family_year_matrix
        a=family_year_matrix('FAM_D6CF3518C8A6')
        self.assertFalse(any(x['type']=='CF' for x in a.get('2021',[])))
        self.assertTrue(any(x['type']=='CF' for x in a.get('2023',[])))

if __name__=='__main__':unittest.main()
