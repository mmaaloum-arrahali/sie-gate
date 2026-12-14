import unittest
from ipbox.procedure_orchestrator import orchestrate_evidence
from ipbox.journey_engine import _attach_outcomes


class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.paths = [dict(id=p, type='CF', years=['2021'], date_start='2023-01-01',
                           events=[dict(documents=[dict(id=d)])]) for p,d in [('a',1),('b',2)]]
        self.step = dict(procedure_type='CF', fiscal_year='2021', device='IP BOX', round_number=1)
        self.doc = dict(document_id=1, filename='A.pdf', procedure_type='CF', validated=1, fiscal_years='2021')

    def test_document_disambiguates_whole_round(self):
        docs, rounds, pending, remainder = orchestrate_evidence(self.paths,[self.doc],
            [dict(self.step,document_id=1),self.step], '2021')
        self.assertEqual(list(docs),['a'])
        self.assertEqual(len(rounds['a'][0]['entries']),2)
        self.assertEqual((pending,remainder),([],[]))

    def test_ambiguous_and_conflicting_references(self):
        docs, rounds, pending, remainder = orchestrate_evidence(self.paths,[dict(self.doc,document_id=3)],
            [dict(self.step,document_id=d) for d in (1,2)])
        self.assertFalse(docs or rounds)
        self.assertEqual(pending,['A.pdf'])
        self.assertEqual(len(remainder),1)

    def test_outcomes_require_compatible_origin(self):
        outcome = dict(event_date='2024-01-01',fiscal_years='2021')
        future = dict(outcome,event_date='2020-01-01',documents=[{'id':1}])
        linked = dict(outcome,documents=[{'id':2}])
        self.assertEqual(_attach_outcomes(self.paths,[outcome,future,linked]),[outcome,future])
        self.assertEqual(self.paths[1]['outcomes'],[linked])
