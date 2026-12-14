import unittest

from ipbox.journey_engine import future_stages


class JourneyProjectionTests(unittest.TestCase):
    def test_dic_projection_keeps_only_unobserved_stages_as_possibilities(self):
        stages=future_stages('DIC','dic_request')
        self.assertEqual(stages[0]['code'],'dic_response')
        self.assertTrue(all(stage['conditional'] for stage in stages))
        self.assertNotIn('dic_request',[stage['code'] for stage in stages])

    def test_terminal_stage_has_no_future_projection(self):
        self.assertEqual(future_stages('CF','cf_final'),[])


class MultiYearTimelineTests(unittest.TestCase):
    def test_disjoint_dic_years_share_a_card_and_keep_all_steps(self):
        from ipbox.journey_engine import build_family_journeys
        journey = build_family_journeys('FAM_856624B09FD6')
        cards = journey['timeline_threads']
        dic = [card for card in cards if card['process_types'] == ['DIC']]
        self.assertEqual(len(dic),1)
        self.assertEqual(dic[0]['years'],['2020','2021','2022'])
        self.assertEqual(len(dic[0]['process_ids']),2)
        self.assertEqual(dic[0]['current']['date'],'2024-06-26')
        self.assertTrue(any('CONTENTIEUX' in card['process_types'] for card in cards))


if __name__=='__main__':
    unittest.main()
