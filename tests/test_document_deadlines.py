import unittest
from ipbox.document_deadlines import deadline_clauses, document_tasks

class DocumentDeadlinesTests(unittest.TestCase):
    def test_fixed_relative_and_incidental_dates(self):
        text='Courrier du 01/06/2026. Merci de répondre avant le 30 juin 2026. Vous disposez d’un délai de deux mois à compter de la notification.'
        hits=deadline_clauses(text)
        self.assertEqual([h[0] for h in hits],['2026-06-30',''])
        self.assertIn('notification',hits[1][2])
        self.assertEqual(deadline_clauses('Date limite : 31/02/2026'),())
        row=dict(document_id=4,page_no=2,family_id='A',text=text)
        self.assertEqual(len(list(document_tasks([row,row]))),2)
