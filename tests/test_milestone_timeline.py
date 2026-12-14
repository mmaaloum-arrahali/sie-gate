import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from ipbox.bi_timeline import aggregate_timeline
from ipbox.journey_engine import build_family_journeys, bulk_journey_inputs
from ipbox import storage
class TimelineTests(unittest.TestCase):
 def test_repeated_rounds_count_one_family_and_keep_independent_lanes(self):
  event={'id':1,'stage_code_canonical':'dic_request','fiscal_years':'2023'}
  data={'a':{'processes':[{'type':'DIC','years':['2023'],'events':[event,event,{**event,'id':2}]},{'type':'CF','years':['2023'],'events':[{'id':3,'stage_code_canonical':'cf_start','fiscal_years':'2023'}]}]}}
  lanes={x['type']:x for x in aggregate_timeline(data,'2023')['lanes']}
  self.assertEqual(lanes['DIC']['count'],1);self.assertEqual(lanes['DIC']['stages'][0]['count'],1);self.assertEqual(lanes['CF']['count'],1)
 def test_year_filter_does_not_use_event_date_or_inherit_unassigned_year(self):
  data={'a':{'processes':[{'type':'CF','years':['2022','2023'],'events':[{'id':1,'stage_code_canonical':'cf_proposal','fiscal_years':'2022','event_date':'2023-01-01'},{'id':2,'stage_code_canonical':'cf_start','fiscal_years':''}]}]}}
  lane=next(x for x in aggregate_timeline(data,'2023')['lanes'] if x['type']=='CF')
  self.assertEqual(lane['count'],1);self.assertFalse(any(x['count'] for x in lane['stages']))
 def test_synthetic_anchor_does_not_become_observed_milestone(self):
  data={'a':{'processes':[{'type':'DIC','years':['2023'],'events':[{'id':'virtual','stage_code_canonical':'dic_request','synthetic_anchor':True}]}]}}
  lane=next(x for x in aggregate_timeline(data)['lanes'] if x['type']=='DIC')
  self.assertFalse(any(x['count'] for x in lane['stages']))

 def test_identified_lane_denominator_includes_unobserved_and_manual_families(self):
  data={
   'observed':{'processes':[{'type':'CF','years':['2023'],'events':[{'stage_code_canonical':'cf_start','fiscal_years':'2023'}]}]},
   'tracker':{'processes':[{'type':'CF','years':['2023'],'events':[{'stage_code_canonical':'cf_start','synthetic_anchor':True}]}]},
   'manual':{'processes':[]}, 'outside':{'processes':[]}}
  lane=next(x for x in aggregate_timeline(data,'2023',[{'family_id':'manual','fiscal_year':'2023','procedure_type':'RH1'}])['lanes'] if x['type']=='CF')
  self.assertEqual(lane['count'],3)
  self.assertEqual(lane.get('scope_count'),4)
  self.assertEqual(lane.get('observed_count'),1)
  self.assertEqual(lane['unobserved_family_ids'],['manual','tracker'])
  observed=next(x for x in lane['stages'] if x['code']=='cf_start')
  manual=next(x for x in lane['stages'] if x['code']=='manual_round')
  self.assertEqual((observed['count'],observed['denominator'],observed['kind']),(1,3,'observed'))
  self.assertEqual((manual['count'],manual['denominator'],manual['kind']),(1,3,'to_qualify'))

 def test_filtered_out_year_does_not_supply_observed_numerator(self):
  data={'a':{'processes':[{'type':'CF','years':['2023'],'events':[{'stage_code_canonical':'cf_start','fiscal_years':'2022'}]}]}}
  lane=next(x for x in aggregate_timeline(data,'2023')['lanes'] if x['type']=='CF')
  self.assertEqual((lane['count'],lane.get('observed_count')),(1,0))

 def test_event_correction_is_visible_in_bulk_and_individual_journeys_without_changing_origin(self):
  with tempfile.TemporaryDirectory() as temp, patch.object(storage,'DB_PATH',Path(temp)/'fixture.db'):
   storage.init_db()
   with storage.db() as con:
    con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('fixture','fixture','Fixture')")
    con.execute("INSERT INTO case_events(id,family_id,event_date,event_type,summary,source_tier,fiscal_years,stage_code) VALUES(1,'fixture','2025-02-01','CF','Ouverture du contrôle fiscal','tracker_priority','2023','cf_start')")
    con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('event_updated','family','fixture',?)",(json.dumps({'event_id':1,'summary':'Correction de commentaire'}),))
    con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('event_updated','family','fixture','incomplete json')")
   bulk=bulk_journey_inputs()
   for prefetched in (None,bulk['fixture']):
    journey=build_family_journeys('fixture',prefetched=prefetched)
    event=next(e for p in journey['processes'] for e in p['events'] if 1 in e.get('raw_event_ids',[]))
    self.assertTrue(event.get('human_corrected'))
    self.assertEqual(event['source_tier'],'tracker_priority')
