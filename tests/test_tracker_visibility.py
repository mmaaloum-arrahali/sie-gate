import unittest
from unittest.mock import patch
from ipbox import provenance


class TrackerVisibilityTests(unittest.TestCase):
    def test_consultant_keeps_comments_and_document_references_without_technical_origin(self):
        original = {'source_rows': [{'file': 'ONELAW_TRACKER', 'line': 38}],
                    'source_records': [{'id': 38, 'source_name': 'LEYTON_TRACKER', 'source_row': 100,
                                        'raw_json': '{private}', 'comments': 'Courrier reçu', 'fiscal_years': '2023'}],
                    'documents': [{'id': 5, 'filename': 'rejet.pdf', 'page': 3}],
                    'dominant_issue': {'source_kind': 'suivi', 'source': 'ONELAW_TRACKER', 'text': 'Originalité'}}
        result = provenance.public_payload(original)
        self.assertEqual(result['source_rows'], [])
        self.assertNotIn('ONELAW', str(result))
        self.assertNotIn('LEYTON', str(result))
        self.assertEqual(result['source_records'][0]['comments'], 'Courrier reçu')
        self.assertNotIn('raw_json', result['source_records'][0])
        self.assertEqual(result['documents'], original['documents'])
        self.assertEqual(original['source_records'][0]['source_row'], 100)

    def test_other_tracker_origins_are_hidden_while_pdf_labels_remain(self):
        data={'tracking_only':[{'source':'CF_DIC_TA'},{'source':'RPC_2023_TRACKER'}],
              'finance_sources':[{'source_record_id':1,'source_label':'Some workbook.xlsx','source_file_url':'/api/source-files/1/file'}],
              'documented':[{'source':'courrier.pdf · p. 2'}]}
        result=provenance.public_payload(data)
        self.assertEqual([x['source'] for x in result['tracking_only']],['',''])
        self.assertNotIn('Some workbook',str(result))
        self.assertNotIn('/api/source-files',str(result))
        self.assertEqual(result['documented'],data['documented'])

    def test_bi_csv_hides_tracker_origins_without_losing_document_references(self):
        import json,csv,io
        from unittest.mock import patch
        from ipbox.bi_traceability import csv_export
        metadata={'filters':{},'family_count':1,'generated_at':'now','data_updated_at':'now','definitions':{}}
        with patch('ipbox.bi_traceability.document_references',return_value={'A':[{'document_id':7,'filename':'courrier.pdf'}]}),patch('ipbox.bi_traceability.financial_source_references',return_value={1:[{'source_name':'ONELAW_TRACKER','source_sheet':'Base OL','source_row':38,'source_record_id':12}]}):
            result=csv_export(metadata,[{'family_id':'A','financial_id':1}],include_sources=False)
        self.assertNotIn('ONELAW',result);self.assertNotIn('Base OL',result)
        self.assertIn('courrier.pdf',result)

    @patch('ipbox.consultant_portal.enabled', return_value=False)
    def test_workbook_route_is_denied_to_non_admin(self, _mode):
        from ipbox import server
        from unittest.mock import patch
        handler=object.__new__(server.Handler);handler.path='/api/source-files/1/file';handler.headers={}
        replies=[];handler.send_json=lambda value,status=200:replies.append((status,value))
        with patch.object(server,'_request_actor',return_value={'role':'consultant'}),patch.object(server,'row',return_value=None):
            handler.do_GET()
        self.assertEqual(replies[0][0],403)

    @patch('ipbox.consultant_portal.enabled', return_value=False)
    def test_knowledge_export_redacts_technical_tracker_data(self, _mode):
        from ipbox import server
        from unittest.mock import patch
        import io
        handler=object.__new__(server.Handler);handler.path='/api/export/knowledge';handler.headers={};handler.wfile=io.BytesIO()
        handler.send_response=lambda *a:None;handler.send_header=lambda *a:None;handler.end_headers=lambda:None
        with patch.object(server,'_request_actor',return_value={'role':'consultant'}),patch.object(server,'rows',return_value=[{'source_name':'ONELAW_TRACKER','raw_json':'SECRET','comments':'Courrier reçu'}]):
            handler.do_GET()
        result=handler.wfile.getvalue().decode()
        self.assertNotIn('ONELAW_TRACKER',result)
        self.assertNotIn('SECRET',result)
        self.assertIn('Courrier reçu',result)
