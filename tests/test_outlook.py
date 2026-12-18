"""Outlook sign-in and mailbox data use a temporary vault and simulated Microsoft endpoints."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from social.app.channels.integrations import IntegrationError
from social.app.core.service import AppService


CLIENT_ID = "cd6dd1b4-9da2-42d7-a465-1ee654849d86"


class OutlookTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.service = AppService(Path(directory.name))
        self.addCleanup(self.service.close)
        self.service.setup("temporary master password")
        self.mail_id = self.service.add_email("studio@outlook.com", "outlook")["id"]
        self.application = self.enterContext(patch("social.app.channels.outlook.msal.PublicClientApplication"))
        self.graph = self.enterContext(patch("social.app.channels.outlook.httpx.get"))
        self.graph.return_value = httpx.Response(200, json={"mail": "studio@outlook.com"})
        self.app = self.application.return_value
        self.app.acquire_token_interactive.side_effect = self.sign_in
        self.app.get_accounts.return_value = [{"username": "studio@outlook.com"}]
        self.app.acquire_token_silent.return_value = {"access_token": "temporary-access"}

    def sign_in(self, scopes, login_hint, timeout):
        self.assertEqual(set(scopes), {"User.Read", "Mail.Read"})
        self.assertEqual(login_hint, "studio@outlook.com")
        cache = self.application.call_args.kwargs["token_cache"]
        cache.deserialize(json.dumps({"test": "temporary-refresh"}))
        return {"access_token": "temporary-access"}

    def test_inbox_reuses_private_cache_after_restart_and_converts_messages(self):
        self.graph.return_value = httpx.Response(200, json={"proxyAddresses": ["smtp:Studio@outlook.com"]})
        connected = self.service.connect_outlook(self.mail_id, CLIENT_ID)
        self.assertTrue(connected["outlook_connected"])
        self.assertNotIn("outlook_auth", connected)
        self.assertNotIn(b"temporary-refresh", self.service.vault.path.read_bytes())
        self.service.close()
        self.service.unlock("temporary master password")
        self.graph.return_value = httpx.Response(200, json={"value": [{
            "id": "123", "subject": "Test", "receivedDateTime": "2026-01-01T10:00:00Z",
            "from": {"emailAddress": {"address": "test@example.org"}},
            "body": {"contentType": "html", "content": "<p>Ein &amp; zwei</p><script>hidden</script>"},
        }]})
        message, = self.service.fetch_inbox(self.mail_id)
        self.assertEqual(message["sender"], "test@example.org")
        self.assertEqual(message["body"].strip(), "Ein & zwei")
        self.app.acquire_token_interactive.assert_called_once()
        cache = self.application.call_args.kwargs["token_cache"]
        self.assertIn("temporary-refresh", cache.serialize())
        request = self.graph.call_args
        self.assertEqual(request.args[0], "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages")
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer temporary-access")
        self.assertFalse(request.kwargs["follow_redirects"])
        self.assertNotIn("outlook_auth", self.service.list_emails()[0])
        export = self.service.delete_email(self.mail_id, str(self.service.data_dir))
        self.assertNotIn("temporary-refresh", Path(export).read_text(encoding="utf-8"))

    def test_wrong_microsoft_account_and_failed_login_leave_existing_connection_intact(self):
        self.service.connect_outlook(self.mail_id, CLIENT_ID)
        saved = self.service.vault.get("email", self.mail_id)
        self.graph.return_value = httpx.Response(200, json={"mail": "other@outlook.com"})
        with self.assertRaisesRegex(IntegrationError, "Postfachadresse"):
            self.service.connect_outlook(self.mail_id, CLIENT_ID)
        self.app.acquire_token_interactive.side_effect = RuntimeError("sensitive auth response")
        with self.assertRaises(IntegrationError) as error:
            self.service.connect_outlook(self.mail_id, CLIENT_ID)
        self.assertNotIn("sensitive", str(error.exception))
        self.assertEqual(saved, self.service.vault.get("email", self.mail_id))

    def test_disconnect_or_address_change_removes_the_connection(self):
        self.service.connect_outlook(self.mail_id, CLIENT_ID)
        self.assertFalse(self.service.disconnect_outlook(self.mail_id)["outlook_connected"])
        self.service.connect_outlook(self.mail_id, CLIENT_ID)
        self.service.update_email(self.mail_id, address="new@outlook.de")
        with self.assertRaisesRegex(IntegrationError, "email connect"):
            self.service.fetch_inbox(self.mail_id)
        self.app.acquire_token_silent.assert_not_called()
        self.assertNotIn("outlook_auth", self.service.vault.get("email", self.mail_id))

    def test_refresh_is_saved_even_when_graph_denies_access(self):
        def renew(scopes, account):
            cache = self.application.call_args.kwargs["token_cache"]
            cache.deserialize(json.dumps({"test": "rotated-refresh"}))
            cache.has_state_changed = True
            return {"access_token": "new-access"}

        self.service.connect_outlook(self.mail_id, CLIENT_ID)
        self.app.acquire_token_silent.side_effect = renew
        self.graph.return_value = httpx.Response(403, text="new-access")
        with self.assertRaisesRegex(IntegrationError, "email connect") as error:
            self.service.fetch_inbox(self.mail_id)
        self.assertNotIn("new-access", str(error.exception))
        saved = self.service.vault.get("email", self.mail_id)["outlook_auth"]
        self.assertIn("rotated-refresh", saved["cache"])
