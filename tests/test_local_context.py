import unittest
from unittest.mock import patch
try:
    from ipbox.local_context import related_cases
except ImportError:
    related_cases=None


class LocalContextTests(unittest.TestCase):
    def test_region_does_not_narrow_to_sie_and_undocumented_cases_have_no_rejection_facts(self):
        self.assertTrue(callable(related_cases))
        data=[{'family_id':'A','company':'Alpha','region':'Grand Est','sie':'SIE Nancy','years':'2023','process_lanes':['CF']},
              {'family_id':'B','company':'Beta','region':'Grand Est','sie':'SIE Metz','years':'2024','process_lanes':['RPC']},
              {'family_id':'C','company':'Gamma','region':'Occitanie','sie':'SIE Toulouse','years':'2023','process_lanes':['CF']}]
        with patch('ipbox.local_context.family_worklist',return_value=data),patch('ipbox.local_context.rows',return_value=[]):
            result=related_cases('region','Grand Est')
            self.assertEqual(result['total'],2)
            self.assertEqual(result['cases'][0]['motifs'],[])
            self.assertEqual(result['cases'][0]['documents'],[])
            result=related_cases('sie','SIE Nancy',procedure='CF')
            self.assertEqual([x['family_id'] for x in result['cases']],['A'])
            self.assertEqual(related_cases('region','Grand Est',procedure='CF',year='2024')['total'],0)

    def test_empty_or_unknown_scope_never_expands_to_portfolio(self):
        self.assertTrue(callable(related_cases))
        for kind,value in [('region',''),('global','all')]:
            with self.assertRaises(ValueError):related_cases(kind,value)
