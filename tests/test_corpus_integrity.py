"""Fiabilisation du corpus : corrections déterministes, provenance conservée, idempotence."""
import tempfile, unittest
from pathlib import Path
from ipbox import storage
from ipbox.admin_units import is_departement_label, is_regional_direction, normalize_sie
from ipbox.canonical import parse_date
from ipbox.corpus_integrity import normalize_corpus, scorecard, valid_iso


class CorpusIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous = storage.DB_PATH
        cls.tmp = tempfile.TemporaryDirectory()
        storage.DB_PATH = Path(cls.tmp.name) / "t.db"
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F','T','T')")
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('C','F','T')")
            con.execute("INSERT INTO documents(id,case_id,filename) VALUES(1,'C','a.pdf')")
            for rec in (10, 11, 12, 20, 21, 22):
                con.execute("INSERT INTO source_records(id,source_name,family_id,company,company_norm) VALUES(?,?,?,?,?)", (rec, "TEST", "F", "T", "T"))
            ins = "INSERT INTO case_events(id,family_id,event_date,event_type,summary,source_tier,source_record_id) VALUES(?,?,?,?,?,?,?)"
            con.execute(ins, (1, "F", "", "remboursement", "2023-03-06", "tracker_operational", 10))               # date décalée
            con.execute(ins, (2, "F", "2022-21-20", "suivi", "CII 2019-20-21-22 (validé)", "tracker_curated", 11))  # fausse date
            con.execute(ins, (3, "F", "0204-05-15", "suivi", "RH1 du 15/05/204", "tracker_curated", 12))            # faute de frappe : jamais devinée
            for i, (tier, rec) in enumerate((("tracker_priority", 20), ("tracker_curated", 21), ("tracker_curated", 22)), start=10):
                con.execute(ins, (i, "F", "2024-05-03", "demande_information", "Demande IPBOX + CII du 03/05/2024", tier, rec))
            con.execute("INSERT INTO event_documents(event_id,document_id,role) VALUES(11,1,'preuve')")
        cls.first = normalize_corpus()
        cls.second = normalize_corpus()

    @classmethod
    def tearDownClass(cls):
        storage.DB_PATH = cls.previous
        cls.tmp.cleanup()

    def event(self, eid):
        return storage.row("SELECT * FROM case_events WHERE id=?", (eid,))

    def test_a_single_safety_backup_is_taken_before_the_first_change(self):
        backups = list((Path(self.tmp.name) / "backups").glob("ipbox_avant_fiabilisation_*.db"))
        self.assertEqual(len(backups), 1, "une sauvegarde unique doit précéder la première correction")
        self.assertTrue(self.first["backup"].endswith(backups[0].name))
        self.assertEqual(self.second["backup"], "", "pas de nouvelle sauvegarde quand rien ne change")

    def test_counts_and_idempotence(self):
        self.assertEqual((self.first["dates_restored"], self.first["false_dates_cleared"], self.first["duplicates_merged"]), (1, 1, 2))
        self.assertEqual(self.second["changed"], 0, "un second passage ne doit rien modifier")

    def test_shifted_date_is_restored_without_inventing_a_label(self):
        e = self.event(1)
        self.assertEqual(e["event_date"], "2023-03-06")
        self.assertIn("libellé absent de la source", e["summary"])

    def test_year_list_is_not_a_date_but_the_source_text_is_kept(self):
        e = self.event(2)
        self.assertEqual(e["event_date"], "")
        self.assertIn("2019-20-21-22", e["summary"])

    def test_probable_typo_is_never_guessed_and_stays_flagged(self):
        self.assertEqual(self.event(3)["event_date"], "0204-05-15")
        invalid = next(r for r in scorecard()["rows"] if r["code"] == "EVENEMENTS")
        self.assertIn("1 date(s) invalide(s)", invalid["detail"])

    def test_duplicates_keep_provenance_and_linked_documents(self):
        self.assertEqual(storage.row("SELECT COUNT(*) n FROM case_events WHERE event_date='2024-05-03'")["n"], 1)
        sources = storage.rows("SELECT role,source_tier,source_record_id FROM case_event_sources WHERE event_id=10 ORDER BY role,source_record_id")
        self.assertEqual(sorted(s["source_record_id"] for s in sources), [20, 21, 22])
        self.assertEqual([s["role"] for s in sources].count("doublon_fusionne"), 2)
        self.assertEqual(storage.row("SELECT COUNT(*) n FROM case_events WHERE id IN (11,12)")["n"], 0)
        self.assertEqual(storage.row("SELECT COUNT(*) n FROM event_documents WHERE event_id=10")["n"], 1, "la pièce liée au doublon doit suivre le fait conservé")

    def test_every_change_is_logged_and_foreign_keys_hold(self):
        actions = {r["action"]: r["n"] for r in storage.rows("SELECT action,COUNT(*) n FROM corpus_normalization_log GROUP BY action")}
        self.assertEqual(actions, {"date_decalee_restauree": 1, "fausse_date_videe": 1, "doublon_fusionne": 2})
        with storage.db() as con:
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_date_validation(self):
        self.assertTrue(valid_iso("2024-02-29")); self.assertFalse(valid_iso("2022-21-20")); self.assertFalse(valid_iso("0204-05-15"))
        self.assertEqual(parse_date("CII 2019-20-21-22"), "")
        self.assertEqual(parse_date("RH1 du 15/05/2024"), "2024-05-15")
        self.assertEqual(parse_date("le 2024-02-30"), "")


class ServiceKinds(unittest.TestCase):
    def test_department_label_is_not_a_precise_sie(self):
        for label in ("SIE YVELINES", "DES HAUTES-PYRENEES", "Meurthe-et-Moselle", "SIE Gers"):
            self.assertTrue(is_departement_label(label), label)
        for label in ("VERSAILLES", "SIE Paris 9E", "Lille Nord", "SIE Nantes Sud"):
            self.assertFalse(is_departement_label(label), label)

    def test_control_services_are_not_sie(self):
        for label in ("PCE de Tarbes", "DCF ILE DE France", "DIRCOFI SUD-PYRENEES"):
            self.assertTrue(is_regional_direction(label), label)
            self.assertEqual(normalize_sie(label), "", label)
        self.assertNotEqual(normalize_sie("VERSAILLES"), "")


if __name__ == "__main__":
    unittest.main()

