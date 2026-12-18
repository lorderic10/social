from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from social.app.core.service import AppService
from social.app.core.storage import VaultError


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.service = AppService(Path(self.tmp.name) / "data")
        self.service.setup("a strong test password")
        self.desktop = Path(self.tmp.name) / "Desktop"
        self.desktop.mkdir()

    def tearDown(self):
        self.service.close()
        self.tmp.cleanup()

    def mail(self):
        return self.service.add_email("studio@mailbox.org", "mailbox", "mail-secret-123456")

    def account(self, email):
        return self.service.create_account("studio", "instagram", email["id"], "Naturvideos aus Berlin", "social-secret-123456", existing=True)

    def test_remove_exports_before_delete_and_keeps_account_on_failure(self):
        email = self.mail()
        with self.assertRaises(ValueError):
            self.service.delete_email(email["id"], str(self.desktop / "absent"))
        self.assertEqual(len(self.service.list_emails()), 1)
        with patch("social.app.core.service.private_write", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                self.service.delete_email(email["id"], str(self.desktop))
        self.assertEqual(len(self.service.list_emails()), 1)
        exported = Path(self.service.delete_email(email["id"], str(self.desktop)))
        self.assertIn("studio@mailbox.org", exported.read_text())
        self.assertIn("mail-secret-123456", exported.read_text())
        self.assertEqual(exported.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.service.list_emails(), [])

    def test_email_dependencies_and_public_credentials(self):
        email = self.mail()
        account = self.account(email)
        with self.assertRaisesRegex(ValueError, "verknüpften"):
            self.service.delete_email(email["id"], str(self.desktop))
        self.assertNotIn("password", self.service.list_emails()[0])
        self.assertNotIn("password", self.service.list_accounts()[0])
        self.assertNotIn("access_token", self.service.list_accounts()[0])
        self.assertEqual(self.service.account_credentials(account["id"])["password"], "social-secret-123456")
        self.service.delete_account(account["id"], str(self.desktop))
        self.service.delete_email(email["id"], str(self.desktop))
        self.assertEqual(self.service.list_accounts(), [])

    def test_signup_never_claims_live_account_and_unconfirmed_mail_not_linkable(self):
        browser = Mock()
        browser.signup.return_value = {"status": "opened", "message": "Captcha nötig"}
        with patch.object(self.service, "_browser_assistant", return_value=browser):
            records = self.service.create_emails("mychannel", ["proton", "tuta"])
        self.assertEqual(len(records), 2)
        self.assertTrue(all(r["status"] == "needs_action" for r in records))
        with self.assertRaisesRegex(ValueError, "bestätigen"):
            self.service.create_account("channel", "tiktok", records[0]["id"], "Filmclips")
        self.service.confirm_email(records[0]["id"], "actual-address@proton.me")
        self.assertEqual(self.service.list_emails()[0]["address"], "actual-address@proton.me")

    def test_settings_are_encrypted_and_blank_keys_are_preserved(self):
        self.service.save_settings({}, {"openai": "sk-test-very-secret"})
        self.service.save_settings({"chat_model": "custom-model"}, {"openai": ""})
        settings = self.service.get_settings()
        self.assertTrue(settings["providers"]["openai"]["has_key"])
        self.assertEqual(settings["chat_model"], "custom-model")
        self.assertNotIn("sk-test-very-secret", str(settings))
        self.assertNotIn(b"sk-test-very-secret", self.service.vault.path.read_bytes())
        self.service.save_settings({}, {"openai": None})
        self.assertFalse(self.service.get_settings()["providers"]["openai"]["has_key"])

    def test_memory_blocks_credentials_and_unknown_agent_tools(self):
        self.mail()
        with self.assertRaisesRegex(ValueError, "Zugangsdaten"):
            self.service.write_memory("Remember mail-secret-123456")
        self.service._tool("remember", {"note": "Videos sollen ruhig und naturbezogen sein."})
        self.assertIn("naturbezogen", self.service.read_memory())
        for name in ("publish_content", "delete_email", "run_shell", "email_credentials"):
            with self.assertRaises(ValueError):
                self.service._tool(name, {})

    def test_generation_uses_channel_description_and_preserves_video_id(self):
        account = self.account(self.mail())
        fake = Mock()
        fake.chat.return_value = "Ein ruhiger Naturclip."
        with patch.object(self.service, "_ai_client", return_value=fake):
            text = self.service.generate_content("Neuer Beitrag", "text", account["id"])
            self.assertIn("Naturvideos aus Berlin", fake.chat.call_args.args[0][0]["content"])
            self.assertEqual(Path(text["path"]).read_text(), "Ein ruhiger Naturclip.")
            fake.start_video.return_value = {"remote_id": "task_123", "status": "queued"}
            video = self.service.generate_content("Wald", "video", account["id"])
            self.assertEqual(video["status"], "generating")
            self.assertEqual(video["remote_id"], "task_123")
            fake.poll_video.return_value = {"status": "failed", "error": "quota"}
            self.assertEqual(self.service.poll_content(video["id"])["status"], "failed")

    def test_tiktok_draft_is_not_labeled_published(self):
        account = self.service.create_account("studio", "tiktok", self.mail()["id"], "Natur", "pw-existing", existing=True)
        self.service.update_account(account["id"], access_token="token")
        source = Path(self.tmp.name) / "movie.mp4"
        source.write_bytes(b"offline test fixture")
        content = self.service.import_content(str(source), account["id"])
        api = Mock()
        api.__enter__ = Mock(return_value=api)
        api.__exit__ = Mock(return_value=False)
        api.publish.return_value = {"remote_id": "upload123", "status": "needs_action", "message": "Complete in TikTok"}
        with patch.object(self.service, "_social_api", return_value=api):
            result = self.service.publish_content(content["id"], account["id"], "Nature")
            self.assertEqual(result["status"], "needs_action")
            with self.assertRaisesRegex(ValueError, "bereits"):
                self.service.publish_content(content["id"], account["id"])

    def test_manual_publish_requirements_allow_retry_before_any_upload(self):
        account = self.account(self.mail())
        source = Path(self.tmp.name) / "image.jpg"
        source.write_bytes(b"offline test fixture")
        content = self.service.import_content(str(source), account["id"])
        api = Mock()
        api.__enter__ = Mock(return_value=api)
        api.__exit__ = Mock(return_value=False)
        api.publish.side_effect = [
            {"remote_id": "", "status": "needs_action", "message": "Public URL required"},
            {"remote_id": "published1", "status": "published"},
        ]
        with patch.object(self.service, "_social_api", return_value=api):
            self.service.publish_content(content["id"], account["id"])
            result = self.service.publish_content(content["id"], account["id"], public_url="https://cdn.example/a.jpg")
        self.assertEqual(result["status"], "published")
        self.assertEqual(api.publish.call_count, 2)

    def test_sync_preserves_credentials_changed_while_network_runs(self):
        account = self.account(self.mail())
        api = Mock()
        api.__enter__ = Mock(return_value=api)
        api.__exit__ = Mock(return_value=False)
        def sync():
            self.service.update_account(account["id"], password="new-password", description="Neue Beschreibung")
            return {"profile": {}, "posts": [], "stats": {"followers": 15}}
        api.sync.side_effect = sync
        with patch.object(self.service, "_social_api", return_value=api):
            self.service.sync_account(account["id"])
        stored = self.service._account(account["id"])
        self.assertEqual(stored["password"], "new-password")
        self.assertEqual(stored["description"], "Neue Beschreibung")
        self.assertEqual(stored["stats"], {"followers": 15})

    def test_browser_signup_preserves_edited_address_and_password(self):
        email = self.mail()
        browser = Mock()
        def signup(*args):
            self.service.update_email(email["id"], address="changed@mailbox.org", password="changed-password")
            return {"status": "needs_action", "message": "Check browser"}
        browser.signup.side_effect = signup
        with patch.object(self.service, "_browser_assistant", return_value=browser):
            self.service.start_email_signup(email["id"])
        self.assertEqual(self.service.email_credentials(email["id"]), {"address": "changed@mailbox.org", "password": "changed-password"})

    def test_close_locks_vault_even_when_browser_shutdown_fails(self):
        self.service._browser = Mock()
        self.service._browser.close.side_effect = RuntimeError("browser closed unexpectedly")
        with self.assertRaises(RuntimeError):
            self.service.close()
        with self.assertRaises(VaultError):
            self.service.list_emails()

    def test_agent_executes_bounded_app_tools_and_persists_conversation(self):
        self.mail()
        fake = Mock()
        def answer(messages, system, tools, execute):
            self.assertNotIn("mail-secret-123456", system)
            self.assertNotIn("mail-secret-123456", str(execute("list_emails", {})))
            execute("remember", {"note": "Kurze deutsche Bildunterschriften bevorzugt."})
            return "Präferenz gespeichert."
        fake.chat.side_effect = answer
        with patch.object(self.service, "_ai_client", return_value=fake):
            self.assertEqual(self.service.chat("Merke dir kurze Bildunterschriften"), "Präferenz gespeichert.")
        self.assertEqual([r["role"] for r in self.service.chat_history()], ["user", "assistant"])
        self.assertIn("Bildunterschriften", self.service.read_memory())

    def test_pending_instagram_container_can_finish_without_uploading_again(self):
        account = self.account(self.mail())
        content = self.service.vault.put("content", {"title": "Clip", "kind": "video", "status": "needs_action",
            "published": {account["id"]: {"status": "processing", "remote_id": "container123", "created_at": "original"}}})
        api = Mock()
        api.__enter__ = Mock(return_value=api)
        api.__exit__ = Mock(return_value=False)
        api.resume_publish.return_value = {"status": "published", "remote_id": "post456", "url": "https://www.instagram.com/p/post456/"}
        with patch.object(self.service, "_social_api", return_value=api):
            updated = self.service.poll_publication(content["id"], account["id"])
        self.assertEqual(updated["status"], "published")
        self.assertEqual(updated["published"][account["id"]]["remote_id"], "post456")
        self.assertEqual(updated["published"][account["id"]]["created_at"], "original")
        api.resume_publish.assert_called_once_with("container123")
        api.publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
