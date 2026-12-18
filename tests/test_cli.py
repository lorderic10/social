"""Exercise the same entry point, vault and process boundaries as the IDE agent."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from social.app.cli.main import main
from social.app.core.service import AppService


class CliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "data"
        self.password = "synthetic master password"

    def cli(self, *args, **env):
        return subprocess.run(
            [sys.executable, "-m", "social", "--data-dir", str(self.directory), *args],
            cwd=Path(__file__).resolve().parents[2],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
            env={**os.environ, "SOCIAL_MASTER_PASSWORD": self.password, **env},
        )

    def test_public_commands_work_without_vault(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["--data-dir", str(self.directory)]), 0)
            self.assertEqual(main(["--check"]), 0)
        self.assertIn("account", output.getvalue())
        status = self.cli("vault", "status")
        self.assertEqual(json.loads(status.stdout)["initialized"], False)
        self.assertIn("minimax", json.loads(self.cli("settings", "providers").stdout))
        preview = self.cli("content", "generate", "video", "Strand", "--provider", "vidu", "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(json.loads(preview.stdout)["video_options"]["estimated_credits"], 24)
        account = self.cli("content", "generate", "video", "Strand", "--provider", "vidu", "--dry-run",
                           "--account", "studio")
        self.assertNotEqual(account.returncode, 0)
        self.assertFalse(self.directory.exists())

    def test_cli_opens_existing_vault_and_keeps_secrets_out_of_pipes(self):
        service = AppService(self.directory)
        service.setup(self.password)
        secret = "synthetic mailbox secret"
        email = service.add_email("studio@tuta.com", "tuta", secret)
        service.close()
        success = self.cli("email", "list")
        self.assertEqual(json.loads(success.stdout)[0]["id"], email["id"])
        reveal = self.cli("email", "credentials", email["id"])
        self.assertNotEqual(reveal.returncode, 0)
        wrong = self.cli("email", "list", SOCIAL_MASTER_PASSWORD="wrong test password")
        self.assertNotEqual(wrong.returncode, 0)
        for command in (success, reveal, wrong):
            self.assertNotIn(secret, command.stdout + command.stderr)
            self.assertNotIn(self.password, command.stdout + command.stderr)

    def test_simultaneous_commands_append_without_losing_notes(self):
        self.assertEqual(self.cli("vault", "init").returncode, 0)
        notes = [f"Testnotiz {i}" for i in range(4)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            calls = list(pool.map(lambda note: self.cli("memory", "append", note), notes))
        for call in calls:
            self.assertEqual(call.returncode, 0, call.stderr)
        memory = json.loads(self.cli("memory", "read").stdout)
        for note in notes:
            self.assertEqual(memory.count(note), 1)

    def test_connect_checks_password_and_forget_preserves_vault(self):
        service = AppService(self.directory)
        service.setup(self.password)
        service.close()
        prefix = ["--data-dir", str(self.directory)]
        with patch("social.app.cli.common._system_keyring") as system, patch.dict(os.environ, {"SOCIAL_MASTER_PASSWORD": ""}), \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            backend = system.return_value
            with patch("social.app.cli.main.read_secret", return_value="wrong password"):
                self.assertEqual(main([*prefix, "vault", "connect"]), 1)
            backend.set_password.assert_not_called()
            with patch("social.app.cli.main.read_secret", return_value=self.password):
                self.assertEqual(main([*prefix, "vault", "connect"]), 0)
            backend.set_password.assert_called_once_with("social-account-manager", str(self.directory), self.password)
            backend.get_password.return_value = self.password
            self.assertEqual(main([*prefix, "email", "list"]), 0)
            self.assertEqual(main([*prefix, "vault", "forget"]), 0)
            backend.delete_password.assert_called_once_with("social-account-manager", str(self.directory))
        self.assertNotIn(self.password, output.getvalue())
        self.assertTrue(json.loads(self.cli("vault", "status").stdout)["initialized"])
