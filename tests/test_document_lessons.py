import unittest

from ipbox.document_lessons import prepare_lessons, document_positions, topic_summaries


class DocumentaryLessonsTests(unittest.TestCase):
    def setUp(self):
        self.quote='Le service considère que les choix de conception propres au logiciel ne sont pas justifiés par les éléments présentés.'
        self.doc={'document_id':1,'family_id':'A','filename':'decision.pdf','company':'Alpha','fiscal_years':'2020',
                  'source_quality':'decision_admin','inspector':'Alice','procedure_type':'reclamation_contentieuse','sha256':'abc'}
        self.record={'id':'one','document_id':1,'page':2,'quote':self.quote,'topic':'originalite',
                     'kind':'decision','summary':'Choix de conception non justifiés.','lesson':'Relier les choix de conception aux pièces techniques.',
                     'outcome':'defavorable','source_sha256':'abc'}
        self.pages={1:[{'page':2,'text':'Motifs. '+self.quote}]}

    def prepare(self,record=None,doc=None,pages=None):
        return prepare_lessons([record or self.record],[doc or self.doc],pages if pages is not None else self.pages)

    def test_exact_page_and_hash_are_required(self):
        self.assertEqual(len(self.prepare()['entries']),1)
        self.assertFalse(self.prepare({**self.record,'page':1})['entries'])
        self.assertFalse(self.prepare({**self.record,'quote':'Une conclusion absente de la pièce.'})['entries'])
        self.assertFalse(self.prepare({**self.record,'source_sha256':'other'})['entries'])

    def test_years_are_json_lists_and_passage_scope_can_be_narrower_than_pdf(self):
        import json
        entry=self.prepare({**self.record,'fiscal_years':'2020'},
                           {**self.doc,'fiscal_years':'2020;2021'})['entries'][0]
        self.assertEqual(entry['years'],['2020'])
        json.dumps(entry)
        self.assertFalse(self.prepare({**self.record,'fiscal_years':'2021'})['entries'])

    def test_company_response_never_becomes_administrative_decision(self):
        doc={**self.doc,'source_quality':'taxpayer_submission'}
        self.assertFalse(self.prepare(doc=doc)['entries'])
        entry=self.prepare({**self.record,'kind':'response','outcome':''},doc)['entries'][0]
        self.assertEqual(document_positions([entry])['responses'],1)
        self.assertEqual(document_positions([entry])['unfavorable'],0)

    def test_provisional_objection_is_not_a_decision_and_actor_is_document_actor(self):
        entry=self.prepare({**self.record,'kind':'objection'}, {**self.doc,'source_quality':'procedure_admin'})['entries'][0]
        positions=document_positions([entry,entry])
        self.assertEqual((positions['objections'],positions['unfavorable']),(1,0))
        self.assertEqual(entry['inspector'],'Alice')
        self.assertEqual(entry['validation'],'lecture_documentaire_assistant')
        self.assertFalse(self.prepare(doc={**self.doc,'source_quality':'human_validated_document',
                                          'document_type':'Proposition de rectification'})['entries'])

    def test_summaries_count_distinct_families_and_keep_quoted_evidence(self):
        entry=self.prepare()['entries'][0]
        topic=topic_summaries([entry,{**entry,'id':'two'}])[0]
        self.assertEqual(topic['family_count'],1)
        self.assertEqual(topic['entries'][0]['quote'],self.quote)

    def test_mixed_fiscal_scheme_is_not_accepted_as_ipbox_lesson(self):
        self.assertFalse(self.prepare(doc={**self.doc,'fiscal_scheme':'CIR'})['entries'])
        self.assertFalse(self.prepare({**self.record,'scheme':'CII'})['entries'])

    def test_two_pdf_versions_of_one_judgment_are_one_favorable_act(self):
        entry=self.prepare()['entries'][0]
        records=[{**entry,'document_id':i,'act_id':'TA-2301859','outcome':'favorable'} for i in (204,208)]
        self.assertEqual(document_positions(records)['favorable'],1)

    def test_collection_notice_is_a_procedural_act_without_a_success_outcome(self):
        entry=self.prepare({**self.record,'kind':'procedural_act','outcome':''},
                           {**self.doc,'source_quality':'imported_unreviewed','document_type':'Avis de mise en recouvrement'})['entries'][0]
        positions=document_positions([entry])
        self.assertEqual((positions['favorable'],positions['unfavorable'],positions['objections']),(0,0,0))


if __name__=='__main__':unittest.main()
