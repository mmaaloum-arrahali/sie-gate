"""Conservative scope repair uses a real temporary SQLite database."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from ipbox import scope_cleanup as cleanup
from ipbox import finance, storage


AUTO_NOTE = "Montant issu du suivi Excel ; à confirmer par pièce"
SPLIT_COMMENT = "Retour SIE:\n- CIR 2022 23653€, restitué le 30/09/24\n- IS 2022 12845€, remboursé le 24/09/24"


class ScopeCleanup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "scope.db"
        with closing(sqlite3.connect(self.path)) as con, con:
            con.executescript("""
            CREATE TABLE source_records(id INTEGER PRIMARY KEY,family_id TEXT,source_name TEXT,
              fiscal_years TEXT,device TEXT DEFAULT '',raw_json TEXT,comments TEXT DEFAULT '',
              amount TEXT,amount_nature TEXT,is_current INTEGER DEFAULT 1);
            CREATE TABLE case_year_financials(id INTEGER PRIMARY KEY,family_id TEXT,fiscal_year TEXT,
              source_type TEXT,source_quality TEXT,source_label TEXT,source_record_id INTEGER,
              source_case_id TEXT,document_id INTEGER,confidence REAL,amount_note TEXT,
              is_gain_claimed REAL,is_gain_accepted REAL,is_gain_refunded REAL,
              is_gain_at_risk REAL,is_gain_redressed REAL,updated_at TEXT);
            CREATE TABLE financial_sources(id INTEGER PRIMARY KEY,financial_id INTEGER,
              source_type TEXT,source_record_id INTEGER,source_case_id TEXT,document_id INTEGER,
              amount REAL,notes TEXT,confidence REAL);
            CREATE TABLE documents(id INTEGER PRIMARY KEY,filename TEXT);
            CREATE TABLE motif_observations(id INTEGER PRIMARY KEY,fact TEXT);
            INSERT INTO documents VALUES(1,'original.pdf');
            INSERT INTO motif_observations VALUES(1,'Originalité et R&D IPBOX');
            """)
            for sid, label, comment in [(1, "CONTENTIEUX_IPBOX", ""), (2, "LEYTON_TRACKER", SPLIT_COMMENT)]:
                con.execute("INSERT INTO source_records(id,family_id,source_name,fiscal_years,raw_json,comments,amount,amount_nature) VALUES(?,?,?,?,?,?,?,?)",
                            (sid, "F1", label, "2022", "{}", comment, "36498", "Gain d'IS / remboursement demandé"))
            con.execute("INSERT INTO source_records(id,family_id,source_name,fiscal_years,raw_json) VALUES(3,'F2','ONELAW_TRACKER','2021',?)",
                        (json.dumps({"raw_extra": {"BU/THEME": "CIR-IPB"}}),))
            con.execute("INSERT INTO case_year_financials VALUES(10,'F1','2022','tracker','tracker_financial_curated','CONTENTIEUX_IPBOX',1,NULL,NULL,.65,?,36498,36498,36498,0,0,'original')", (AUTO_NOTE,))
            for sid in (1, 2):
                con.execute("INSERT INTO financial_sources VALUES(?,?, 'tracker',?,NULL,NULL,36498,?,.65)", (sid, 10, sid, AUTO_NOTE))

    def tearDown(self):
        self.tmp.cleanup()

    def query(self, sql):
        with closing(sqlite3.connect(self.path)) as con:
            return con.execute(sql).fetchall()

    def test_inspection_finds_exact_split_and_legacy_device_without_writes(self):
        before = self.path.read_bytes()
        report = cleanup.inspect_cleanup(self.path)
        self.assertEqual(report["counts"], {"legacy_devices": 1, "finance_splits": 1})
        self.assertEqual(report["finance_splits"][0]["ipbox_amount"], 12845)
        self.assertEqual(report["finance_splits"][0]["excluded_credit_amount"], 23653)
        self.assertEqual(self.path.read_bytes(), before)

    def test_apply_backs_up_original_values_and_preserves_proofs_and_source_text(self):
        result = cleanup.apply_cleanup(self.path, Path(self.tmp.name) / "backups")
        with closing(sqlite3.connect(result["backup_path"])) as backup:
            self.assertEqual(backup.execute("SELECT is_gain_refunded FROM case_year_financials").fetchone()[0], 36498)
            self.assertEqual(backup.execute("SELECT device FROM source_records WHERE id=3").fetchone()[0], "")
        self.assertEqual(self.query("SELECT is_gain_claimed,is_gain_accepted,is_gain_refunded FROM case_year_financials"), [(12845, 12845, 12845)])
        self.assertEqual(self.query("SELECT amount FROM financial_sources ORDER BY id"), [(12845,), (12845,)])
        self.assertEqual(self.query("SELECT device FROM source_records WHERE id=3"), [("CIR-IPB",)])
        self.assertEqual(self.query("SELECT comments,amount FROM source_records WHERE id=2"), [(SPLIT_COMMENT, "36498")])
        self.assertEqual(self.query("SELECT filename FROM documents"), [("original.pdf",)])
        self.assertEqual(self.query("SELECT fact FROM motif_observations"), [("Originalité et R&D IPBOX",)])
        audit = json.loads(Path(result["audit_path"]).read_text(encoding="utf-8"))
        self.assertEqual(audit["before"]["case_year_financials"][0]["is_gain_refunded"], 36498)
        self.assertEqual(cleanup.inspect_cleanup(self.path)["counts"], {"legacy_devices": 0, "finance_splits": 0})

    def test_human_correction_or_document_reference_is_preserved(self):
        for update in ["amount_note='Correction validée manuellement'", "source_type='manual'", "is_gain_accepted=30000", "document_id=1"]:
            with self.subTest(update=update):
                with closing(sqlite3.connect(self.path)) as con, con:
                    con.execute("SAVEPOINT fixture")
                    con.execute("UPDATE case_year_financials SET " + update)
                    con.commit()
                self.assertEqual(cleanup.inspect_cleanup(self.path)["counts"]["finance_splits"], 0)
                with closing(sqlite3.connect(self.path)) as con, con:
                    con.execute("UPDATE case_year_financials SET amount_note=?,source_type='tracker',is_gain_accepted=36498,document_id=NULL", (AUTO_NOTE,))

    def test_split_requires_same_year_exact_sum_and_explicit_refund_lines(self):
        cases = [
            (SPLIT_COMMENT, "36498", "2022", 12845),
            (SPLIT_COMMENT, "40000", "2022", None),
            (SPLIT_COMMENT, "36498", "2021", None),
            (SPLIT_COMMENT.replace("IS 2022", "IS 2021"), "36498", "2022", None),
            ("CIR 2022 23653€ demandé\nIS 2022 12845€ demandé", "36498", "2022", None),
            (SPLIT_COMMENT + "\n- CII 2022 100€, remboursé", "36498", "2022", None),
        ]
        for comments, amount, year, expected in cases:
            with self.subTest(comments=comments, amount=amount, year=year):
                split = cleanup.explicit_ipbox_refund_split({"comments": comments, "amount": amount, "fiscal_years": year})
                self.assertEqual(split["ipbox_amount"] if split else None, expected)

    def test_audited_human_edit_is_not_reclassified_even_when_amount_matches(self):
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute('CREATE TABLE audit_log(event_type TEXT,entity_id TEXT,payload_json TEXT)')
            con.execute("INSERT INTO audit_log VALUES('financial_updated','F1',?)", (json.dumps({'year': '2022'}),))
        self.assertEqual(cleanup.inspect_cleanup(self.path)['counts']['finance_splits'], 0)


class FinanceScope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous = storage.DB_PATH
        storage.DB_PATH = Path(self.tmp.name) / "finance.db"
        storage.init_db()
        with storage.db() as con:
            for fid in ('SPLIT', 'CIR_ONLY', 'MIXED'):
                con.execute('INSERT INTO case_families(id,company_norm,company_display) VALUES(?,?,?)', (fid, fid, fid))
            for sid, source, comments in ((1, 'CONTENTIEUX_IPBOX', ''), (2, 'LEYTON_TRACKER', SPLIT_COMMENT)):
                con.execute('''INSERT INTO source_records(id,family_id,source_name,source_sheet,source_row,company,company_norm,fiscal_years,amount,amount_nature,status,issue_outcome,refund_date,comments,raw_json)
                  VALUES(?,'SPLIT',?,'test',?,'SPLIT','SPLIT','2022','36498',"Gain d'IS / remboursement demandé",'4-Remboursé','favorable','2024-09-24',?,'{}')''', (sid, source, sid, comments))
            for sid, fid, device, amount in ((3, 'CIR_ONLY', 'CIR', '90000'), (4, 'MIXED', 'CIR-IPB', '2500')):
                con.execute('''INSERT INTO source_records(id,family_id,source_name,source_sheet,source_row,company,company_norm,fiscal_years,amount,amount_nature,status,device,problematic)
                  VALUES(?,?,'TRACKER','test',?,?,?,'2022',?,"Gain d'IS",'Rejet',?,'Rejet CIR et R&D / Nexus')''', (sid, fid, sid, fid, fid, amount, device))

    def tearDown(self):
        storage.DB_PATH = self.previous
        self.tmp.cleanup()

    def test_rebuild_splits_refunds_across_sources_and_excludes_only_standalone(self):
        finance.seed_preanalysed_finance()
        finance.seed_preanalysed_finance()
        data = finance.financial_rows()
        self.assertEqual({r['family_id'] for r in data}, {'SPLIT', 'MIXED'})
        split = next(r for r in data if r['family_id'] == 'SPLIT')
        self.assertEqual((split['is_gain_claimed'], split['is_gain_accepted'], split['is_gain_refunded']), (12845, 12845, 12845))
        self.assertEqual([r['amount'] for r in storage.rows('SELECT amount FROM financial_sources WHERE financial_id=? ORDER BY id', (split['id'],))], [12845, 12845])
        self.assertIn(cleanup.SPLIT_TAG, split['amount_note'])
        self.assertEqual(storage.row('SELECT amount,comments FROM source_records WHERE id=2'), {'amount': '36498', 'comments': SPLIT_COMMENT})

    def test_financial_read_filters_existing_standalone_without_dropping_mixed_motives(self):
        with storage.db() as con:
            for fid, sid in (('CIR_ONLY', 3), ('MIXED', 4)):
                con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,source_type,source_record_id,is_gain_claimed,dominant_motif) VALUES(?,'2022','tracker',?,90000,'CIR, R&D et Nexus')", (fid, sid))
        self.assertEqual({r['family_id'] for r in finance.financial_rows()}, {'MIXED'})

    def test_rebuild_keeps_human_and_document_derived_financial_values(self):
        with storage.db() as con:
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('PROOF','SPLIT','SPLIT')")
            con.execute("INSERT INTO documents(id,case_id,filename) VALUES(1,'PROOF','proof.pdf')")
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,source_type,source_record_id,is_gain_claimed,is_gain_accepted,amount_note,document_id) VALUES('SPLIT','2022','tracker',1,13000,13000,'Pièce validée',1)")
        finance.seed_preanalysed_finance()
        line = storage.row("SELECT * FROM case_year_financials WHERE family_id='SPLIT'")
        self.assertEqual((line['is_gain_claimed'], line['is_gain_accepted'], line['document_id'], line['amount_note']), (13000, 13000, 1, 'Pièce validée'))

    def test_finance_geography_uses_ipbox_source_even_when_cir_has_higher_confidence(self):
        with storage.db() as con:
            con.execute("UPDATE source_records SET device='IPB',learning_region='Île-de-France',administration='SIE PARIS',geo_confidence=.7 WHERE id=4")
            con.execute("INSERT INTO source_records(id,family_id,source_name,source_sheet,source_row,company,company_norm,fiscal_years,device,learning_region,administration,geo_confidence) VALUES(5,'MIXED','CIR_TRACKER','test',5,'MIXED','MIXED','2022','CIR','Occitanie','SIE TOULOUSE',1)")
            con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,source_type,source_record_id,is_gain_claimed) VALUES('MIXED','2022','tracker',4,2500)")
        line = finance.financial_rows(family_id='MIXED')[0]
        self.assertEqual((line['region'], line['sie']), ('Île-de-France', 'SIE Paris'))
        group = next(x for x in finance.friendly_sie_summary()['sies']
                     if any(f['family_id'] == 'MIXED' for f in x['families']))
        self.assertEqual((group['region'], group['sie']), ('Île-de-France', 'SIE PARIS'))


if __name__ == "__main__":
    unittest.main()
