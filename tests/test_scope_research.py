import unittest

from ipbox import scope_research as service


def family(fid, outcome='favorable', year='2020', procedure='reclamation_contentieuse', closed=True):
    return {'family_id': fid, 'company': fid, 'sie': 'SIE Rennes', 'inspector': 'Inspecteur actuel',
            'region': 'Bretagne', 'years': [year], 'lifecycle': 'cloture' if closed else 'en_cours',
            'outcome': outcome, 'year_states': {year: {'procedural': {
                'kind': 'closed' if closed else 'open', 'terminal': closed,
                'procedure': procedure, 'outcome': outcome}}}}


def document(did, fid, inspector='Alice Martin', year='2020', procedure='reclamation_contentieuse', theme='Nexus'):
    return {'document_id': did, 'case_id': str(did), 'family_id': fid, 'filename': 'demande.pdf',
            'validated': 1, 'source_quality': 'procedure_admin', 'inspector': inspector,
            'sie': 'SIE Rennes', 'service': 'DRFIP Bretagne', 'doc_date': '2022-01-01',
            'fiscal_years': year, 'procedure_type': procedure, 'phase': 'rpc_instruction',
            'structured_json': {'question_requests': {'applicable': True, 'questions': [
                {'page': 1, 'passage': 'Veuillez fournir le calcul détaillé du ratio Nexus pour cet actif.',
                 'themes': [theme], 'dispositifs': ['IP_BOX']}]}}}


class ScopeResearchTests(unittest.TestCase):
    def build(self, families=None, documents=None, **filters):
        return service.build_research(families or [], documents or [], **filters)

    def test_empty_search_offers_options_without_expanding_to_all_cases(self):
        result = self.build([family('A')], [document(1, 'A')])
        self.assertEqual(result['families'], [])
        self.assertEqual(result['success']['actor']['rate'], None)
        self.assertTrue(any(o['value'] == 'Alice Martin' for o in result['options']))

    def test_general_control_formalities_never_seed_ipbox_similarity(self):
        a,b=document(1,'A'),document(2,'B',inspector='Bob')
        for d in (a,b):
            q=d['structured_json']['question_requests']['questions'][0]
            q.update(themes=['Comptabilité / traçabilité'],dispositifs=['PÉRIMÈTRE NON PRÉCISÉ'],
                     passage='Merci de présenter le fichier des écritures comptables lors de notre première intervention.')
        result=self.build([family('A'),family('B')],[a,b],axis='inspector',value='Alice')
        self.assertEqual(result['questions'],[])
        self.assertEqual(len(result['general_questions']),1)
        self.assertEqual(result['similar_families'],[])

    def test_substantive_readings_supply_learning_and_comparison_without_closed_cases(self):
        docs=[document(1,'A'),document(2,'B',inspector='Bob')]
        lessons=[{'id':str(i),'document_id':i,'family_id':fid,'topic':'originalite','kind':'objection',
                  'summary':'Choix de conception insuffisamment justifiés','lesson':'Relier les choix aux pièces',
                  'quote':'Le service estime les choix insuffisamment justifiés.',
                  'procedure':'RPC','fiscal_years':'2020','inspector':actor,'outcome':''}
                 for i,fid,actor in [(1,'A','Alice'),(2,'B','Bob')]]
        result=self.build([family('A',closed=False),family('B',closed=False)],docs,
                          lessons=lessons,axis='inspector',value='Alice')
        self.assertEqual(result['learning']['topics'][0]['family_count'],1)
        self.assertEqual(result['success']['actor']['document_positions']['objections'],1)
        self.assertIsNone(result['success']['actor']['rate'])
        self.assertEqual([f['family_id'] for f in result['similar_families']],['B'])
        self.assertEqual(result['success']['similar']['document_positions']['objections'],1)

    def test_passage_specific_year_is_not_replaced_by_multi_year_document(self):
        doc=document(1,'A',year='2020;2021')
        lesson={'id':'one','document_id':1,'family_id':'A','topic':'procedure','kind':'decision',
                'summary':'Plafond de la seule demande 2020','quote':'La réclamation 2020 est plafonnée.',
                'fiscal_years':'2020','procedure':'RPC','outcome':'favorable_partiel'}
        result=self.build([family('A',year='2021')],[doc],lessons=[lesson],axis='company',value='A',year='2021')
        self.assertEqual(result['learning']['topics'],[])
        self.assertEqual(result['success']['actor']['document_positions']['partial'],0)

    def test_document_actor_does_not_inherit_the_current_family_inspector(self):
        f = family('A')
        result = self.build([f], [document(1, 'A')], axis='inspector', value='actuel')
        self.assertEqual(len(result['families']), 1)
        self.assertEqual(result['questions'], [])
        result = self.build([f], [document(1, 'A')], axis='inspector', value='alice')
        self.assertEqual(result['questions'][0]['inspector'], 'Alice Martin')
        self.assertEqual(result['questions'][0]['attribution'], 'direct')

    def test_year_and_procedure_must_match_the_same_source(self):
        docs = [document(1, 'A', year='2020'), document(2, 'A', year='2021', procedure='controle_fiscal')]
        result = self.build([family('A')], docs, axis='inspector', value='Alice', year='2020', procedure='CF')
        self.assertEqual(result['families'], [])
        self.assertEqual(result['similar_families'], [])

    def test_similar_cohort_requires_question_and_procedure_and_excludes_source_families(self):
        fams = [family('A'), family('B'), family('C'), family('D')]
        docs = [document(1, 'A'), document(2, 'B', inspector='Bob'),
                document(3, 'C', inspector='Bob', procedure='controle_fiscal'),
                document(4, 'D', inspector='Bob', theme='Originalité')]
        result = self.build(fams, docs, axis='inspector', value='Alice')
        self.assertEqual([f['family_id'] for f in result['similar_families']], ['B'])
        self.assertEqual(result['success']['similar']['total'], 1)

    def test_closed_denominator_excludes_open_and_unknown_and_separates_partial(self):
        fams = [family('A'), family('B', 'favorable_partiel'), family('C', 'defavorable'),
                family('D', closed=False), {'family_id': 'E', 'company': 'E', 'sie': 'SIE Rennes'}]
        sources = [{'family_id': f['family_id'], 'sie': 'SIE Rennes', 'fiscal_years': '2020',
                    'procedure_type': 'reclamation_contentieuse', 'stage_code': 'clos_accepte',
                    'issue_outcome': f.get('outcome', '')} for f in fams]
        result = self.build(fams, [], source_records=sources, axis='sie', value='Rennes')
        stats = result['success']['actor']
        self.assertEqual((stats['closed'], stats['favorable'], stats['partial'], stats['unfavorable']), (3, 1, 1, 1))
        self.assertEqual((stats['ongoing'], stats['unknown']), (1, 1))
        self.assertAlmostEqual(stats['rate'], 33.3)
        self.assertTrue(stats['small_sample'])

    def test_one_family_is_counted_once_despite_multiple_documents_and_years(self):
        f = family('A');f['inspector'] = 'Alice Martin';f['year_states']['2021'] = f['year_states']['2020']
        decision = document(1, 'A');decision.update(source_quality='decision_admin',outcome='favorable',structured_json={},phase='rpc_decision')
        result = self.build([f, f], [decision, document(2, 'A')], axis='inspector', value='Alice')
        self.assertEqual(result['scope']['family_count'], 1)
        self.assertEqual(result['success']['actor']['closed'], 1)

    def test_credit_only_and_taxpayer_letters_are_not_attributed_as_inspector_questions(self):
        a = document(1, 'A');a['fiscal_scheme'] = 'CIR'
        b = document(2, 'B');b['source_quality'] = 'taxpayer_submission'
        result = self.build([family('A'), family('B')], [a, b], axis='sie', value='Rennes')
        self.assertEqual(result['questions'], [])

    def test_empty_results_do_not_fallback_to_global_portfolio(self):
        result = self.build([family('A')], [document(1, 'A')], axis='direction', value='inexistant')
        self.assertEqual(result['scope']['family_count'], 0)
        self.assertEqual(result['families'], [])
        self.assertIsNone(result['success']['similar']['rate'])

    def test_historical_inspector_does_not_receive_another_actors_success(self):
        f = family('A')
        old = document(1, 'A', inspector='Alice Martin')
        decision = document(2, 'A', inspector='Inspecteur actuel')
        decision.update(source_quality='decision_admin', phase='rpc_decision', outcome='favorable')
        result = self.build([f], [old, decision], axis='inspector', value='Alice')
        self.assertEqual(len(result['families']), 1)
        self.assertIsNone(result['success']['actor']['rate'])
        self.assertEqual(result['success']['actor']['unknown'], 1)

    def test_actor_success_never_uses_another_year_or_procedure_closure(self):
        f = family('A', year='2021', procedure='controle_fiscal');f['inspector'] = 'Alice Martin'
        result = self.build([f], [document(1, 'A', year='2020')], axis='inspector', value='Alice')
        self.assertIsNone(result['success']['actor']['rate'])
        self.assertEqual(result['success']['actor']['unknown'], 1)

    def test_current_actor_without_any_attributable_closure_stays_unknown(self):
        f = family('A');f['inspector'] = 'Alice Martin'
        result = self.build([f], [document(1, 'A')], axis='inspector', value='Alice')
        self.assertIsNone(result['success']['actor']['rate'])

    def test_actor_decision_must_prove_each_retained_year_and_procedure(self):
        f = family('A', year='2021', procedure='controle_fiscal')
        question = document(1, 'A', year='2021', procedure='controle_fiscal')
        alice = document(2, 'A', year='2020')
        bob = document(3, 'A', inspector='Bob', year='2021', procedure='controle_fiscal')
        for d in (alice, bob):
            d.update(source_quality='decision_admin', outcome='favorable', structured_json={})
        result = self.build([f], [question, alice, bob], axis='inspector', value='Alice')
        self.assertIsNone(result['success']['actor']['rate'])
        self.assertEqual(result['success']['actor']['documented_closed'], 0)

    def test_financial_rollup_cannot_attribute_current_sie_to_historical_year(self):
        f = family('A'); f['sie'] = 'SIE Paris'
        money = {'family_id':'A','sie':'SIE Paris','fiscal_years':'2019','procedure_type':'CF'}
        result = self.build([f], [], financials=[money], axis='sie', value='Paris', year='2019', procedure='CF')
        self.assertEqual(result['families'], [])

    def test_unknown_financial_amount_stays_unknown_after_year_filter(self):
        result = self.build([family('A')], [document(1,'A')], axis='company',value='A',year='2020',
                            financials=[{'family_id':'A','fiscal_years':'2020','is_gain_claimed':0}])
        self.assertIsNone(result['scope']['finance']['tracked'])
        self.assertEqual(result['scope']['unknown_amount_families'],1)

    def test_similar_questions_do_not_borrow_a_closure_from_another_year(self):
        result = self.build([family('A'),family('B',year='2021')],
                            [document(1,'A'),document(2,'B',inspector='Bob')],
                            axis='inspector',value='Alice')
        self.assertEqual(len(result['similar_families']),1)
        self.assertIsNone(result['success']['similar']['rate'])

    def test_dismissed_question_never_becomes_evidence_or_a_similarity_seed(self):
        from ipbox.question_intelligence import question_signature
        doc = document(1, 'A')
        q = doc['structured_json']['question_requests']['questions'][0]
        signature = question_signature(1, 1, 'Nexus', 'IP_BOX', q['passage'])
        result = self.build([family('A'), family('B')], [doc, document(2, 'B', inspector='Bob')],
                            axis='inspector', value='Alice',
                            question_reviews=[{'signature':signature,'verdict':'dismissed'}])
        self.assertEqual(result['questions'], [])
        self.assertEqual(result['similar_families'], [])

    def test_numbered_and_bulleted_demands_remain_complete_source_passages(self):
        from ipbox.question_intelligence import extract_requests
        page = {'page': 1, 'text': 'Pour instruire votre réclamation au titre de l’article 238, veuillez communiquer les éléments suivants :\n'
                '1) Description de l’actif et de son caractère original protégé par le droit d’auteur ;\n'
                '2) Copies des contrats de concession pour les exercices concernés ;\n'
                '- Détail du calcul du ratio Nexus et des dépenses de recherche ;\n'
                'Je vous prie d’agréer mes salutations.'}
        result = extract_requests([page], 'rpc_instruction', 'demande.pdf')
        passages = [q['passage'] for q in result['questions']]
        self.assertIn('2) Copies des contrats de concession pour les exercices concernés ;', passages)
        self.assertTrue(any('ratio Nexus' in p for p in passages))
        self.assertFalse(any('salutations' in p for p in passages))
        self.assertTrue(any('IP_BOX' in q['dispositifs'] for q in result['questions']))

    def test_plain_numbered_list_without_an_explicit_request_is_not_an_inspector_question(self):
        from ipbox.question_intelligence import extract_requests
        result = extract_requests([{'page':1,'text':'Notre société dispose des éléments suivants :\n1) Contrats de concession signés ;\n2) Calcul Nexus et dépenses de recherche.'}], 'rpc_instruction', 'annexe.pdf')
        self.assertEqual(result['questions'], [])


if __name__ == '__main__':
    unittest.main()
