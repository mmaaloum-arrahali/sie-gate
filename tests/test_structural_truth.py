"""Regression checks against false procedural causality and false fiscal years."""
import unittest
from ipbox.document_scope import analyze_year_scope
from ipbox.journey_engine import (_attach_rpc_origins,_attach_dic_origins,_attach_litigation,
                                  _build_process_threads,build_family_journeys,bulk_journey_inputs)


def proc(typ,id,year='2022',date='',stat=''):
    return {'id':id,'type':typ,'label':typ,'short_label':typ,'years':[year],
            'date_start':date,'date_end':date,'current':{},'events':[
            {'source_status':stat,'phase':stat,'summary':stat}], 'stage_groups':[]}

class StructuralTruthTests(unittest.TestCase):
    def test_dic_marker_does_not_create_a_control_fiscal_lane(self):
        from ipbox.journey_engine import _structured_source_processes
        dic_row={'procedure_type':'controle_fiscal','stage_code':'dic_en_cours',
                 'status':'CONTRÔLE FISCAL','comments':'28/05/2026 : Demande d’information complémentaire de l’AF'}
        types=[ptype for ptype,_stage in _structured_source_processes(dic_row)]
        self.assertEqual(types,['DIC'])

    def test_explicit_control_marker_keeps_a_control_lane(self):
        from ipbox.journey_engine import _structured_source_processes
        cf_row={'procedure_type':'controle_fiscal','stage_code':'cf_request',
                'status':'CONTRÔLE FISCAL','comments':'Engagement du contrôle ; proposition de rectification'}
        types=[ptype for ptype,_stage in _structured_source_processes(cf_row)]
        self.assertEqual(types,['CF'])
    def test_dossier_verification_accepts_documented_equasens_claim_with_distinct_dic(self):
        from ipbox.analytics import dossier_self_test
        journeys=build_family_journeys('FAM_DA8AE3C74898')
        types={p['type'] for p in journeys['processes']}
        self.assertIn('RPC',types)
        self.assertIn('DIC',types)
        checks=dossier_self_test()
        self.assertTrue(checks['ok'],[t for t in checks['tests'] if not t['ok']])

    def test_procedural_verification_accepts_avanteam_rpc_ta_without_inventing_cf_origin(self):
        from ipbox.journey_engine import self_test
        journeys=build_family_journeys('FAM_7FCC0FCC758D')
        thread=next(t for t in journeys['threads'] if 'CONTENTIEUX' in t['process_types'])
        self.assertIn('RPC',thread['process_types'])
        self.assertNotIn('CF',thread['process_types'])
        checks=self_test()
        self.assertTrue(checks['ok'],[t for t in checks['checks'] if not t['ok']])

    def test_explicit_control_claim_litigation_chain_remains_supported(self):
        cf=proc('CF','cf-1',date='2022-01-01')
        rpc=proc('RPC','rpc-1',date='2023-01-01',stat='Réclamation après contrôle fiscal')
        ta=proc('CONTENTIEUX','ta-1',date='2024-01-01')
        _attach_rpc_origins([cf,rpc,ta]);_attach_litigation([cf,rpc,ta])
        self.assertEqual(rpc.get('origin_process_id'),'cf-1')
        self.assertEqual(ta.get('origin_process_id'),'rpc-1')
        self.assertEqual(set(_build_process_threads([cf,rpc,ta])[0]['process_types']),{'CF','RPC','CONTENTIEUX'})

    def test_shared_years_and_dates_do_not_prove_control_claim_origin(self):
        cf=proc('CF','cf-1',date='2022-01-01')
        rpc=proc('RPC','rpc-1',date='2023-01-01',stat='Réclamation contentieuse')
        _attach_rpc_origins([cf,rpc])
        self.assertFalse(rpc.get('origin_process_id'))

    def test_control_origin_mentions_accept_accents_in_phase_or_status(self):
        for field in ('phase','source_status'):
            for mention in ('Réclamation après contrôle fiscal','Reclamation apres controle fiscal'):
                with self.subTest(field=field,mention=mention):
                    cf=proc('CF','cf-1',date='2022-01-01')
                    rpc=proc('RPC','rpc-1',date='2023-01-01')
                    rpc['events']=[{field:mention}]
                    _attach_rpc_origins([cf,rpc])
                    self.assertEqual(rpc.get('origin_process_id'),'cf-1')

    def test_rpc_dic_explicit_correct_direction(self):
        rpc=proc('RPC','rpc-1',date='2024-06-01')
        dic=proc('DIC','dic-1',date='2024-06-28',stat='RPC-DIC')
        _attach_rpc_origins([rpc,dic]);_attach_dic_origins([rpc,dic])
        self.assertEqual(dic.get('origin_process_id'),'rpc-1')
        self.assertFalse(rpc.get('origin_process_id'))
        threads=_build_process_threads([rpc,dic])
        self.assertEqual(len(threads),1)
        self.assertEqual(threads[0]['label'],'RPC · demande d’informations')
    def test_dic_dated_before_rpc_no_inferred_chain(self):
        rpc=proc('RPC','rpc-1',date='2024-07-01')
        dic=proc('DIC','dic-1',date='2024-06-20',stat='RPC-DIC')
        _attach_dic_origins([rpc,dic])
        self.assertFalse(dic.get('origin_process_id'))
        self.assertIn('incohérents',dic.get('relationship_review',''))
    def test_dic_no_automatic_judicial_appeal(self):
        dic=proc('DIC','dic-1',date='2024-03-01')
        ta=proc('CONTENTIEUX','ta-1',date='2025-06-20')
        _attach_litigation([dic,ta])
        self.assertFalse(ta.get('origin_process_id'))
    def test_document_date_not_fiscal_year(self):
        s='Bordeaux, le 28 mai 2025. La société sollicite un dégrèvement d’IS au titre des exercices 2021 et 2022.'
        r=analyze_year_scope([{'page':1,'text':s}])
        self.assertEqual(r['concerned_years_candidates'],['2021','2022'])
        self.assertNotIn('2025',r['concerned_years_candidates'])
    def test_legal_reference_and_lookback_do_not_count(self):
        s='Conformément à la loi de finances pour 2019 et aux dépenses Nexus des exercices antérieurs. La demande CIR porte sur l’année 2021.'
        r=analyze_year_scope([{'page':1,'text':s}])
        self.assertEqual(r['concerned_years_candidates'],['2021'])
    def test_control_date_does_not_become_claim_scope(self):
        s='Vérification réalisée courant l’année 2024, relative aux exercices 2021 et 2022.'
        r=analyze_year_scope([{'page':1,'text':s}])
        self.assertEqual(r['concerned_years_candidates'],['2021','2022'])
    def test_corpus_never_suggests_dic_to_rpc_or_dic_to_ta(self):
        for fid,pre in bulk_journey_inputs().items():
            for t in build_family_journeys(fid,pre)['threads']:
                self.assertNotIn('DIC → RPC',t['label'],fid)
                self.assertNotIn('DIC → TA',t['label'],fid)

if __name__=='__main__':unittest.main()
