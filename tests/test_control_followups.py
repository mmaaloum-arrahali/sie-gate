import copy
import json
import unittest
from datetime import date
from unittest.mock import patch


def process(pid, typ, when, stage, text, years=('2020',), family='F', **extra):
    return {'id': pid, 'type': typ, 'years': list(years), 'events': [
        {'family_id': family, 'event_date': when, 'stage_code_canonical': stage,
         'summary': text, **extra}]}


class ControlFollowupsTests(unittest.TestCase):
    def build(self, ps, pages=None):
        from ipbox.control_followups import build_control_followups
        return build_control_followups('F', ps, pages=pages or [], today=date(2026, 11, 23))

    def test_rpc_dic_sequence_preserves_both_steps_without_mutating_origins(self):
        rpc = process('rpc-1', 'RPC', '2023-12-29', 'rpc_filed', 'RPC déposée')
        dic = process('dic-1', 'DIC', '2024-09-30', 'dic_request', 'DIC reçue')
        dic['origin_process_id'] = 'rpc-1'
        cf = process('cf-1', 'CF', '2026-07-02', 'cf_start', 'Avis de vérification de comptabilité')
        ps = [rpc, dic, cf]; before = copy.deepcopy(ps)
        result = self.build(ps)
        self.assertEqual([(x['from_process_id'], x['to_process_id']) for x in result], [('rpc-1', 'cf-1'), ('dic-1', 'cf-1')])
        self.assertTrue(all(x['status'] == 'chronological_followup' for x in result))
        self.assertEqual(result[0]['shared_years'], ['2020'])
        self.assertIn('causal', result[0]['explanation'])
        self.assertEqual(ps, before)
        json.dumps(result)

    def test_only_closest_preceding_process_of_each_type_is_selected(self):
        ps = [process('rpc-1','RPC','2022-01-01','rpc_filed','RPC'),
              process('rpc-2','RPC','2024-01-01','rpc_filed','RPC'),
              process('cf-1','CF','2025-01-01','cf_start','Avis de vérification')]
        self.assertEqual([x['from_process_id'] for x in self.build(ps)], ['rpc-2'])

    def test_invalid_future_missing_same_day_and_cross_family_dates_never_link(self):
        cf = process('cf-1','CF','2025-01-01','cf_start','Avis de vérification')
        for when in ('0204-01-01','2024-02-31','', '2027-01-01','2025-01-01'):
            with self.subTest(when=when):
                self.assertEqual(self.build([process('rpc-1','RPC',when,'rpc_filed','RPC'), cf]), [])
        self.assertEqual(self.build([process('rpc-1','RPC','2024-01-01','rpc_filed','RPC',family='OTHER'), cf]), [])

    def test_prior_control_and_later_exchange_do_not_become_new_opening(self):
        cf = process('cf-1','CF','2023-01-01','cf_start','Avis de vérification')
        cf['events'].append({'event_date':'2025-01-01','stage_code_canonical':'cf_request','summary':'Demande de pièces'})
        rpc = process('rpc-1','RPC','2024-01-01','rpc_filed','RPC sur AMR')
        rpc['origin_process_id'] = 'cf-1'
        self.assertEqual(self.build([cf, rpc]), [])

    def test_fake_opening_accuse_and_information_response_are_excluded(self):
        rpc = process('rpc-1','RPC','2024-01-01','rpc_filed','RPC')
        for text in ('Accusé', 'Envoi éléments complémentaires', 'Nouveau RDV avec AF'):
            self.assertEqual(self.build([rpc, process('cf-1','CF','2025-01-01','cf_start',text)]), [])

    def test_copy_requests_hypothetical_or_existing_control_are_not_openings(self):
        rpc = process('rpc-1','RPC','2023-01-01','rpc_filed','RPC déposée')
        for text in ("Demande de copie de l avis de verification",
                     "Demande de communication de l'avis de vérification",
                     "Un avis de vérification pourrait être reçu",
                     "Avis de vérification du contrôle déjà en cours"):
            with self.subTest(text=text):
                cf = process('cf-1','CF','2024-01-01','cf_request',text)
                self.assertEqual(self.build([rpc,cf]), [])

    def test_distinct_years_and_first_known_act_are_explicitly_qualified(self):
        rpc = process('rpc-1','RPC','2022-01-01','rpc_instruction','Instruction RPC',years=('2019',))
        cf = process('cf-1','CF','2024-01-01','cf_proposal','Proposition de rectification',years=('2022',))
        item = self.build([rpc,cf])[0]
        self.assertEqual(item['shared_years'], [])
        self.assertIn('distincts', item['explanation'])
        self.assertIn('incomplète', item['explanation'])

    def test_page_evidence_and_explicit_link_are_sourced_verbatim(self):
        rpc = process('rpc-1','RPC','2023-01-01','rpc_filed','RPC déposée')
        cf = process('cf-1','CF','2024-01-01','cf_start','Avis de vérification',documents=[{'id':7}])
        quote = 'Le contrôle fiscal est engagé à la suite de votre réclamation du 01/01/2023.'
        item = self.build([rpc,cf],pages=[{'document_id':7,'page_no':2,'text':quote}])[0]
        self.assertEqual(item['status'], 'documented_link')
        ev = next(x for x in item['evidence'] if x['role']=='explicit_link')
        self.assertEqual((ev['document_id'],ev['page'],ev['quote']), (7,2,quote))

    def test_generic_page_mention_does_not_assert_explicit_link(self):
        rpc = process('rpc-1','RPC','2023-01-01','rpc_filed','RPC déposée')
        cf = process('cf-1','CF','2024-01-01','cf_start','Avis de vérification',documents=[{'id':7}])
        item = self.build([rpc,cf],pages=[{'document_id':7,'page_no':1,'text':'Contrôle fiscal. Une réclamation a été déposée.'}])[0]
        self.assertEqual(item['status'],'chronological_followup')

    def test_negated_hypothetical_and_other_request_links_are_not_documented(self):
        rpc = process('rpc-1','RPC','2023-01-01','rpc_filed','RPC déposée')
        cf = process('cf-1','CF','2024-01-01','cf_start','Avis de vérification',documents=[{'id':7}])
        for quote in ("Le contrôle fiscal n'a pas été déclenché par votre réclamation.",
                      'Un contrôle fiscal pourrait être déclenché par une réclamation.',
                      'Un contrôle fiscal serait engagé à la suite de votre réclamation.',
                      'Le contrôle fiscal est engagé à la suite de votre réclamation du 01/01/2022.'):
            with self.subTest(quote=quote):
                item = self.build([rpc,cf],pages=[{'document_id':7,'page_no':1,'text':quote}])[0]
                self.assertEqual(item['status'],'chronological_followup')

    def test_explicit_link_to_another_dated_control_is_only_chronological(self):
        rpc = process('rpc-1','RPC','2023-01-01','rpc_filed','RPC déposée')
        cf = process('cf-1','CF','2025-01-01','cf_start','Avis de vérification',documents=[{'id':7}])
        for quote in ('Le contrôle fiscal de 2023 a été engagé à la suite de votre réclamation du 01/01/2023.',
                      'Le contrôle fiscal du 02/01/2023 a été engagé à la suite de votre réclamation du 01/01/2023.',
                      'Le contrôle fiscal des exercices 2018 et 2019 a été engagé à la suite de votre réclamation du 01/01/2023.'):
            with self.subTest(quote=quote):
                item = self.build([rpc,cf],pages=[{'document_id':7,'page_no':1,'text':quote}])[0]
                self.assertEqual(item['status'],'chronological_followup')

    def test_embedded_request_and_opening_dates_beat_later_document_dates(self):
        rpc = process('rpc-1','RPC','2024-04-25','rpc_decision','Rejet RPC',documents=[{'id':1}])
        cf = process('cf-1','CF','2025-07-24','cf_observations','Réponse au contrôle',documents=[{'id':2}])
        pages = [{'document_id':1,'page_no':1,'text':'Date de réclamation 02/01/2023. Objet : rejet.'},
                 {'document_id':2,'page_no':1,'text':"Par suite de la réunion d’ouverture du 10 juin 2025, voici les documents."}]
        item = self.build([rpc,cf],pages=pages)[0]
        self.assertEqual((item['from_date'],item['to_date']),('2023-01-02','2025-06-10'))
        self.assertEqual(item['evidence'][0]['document_id'],1)

    def test_journey_exposes_followups_separately_from_origin_threads(self):
        from ipbox.journey_engine import build_family_journeys
        data = {'recs': [], 'docs': [], 'finance': [], '_followup_pages': [], 'events': [
            {'id':1,'family_id':'F','event_date':'2023-01-01','event_type':'rpc_filed',
             'summary':'RPC déposée','phase':'RPC','fiscal_years':'2020'},
            {'id':2,'family_id':'F','event_date':'2024-01-01','event_type':'controle_fiscal',
             'summary':'Avis de vérification de comptabilité','phase':'Contrôle fiscal','fiscal_years':'2020'}]}
        journey = build_family_journeys('F', prefetched=data)
        self.assertEqual(len(journey.get('control_followups', [])), 1)
        self.assertTrue(all(not p.get('origin_process_id') for p in journey['processes']))

    def test_portfolio_uses_worklist_family_id_contract(self):
        from ipbox.control_followups import portfolio_control_followups
        data = {'recs': [], 'docs': [], 'finance': [], 'events': [
            {'id':1,'family_id':'F','event_date':'2023-01-01','event_type':'rpc_filed',
             'summary':'RPC déposée','phase':'RPC','fiscal_years':'2020'},
            {'id':2,'family_id':'F','event_date':'2024-01-01','event_type':'controle_fiscal',
             'summary':'Avis de vérification de comptabilité','phase':'Contrôle fiscal','fiscal_years':'2020'}]}
        with patch('ipbox.analytics.family_worklist',return_value=[{'family_id':'F','company':'Example'}]), \
             patch('ipbox.journey_engine.bulk_journey_inputs',return_value={'F':data}):
            result = portfolio_control_followups()
        self.assertEqual(result['summary'],{'families':1,'links':1,'documented_links':0,'chronological_links':1})
        self.assertEqual(result['items'][0]['company'],'Example')


if __name__ == '__main__':
    unittest.main()
