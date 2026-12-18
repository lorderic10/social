import argparse
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from social.app.cli import content
from social.app.core.service import AppService


class ContentCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.service = AppService(self.root / "vault")
        self.service.setup("local test password")
        self.addCleanup(self.service.close)
        self.parser = argparse.ArgumentParser()
        content.register(self.parser.add_subparsers(required=True))

    def invoke(self, *argv):
        args = self.parser.parse_args(argv)
        return args.run(self.service, args)

    def test_import_and_show_preserve_text_and_account(self):
        mail = self.service.add_email("studio@tuta.com", "tuta", "mail-password")
        account = self.service.create_account("studio", "instagram", mail["id"], "Kochvideos",
                                              "account-password", existing=True)
        path = self.root / "caption.md"
        path.write_text("Zutaten für den nächsten Clip", encoding="utf-8")
        record = self.invoke("content", "import", str(path), "--title", "Einkauf", "--account", account["id"])
        self.assertEqual(self.invoke("content", "list", "--account", "other"), [])
        item, = self.invoke("content", "list", "--account", account["id"])
        self.assertEqual(item["title"], "Einkauf")
        self.assertNotIn("body", item)
        self.assertEqual(self.invoke("content", "show", record["id"])["body"], path.read_text(encoding="utf-8"))

    def test_secret_and_model_selection_roundtrip(self):
        with patch.object(content, "read_secret", return_value="secret-provider-key"):
            result = self.invoke("settings", "set-key", "deepseek")
        self.assertTrue(result["has_key"])
        settings = self.invoke("settings", "model", "chat", "deepseek", "custom-chat")
        self.assertNotIn("secret-provider-key", str(settings))
        self.invoke("settings", "model", "chat", "openai")
        self.assertEqual(self.invoke("settings", "model", "chat", "deepseek")["chat_model"], "custom-chat")
        with self.assertRaisesRegex(ValueError, "Medientyp"):
            self.invoke("settings", "model", "image", "deepseek")
        self.assertFalse(self.invoke("settings", "remove-key", "deepseek")["has_key"])
        self.assertFalse(self.invoke("settings", "show")["providers"]["deepseek"]["has_key"])

    def test_instagram_poll_reuses_pending_upload_from_publish(self):
        mail = self.service.add_email("studio@tuta.com", "tuta", "mail-password")
        account = self.service.create_account("studio", "instagram", mail["id"], "Kochvideos",
                                              "account-password", existing=True)
        path = self.root / "clip.mp4"
        path.write_bytes(b"local test data")
        clip = self.invoke("content", "import", str(path))
        api = MagicMock()
        api.__enter__.return_value = api
        api.publish.return_value = {"status": "processing", "remote_id": "container-id"}
        api.resume_publish.return_value = {"status": "published", "remote_id": "post-id"}
        url = "https://example.org/clip.mp4"
        with patch.object(self.service, "_social_api", return_value=api):
            self.invoke("content", "publish", clip["id"], "--account", account["id"],
                        "--caption", "Neu", "--public-url", url)
            saved = self.invoke("content", "poll-publication", clip["id"], "--account", account["id"])
        api.publish.assert_called_once_with(Path(clip["path"]), "Neu", url)
        api.resume_publish.assert_called_once_with("container-id")
        self.assertEqual(saved["published"][account["id"]]["remote_id"], "post-id")
        self.assertEqual(self.invoke("content", "list", "--account", account["id"])[0]["id"], clip["id"])

    def test_memory_file_and_append_use_shared_credential_checks(self):
        path = self.root / "style.md"
        path.write_text("# Kanalprofil\nKurzfilme.", encoding="utf-8")
        self.invoke("memory", "write", str(path))
        self.invoke("memory", "append", "Länge 20 Sekunden.")
        expected = "# Kanalprofil\nKurzfilme.\n\n- Länge 20 Sekunden.\n"
        self.assertEqual(self.invoke("memory", "read"), expected)
        self.service.save_settings({}, {"openai": "saved-test-secret"})
        with self.assertRaisesRegex(ValueError, "Zugangsdaten"):
            self.invoke("memory", "append", "saved-test-secret")
        self.assertEqual(self.invoke("memory", "read"), expected)
