import tempfile
import unittest
from pathlib import Path
from ipbox import storage
from ipbox.question_intelligence import extract_requests,question_signature,review_question

class QuestionReviewPersistence(unittest.TestCase):
    def test_confirm_requires_real_quote_and_saves(self):
        previous=storage.DB_PATH
        with tempfile.TemporaryDirectory() as tmp:
            try:
                storage.DB_PATH=Path(tmp)/'test.db';storage.init_db()
                passage='Veuillez nous transmettre les contrats de concession ainsi que les factures détaillant les revenus IP BOX.'
                with storage.db() as con:
                    con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F1','TEST','TEST')")
                    con.execute("INSERT INTO cases(id,family_id,company) VALUES('C1','F1','TEST')")
                    con.execute("INSERT INTO documents(id,case_id,filename) VALUES(999,'C1','Demande d information DIC.pdf')")
                    con.execute("INSERT INTO document_analysis(document_id,stage_code) VALUES(999,'dic_request')")
                    con.execute('INSERT INTO document_pages(document_id,page_no,text) VALUES(999,1,?)',(passage,))
                q=extract_requests([{'page':1,'text':passage}],'dic_request','Demande d information DIC.pdf')['questions'][0]
                sig=question_signature(999,1,q['themes'][0],q['dispositifs'][0],q['passage'])
                with self.assertRaises(ValueError):review_question(999,'fake-signature','confirmed','Justification détaillée','Consultant')
                with self.assertRaises(ValueError):review_question(999,sig,'confirmed','trop court','Consultant')
                result=review_question(999,sig,'confirmed','Le passage est vérifié page 1','Consultant')
                self.assertTrue(result['ok'])
                record=storage.row('SELECT * FROM document_question_reviews WHERE signature=?',(sig,))
                self.assertEqual(record['verdict'],'confirmed')
            finally:
                storage.DB_PATH=previous
