"""File d'anomalies : pagination côté serveur et cache dépendant de la page (le cache à clé fixe renvoyait une mauvaise taille)."""
import json, os, tempfile, threading, unittest, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from ipbox import storage, server
from ipbox.access_control import login
from ipbox.governance_anomalies import governance_anomalies


class GovernancePagination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous = storage.DB_PATH
        cls.tmp = tempfile.TemporaryDirectory()
        storage.DB_PATH = Path(cls.tmp.name) / "t.db"
        storage.init_db()
        with storage.db() as con:
            for i in range(7):  # 7 dossiers, chacun avec le même fait daté enregistré deux fois : au moins 7 anomalies
                fid = f"F{i}"
                con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES(?,?,?)", (fid, fid, f"Société {i}"))
                for rec in (1, 2):
                    con.execute("INSERT INTO source_records(id,source_name,family_id,company,company_norm,fiscal_years) VALUES(?,?,?,?,?,?)",
                                (i * 10 + rec, "TEST", fid, fid, fid, "2022"))
                    con.execute("INSERT INTO case_events(family_id,event_date,event_type,phase,summary,source_record_id,source_tier) VALUES(?,?,?,?,?,?,?)",
                                (fid, "2024-05-03", "suivi", "", "Demande d'informations adressée au contribuable", i * 10 + rec, "tracker_curated"))

    @classmethod
    def tearDownClass(cls):
        storage.DB_PATH = cls.previous
        cls.tmp.cleanup()

    def test_pages_cover_every_anomaly_exactly_once(self):
        full = governance_anomalies(1000)
        self.assertGreaterEqual(full["count"], 7)
        seen, offset = [], 0
        while True:
            page = governance_anomalies(3, offset)
            self.assertEqual((page["offset"], page["limit"]), (offset, 3))
            seen += [x["signature"] for x in page["items"]]
            if not page["has_more"]:
                break
            offset += 3
        self.assertEqual(len(seen), full["count"])
        self.assertEqual(len(set(seen)), full["count"], "une anomalie apparaît dans deux pages")
        self.assertEqual(seen, [x["signature"] for x in full["items"]], "l'ordre doit rester celui de la file complète")

    def test_http_cache_key_depends_on_the_requested_page(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with patch.dict(os.environ, {"IPBOX_MANAGER_PIN": "pagination-test-pin"}):
                token = login("manager", "pagination-test-pin")
            def get(query):
                req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/governance/anomalies?{query}",
                                             headers={"X-IPBox-User": "manager", "X-IPBox-Session": token})
                return json.loads(urllib.request.urlopen(req, timeout=30).read())
            one, three, third_page = get("limit=1"), get("limit=3"), get("limit=3&offset=3")
            self.assertEqual((len(one["items"]), len(three["items"])), (1, 3), "la page de 3 ne doit pas être servie depuis le cache de la page de 1")
            self.assertEqual(len(third_page["items"]), 3)
            self.assertNotEqual([x["signature"] for x in three["items"]], [x["signature"] for x in third_page["items"]])
        finally:
            httpd.shutdown(); httpd.server_close()


if __name__ == "__main__":
    unittest.main()
