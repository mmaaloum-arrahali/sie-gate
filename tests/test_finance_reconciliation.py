"""Rapprochement pièces curatées / suivi financier : on comble, on signale, on n'écrase jamais."""
import tempfile, unittest
from pathlib import Path
from ipbox import storage, finance_reconciliation as fr
from ipbox.admin_units import is_departement_label, normalize_sie
from ipbox.corpus_integrity import SCHEMA
from ipbox.document_intelligence import _plausible_company


class FinanceReconciliation(unittest.TestCase):
    def setUp(self):
        self.previous = storage.DB_PATH
        self.tmp = tempfile.TemporaryDirectory()
        storage.DB_PATH = Path(self.tmp.name) / "t.db"
        storage.init_db()
        with storage.db() as con:
            con.executescript(SCHEMA)
            for fid in ("F1", "F2", "F3", "F4"):
                con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES(?,?,?)", (fid, fid, fid))
            def case(cid, fam, years, amounts, outcome="defavorable"):
                con.execute("INSERT INTO cases(id,family_id,company,fiscal_years,amounts,outcome) VALUES(?,?,?,?,?,?)", (cid, fam, fam, years, amounts, outcome))
            case("C_ANG", "F1", "2021 ; 2022", "Dégrèvements IS demandés : 55 220 € (2021) ; 49 259 € (2022). CIR 2022 de 7 579 € traité séparément.")
            case("C_SIRAP", "F2", "2021 ; 2022", "Restitutions IS demandées : 114 300 € (2021) ; 100 744 € (2022).")
            case("C_SOFILU", "F3", "Litige traité comme exercice clos en 2021 (réclamation mentionnant IS 2020)", "Dégrèvement demandé : 266 808 €")
            case("MACOMPTA_2026_TA", "F4", "2020;2021", "Décharge IS demandée : 88 690 € (2020) ; 147 567 € (2021), sous réserve du dispositif", "favorable")
            line = "INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,is_gain_accepted,current_stage) VALUES(?,?,?,?,?)"
            con.execute(line, ("F1", "2020", 55220, 0, "instruction"))      # même montant que la pièce, mais sur un autre exercice
            con.execute(line, ("F1", "2021", 56838, 0, "instruction"))      # montant différent de la pièce
            con.execute(line, ("F4", "2020", 88690, 88690, "decision"))
            con.execute(line, ("F4", "2021", 147567, 147567, "decision"))
            rec = "INSERT INTO source_records(id,source_name,family_id,company,company_norm,fiscal_years,stage_code,issue_outcome,is_current) VALUES(?,?,?,?,?,?,?,?,1)"
            con.execute(rec, (1, "LEYTON", "F1", "F1", "F1", "2021 2022", "ta_memoir", "contentieux"))
            con.execute(rec, (2, "ONELAW", "F1", "F1", "F1", "2021", "dic_en_cours", "favorable"))

    def tearDown(self):
        storage.DB_PATH = self.previous
        self.tmp.cleanup()

    def line(self, fam, year):
        return storage.row("SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?", (fam, year))

    def test_missing_amounts_are_filled_conflicts_are_flagged_never_overwritten(self):
        with storage.db() as con:
            stats = fr.reconcile(con)
        self.assertEqual((stats["filled"], stats["conflicts"], stats["to_verify"], stats["unresolved"]), (3, 1, 1, 1))
        self.assertEqual(self.line("F1", "2021")["is_gain_claimed"], 56838, "un montant du suivi ne doit jamais être écrasé")
        self.assertEqual(self.line("F1", "2022")["is_gain_claimed"], 49259)
        sirap = self.line("F2", "2021")
        self.assertEqual((sirap["is_gain_claimed"], sirap["financial_status"], sirap["issue_outcome"]), (114300, "en_cours", "defavorable"))
        self.assertIn(fr.TAG_PIECE, sirap["characteristics"])
        self.assertEqual(storage.row("SELECT COUNT(*) n FROM financial_sources WHERE source_case_id='C_SIRAP'")["n"], 2)
        kinds = {r["kind"] for r in storage.rows("SELECT kind FROM finance_reconciliation")}
        self.assertEqual(kinds, {"comble", "conflit", "annee_a_verifier", "annee_a_preciser"})

    def test_reconciliation_is_idempotent(self):
        with storage.db() as con:
            fr.reconcile(con); fr.reconcile(con); second = fr.reconcile(con)
            filled_logged = con.execute("SELECT COUNT(*) FROM corpus_normalization_log WHERE action='montant_comble_depuis_piece'").fetchone()[0]
        self.assertEqual(filled_logged, 3, "chaque montant n'est comblé (et journalisé) qu'une fois")
        self.assertEqual((second["filled"], second["conflicts"]), (3, 1))

    def test_documented_correction_applies_only_to_the_exact_known_value(self):
        with storage.db() as con:
            self.assertEqual(fr.apply_documented_corrections(con), 2)
            self.assertEqual(fr.apply_documented_corrections(con), 0)
        l20, l21 = self.line("F4", "2020"), self.line("F4", "2021")
        self.assertEqual((l20["is_gain_claimed"], l20["is_gain_accepted"]), (87750, 87750))
        self.assertIn("87 750", l20["amount_note"]); self.assertIn(fr.TAG_CEILING, l20["characteristics"])
        self.assertEqual(l21["is_gain_accepted"], 147567); self.assertIn("montant définitif", l21["amount_note"])
        with storage.db() as con:  # une corrélation avec le jugement ne doit pas faire de bruit dans le rapprochement
            stats = fr.reconcile(con)
        self.assertNotIn("F4", {r["family_id"] for r in storage.rows("SELECT family_id FROM finance_reconciliation WHERE kind IN ('conflit','annee_a_verifier')")})

    def test_human_edited_value_is_never_corrected(self):
        with storage.db() as con:
            con.execute("UPDATE case_year_financials SET is_gain_accepted=80000 WHERE family_id='F4' AND fiscal_year='2020'")
            self.assertEqual(fr.apply_documented_corrections(con), 1, "seule la ligne 2021, restée à la valeur connue, est corrigée")
        self.assertEqual(self.line("F4", "2020")["is_gain_accepted"], 80000)

    def test_stage_is_raised_to_the_most_advanced_source_and_conflicts_are_counted(self):
        with storage.db() as con:
            self.assertEqual(fr.sync_stages(con), 1)       # seule F1 2021 est couverte par des sources plus avancées
            self.assertEqual(fr.sync_stages(con), 0)
            clash, total = fr.status_conflicts(con)
        self.assertEqual(self.line("F1", "2021")["current_stage"], "ta_memoir")
        self.assertEqual(self.line("F4", "2020")["current_stage"], "decision", "une étape déjà plus avancée n'est pas rétrogradée")
        self.assertEqual((clash, total), (1, 1))


class ServiceLabelsAndCompany(unittest.TestCase):
    def test_generic_and_duplicated_service_labels(self):
        self.assertEqual(normalize_sie("SIE Finances Publiques"), "")
        doubled = normalize_sie("SIE Departement De La Cote Dor Departement De La Cote Dor")
        self.assertTrue(is_departement_label(doubled), doubled)
        self.assertTrue(is_departement_label("SIE Departement De La Cote Dor"))
        self.assertFalse(is_departement_label("SIE Dijon"))

    def test_a_sentence_is_not_a_company_name(self):
        self.assertEqual(_plausible_company("déclarative n'ont, en principe, pas pour effet d'interdire au contribuable de régulariser sa"), "")
        self.assertEqual(_plausible_company("SAS E-LIBERTY SERVICES"), "SAS E-LIBERTY SERVICES")
        self.assertEqual(_plausible_company("CONTRE : SAS E-LIBERTY SERVICES"), "CONTRE : SAS E-LIBERTY SERVICES")


if __name__ == "__main__":
    unittest.main()
