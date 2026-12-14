import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from ipbox import pdf_engine, ocr_runtime, document_intelligence as intelligence


class OCRDetectionTests(unittest.TestCase):
    def test_rich_first_and_last_pages_do_not_hide_a_scanned_middle_page(self):
        native=('Document fiscal relatif aux exercices et aux pièces comptables. '*80)
        reader=Mock();reader.pages=[Mock(),Mock(),Mock()]
        for page,text in zip(reader.pages,[native,'',native]):page.extract_text.return_value=text
        recovered=[{'page':1,'text':native,'mode':'native'},{'page':2,'text':'Exercice 2023 : restitution 123 456 euros','mode':'ocr'},{'page':3,'text':native,'mode':'native'}]
        with patch.object(pdf_engine,'PdfReader',return_value=reader),patch.object(pdf_engine,'_try_ocr',return_value=(recovered,'hybrid_ocr','')) as ocr:
            pages,mode,error=pdf_engine.extract_pdf(Path('mixed.pdf'))
        ocr.assert_called_once();self.assertIn('123 456',pages[1]['text'])

    def test_a_more_concise_ocr_page_does_not_discard_a_restored_scanned_page(self):
        reader=Mock();reader.pages=[Mock(),Mock(),Mock()]
        for page,text in zip(reader.pages,['A'*500,'','B'*1000]):page.extract_text.return_value=text
        recovered=[{'page':1,'text':'C'*450,'mode':'ocr'},{'page':2,'text':'Restitution 123 EUR','mode':'ocr'},{'page':3,'text':'B'*1000,'mode':'native'}]
        with patch.object(pdf_engine,'PdfReader',return_value=reader),patch.object(pdf_engine,'_try_ocr',return_value=(recovered,'hybrid_ocr','')):
            pages,mode,error=pdf_engine.extract_pdf(Path('mixed.pdf'))
        self.assertIn('123 EUR',pages[1]['text']);self.assertEqual(mode,'hybrid_ocr')

    def test_rapidocr_accepts_numpy_result_arrays(self):
        import numpy as np
        result=SimpleNamespace(txts=np.array(['Exercice 2023','Montant 123 456 €']),scores=np.array([.93,.88]))
        with patch.object(ocr_runtime,'get_rapid_ocr',return_value=('rapidocr',Mock(return_value=result))):
            text,confidence=ocr_runtime.rapidocr_text(b'png')
        self.assertIn('123 456',text);self.assertAlmostEqual(confidence,.905)

    def test_tesseract_word_data_retains_rows_amounts_and_real_confidence(self):
        from PIL import Image
        stream=io.BytesIO();Image.new('RGB',(500,100),'white').save(stream,format='PNG')
        pyt=Mock();pyt.Output.DICT='dict'
        pyt.image_to_data.return_value={'text':['Exercice','2023','Restitution','123','456,78','€'],
          'conf':[95,96,93,90,91,92],'block_num':[1]*6,'par_num':[1]*6,'line_num':[1,1,2,2,2,2],
          'left':[5,100,5,220,260,330],'width':[80,40,100,30,60,15],'top':[5,5,35,35,35,35]}
        with patch.object(ocr_runtime,'configure_pytesseract',return_value=(pyt,'tesseract.exe','fra')):
            text,confidence,_=ocr_runtime.tesseract_text(stream.getvalue(),want_confidence=True)
        self.assertIn('Exercice 2023',text);self.assertIn('123 456,78',text)
        self.assertIn('\n',text);self.assertGreater(confidence,90)
        pyt.image_to_string.assert_not_called()

    def test_french_narrow_spaces_do_not_truncate_amounts(self):
        self.assertEqual(intelligence._money('1\u202f234\u202f567,89'),1234567.89)

    def test_impossible_document_dates_remain_unqualified(self):
        self.assertEqual(intelligence._date_iso('31/02/2026'),'')
        self.assertEqual(intelligence._date_iso('31 février 2026'),'')

    def test_contact_extraction_rejects_administrative_ocr_noise(self):
        pages=[
            {'page':1,'text':'DIRECTION DES VERIFICATIONS NATIONALES\nET INTERNATIONALES\nAffaire suivie par : Raphaëlle MARCHISET\nVotre correspondant: Karen MATHIEU-POZZI 54600 VILLERS LES NANCY'},
            {'page':2,'text':"vous pouvez solliciter mon supérieur hiérarchique :\nBénédicte POGU, Inspectrice Principale des Finances Publiques, DIRECTION DES VERIFICATIONS\nSi des divergences subsistent, l'interlocuteur chargé par ma direction d'étudier personnellement les désaccords :"},
        ]
        contacts=intelligence.extract_contacts(pages)
        names=[c['name'] for c in contacts]
        self.assertIn('Raphaëlle MARCHISET',names)
        self.assertIn('Karen MATHIEU-POZZI',names)
        self.assertIn('Bénédicte POGU',names)
        self.assertFalse(any('NATIONALES' in name or 'personnellement' in intelligence._ascii(name) for name in names))

    def test_contact_extraction_rejects_corrupted_characters(self):
        for raw in ('Rapha�lle MARCHISET', 'Agn�s ROSSI', 'C�dric AUBELEAU', '\ufffdname PERSONNE'):
            self.assertEqual(intelligence.clean_contact_name(raw), '')

    def test_document_date_is_not_a_fallback_fiscal_year_for_money(self):
        rows=intelligence.extract_financial_candidates([{'page':1,'text':'Paris, le 17/11/2026\nRésultat net IP BOX : 123 456,78 €'}],[])
        self.assertTrue(rows);self.assertTrue(all(not r['fiscal_year'] for r in rows),rows)

    def test_euros_written_in_letters_keep_the_amount_and_its_source(self):
        text='Exercice fiscal 2023\nRésultat net IP BOX : -1\u202f234,56 euros'
        rows=intelligence.extract_financial_candidates([{'page':2,'text':text}],[])
        self.assertTrue(rows);self.assertEqual(rows[0]['amount'],-1234.56)
        self.assertEqual(rows[0]['page'],2);self.assertIn('euros',rows[0]['passage'])

    def test_restitution_without_a_year_is_kept_for_human_qualification(self):
        for prefix,expected in [('', ''),('Exercice fiscal 2023\n','2023')]:
            with self.subTest(prefix=prefix):
                rows=intelligence.extract_financial_candidates([{'page':1,'text':prefix+'Restitution demandée : 123 456,78 euros'}],[])
                self.assertTrue(rows);self.assertEqual(rows[0]['amount'],123456.78)
                self.assertEqual(rows[0]['fiscal_year'],expected);self.assertIn('Restitution',rows[0]['passage'])

    def test_historical_cir_year_does_not_become_the_ipbox_amount_year(self):
        text='Historique CIR : exercice 2020\nRésultat net IP BOX : 123 456,78 euros'
        rows=intelligence.extract_financial_candidates([{'page':1,'text':text}],[])
        self.assertTrue(rows);self.assertTrue(all(not r['fiscal_year'] for r in rows),rows)

    def test_zero_ocr_confidence_remains_zero_and_requires_review(self):
        import pymupdf
        from ipbox.extraction_quality import summarize_pages
        page=Mock();page.get_pixmap.return_value.tobytes.return_value=b'png'
        with patch.object(pymupdf,'open',return_value=[page]),patch.object(pdf_engine,'get_rapid_ocr',return_value=('',None)),patch.object(pdf_engine,'find_tesseract',return_value='tesseract.exe'),patch.object(pdf_engine,'tesseract_text',return_value=('Texte fiscal ' * 80,0.0,'test')):
            pages,mode,error=pdf_engine._try_ocr(Path('fake.pdf'))
        self.assertEqual(pages[0]['ocr_confidence'],0)
        self.assertEqual(summarize_pages(pages)['review_pages'],[1])

    def test_extraction_quality_and_field_sources_remain_in_the_analysis(self):
        pages=[{'page':1,'text':'Paris, le 17/11/2026\nSIE : SIE Nancy\nObjet : Réclamation contentieuse\nAu titre de l’exercice 2023, la restitution demandée est de 123 456,78 €.','mode':'ocr','ocr_engine':'tesseract','ocr_confidence':.52}]
        result=intelligence.analyze_document(pages,'letter.pdf')
        self.assertEqual(result['extraction_quality']['review_pages'],[1])
        source=result['field_sources']['sie'][0]
        self.assertEqual(source['page'],1);self.assertIn('Nancy',source['passage'])
        self.assertEqual(result['extraction_quality']['pages'][0]['confidence'],.52)


if __name__=='__main__':unittest.main()
