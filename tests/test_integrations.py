"""Integration contracts without network requests, live accounts, or a browser."""
import json
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

import httpx

from social.app.channels.browser import BrowserAssistant, _trusted
from social.app.channels.integrations import IntegrationError, SocialAPI, fetch_inbox


class SocialAPITests(unittest.TestCase):
    def api(self, platform, handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        return SocialAPI(platform, "test-secret-token", "12345", client=client)

    def test_instagram_sync_returns_real_counts_without_inventing_metrics(self):
        def handler(request):
            self.assertEqual(request.headers["authorization"], "Bearer test-secret-token")
            self.assertNotIn("access_token", request.url.params)
            if request.url.path.endswith("/media"):
                return httpx.Response(200, json={"data": [{"id": "post1", "caption": "Hallo", "permalink": "https://instagram.com/p/x", "timestamp": "2026-10-20", "like_count": 4}]})
            return httpx.Response(200, json={"id": "12345", "username": "test", "followers_count": 12})
        result = self.api("instagram", handler).sync()
        self.assertEqual(result["stats"], {"followers_count": 12})
        self.assertEqual(result["posts"][0]["stats"], {"like_count": 4})
        self.assertEqual(result["posts"][0]["remote_id"], "post1")

    def test_facebook_nested_engagement_counts(self):
        def handler(request):
            return httpx.Response(200, json={"data": [{"id": "1_2", "reactions": {"summary": {"total_count": 7}}, "shares": {"count": 2}}]} if request.url.path.endswith("/posts") else {"id": "12345", "fan_count": 80})
        result = self.api("facebook", handler).sync()
        self.assertEqual(result["posts"][0]["stats"], {"reactions": 7, "shares": 2})

    def test_tiktok_sync_uses_display_api_and_decodes_time(self):
        def handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"data": {"user": {"open_id": "12345", "follower_count": 9}}, "error": {"code": "ok"}})
            self.assertEqual(request.url.path, "/v2/video/list/")
            self.assertEqual(json.loads(request.content), {"max_count": 20})
            return httpx.Response(200, json={"data": {"videos": [{"id": "vid", "title": "Clip", "create_time": 0, "view_count": 17}]}, "error": {"code": "ok"}})
        result = self.api("tiktok", handler).sync()
        self.assertEqual(result["posts"][0]["created_at"], "1970-01-01T00:00:00+00:00")
        self.assertEqual(result["posts"][0]["stats"], {"view_count": 17})

    def test_provider_errors_redact_token(self):
        api = self.api("facebook", lambda request: httpx.Response(401, json={"error": {"code": 190, "message": "Invalid test-secret-token access_token=another-secret"}}))
        with self.assertRaises(IntegrationError) as error:
            api.sync()
        self.assertNotIn("test-secret-token", str(error.exception))
        self.assertNotIn("another-secret", str(error.exception))
        self.assertIn("401", str(error.exception))

    def test_redirects_do_not_forward_credentials(self):
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(302, headers={"location": "https://other.example/"})
        with self.assertRaises(IntegrationError):
            self.api("facebook", handler).sync()
        self.assertEqual(len(requests), 1)

    def test_facebook_photo_posts_multipart_to_page(self):
        def handler(request):
            self.assertEqual(request.url.path, "/v24.0/12345/photos")
            self.assertIn(b"caption", request.content)
            self.assertIn(b"my caption", request.content)
            self.assertIn(b"jpeg-bytes", request.content)
            return httpx.Response(200, json={"id": "photo", "post_id": "12345_9"})
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "image.jpg"
            path.write_bytes(b"jpeg-bytes")
            result = self.api("facebook", handler).publish(path, "my caption")
        self.assertEqual(result["status"], "published")
        self.assertEqual(result["remote_id"], "12345_9")

    def test_instagram_container_then_publish(self):
        seen = []
        def handler(request):
            seen.append((request.method, request.url.path))
            if request.url.path.endswith("/media"):
                self.assertIn(b"image_url=https%3A%2F%2Fcdn.example%2Fa.jpg", request.content)
                return httpx.Response(200, json={"id": "container"})
            if request.url.path.endswith("/container"):
                return httpx.Response(200, json={"status_code": "FINISHED"})
            if request.url.path.endswith("/media_publish"):
                self.assertEqual(request.content, b"creation_id=container")
                return httpx.Response(200, json={"id": "published"})
            return httpx.Response(200, json={"permalink": "https://instagram.com/p/x"})
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "a.jpg"
            path.write_bytes(b"image")
            result = self.api("instagram", handler).publish(path, "Hi", "https://cdn.example/a.jpg")
        self.assertEqual(result["status"], "published")
        self.assertEqual(seen, [("POST", "/v24.0/12345/media"), ("GET", "/v24.0/container"), ("POST", "/v24.0/12345/media_publish"), ("GET", "/v24.0/published")])

    def test_instagram_missing_public_url_does_not_make_request(self):
        def handler(request):
            self.fail("No media may be uploaded without a public URL")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "a.jpg"
            path.write_bytes(b"image")
            api = self.api("instagram", handler)
            for url in ("", "https://127.0.0.1/a.jpg", "http://cdn.example/a.jpg"):
                self.assertEqual(api.publish(path, "", url)["status"], "needs_action")

    def test_instagram_pending_container_can_be_resumed_without_reupload(self):
        seen = []
        states = iter(("IN_PROGRESS", "FINISHED"))
        def handler(request):
            seen.append((request.method, request.url.path))
            if request.url.path.endswith("/existing-container"):
                return httpx.Response(200, json={"status_code": next(states)})
            if request.url.path.endswith("/media_publish"):
                self.assertEqual(request.content, b"creation_id=existing-container")
                return httpx.Response(200, json={"id": "post1"})
            return httpx.Response(200, json={"permalink": "https://instagram.com/p/x"})
        api = self.api("instagram", handler)
        self.assertEqual(api.resume_publish("existing-container")["status"], "processing")
        published = api.resume_publish("existing-container")
        self.assertEqual(published["status"], "published")
        self.assertEqual(published["remote_id"], "post1")
        self.assertNotIn(("POST", "/v24.0/12345/media"), seen)

    def test_instagram_already_published_container_is_not_published_twice(self):
        def handler(request):
            self.assertEqual(request.method, "GET")
            return httpx.Response(200, json={"status_code": "PUBLISHED"})
        result = self.api("instagram", handler).resume_publish("container")
        self.assertEqual(result["status"], "needs_action")
        self.assertIn("bereits", result["message"])

    def test_tiktok_upload_merges_trailing_bytes_and_requires_user_completion(self):
        size = 10 * 1024 * 1024 + 17
        def handler(request):
            if request.method == "POST":
                info = json.loads(request.content)["source_info"]
                self.assertEqual(info["total_chunk_count"], 1)
                self.assertEqual(info["video_size"], size)
                return httpx.Response(200, json={"data": {"publish_id": "draft1", "upload_url": "https://open-upload.tiktokapis.com/video/?upload_token=upload-secret"}, "error": {"code": "ok"}})
            self.assertNotIn("authorization", request.headers)
            self.assertEqual(request.headers["content-range"], f"bytes 0-{size - 1}/{size}")
            self.assertEqual(len(request.content), size)
            return httpx.Response(201)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "a.mp4"
            with path.open("wb") as file:
                file.truncate(size)
            result = self.api("tiktok", handler).publish(path, "caption")
        self.assertEqual(result["status"], "needs_action")
        self.assertEqual(result["remote_id"], "draft1")

    def test_tiktok_rejects_foreign_upload_host(self):
        api = self.api("tiktok", lambda request: httpx.Response(200, json={"data": {"publish_id": "x", "upload_url": "https://tiktokapis.com.evil.example/file"}, "error": {"code": "ok"}}))
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "a.mp4"
            path.write_bytes(b"video")
            with self.assertRaisesRegex(IntegrationError, "vertrauenswürdige"):
                api.publish(path, "")


class InboxTests(unittest.TestCase):
    def test_mailbox_fetch_is_read_only_and_decodes_headers(self):
        raw = (b"From: Person <person@example.org>\r\nSubject: =?utf-8?q?Gr=C3=BC=C3=9Fe?=\r\n"
               b"MIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: base64\r\n\r\nSGFsbG8=\r\n")
        class FakeIMAP:
            def __init__(self, host, port, **kwargs):
                self.host, self.port, self.logged_out = host, port, False
                self.selected = None
            def login(self, username, password):
                self.login_values = username, password
            def select(self, folder, readonly):
                self.selected = folder, readonly
                return "OK", [b"2"]
            def uid(self, command, *args):
                if command == "search":
                    return "OK", [b"11 12"]
                self.fetch_args = args
                return "OK", [(b"header", raw), b")"]
            def logout(self):
                self.logged_out = True
        connection = FakeIMAP("imap.mailbox.org", 993)
        with patch("social.app.channels.integrations.imaplib.IMAP4_SSL", return_value=connection) as connect:
            messages = fetch_inbox({"provider": "mailbox", "address": "a@mailbox.org", "imap_password": "app-password"}, "normal-password", limit=1)
        self.assertEqual(connect.call_args.args, ("imap.mailbox.org", 993))
        self.assertEqual(connection.login_values, ("a@mailbox.org", "app-password"))
        self.assertEqual(connection.selected, ("INBOX", True))
        self.assertEqual(connection.fetch_args, (b"12", "(BODY.PEEK[])"))
        self.assertTrue(connection.logged_out)
        self.assertEqual(messages[0]["subject"], "Grüße")
        self.assertEqual(messages[0]["body"], "Hallo")

    def test_unsupported_providers_explain_real_requirements(self):
        with self.assertRaisesRegex(IntegrationError, "kein IMAP"):
            fetch_inbox({"provider": "tuta"}, "secret")
        with self.assertRaisesRegex(IntegrationError, "Bridge"):
            fetch_inbox({"provider": "proton"}, "secret")

    def test_imap_errors_redact_secret_and_logout(self):
        connection = types.SimpleNamespace(login=lambda *args: (_ for _ in ()).throw(RuntimeError("bad secret-value")), logout=lambda: None)
        with patch("social.app.channels.integrations.imaplib.IMAP4_SSL", return_value=connection):
            with self.assertRaises(IntegrationError) as error:
                fetch_inbox({"provider": "mailbox", "address": "a@mailbox.org"}, "secret-value")
        self.assertNotIn("secret-value", str(error.exception))


class BrowserTests(unittest.TestCase):
    def test_browser_fallback_opens_only_provider_url(self):
        fake_module = types.ModuleType("playwright.sync_api")
        fake_module.sync_playwright = lambda: (_ for _ in ()).throw(RuntimeError("unavailable"))
        with tempfile.TemporaryDirectory() as temporary, patch.dict("sys.modules", {"playwright.sync_api": fake_module}), patch("social.app.channels.browser.webbrowser.open", return_value=True) as open_browser:
            assistant = BrowserAssistant(Path(temporary))
            self.addCleanup(assistant.close)
            result = assistant.signup("email", {"provider": "proton", "name": "sample"}, "secret-password")
        self.assertEqual(result["status"], "needs_action")
        self.assertIn("Standardbrowser", result["message"])
        self.assertNotIn("secret-password", str(open_browser.call_args))
        self.assertIn("account.proton.me", open_browser.call_args.args[0])

    def test_browser_operations_keep_same_worker_thread(self):
        assistant = BrowserAssistant(Path("/tmp"))
        self.addCleanup(assistant.close)
        ids = []
        def show(*args):
            ids.append(threading.get_ident())
            return {"status": "needs_action"}
        assistant._show = show
        assistant.signup("email", {"provider": "proton", "name": "sample"}, "secret")
        assistant.open("email", {"provider": "proton", "name": "sample"})
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], threading.get_ident())

    def test_browser_never_prefills_foreign_origins(self):
        self.assertTrue(_trusted("https://account.proton.me/signup", "proton"))
        self.assertFalse(_trusted("https://proton.me.attacker.example/signup", "proton"))
        self.assertFalse(_trusted("http://account.proton.me/signup", "proton"))

    def test_outlook_only_fills_exact_microsoft_identity_hosts(self):
        for host in ("login.live.com", "signup.live.com", "login.microsoftonline.com"):
            self.assertTrue(_trusted(f"https://{host}/", "outlook"))
        for url in ("http://login.live.com/", "https://login.live.com.example.org/",
                    "https://other.login.live.com/", "https://outlook.live.com/mail/"):
            self.assertFalse(_trusted(url, "outlook"))

    def test_outlook_uses_local_part_on_signup_and_full_address_on_passwordless_login(self):
        assistant = BrowserAssistant(Path("/tmp"))
        self.addCleanup(assistant.close)
        page = Mock()
        page.is_closed.return_value = False
        assistant._browser = Mock()
        assistant._browser.new_context.return_value.pages = [page]
        record = {"provider": "outlook", "id": "test", "address": "studio@outlook.com"}
        signup = Mock(url="https://signup.live.com/")
        signup.locator.return_value.count.return_value = 1
        signup_field = signup.locator.return_value.nth.return_value
        page.frames = [signup]
        result = assistant.signup("email", record, "example-password")
        self.assertEqual(result["status"], "needs_action")
        self.assertEqual(page.goto.call_args.args[0], "https://outlook.live.com/mail/?prompt=create_account")
        self.assertEqual([call.args[0] for call in signup_field.fill.call_args_list], ["studio", "example-password"])
        login = Mock(url="https://login.live.com/")
        login.locator.return_value.count.return_value = 1
        login_field = login.locator.return_value.nth.return_value
        page.frames = [login]
        result = assistant.open("email", record)
        self.assertEqual(result["status"], "opened")
        self.assertEqual(page.goto.call_args.args[0], "https://outlook.live.com/mail/")
        self.assertEqual([call.args[0] for call in login_field.fill.call_args_list], ["studio@outlook.com"])

    def test_browser_waits_for_spa_form_and_uses_linked_email_for_login(self):
        case = self
        filled = []
        class Field:
            def __init__(self, selector):
                self.selector = selector
            def is_visible(self):
                return True
            def is_editable(self):
                return True
            def fill(self, value, **kwargs):
                filled.append((self.selector, value))
        class Locator:
            def __init__(self, page, selector):
                self.page, self.selector = page, selector
            def count(self):
                return 1 if self.page.waits else 0
            def nth(self, index):
                return Field(self.selector)
        class Frame:
            def __init__(self, page, url):
                self.page, self.url = page, url
            def locator(self, selector):
                case.assertEqual(self.url, "https://www.facebook.com/")
                return Locator(self.page, selector)
        class Page:
            waits = 0
            def __init__(self):
                self.frames = [Frame(self, "https://captcha.other.example/"), Frame(self, "https://www.facebook.com/")]
            def is_closed(self):
                return False
            def goto(self, *args, **kwargs):
                pass
            def bring_to_front(self):
                pass
            def wait_for_timeout(self, milliseconds):
                case.assertNotEqual(threading.get_ident(), main_thread)
                self.waits += 1
        main_thread = threading.get_ident()
        page = Page()
        context = types.SimpleNamespace(pages=[page])
        assistant = BrowserAssistant(Path("/tmp"))
        assistant._browser = types.SimpleNamespace(is_connected=lambda: True, new_context=lambda **kwargs: context, close=lambda: None)
        self.addCleanup(assistant.close)
        result = assistant.open("social", {"id": "account1", "name": "channel", "platform": "facebook", "email_address": "linked@mailbox.org"}, "secret-password")
        self.assertEqual(result["status"], "opened")
        self.assertEqual(page.waits, 1)
        self.assertIn(('input[name="reg_email__"], input[name="email"]', "linked@mailbox.org"), filled)
        self.assertIn(('input[name="reg_passwd__"], input[name="pass"]', "secret-password"), filled)


if __name__ == "__main__":
    unittest.main()
