"""Non-régression P0: exercice × voie et apprentissages à provenance traçable."""
import unittest

from ipbox.bi_engine import regional_bi
from ipbox.procedure_truth import (annual_procedures, annual_disagreements,
    year_procedure_membership, family_year_matrix, normalize_procedure)
from ipbox.learning_insights import (learning_insights, document_fiscal_years, actor_role)
from ipbox.analytics import family_user_detail, consolidated_year_view
from ipbox.finance import family_finance


class ProcedureYearTruthTests(unittest.TestCase):
    def test_aliases_are_stable(self):
        for raw in ('CF','control','controle_fiscal','Contrôle fiscal'):
            self.assertEqual(normalize_procedure(raw), 'CF')
        self.assertEqual(normalize_procedure('reclamation_contentieuse'),'RPC')
        self.assertEqual(normalize_procedure('TA'),'CONTENTIEUX')
        self.assertEqual(normalize_procedure('non_qualifie'),'')

    def test_cross_year_process_never_inherits(self):
        model={'processes':[{'id':'cf-1','type':'CF','years':['2023'],'events':[{'fiscal_years':'2023'}]},
                            {'id':'rpc-1','type':'RPC','years':['2021'],'events':[{'fiscal_years':'2021'}]}]}
        self.assertEqual(year_procedure_membership('f','2021','control',journey=model)['status'],'absent')
        self.assertEqual(year_procedure_membership('f','2023','control',journey=model)['process_ids'],['cf-1'])
        self.assertEqual(year_procedure_membership('f','2021','rpc',journey=model)['process_ids'],['rpc-1'])

    def test_multiple_independent_processes_same_year(self):
        model={'processes':[{'id':'cf-1','type':'CF','years':['2020'],'events':[]},
                            {'id':'dic-2','type':'DIC','years':['2020'],'events':[]},
                            {'id':'rpc-1','type':'RPC','years':['2019','2021'],'events':[]}]}
        annual=annual_procedures(model,'2020')
        self.assertEqual({a['type'] for a in annual},{'CF','DIC'})
        self.assertEqual(len(family_year_matrix('f',journey=model)),3)

    def test_document_must_match_both_year_and_type(self):
        model={'processes':[{'id':'cf-1','type':'CF','years':['2022'],'events':[]}]}
        cases=[{'id':'x','validated':1,'procedure_type':'controle_fiscal','fiscal_years':'2023'},
               {'id':'y','validated':1,'procedure_type':'reclamation_contentieuse','fiscal_years':'2022'}]
        self.assertEqual(annual_procedures(model,'2022',cases)[0]['status'],'inferred')
        cases.append({'id':'z','validated':1,'procedure_type':'controle_fiscal','fiscal_years':'2022'})
        self.assertEqual(annual_procedures(model,'2022',cases)[0]['status'],'confirmed')

    def test_year_record_conflicts_are_not_silently_reconciled(self):
        issues=annual_disagreements('f','2021',[{'type':'RPC'}],
             [{'id':1,'fiscal_years':'2021','procedure_type':'controle_fiscal','source_name':'Tracker'}])
        self.assertEqual(len(issues),1)
        self.assertEqual(issues[0]['status'],'à_arbitrer')
        self.assertFalse(annual_disagreements('f','2022',[{'type':'RPC'}],
             [{'id':1,'fiscal_years':'2021','procedure_type':'controle_fiscal'}]))

    def test_invalid_year_must_not_guess(self):
        self.assertEqual(year_procedure_membership('f','', 'cf',journey={})['status'],'disputed')

    def test_actual_felix_cf_only_2023(self):
        fid='FAM_D6CF3518C8A6'
        self.assertEqual(year_procedure_membership(fid,'2021','CF')['status'],'absent')
        self.assertEqual(year_procedure_membership(fid,'2022','CF')['status'],'absent')
        self.assertIn(year_procedure_membership(fid,'2023','CF')['status'],('confirmed','inferred'))

    def test_actual_delta_multi_process_years(self):
        fid='FAM_7897F904EC3B'
        self.assertEqual(year_procedure_membership(fid,'2019','CF')['status'],'absent')
        self.assertEqual(year_procedure_membership(fid,'2021','CF')['status'],'absent')
        # The DIC census qualifies the uncorroborated CF label for the same year.
        self.assertEqual(year_procedure_membership(fid,'2020','CF')['status'],'absent')
        self.assertIn(year_procedure_membership(fid,'2020','DIC')['status'],('confirmed','inferred'))
        self.assertIn(year_procedure_membership(fid,'2021','RPC')['status'],('confirmed','inferred'))

    def test_bi_strict_never_returns_false_year(self):
        d=regional_bi(year='2021',procedure='control')
        fids={x['family_id'] for x in d['families']}
        self.assertNotIn('FAM_D6CF3518C8A6',fids)
        self.assertNotIn('FAM_7897F904EC3B',fids)
        for x in d['families']:
            self.assertTrue(any(p['type']=='CF' for p in x['annual_procedures']),x['family_id'])
        self.assertEqual(d['kpis']['families'],len(d['families']))

    def test_bi_keeps_verified_other_years(self):
        d=regional_bi(year='2023',procedure='control')
        fids={x['family_id'] for x in d['families']}
        self.assertIn('FAM_D6CF3518C8A6',fids)

    def test_annual_operational_status_separate(self):
        fid='FAM_D6CF3518C8A6'
        w=family_user_detail(fid)
        r=consolidated_year_view(fid,w,family_finance(fid))
        by_year={x['fiscal_year']:x for x in r}
        self.assertNotIn('Contrôle fiscal',by_year['2021']['procedures'])
        self.assertIn('Contrôle fiscal',by_year['2023']['procedures'])
        self.assertIn('operational_tracker_statuses',by_year['2021'])
        self.assertIn('procedure_instances',by_year['2021'])


class EvidenceLearningTests(unittest.TestCase):
    def test_role_of_correspondent_distinct_from_inspector(self):
        self.assertEqual(actor_role({'inspector_function':'Affaire suivie par'}),'correspondant_documenté')
        self.assertEqual(actor_role({'inspector_function':'Inspecteur divisionnaire des finances publiques'}),'inspecteur_documenté')
        self.assertEqual(actor_role({'inspector_function':'Non connu'}),'fonction_non_établie')

    def test_fiscal_year_field_cannot_use_context_year(self):
        raw='Litige traité comme exercice clos en 2021 (réclamation mentionnant IS 2020)'
        self.assertEqual(document_fiscal_years(raw),set())
        self.assertEqual(document_fiscal_years('31/08/2023 ; 31/08/2024'),{'2023','2024'})

    def test_region_deduplicated_by_families(self):
        d=learning_insights(scope_type='region',scope_value='Pays de la Loire')
        self.assertEqual(d['summary']['adverse_documented_families'],2)
        self.assertTrue(d['insights'])
        self.assertTrue(all(i['support_families']<=2 for i in d['insights']))
        self.assertTrue(all(i['evidence'] for i in d['insights']))
        self.assertTrue(all(i['status']=='observation_documentée_non_validée_comme_règle' for i in d['insights']))

    def test_personal_role_scope_does_not_double_count(self):
        a=learning_insights(scope_type='inspector',scope_value='Pierre REVERDY')
        b=learning_insights(scope_type='inspector',scope_value='Pierre REVERDY',role='correspondant_documenté')
        self.assertEqual(a['summary']['adverse_documented_families'],1)
        self.assertEqual(b['summary']['adverse_documented_families'],1)
        self.assertEqual({e['actor_role'] for x in a['insights'] for e in x['evidence']},{'inspecteur_documenté'})
        self.assertEqual({e['actor_role'] for x in b['insights'] for e in x['evidence']},{'correspondant_documenté'})

    def test_year_procedure_scope_uses_document_itself(self):
        r=learning_insights(scope_type='region',scope_value='Pays de la Loire', fiscal_year='2022',procedure='control')
        self.assertTrue(all('2022' in e['fiscal_years'] and e['procedure']=='CF'
                            for x in r['insights'] for e in x['evidence']))

    def test_candidates_not_presented_as_validated(self):
        r=learning_insights(scope_type='region',scope_value='Pays de la Loire')
        self.assertIn('learning_candidates',r)
        self.assertIn('manager_validated_cards',r)
        self.assertTrue(all(item['status'] in {'candidate','submitted','approved'} for item in r['learning_candidates']))

    def test_invalid_scope_rejected(self):
        with self.assertRaises(ValueError): learning_insights(scope_type='invalid')


if __name__=='__main__': unittest.main()
