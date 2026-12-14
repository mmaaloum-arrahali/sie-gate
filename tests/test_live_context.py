import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ipbox import storage
from ipbox.local_context import related_cases
from ipbox.learning_insights import learning_insights


class LiveContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.patcher=patch.object(storage,'DB_PATH',Path(self.tmp.name)/'test.db');self.patcher.start();storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display,naf_code,naf_version) VALUES('A','A','Alpha','62.01Z','NAFRev2')")
            con.execute("INSERT INTO case_families(id,company_norm,company_display,naf_code,naf_version) VALUES('B','B','Beta','60.20A','NAFRev2')")
        self.families=[{'family_id':'A','company':'Alpha','region':'Grand Est','sie':'SIE Nancy','years':'2023','process_lanes':['CF'],'activity':{'version':'NAFRev2','division':'62','code':'62.01Z'}},
                       {'family_id':'B','company':'Beta','region':'Grand Est','sie':'SIE Metz','years':'2023','process_lanes':['CF'],'activity':{'version':'NAFRev2','division':'60','code':'60.20A'}}]

    def tearDown(self):
        self.patcher.stop();self.tmp.cleanup()

    def test_geography_and_sector_are_conjunctive_for_related_cases(self):
        with patch('ipbox.local_context.family_worklist',return_value=self.families):
            data=related_cases('region','Grand Est',sie='SIE Nancy',sector='NAFRev2:62')
            self.assertEqual([x['family_id'] for x in data['cases']],['A'])
            self.assertEqual(related_cases('region','Grand Est',sie='SIE Nancy',sector='NAFRev2:60')['total'],0)

    def test_sector_can_be_explored_without_geography_and_without_inferred_classification(self):
        with patch('ipbox.local_context.family_worklist',return_value=self.families):
            data=related_cases('sector','NAFRev2:62')
            self.assertEqual([x['family_id'] for x in data['cases']],['A'])

    def test_documentary_learning_accepts_the_same_sector_and_city_filters(self):
        data=learning_insights(scope_type='global',sector='NAFRev2:62',activity='NAFRev2:62.01Z',city='Nancy')
        self.assertEqual(data['scope']['cross_filters']['sector'],'NAFRev2:62')
        self.assertEqual(data['summary']['adverse_documented_families'],0)

    def test_sector_filter_applies_to_governance_cards_too(self):
        with storage.db() as con:
            con.execute("INSERT INTO knowledge_cards(scope_type,scope_value,title,observation,recommendation,validated) VALUES('global','','Carte globale','Observation','Recommandation',1)")
        data=learning_insights(scope_type='global',sector='NAFRev2:62')
        self.assertEqual(data['manager_validated_cards'],[])
