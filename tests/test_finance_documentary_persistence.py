"""Reseeding must preserve documentary corrections in an isolated database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import finance, storage


class DocumentaryPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patcher = patch.object(storage, 'DB_PATH', Path(self.temp.name) / 'finance.db')
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F','EXAMPLE','Example')")
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('C','F','Example')")
            con.execute("INSERT INTO documents(id,case_id,filename) VALUES(310,'C','decision.pdf')")

    def tracker(self, years='2021', amount='85594'):
        with storage.db() as con:
            con.execute("""INSERT INTO source_records(id,family_id,source_name,fiscal_years,
                amount,amount_nature,device,raw_json) VALUES(4429,'F','LEYTON_TRACKER',?,?,'Gain IS','IP BOX','{}')""",
                        (years, amount))

    def corrected(self, tag='documentary_year_correction:2021:2019', document_id=310):
        with storage.db() as con:
            con.execute("""INSERT INTO case_year_financials(family_id,fiscal_year,source_record_id,
                source_type,document_id,characteristics,is_gain_claimed)
                VALUES('F','2019',4429,'document',?,?,85594)""", (document_id, tag))

    def test_exact_documentary_year_tag_blocks_recreating_old_year(self):
        self.tracker()
        self.corrected()
        finance.seed_preanalysed_finance()
        finance.seed_preanalysed_finance()
        self.assertEqual(storage.rows('SELECT fiscal_year,is_gain_claimed FROM case_year_financials'),
                         [{'fiscal_year': '2019', 'is_gain_claimed': 85594.0}])
        self.assertEqual(storage.row('SELECT fiscal_years,amount FROM source_records'),
                         {'fiscal_years': '2021', 'amount': '85594'})

    def test_untagged_documentary_row_does_not_suppress_multiyear_allocations(self):
        self.tracker('2019 2021', '2019: 85594; 2021: 12000')
        self.corrected(tag='')
        finance.seed_preanalysed_finance()
        self.assertEqual(storage.rows('SELECT fiscal_year,is_gain_claimed FROM case_year_financials ORDER BY fiscal_year'),
                         [{'fiscal_year': '2019', 'is_gain_claimed': 85594.0},
                          {'fiscal_year': '2021', 'is_gain_claimed': 12000.0}])

    def test_year_tag_without_document_does_not_suppress_tracker(self):
        self.tracker()
        self.corrected(document_id=None)
        finance.seed_preanalysed_finance()
        self.assertIsNotNone(storage.row("SELECT id FROM case_year_financials WHERE fiscal_year='2021'"))

    def test_documentary_conflict_without_document_pointer_survives_reseeding(self):
        self.tracker()
        with storage.db() as con:
            con.execute("""INSERT INTO case_year_financials(family_id,fiscal_year,source_type,
                source_record_id,is_gain_claimed,characteristics,amount_note)
                VALUES('F','2021','documentary_conflict',4429,368469,'source_amount_conflict','Needs arbitration')""")
        finance.seed_preanalysed_finance()
        finance.seed_preanalysed_finance()
        actual = storage.row('SELECT source_type,is_gain_claimed,characteristics,amount_note FROM case_year_financials')
        self.assertEqual(actual, {'source_type': 'documentary_conflict', 'is_gain_claimed': 368469.0,
                                 'characteristics': 'source_amount_conflict', 'amount_note': 'Needs arbitration'})
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM financial_sources')['n'], 1)


if __name__ == '__main__':
    unittest.main()
