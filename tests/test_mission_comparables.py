import unittest
from unittest.mock import patch
from ipbox import mission_comparables as mc


class RelevanceTests(unittest.TestCase):
    def test_relevance_explains_exact_partial_different_and_missing_criteria(self):
        context={'region':'Grand Est','city':'Nancy','sie':'SIE Nancy','activity':'NAFRev2:62.01Z','procedure':'RPC','year':'2023'}
        candidate={'region':'Grand Est','cities':['Nancy'],'sie':'SIE Metz','activity':{'version':'NAFRev2','code':'62.02A','division':'62'},'matching_years':['2023']}
        result=mc.relevance(candidate,context)
        self.assertLess(result['score'],100)
        self.assertGreater(result['score'],0)
        self.assertIn('SIE',result['different'])
        self.assertIn('Sous-activité NAF',result['partial'])
        self.assertIn('Ville',result['matched'])
        self.assertEqual(mc.relevance({'matching_years':['2023']},context)['missing'],['Région','Ville','SIE','Sous-activité NAF'])

    def test_broad_region_alone_is_not_presented_as_strong_evidence(self):
        result=mc.relevance({'region':'Grand Est'},{'region':'Grand Est'})
        self.assertEqual(result['score'],100)
        self.assertNotEqual(result['level'],'forte')
        self.assertFalse(result['legal_prediction'])

    def test_specificity_labels_require_observed_fields_and_the_same_naf_version(self):
        context={'region':'Grand Est','city':'Nancy','sie':'SIE Nancy','activity':'NAFRev2:62.01Z'}
        exact={'region':'Grand Est','cities':['Nancy'],'sie':'SIE Nancy',
               'activity':{'version':'NAFRev2','code':'62.01Z','division':'62'}}
        result=mc.relevance(exact,context)
        self.assertEqual(result['activity_match']['level'],'subactivity')
        self.assertEqual(result['territory_match']['level'],'sie')
        other_version={**exact,'activity':{'version':'NAF2025','code':'62.01Z','division':'62'}}
        self.assertEqual(mc.relevance(other_version,context)['activity_match']['level'],'different')
        missing=mc.relevance({'region':'Non localisée','cities':[],'sie':''},context)
        self.assertEqual(missing['activity_match']['level'],'missing')
        self.assertEqual(missing['territory_match']['level'],'missing')
        self.assertEqual(mc.relevance({}, {})['matched'],[])

    def test_missing_criteria_distinguish_the_live_dossier_from_the_comparable(self):
        populated={'region':'Grand Est','sie':'SIE Nancy','activity':{'version':'NAFRev2','code':'62.01Z','division':'62'}}
        unrequested=mc.relevance(populated,{})
        self.assertFalse(unrequested['activity_match']['requested'])
        self.assertFalse(unrequested['territory_match']['requested'])
        self.assertIn('votre dossier',unrequested['activity_match']['label'])
        self.assertIn('votre dossier',unrequested['territory_match']['label'])
        missing=mc.relevance({},{'region':'Grand Est','activity':'NAFRev2:62.01Z'})
        self.assertTrue(missing['activity_match']['requested'])
        self.assertTrue(missing['territory_match']['requested'])
        self.assertIn('comparable',missing['activity_match']['label'])
        self.assertIn('comparable',missing['territory_match']['label'])

    def test_two_axes_are_queried_independently_and_cross_is_explicit(self):
        calls=[]
        def related(scope,value,**kw):
            calls.append((scope,value,kw))
            fid='A' if scope=='region' else 'B' if not kw.get('region') else 'C'
            return {'cases':[{'family_id':fid,'company':fid,'region':'Grand Est'}],'family_ids':[fid],'total':1,'filters':kw}
        with patch('ipbox.local_context.related_cases',side_effect=related):
            result=mc.mission_comparables(region='Grand Est',sector='NAFRev2:62',procedure='RPC',exclude='SELF')
        self.assertEqual(set(result['axes']),{'territory','sector','cross'})
        territory=next(x for x in calls if x[0]=='region')
        sector=next(x for x in calls if x[0]=='sector' and not x[2].get('region'))
        self.assertFalse(territory[2].get('sector'))
        self.assertFalse(sector[2].get('region'))
        self.assertTrue(all(x[2]['exclude']=='SELF' and x[2]['procedure']=='RPC' for x in calls))

    def test_empty_context_does_not_expand_to_unrelated_portfolio(self):
        with patch('ipbox.local_context.related_cases') as related:
            data=mc.mission_comparables(procedure='RPC')
            self.assertEqual(data['total'],0)
            self.assertEqual(data['cases'],[])
            related.assert_not_called()

    def test_most_relevant_case_is_sorted_before_display_limit(self):
        from ipbox.local_context import related_cases
        families=[{'family_id':str(i),'company':str(i),'region':'Grand Est','sie':'SIE Metz','years':['2023']} for i in range(21)]
        families[-1]['sie']='SIE Nancy'
        with patch('ipbox.local_context.family_worklist',return_value=families),patch('ipbox.local_context.rows',return_value=[]):
            data=related_cases('region','Grand Est',limit=1,rank_context={'region':'Grand Est','sie':'SIE Nancy'})
        self.assertEqual(data['cases'][0]['family_id'],'20')
        self.assertEqual(len(data['family_ids']),21)

    def test_brief_choices_keep_sector_options_independent_of_geography(self):
        calls=[]
        def options(**kw):
            calls.append(kw)
            return {'facets':{'regions':[{'value':'Grand Est','count':4}],'cities':[],'sies':[],
                              'sectors':[] if kw.get('region') else [{'value':'NAFRev2:58','count':21}],
                              'activities':[]},'unclassified':{'activity':43}}
        with patch('ipbox.local_context.discovery_options',side_effect=options):
            result=mc.mission_discovery_options(region='Grand Est',sector='NAFRev2:58',procedure='RPC')
        self.assertEqual(result['facets']['sectors'][0]['count'],21)
        self.assertEqual(result['filters']['region'],'Grand Est')
        self.assertTrue(any(not c.get('region') and c.get('sector') for c in calls))


class MissionCohortTests(unittest.TestCase):
    def family(self,fid,*,region='Grand Est',city='Nancy',sie='SIE Nancy',code='62.01Z',version='NAFRev2'):
        return {'family_id':fid,'company':fid,'region':region,'sie':sie,'years':['2023'],
                'manual_city':city,'activity':{'version':version,'code':code,'division':code[:2]}}

    def compare(self,families,*,case_rows=(),documents=(),motifs=(),**context):
        # Replace storage reads only: selection, annual membership, source links and ranking stay real.
        def read(sql,params=()):
            if 'SELECT id,manual_city' in sql:
                return [{'id':f['family_id'],'manual_city':f['manual_city']} for f in families if f.get('manual_city')]
            if 'FROM documents d JOIN cases' in sql:
                return [d for d in documents if d['family_id'] in params]
            if 'FROM motif_observations' in sql:
                return [m for m in motifs if m['family_id'] in params]
            if 'FROM cases c' in sql:
                return list(case_rows)
            raise AssertionError(sql)
        with patch('ipbox.local_context.family_worklist',return_value=families), \
             patch('ipbox.local_context.rows',side_effect=read), \
             patch('ipbox.local_context.bulk_journey_inputs',return_value={}), \
             patch('ipbox.local_context.build_family_journeys',return_value={'processes':[]}):
            return mc.mission_comparables(**context)

    def test_region_cohort_keeps_other_sies_and_ranks_exact_activity_first(self):
        families=[self.family('same-sie-sector',code='62.02A'),
                  self.family('exact-other-sie',city='Metz',sie='SIE Metz'),
                  self.family('exact-same-sie'),
                  self.family('other-region',region='Occitanie',city='Toulouse',sie='SIE Toulouse')]
        result=self.compare(families,region='Grand Est',city='Nancy',sie='SIE Nancy',activity='NAFRev2:62.01Z')
        self.assertEqual([c['family_id'] for c in result['cases']],
                         ['exact-same-sie','exact-other-sie','other-region','same-sie-sector'])
        territory=result['axes']['territory']
        self.assertEqual(set(territory['family_ids']),{'same-sie-sector','exact-other-sie','exact-same-sie'})
        self.assertEqual(territory['scope_type'],'region')
        self.assertEqual(territory['filters']['city'],'')
        self.assertEqual(territory['filters']['sie'],'')
        self.assertEqual(result['context']['sie'],'SIE Nancy')

    def test_cross_includes_same_sector_adjacent_codes_with_explicit_partial_match(self):
        families=[self.family('exact'),self.family('adjacent',code='62.02A'),
                  self.family('other-sector',code='58.29A')]
        result=self.compare(families,region='Grand Est',sector='NAFRev2:62',activity='NAFRev2:62.01Z')
        cross=result['axes']['cross']
        self.assertEqual(set(cross['family_ids']),{'exact','adjacent'})
        adjacent=next(c for c in cross['cases'] if c['family_id']=='adjacent')
        self.assertEqual(adjacent['relevance']['activity_match']['level'],'sector')
        self.assertIn('Sous-activité NAF',adjacent['relevance']['partial'])
        self.assertEqual(cross['filters']['sector'],'NAFRev2:62')
        self.assertEqual(cross['filters']['activity'],'')

    def test_same_sie_then_same_city_then_same_region_break_activity_ties(self):
        families=[self.family('region',city='Metz',sie='SIE Metz'),
                  self.family('city',sie='SIE Nancy Sud'),self.family('sie')]
        result=self.compare(families,region='Grand Est',city='Nancy',sie='SIE Nancy',activity='NAFRev2:62.01Z')
        self.assertEqual([c['family_id'] for c in result['cases']],['sie','city','region'])
        self.assertEqual([c['relevance']['territory_match']['level'] for c in result['cases']],['sie','city','region'])

    def test_specificity_is_ranked_before_each_axis_display_limit(self):
        families=[self.family(f'A{i:02}',code='62.02A') for i in range(25)]
        families.append(self.family('Z-exact',city='Metz',sie='SIE Metz'))
        result=self.compare(families,region='Grand Est',city='Nancy',sie='SIE Nancy',activity='NAFRev2:62.01Z',limit=1)
        self.assertEqual([c['family_id'] for c in result['cases']],['Z-exact'])
        self.assertEqual(result['total'],26)
        self.assertTrue(all(axis['cases'][0]['family_id']=='Z-exact' for axis in result['axes'].values()))

    def test_activity_cohort_never_matches_the_other_naf_namespace(self):
        families=[self.family('rev2'),self.family('2025',version='NAF2025')]
        result=self.compare(families,activity='NAFRev2:62.01Z')
        self.assertEqual([c['family_id'] for c in result['cases']],['rev2'])
        self.assertEqual(result['axes']['sector']['filters']['sector'],'NAFRev2:62')

    def test_unknown_cohort_never_falls_back_to_the_whole_portfolio(self):
        families=[self.family('A')]
        for context in ({'region':'Unknown region'},{'sector':'NAFRev2:99'},{'activity':'UnknownActivity'}):
            with self.subTest(context=context):
                result=self.compare(families,**context)
                self.assertEqual(result['total'],0)
                self.assertEqual(result['cases'],[])

    def test_city_and_sie_are_available_scopes_without_a_region(self):
        families=[self.family('sie'),self.family('city',sie='SIE Nancy Sud'),
                  self.family('other-city',city='Metz',sie='SIE Metz')]
        city=self.compare(families,city='Nancy',sie='SIE Nancy')
        self.assertEqual(city['axes']['territory']['scope_type'],'city')
        self.assertEqual({c['family_id'] for c in city['cases']},{'sie','city'})
        sie=self.compare(families,sie='SIE Nancy')
        self.assertEqual(sie['axes']['territory']['scope_type'],'sie')
        self.assertEqual([c['family_id'] for c in sie['cases']],['sie'])

    def test_deduplicated_results_keep_annual_filters_and_all_confirmed_sources(self):
        families=[self.family('included'),self.family('self'),self.family('other-year'),self.family('other-procedure')]
        case_rows=[{'id':fid,'family_id':fid,'procedure_type':ptype,'fiscal_years':year,
                    'validated':1,'has_document':1,'service_city':'Nancy'}
                   for fid,ptype,year in [('included','RPC','2023'),('self','RPC','2023'),
                                          ('other-year','RPC','2024'),('other-procedure','CF','2023')]]
        documents=[{'id':i,'filename':f'source-{i}.pdf','case_id':'included','family_id':'included',
                    'fiscal_years':'2023','procedure_type':'RPC','validated':1,'service_city':'Nancy'} for i in (10,11)]
        motifs=[{'id':i,'case_id':'included','family_id':'included','category':'Article 238',
                 'submotive':f'Motif {i}','fact':f'Fait {i}','pages':'2','rejection_axis':'eligibility',
                 'fiscal_years':'2023','procedure_type':'RPC','evidence_id':i,'source_file':f'source-{doc}.pdf',
                 'evidence_document_id':doc} for i,doc in ((20,10),(21,11))]
        result=self.compare(families,case_rows=case_rows,documents=documents,motifs=motifs,
                            region='Grand Est',activity='NAFRev2:62.01Z',procedure='RPC',year='2023',exclude='self')
        self.assertEqual(result['total'],1)
        self.assertEqual(result['shown'],1)
        case=result['cases'][0]
        self.assertEqual(case['family_id'],'included')
        self.assertEqual(set(case['comparison_axes']),{'territory','sector','cross'})
        self.assertEqual([m['id'] for m in case['motifs']],[20,21])
        self.assertEqual([m['document_ids'] for m in case['motifs']],[[10],[11]])
        self.assertFalse(case['relevance']['legal_prediction'])
