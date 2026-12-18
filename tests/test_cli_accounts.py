import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from social.app.cli import accounts
from social.app.channels.browser import BrowserAssistant
from social.app.core.service import AppService


class AccountCommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.service = AppService(self.directory / "vault")
        self.service.setup("temporary master password")
        self.addCleanup(self.service.close)
        self.parser = argparse.ArgumentParser()
        accounts.register(self.parser.add_subparsers(required=True))

    def command(self, *argv):
        args = self.parser.parse_args(argv)
        return args.run(self.service, args)

    def test_existing_accounts_are_linked_and_json_is_redacted(self):
        secret = "sample-private-password"
        token = "sample-private-token"
        with patch.object(accounts, "read_secret", return_value=secret):
            email = self.command("email", "add", "studio@tuta.com", "--provider", "tuta")
            account = self.command("account", "add", "Studio", "--platform", "instagram", "--email",
                                   email["id"], "--description", "Animationen")
        with patch.object(accounts, "read_secret", return_value=token):
            updated = self.command("account", "update", account["id"], "--remote-id", "123", "--access-token")
        source = self.directory / "clip.mp4"
        source.write_bytes(b"fixture")
        item = self.service.import_content(str(source), account["id"])
        account_view = self.command("account", "show", account["id"])
        self.assertEqual(account_view["content"][0]["id"], item["id"])
        self.assertNotIn("body", account_view["content"][0])
        with patch.object(self.service, "fetch_inbox", return_value=[{"subject": "Test"}]):
            email_view = self.command("email", "show", email["id"], "--with-inbox")
        self.assertEqual(email_view["accounts"][0]["id"], account["id"])
        self.assertEqual(email_view["inbox"][0]["subject"], "Test")
        # Tuta's web-only inbox must not hide the rest of the overview.
        webmail_view = self.command("email", "show", email["id"], "--with-inbox")
        self.assertIn("Tuta", webmail_view["inbox_error"])
        self.assertEqual(webmail_view["accounts"][0]["id"], account["id"])
        results = json.dumps([email, account, updated, email_view, account_view, self.command("account", "list")])
        self.assertNotIn(secret, results)
        self.assertNotIn(token, results)
        self.assertEqual(self.service.account_credentials(account["id"])["access_token"], token)
        export = self.command("account", "delete", account["id"], "--export-dir", str(self.directory))
        self.assertIn(token, Path(export["export_path"]).read_text())
        self.assertEqual(self.command("email", "show", email["id"])["accounts"], [])

    def test_tiktok_qr_only_for_existing_account_and_no_duplicate_handle(self):
        with patch.object(accounts, "read_secret") as secret, patch.object(self.service, "start_account_signup") as signup:
            email = self.command("email", "add", "studio@outlook.de", "--provider", "outlook")
            options = ("--email", email["id"], "--description", "Animationen", "--qr")
            row = self.command("account", "add", "@studio", "--platform", "tiktok", *options)
            self.assertEqual(row["name"], "studio")
            self.assertEqual(row["login_method"], "qr")
            self.assertEqual(self.service.account_credentials(row["id"])["password"], "")
            with self.assertRaises(ValueError):
                self.command("account", "add", "Studio", "--platform", "tiktok", *options)
            with self.assertRaises(ValueError):
                self.command("account", "add", "Studio", "--platform", "instagram", *options)
            secret.assert_not_called()
            signup.assert_not_called()

    def test_existing_outlook_address_links_to_tiktok_without_microsoft_password(self):
        with patch.object(accounts, "read_secret", return_value="tiktok-password") as read_secret:
            email = self.command("email", "add", "studio@outlook.de", "--provider", "outlook")
            read_secret.assert_not_called()
            account = self.command("account", "add", "Studio", "--platform", "tiktok", "--email",
                                   email["id"], "--description", "Animationen")
        with patch("social.app.channels.integrations.imaplib.IMAP4_SSL") as imap:
            overview = self.command("email", "show", email["id"], "--with-inbox")
        imap.assert_not_called()
        self.assertIn("email connect", overview["inbox_error"])
        self.assertEqual(overview["accounts"][0]["id"], account["id"])
        self.assertNotIn("tiktok-password", json.dumps(overview))
        with patch.object(self.service, "_browser_assistant") as browser:
            self.command("email", "open", email["id"])
            self.assertEqual(browser.return_value.open.call_args.args[1]["address"], "studio@outlook.de")

    def test_outlook_signup_needs_confirmation_before_linking(self):
        with patch.object(self.service, "_browser_assistant") as browser:
            browser.return_value.signup.return_value = {"status": "needs_action"}
            email, = self.command("email", "create", "--name", "studio", "--provider", "outlook")
            browser.return_value.signup.assert_called_once()
        self.assertEqual(email["address"], "studio@outlook.com")
        self.assertEqual(email["status"], "needs_action")
        self.assertNotIn("password", email)
        link = ("account", "add", "Studio", "--platform", "tiktok", "--email", email["id"],
                "--description", "Animationen")
        with patch.object(accounts, "read_secret", return_value="tiktok-password"):
            with self.assertRaisesRegex(ValueError, "bestätigen"):
                self.command(*link)
            self.command("email", "confirm", email["id"])
            self.assertEqual(self.command(*link)["email_id"], email["id"])

    def test_new_registrations_return_transient_browser_results_and_keep_manual_status(self):
        assistant = Mock()
        assistant.signup.return_value = {"managed_window": True, "status": "needs_action",
                                         "message": "Bitte im Browser bestätigen.", "url": "https://tuta.com"}
        with patch.object(self.service, "_browser_assistant", return_value=assistant):
            emails = self.command("email", "create", "--provider", "proton", "tuta")
            self.assertTrue(all(email["browser"]["managed_window"] for email in emails))
            self.assertTrue(all(email["status"] == "needs_action" for email in emails))
            self.assertNotIn("browser", self.command("email", "list")[0])
            email = self.command("email", "confirm", emails[0]["id"], "--address", "studio@proton.me")
            assistant.signup.return_value = {"managed_window": False, "status": "needs_action",
                                             "message": "Anbieterseite manuell öffnen.", "url": "https://www.tiktok.com/signup"}
            account = self.command("account", "create", "Studio", "--platform", "tiktok", "--email",
                                   email["id"], "--description", "Animationen")
            self.assertFalse(account["browser"]["managed_window"])
            self.assertEqual(account["browser"]["url"], assistant.signup.return_value["url"])
            self.assertEqual(account["status"], "needs_action")
            self.assertEqual(self.command("account", "confirm", account["id"])["status"], "active")

    def test_browser_lifetime_tracks_the_last_live_page(self):
        self.assertFalse(self.service.has_open_windows())
        assistant = BrowserAssistant(self.directory)
        self.service._browser = assistant
        assistant._browser = Mock()
        pages = [Mock(), Mock()]
        assistant._contexts["test"] = Mock(pages=pages)
        pages[0].is_closed.return_value = True
        pages[1].is_closed.return_value = False
        self.assertTrue(self.service.has_open_windows())
        pages[1].is_closed.return_value = True
        self.assertFalse(self.service.has_open_windows())

    def test_batch_with_existing_address_leaves_other_providers_untouched(self):
        self.service.add_email("studio@tuta.com", "tuta", "mail-password")
        with patch.object(self.service, "_browser_assistant") as assistant, self.assertRaisesRegex(ValueError, "bereits"):
            self.command("email", "create", "--name", "studio", "--provider", "proton", "tuta")
        assistant.assert_not_called()
        self.assertEqual([r["address"] for r in self.command("email", "list")], ["studio@tuta.com"])
