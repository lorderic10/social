"""Service-level TikTok contracts in a temporary vault, with no network or browser."""
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import httpx
from PIL import Image

from social.app.channels.integrations import IntegrationError, SocialAPI
from social.app.core import quotas, team
from social.app.core.service import AppService


class TeamUploadTests(unittest.TestCase):
    photo_url = "https://cdn.example/a.jpg"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = AppService(self.root / "private")
        self.addCleanup(self.app.close)
        self.app.setup("test-only master password")
        self.enterContext(patch.object(quotas, "_day", return_value="2026-06-01"))
        self.enterContext(patch.object(team, "roster", return_value={
            "Richard": {"language": "de", "handles": ["studio"]},
            "Jorge": {"language": "es", "handles": ["studio2"]},
            "Catherine": {"language": "en", "handles": ["studio3"]},
        }))
        self.mail = self.app.add_email("main@example.org", "mailbox", "test-email-password")
        self.account = self.add_account("studio")
        self.requests = []
        self.state = "PROCESSING_DOWNLOAD"
        client = self.enterContext(httpx.Client(transport=httpx.MockTransport(self.respond)))
        self.enterContext(patch("social.app.channels.integrations.SocialAPI", partial(SocialAPI, client=client)))

    def add_account(self, handle):
        return self.app.vault.put("account", {
            "name": handle, "platform": "tiktok", "email_id": self.mail["id"], "status": "active",
            "password": "", "login_method": "qr", "remote_id": "123", "access_token": "fixture-token",
        })["id"]

    def respond(self, request):
        self.requests.append(request)
        if request.method == "PUT":
            return httpx.Response(201)
        if request.url.path.endswith("/status/fetch/"):
            data = {"status": self.state}
        else:
            data = {"publish_id": f"draft-{len(self.requests)}"}
            if request.url.path.endswith("/inbox/video/init/"):
                data["upload_url"] = "https://open-upload.tiktokapis.com/video/"
        return httpx.Response(200, json={"data": data, "error": {"code": "ok"}})

    def photo(self, index=1, account=""):
        source = self.root / "photo.jpg"
        Image.new("RGB", (32, 48), (index * 24, 0, 0)).save(source)
        return self.app.import_content(str(source), account or self.account)["id"]

    def video(self, index):
        path = self.root / "clip.mp4"
        path.write_bytes(f"offline video {index}".encode())
        return self.app.import_content(str(path), self.account)["id"]

    def usage(self, avatar="Richard"):
        return quotas.summary(self.app.data_dir / "team", avatar)

    def test_missing_url_or_token_and_invalid_metadata_do_not_reserve_or_send(self):
        content = self.photo()
        self.app.update_account(self.account, access_token="")
        saved = self.app.publish_content(content, self.account)
        self.assertEqual(saved["published"][self.account]["status"], "needs_action")
        self.assertEqual(saved["published"][self.account]["remote_id"], "")
        with self.assertRaises(ValueError):
            self.app.poll_publication(content, self.account)
        with self.assertRaises(ValueError):
            self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.app.update_account(self.account, access_token="fixture-token")
        with self.assertRaises(IntegrationError):
            self.app.publish_content(content, self.account, public_url="https://localhost/a.jpg")
        with self.assertRaises(ValueError):
            self.app.publish_content(content, self.account, public_url=self.photo_url, story="trip")
        self.assertEqual(self.requests, [])
        self.assertEqual(self.usage(), {"images": 0, "stories": 0})
        self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.assertEqual(self.usage()["images"], 1)

    def test_poll_reuses_one_submission_until_the_user_publishes_in_tiktok(self):
        content = self.photo()
        saved = self.app.publish_content(content, self.account, "Bildtext", self.photo_url)
        self.assertEqual(saved["status"], "needs_action")
        initial = saved["published"][self.account]
        self.assertEqual(initial["status"], "processing")
        self.assertNotIn(self.photo_url, str(saved))
        self.assertNotIn("fixture-token", str(saved))
        self.assertEqual(json.loads(self.requests[0].content)["post_info"]["description"], "Bildtext")
        for self.state, expected in (("PROCESSING_DOWNLOAD", "processing"), ("SEND_TO_USER_INBOX", "needs_action"),
                                     ("PUBLISH_COMPLETE", "published")):
            saved = self.app.poll_publication(content, self.account)
            entry = saved["published"][self.account]
            self.assertEqual(entry["status"], expected)
            self.assertEqual(entry["created_at"], initial["created_at"])
            self.assertEqual(saved["status"], "published" if expected == "published" else "needs_action")
            with self.assertRaisesRegex(ValueError, "bereits"):
                self.app.publish_content(content, self.account, public_url=self.photo_url)
        with self.assertRaises(ValueError):
            self.app.poll_publication(content, self.account)
        self.assertEqual(len(self.requests), 4)
        for request in self.requests[1:]:
            self.assertEqual(request.url.path, "/v2/post/publish/status/fetch/")
            self.assertEqual(json.loads(request.content), {"publish_id": initial["remote_id"]})
        self.assertEqual(self.usage()["images"], 1)

    def test_failed_pull_is_recorded_and_cannot_reinitialize_the_draft(self):
        content = self.photo()
        self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.state = "FAILED"
        saved = self.app.poll_publication(content, self.account)
        self.assertEqual(saved["published"][self.account]["status"], "failed")
        self.assertNotEqual(saved["status"], "published")
        with self.assertRaises(ValueError):
            self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.assertEqual(len(self.requests), 2)

    def test_temporary_poll_error_keeps_upload_id_for_later_status_check(self):
        content = self.photo()
        saved = self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.state = "UNKNOWN"
        with self.assertRaises(IntegrationError):
            self.app.poll_publication(content, self.account)
        self.assertEqual(self.app.get_content(content)["published"], saved["published"])
        self.state = "SEND_TO_USER_INBOX"
        updated = self.app.poll_publication(content, self.account)
        self.assertEqual(updated["published"][self.account]["status"], "needs_action")
        self.assertEqual(self.requests[1].content, self.requests[2].content)
        self.assertEqual(self.usage()["images"], 1)

    def test_fallback_and_processing_keep_other_accounts_publication_status(self):
        source = self.root / "shared.jpg"
        Image.new("RGB", (32, 48)).save(source)
        content = self.app.import_content(str(source))["id"]
        self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.state = "PUBLISH_COMPLETE"
        first = self.app.poll_publication(content, self.account)
        other = self.add_account("studio2")
        for url, expected in (("", "needs_action"), (self.photo_url, "processing")):
            saved = self.app.publish_content(content, other, public_url=url)
            self.assertEqual(saved["status"], "published")
            self.assertEqual(saved["published"][other]["status"], expected)
            self.assertEqual(saved["published"][self.account], first["published"][self.account])

    def test_account_binding_and_per_avatar_daily_limit_apply_before_requests(self):
        other = self.add_account("studio2")
        with self.assertRaisesRegex(ValueError, "anderen Konto"):
            self.app.publish_content(self.photo(), other, public_url=self.photo_url)
        for index in range(5):
            self.app.publish_content(self.photo(index), self.account, public_url=self.photo_url)
        with self.assertRaisesRegex(ValueError, "Tageslimit"):
            self.app.publish_content(self.photo(6), self.account, public_url=self.photo_url)
        self.assertEqual(len(self.requests), 5)
        self.app.publish_content(self.photo(6, other), other, public_url=self.photo_url)
        self.assertEqual(self.usage()["images"], 5)
        self.assertEqual(self.usage("Jorge")["images"], 1)

    def test_empty_video_fails_before_reserving_a_story(self):
        path = self.root / "empty.mp4"
        path.touch()
        content = self.app.import_content(str(path), self.account)["id"]
        with patch.object(quotas, "reserve", wraps=quotas.reserve) as reserve:
            with self.assertRaisesRegex(ValueError, "leer"):
                self.app.publish_content(content, self.account, story="trip", part=1)
            reserve.assert_not_called()
        self.assertEqual(self.requests, [])
        self.assertEqual(self.usage()["stories"], 0)
        self.assertEqual(self.app.get_content(content)["published"], {})
        self.app.publish_content(self.video(1), self.account, story="trip", part=1)
        self.assertEqual(self.usage()["stories"], 1)

    def test_story_parts_require_order_and_share_one_slot(self):
        first, second = self.video(1), self.video(2)
        with self.assertRaises(ValueError):
            self.app.publish_content(first, self.account)
        with self.assertRaisesRegex(ValueError, "Teil 1"):
            self.app.publish_content(second, self.account, story="trip", part=2)
        self.assertEqual(self.requests, [])
        for part, content in enumerate((first, second), 1):
            saved = self.app.publish_content(content, self.account, story="trip", part=part)
            entry = saved["published"][self.account]
            self.assertEqual((entry["story"], entry["part"], entry["status"]), ("trip", part, "needs_action"))
        self.assertEqual(self.usage(), {"stories": 1, "images": 0})
        self.assertEqual([request.method for request in self.requests], ["POST", "PUT", "POST", "PUT"])

    def test_uncertain_upload_blocks_same_file_without_exposing_provider_secrets(self):
        content = self.photo()
        with patch.object(SocialAPI, "publish", side_effect=IntegrationError("provider-secret")) as submit:
            with self.assertRaisesRegex(ValueError, "Reservierung") as error:
                self.app.publish_content(content, self.account, public_url=self.photo_url)
            self.assertNotIn("provider-secret", str(error.exception))
            with self.assertRaisesRegex(ValueError, "Datei"):
                self.app.publish_content(self.photo(), self.account, public_url=self.photo_url)
            submit.assert_called_once()
        self.assertEqual(self.usage()["images"], 1)

    def test_response_without_receipt_releases_reservation(self):
        content = self.photo()
        with patch.object(SocialAPI, "publish", return_value={"status": "needs_action", "remote_id": ""}):
            self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.assertEqual(self.usage()["images"], 0)
        self.app.publish_content(content, self.account, public_url=self.photo_url)
        self.assertEqual(self.usage()["images"], 1)

    def test_team_account_requires_manual_registration_and_local_linking(self):
        with patch.object(self.app, "_browser_assistant") as browser:
            with self.assertRaisesRegex(ValueError, "manuell.*account add"):
                self.app.create_account("studio2", "tiktok", self.mail["id"], "Test")
            browser.assert_not_called()
        self.assertEqual([row["id"] for row in self.app.list_accounts()], [self.account])

    def test_qr_account_opens_login_without_signup_or_form_filling(self):
        browser = self.app._browser_assistant()
        browser._browser = Mock()
        page = Mock()
        page.is_closed.return_value = False
        browser._browser.new_context.return_value.pages = [page]
        with self.assertRaises(ValueError):
            self.app.start_account_signup(self.account)
        with patch("webbrowser.open") as fallback:
            opened = self.app.open_account(self.account)
        fallback.assert_not_called()
        self.assertEqual(opened["status"], "needs_action")
        self.assertEqual(page.goto.call_args.args[0], "https://www.tiktok.com/login/qrcode")
        page.locator.assert_not_called()
