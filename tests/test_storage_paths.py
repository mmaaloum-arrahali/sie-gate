"""Les pièces doivent rester retrouvables même si l'extraction du ZIP a altéré les accents des noms de fichiers,
et un fichier manquant ne doit jamais empêcher l'application de démarrer (régression de la livraison du 14/10/2026)."""
import tempfile, unittest
from pathlib import Path
from ipbox import storage, server

NAME = "f8ab501dd115eb0f_Réclamation ACNS IPBOX ex 31032023.pdf"


class StoragePaths(unittest.TestCase):
    def test_hash_prefix_finds_files_whatever_the_windows_codepage(self):
        for codepage in ("cp437", "cp850", "cp1252", "latin1"):
            with self.subTest(codepage=codepage), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                altered = NAME.encode("utf-8").decode(codepage)
                (folder / altered).write_bytes(b"%PDF-1.4")
                found = server._resolve_storage_path("ancien_poste/documents/" + NAME, NAME.split("_", 1)[1], folder)
                self.assertIsNotNone(found, f"fichier introuvable après altération {codepage}")
                self.assertEqual(found.name, altered)

    def test_exact_name_and_legacy_prefixes_still_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in (NAME, "doc_" + "ab" * 32 + ".pdf", "seed_7dc7ea62108d_Décision.pdf"):
                (folder / name).write_bytes(b"%PDF-1.4")
            self.assertEqual(server._resolve_storage_path("ancien_poste/" + NAME, "", folder).name, NAME)
            self.assertIsNotNone(server._resolve_storage_path("ancien_poste/doc_" + "ab" * 32 + ".pdf", "", folder))
            self.assertIsNotNone(server._resolve_storage_path("ancien_poste/seed_7dc7ea62108d_Dec?ision.pdf", "", folder))

    def test_genuinely_missing_file_is_not_invented(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "0123456789abcdef_autre.pdf").write_bytes(b"%PDF-1.4")
            self.assertIsNone(server._resolve_storage_path("ancien_poste/ffffffffffffffff_absent.pdf", "", Path(tmp)))

    def test_missing_pdf_is_a_warning_not_a_startup_blocker(self):
        previous = storage.DB_PATH
        with tempfile.TemporaryDirectory() as tmp:
            try:
                storage.DB_PATH = Path(tmp) / "t.db"
                storage.init_db()
                with storage.db() as con:
                    con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('F','T','T')")
                    con.execute("INSERT INTO cases(id,family_id,company) VALUES('C','F','T')")
                    con.execute("INSERT INTO documents(id,case_id,filename,stored_path) VALUES(1,'C','absent.pdf','data/documents/0000000000000000_absent.pdf')")
                result = server.diagnostics()
                pdf = next(t for t in result["tests"] if t["name"] == "Pièces PDF accessibles")
                self.assertFalse(pdf["ok"])
                self.assertFalse(pdf["blocking"])
                self.assertTrue(result["ok"], "un PDF manquant ne doit pas empêcher le démarrage")
                self.assertIn("Pièces PDF accessibles", [w["name"] for w in result["warnings"]])
            finally:
                storage.DB_PATH = previous


if __name__ == "__main__":
    unittest.main()
