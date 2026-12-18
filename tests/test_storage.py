from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from social.app.core.storage import Vault, VaultError


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "vault"
        self.vault = Vault(self.path)
        self.vault.setup("a strong test password")

    def tearDown(self):
        self.vault.close()
        self.tmp.cleanup()

    def test_secrets_are_encrypted_and_survive_reopen(self):
        self.vault.put("email", {"address": "private@example.org", "password": "unique-secret-password"}, "mail1")
        raw = self.vault.path.read_bytes()
        self.assertNotIn(b"private@example.org", raw)
        self.assertNotIn(b"unique-secret-password", raw)
        self.vault.close()
        with self.assertRaises(VaultError):
            self.vault.list("email")
        self.vault.unlock("a strong test password")
        self.assertEqual(self.vault.get("email", "mail1")["password"], "unique-secret-password")

    def test_wrong_password_never_unlocks_or_modifies_data(self):
        self.vault.put("account", {"password": "original"}, "account1")
        self.vault.close()
        previous = self.vault.path.read_bytes()
        with self.assertRaises(VaultError):
            self.vault.unlock("incorrect password")
        self.assertEqual(previous, self.vault.path.read_bytes())
        with self.assertRaises(VaultError):
            self.vault.get("account", "account1")

    def test_ciphertext_cannot_be_moved_between_records(self):
        self.vault.put("email", {"password": "one"}, "one")
        self.vault.put("email", {"password": "two"}, "two")
        with sqlite3.connect(self.vault.path) as db:
            db.execute("UPDATE records SET payload=(SELECT payload FROM records WHERE id='one') WHERE id='two'")
        with self.assertRaises(VaultError):
            self.vault.get("email", "two")

    def test_short_password_is_rejected_before_creating_files(self):
        other = Vault(Path(self.tmp.name) / "other")
        with self.assertRaises(VaultError):
            other.setup("short")
        self.assertFalse(other.path.exists())

    def test_private_permissions(self):
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.vault.path.stat().st_mode & 0o777, 0o600)

    def test_database_connections_close_after_each_operation(self):
        connections = []
        original_connect = sqlite3.connect
        def tracked_connect(*args, **kwargs):
            connection = original_connect(*args, **kwargs)
            connections.append(connection)
            return connection
        with patch("social.app.core.storage.sqlite3.connect", side_effect=tracked_connect):
            self.assertTrue(self.vault.initialized)
            self.vault.put("test", {"value": "saved"}, "one")
            self.assertEqual(self.vault.get("test", "one")["value"], "saved")
            self.vault.list("test")
        for connection in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")


if __name__ == "__main__":
    unittest.main()
