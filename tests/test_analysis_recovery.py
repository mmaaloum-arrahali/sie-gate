import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ipbox import storage, server, pdf_engine


class AnalysisRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)
        self.dbpatch=patch.object(storage,'DB_PATH',self.path/'test.db');self.dbpatch.start();storage.init_db()
        self.pdf=self.path/'source.pdf';self.pdf.write_bytes(b'%PDF test')
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F','F','Test client')")
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('C','F','Test client')")
            self.did=con.execute("INSERT INTO documents(case_id,filename,stored_path,analysis_status,analysis_progress) VALUES('C','source.pdf',?,'error',100)",(str(self.pdf),)).lastrowid

    def tearDown(self):
        self.dbpatch.stop();self.temp.cleanup()

    def test_empty_ocr_preserves_its_error(self):
        blank=[{'page':1,'text':'','mode':'none'}]
        reader=Mock();reader.pages=[Mock()];reader.pages[0].extract_text.return_value=''
        with patch.object(pdf_engine,'PdfReader',return_value=reader),patch.object(pdf_engine,'_try_ocr',return_value=(blank,'needs_ocr','Moteur OCR indisponible')):
            pages,mode,error=pdf_engine.extract_pdf(self.pdf)
        self.assertEqual(mode,'needs_ocr');self.assertIn('OCR',error)

    def test_mixed_pdf_keeps_ocr_failure_visible(self):
        pages=[{'page':1,'text':'Reference courrier 2023','mode':'native'},{'page':2,'text':'','mode':'none'}]
        reader=Mock();reader.pages=[Mock(),Mock()]
        reader.pages[0].extract_text.return_value=pages[0]['text'];reader.pages[1].extract_text.return_value=''
        with patch.object(pdf_engine,'PdfReader',return_value=reader),patch.object(pdf_engine,'_try_ocr',return_value=(pages,'needs_ocr','Erreur rendu/OCR page 2')):
            result,mode,error=pdf_engine.extract_pdf(self.pdf)
        self.assertIn('page 2',error)
        with patch.object(server,'extract_pdf',return_value=(result,mode,error)),patch.object(server,'_persist_document_analysis') as persist,patch.object(server.traceback,'print_exc'):
            server._background_analyze_document(self.did,'C','F',self.pdf,'source.pdf')
        self.assertEqual(storage.row('SELECT analysis_status FROM documents WHERE id=?',(self.did,))['analysis_status'],'error')
        persist.assert_not_called()

    def test_blank_pages_are_not_published_as_a_successful_analysis(self):
        with patch.object(server,'extract_pdf',return_value=([{'page':1,'text':'','mode':'none'}],'needs_ocr','OCR indisponible')),patch.object(server,'_persist_document_analysis') as persist,patch.object(server,'rebuild_signals'),patch.object(server.traceback,'print_exc'):
            server._background_analyze_document(self.did,'C','F',self.pdf,'source.pdf')
        doc=storage.row('SELECT * FROM documents WHERE id=?',(self.did,))
        self.assertEqual(doc['analysis_status'],'error');self.assertFalse(persist.called)
        self.assertEqual(storage.rows('SELECT * FROM document_analysis'),[])

    def test_an_error_at_100_percent_is_retryable_not_ready_to_validate(self):
        job=server.analysis_jobs()[0]
        self.assertEqual(job['next_action'],'retry');self.assertFalse(job.get('review_needed',False))

    def test_orphaned_processing_is_reported_with_an_explicit_retry(self):
        with storage.db() as con:con.execute("UPDATE documents SET analysis_status='analyzing',analysis_progress=35 WHERE id=?",(self.did,))
        handler=object.__new__(server.Handler);handler.path=f'/api/documents/{self.did}/analysis'
        with patch.object(handler,'send_json') as response,patch.object(server,'_resolve_storage_path',return_value=self.pdf),patch.object(server,'_start_analysis_job') as start:
            handler.do_GET()
            self.assertTrue(response.call_args.args[0].get('retry_available'))
            self.assertFalse(response.call_args.args[0].get('processing'))
            start.assert_not_called()

    def test_starting_an_active_analysis_does_not_start_a_second_worker(self):
        thread=Mock();thread.is_alive.return_value=True
        with patch.object(server.threading,'Thread',return_value=thread) as thread_class:
            server._start_analysis_job(self.did,'C','F',self.pdf,'source.pdf')
            server._start_analysis_job(self.did,'C','F',self.pdf,'source.pdf')
            self.assertEqual(thread_class.call_count,1)
        if hasattr(server,'_ANALYSIS_JOBS'):server._ANALYSIS_JOBS.pop(self.did,None)

    def test_retry_does_not_overwrite_a_human_reviewed_analysis(self):
        with storage.db() as con:con.execute("INSERT INTO document_analysis(document_id,review_status) VALUES(?,'human_reviewed')",(self.did,))
        handler=object.__new__(server.Handler);handler.path=f'/api/documents/{self.did}/retry-analysis'
        with patch.object(handler,'send_json') as response,patch.object(server,'_start_analysis_job') as start:
            handler.do_POST()
            self.assertEqual(response.call_args.args[1],409);start.assert_not_called()

    def test_retry_preserves_field_corrections_even_with_a_legacy_auto_status(self):
        with storage.db() as con:
            con.execute("INSERT INTO document_analysis(document_id,review_status) VALUES(?,'auto')",(self.did,))
            con.execute("INSERT INTO document_field_reviews(document_id,field_key,reviewed_value) VALUES(?,'sie','SIE corrigé')",(self.did,))
        handler=object.__new__(server.Handler);handler.path=f'/api/documents/{self.did}/retry-analysis'
        with patch.object(handler,'send_json') as response,patch.object(server,'_start_analysis_job') as start:
            handler.do_POST()
            self.assertEqual(response.call_args.args[1],409);start.assert_not_called()

    def test_retry_preserves_a_legacy_review_required_analysis(self):
        with storage.db() as con:con.execute("INSERT INTO document_analysis(document_id,review_status,structured_json) VALUES(?,'review_required','{\"curated_summary\":\"Human work\"}')",(self.did,))
        handler=object.__new__(server.Handler);handler.path=f'/api/documents/{self.did}/retry-analysis'
        with patch.object(handler,'send_json') as response,patch.object(server,'_start_analysis_job') as start:
            handler.do_POST()
            self.assertEqual(response.call_args.args[1],409);start.assert_not_called()

    def test_evidence_review_reports_rebuild_failure_after_saving_review(self):
        with storage.db() as con:
            eid=con.execute("INSERT INTO evidence_proposals(case_id,document_id,page_no,status) VALUES('C',?,1,'proposed')",(self.did,)).lastrowid
        handler=object.__new__(server.Handler);handler.path=f'/api/evidence/{eid}/reject';handler.headers={'Content-Length':'0'}
        handler.body_json=lambda: {}
        with patch.object(handler,'send_json') as response,patch.object(server,'rebuild_signals',side_effect=RuntimeError('database unavailable')),patch.object(server,'log') as log:
            handler.do_POST()
        payload,status=response.call_args.args
        self.assertEqual(status,503)
        self.assertTrue(payload['review_saved']);self.assertFalse(payload['signals_updated'])
        self.assertEqual(storage.row('SELECT status FROM evidence_proposals WHERE id=?',(eid,))['status'],'rejected')
        self.assertTrue(any(call.args[0]=='evidence_signal_rebuild_failed' for call in log.call_args_list))


if __name__=='__main__':unittest.main()
