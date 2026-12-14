import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import consultant_portal as portal, storage


class ConsultantCredentialTests(unittest.TestCase):
    def test_configuring_a_password_replaces_profile_selection(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(storage, 'DB_PATH', Path(directory) / 'test.db'):
            storage.init_db()
            with storage.db() as con:
                con.execute("INSERT INTO workspace_users(id,display_name,role) VALUES('fixture','Fixture','consultant')")
                con.execute("CREATE TABLE IF NOT EXISTS consultant_credentials(uid TEXT PRIMARY KEY,salt BLOB,digest BLOB)")
            original = portal.select_profile('fixture')
            self.assertEqual(portal.identity(original)['id'], 'fixture')
            portal.set_password('fixture', 'fixture-password')
            self.assertIsNone(portal.identity(original))
            self.assertIsNone(portal.select_profile('fixture'))
            self.assertIsNone(portal.login('fixture', 'incorrect'))
            token = portal.login('fixture', 'fixture-password')
            self.assertEqual(portal.identity(token)['id'], 'fixture')
            portal.logout(token)
            self.assertIsNone(portal.identity(token))
