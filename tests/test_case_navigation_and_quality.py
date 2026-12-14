import unittest
from pathlib import Path
from ipbox.storage import init_db
from ipbox.actors import actor_detail
from ipbox.governance_anomalies import governance_anomalies
from ipbox.journey_engine import _attach_litigation, _build_process_threads

ROOT = Path(__file__).resolve().parents[1]

class NavigationAndQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def test_dossier_acteurs_document_access(self):
        a=actor_detail('inspector','Catherine CODERCH')
        self.assertTrue(a and a['dossiers'])
        self.assertTrue(a['documents'])
        frontend=(ROOT/'frontend/js/bi.js').read_text()
        self.assertIn('data-action="actor-detail" data-kind="${kind}"',frontend)
        self.assertIn('data-action="open-family-tab" data-tab="documents"',frontend)
        self.assertIn('id="actorDocumentAccess"',frontend)
        self.assertIn('data-action="view-document"',frontend)

    def test_governance_not_silently_capped(self):
        result=governance_anomalies(100000)
        self.assertEqual(result['count'],len(result['items']))
        self.assertGreater(result['count'],18)
        self.assertTrue(all('region' in x and 'years' in x for x in result['items']))
        ui=(ROOT/'frontend/js/governance_filter.js').read_text()
        for expected in ('type','severity','region','year','q','govPagination'):
            self.assertIn(expected,ui)

    def test_litigation_cannot_precede_known_origin(self):
        dic={'id':'dic1','type':'DIC','label':'DIC','years':['2020'],'date_start':'2025-04-01','date_end':'2025-04-01','current':{},'events':[]}
        ta={'id':'ta1','type':'CONTENTIEUX','label':'Contentieux','years':['2020'],'date_start':'2024-01-01','date_end':'2024-01-01','current':{},'events':[]}
        _attach_litigation([dic,ta])
        self.assertFalse(ta.get('origin_process_id'))
        threads=_build_process_threads([dic,ta])
        self.assertFalse(any('TA' in t['label'] and 'DIC' in t['label'] for t in threads))

    def test_dic_alone_cannot_generate_ta_origin(self):
        dic={'id':'dic1','type':'DIC','label':'DIC','years':['2020'],'date_start':'2022-02-01','date_end':'2022-12-01','current':{},'events':[]}
        ta={'id':'ta1','type':'CONTENTIEUX','label':'Contentieux','years':['2020'],'date_start':'2023-03-01','date_end':'2023-07-01','current':{},'events':[],'short_label':'TA'}
        _attach_litigation([dic,ta])
        self.assertFalse(ta.get('origin_process_id'))
        threads=_build_process_threads([dic,ta])
        self.assertEqual(len(threads),2)
        self.assertFalse(any('DIC → TA' in x['label'] for x in threads))

    def test_chronology_is_single_workflow_display(self):
        ui=(ROOT/'frontend/js/app.js').read_text()
        self.assertNotIn('${commonProcessHtml(f)}${yearPortfolioHtml(f)}',ui)
        self.assertIn('Consulter les documents (${docs})',ui)
        self.assertIn('Suivi opérationnel du dossier · synthèse et provenance',ui)
        self.assertIn('function uniqueYearEvents(events)',ui)
        self.assertIn('class="threadDocRow"',ui)

if __name__=='__main__':unittest.main()
