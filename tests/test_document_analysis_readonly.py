"""Consulter une analyse de document ne doit jamais détruire un travail humain (régression constatée à l'audit du 14/10/2026)."""
import json, tempfile, threading, unittest, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from ipbox import storage, server

PAGE = ("DÉCISION DE REJET. Madame, Monsieur, votre réclamation contentieuse relative à l'impôt sur les sociétés "
        "des exercices clos en 2021 et 2022 est rejetée. Régime de l'article 238 du code général des impôts : "
        "le lien entre les dépenses de recherche et l'actif n'est pas établi.")


class DocumentAnalysisReadOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous = storage.DB_PATH
        cls.tmp = tempfile.TemporaryDirectory()
        storage.DB_PATH = Path(cls.tmp.name) / "test.db"
        storage.init_db()
        curated = json.dumps({"curated_summary": "Analyse revue par le manager", "algorithm_version": "8.0"}, ensure_ascii=False)
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F1','TEST','TEST')")
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('C1','F1','TEST')")
            for did, name in ((901, "curated.pdf"), (902, "auto.pdf")):
                con.execute("INSERT INTO documents(id,case_id,filename,analysis_status) VALUES(?,?,?,'review')", (did, "C1", name))
                con.execute("INSERT INTO document_pages(document_id,page_no,text) VALUES(?,1,?)", (did, PAGE))
            con.execute("INSERT INTO document_analysis(document_id,overall_outcome,stage_code,structured_json,review_status) VALUES(901,'defavorable','Décision administrative de rejet',?,'review_required')", (curated,))
            con.execute("INSERT INTO document_analysis(document_id,overall_outcome,stage_code,structured_json,review_status) VALUES(902,'non_qualifie','',?, 'auto')", (json.dumps({"algorithm_version": "8.0"}),))
            con.execute("INSERT INTO evidence_proposals(case_id,document_id,page_no,category,excerpt,status) VALUES('C1',901,1,'Nexus','extrait à conserver','proposed')")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close()
        storage.DB_PATH = cls.previous; cls.tmp.cleanup()

    def get(self, did):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/documents/{did}/analysis", timeout=30) as r:
            return json.loads(r.read())

    def snapshot(self, did):
        return (storage.row("SELECT overall_outcome,stage_code,structured_json,updated_at FROM document_analysis WHERE document_id=?", (did,)),
                storage.rows("SELECT id,status,excerpt FROM evidence_proposals WHERE document_id=? ORDER BY id", (did,)))

    def test_consulting_a_curated_analysis_never_writes(self):
        before = self.snapshot(901)
        first, second = self.get(901), self.get(901)
        self.assertEqual(self.snapshot(901), before, "la consultation a modifié l'analyse curatée ou ses propositions de preuve")
        self.assertEqual(first["structured"].get("curated_summary"), "Analyse revue par le manager")
        self.assertEqual(first["stage_code"], "Décision administrative de rejet")
        self.assertEqual(first["structured"]["stage_code"], "Décision administrative de rejet", "l'affichage ne doit pas contredire l'étape enregistrée")
        self.assertEqual(first["structured"]["overall_outcome"], "defavorable")
        self.assertEqual(first["structured"], second["structured"], "deux consultations successives doivent donner le même résultat")
        self.assertEqual(len(self.snapshot(901)[1]), 1, "une proposition de preuve en attente a été supprimée")

    def test_curated_view_still_receives_missing_fields(self):
        data = self.get(901)
        self.assertIn("risk_intelligence", data["structured"], "l'écran doit rester complet pour une analyse curatée plus ancienne")

    def test_automatic_analysis_is_not_rewritten_either(self):
        """Même une analyse purement automatique ne change pas à la consultation : l'affichage ne dépend pas de l'historique."""
        before = self.snapshot(902)
        first, second = self.get(902), self.get(902)
        self.assertEqual(self.snapshot(902), before)
        self.assertEqual(first["structured"], second["structured"])
        self.assertIn("risk_intelligence", first["structured"])


if __name__ == "__main__":
    unittest.main()
