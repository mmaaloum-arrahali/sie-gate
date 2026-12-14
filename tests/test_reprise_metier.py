"""Regression scenarios from the field audit, not synthetic status-only checks."""
import os, unittest
from unittest.mock import patch
from ipbox.canonical import canonicalize_events
from ipbox.journey_engine import classify_event
from ipbox.access_control import login, identify
from ipbox.integrity_rules import valid_date,run
from ipbox.server import _request_actor

class FakeRequest:
    def __init__(self,headers):self.headers=headers

class TestAuditRegression(unittest.TestCase):
    def test_cross_tracker_duplicate_different_lanes(self):
        events=[
          {'id':1,'family_id':'KOOKLIN','event_date':'2024-05-27','event_type':'memoire_contentieux', 'phase':'CTX-TA','summary':'AF demande DTJ par mail du 27/05/2024','fiscal_years':'2021'},
          {'id':2,'family_id':'KOOKLIN','event_date':'2024-05-27','event_type':'suivi', 'phase':'CF','summary':'AF demande DTJ par mail du 27/05/2024','fiscal_years':'2022'},
        ]
        result=canonicalize_events(events,classifier=classify_event)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['raw_event_ids'],[1,2])
        self.assertTrue(result[0]['classification_review_required'])
        self.assertNotEqual(result[0]['stage_code_canonical'],'ta_memoir')
    def test_same_date_different_fact_remains_distinct(self):
        events=[
          {'id':1,'event_date':'2025-05-26','event_type':'suivi','summary':'Dépôt de la requête au TA'},
          {'id':2,'event_date':'2025-05-26','event_type':'suivi','summary':'Réception d’une demande comptable spécifique'},
        ]
        self.assertEqual(len(canonicalize_events(events,classifier=classify_event)),2)
    def test_invalid_dates(self):
        self.assertFalse(valid_date('2022-21-20'))
        self.assertFalse(valid_date('0204-03-20'))
        self.assertTrue(valid_date('2025-05-26'))
    def test_privilege_cannot_be_spoofed_by_header(self):
        guessed=_request_actor(FakeRequest({'X-IPBox-User':'nonexistent','X-IPBox-Role':'admin'}))
        self.assertEqual(guessed['role'],'consultant')
        guessed=_request_actor(FakeRequest({'X-IPBox-User':'manager','X-IPBox-Role':'manager'}))
        self.assertEqual(guessed['role'],'consultant')
    def test_manager_session_uses_pin_and_token(self):
        with patch.dict(os.environ,{'IPBOX_MANAGER_PIN':'some-long-test-pin'}):
            self.assertIsNone(login('admin','wrong'))
            token=login('manager','some-long-test-pin')
            self.assertTrue(identify('manager',token))
            self.assertFalse(identify('admin',token))
            self.assertEqual(_request_actor(FakeRequest({'X-IPBox-User':'manager','X-IPBox-Role':'admin','X-IPBox-Session':token}))['role'],'manager')
    def test_live_database_has_enforced_foreign_keys(self):
        self.assertTrue(run(0)['ok'])
    def test_seed_document_cannot_be_ready_without_text(self):
        from ipbox.storage import row
        n=row("SELECT COUNT(*) n FROM documents d WHERE d.analysis_status='ready' AND NOT EXISTS(SELECT 1 FROM document_pages p WHERE p.document_id=d.id AND LENGTH(TRIM(COALESCE(p.text,'')))>=100)")
        self.assertEqual(n['n'],0)

if __name__=='__main__':unittest.main()
