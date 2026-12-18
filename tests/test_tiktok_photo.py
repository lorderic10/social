"""TikTok draft contracts using only local images and a mock HTTP transport."""
import json
from pathlib import Path
import tempfile
import unittest

import httpx
from PIL import Image

from social.app.channels.integrations import IntegrationError, SocialAPI


class TikTokPhotoTests(unittest.TestCase):
    photo_url = "https://cdn.example/photos/a.jpg"
    publish_id = "p_inbox_url~v2.123456789"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.photo = Path(temporary.name) / "a.jpg"
        Image.new("RGB", (32, 48)).save(self.photo)
        self.requests = []
        self.response = httpx.Response(200, json={"data": {"publish_id": self.publish_id}, "error": {"code": "ok"}})
        client = httpx.Client(transport=httpx.MockTransport(self.handle), follow_redirects=True)
        self.addCleanup(client.close)
        self.api = SocialAPI("tiktok", "test-secret-token", "123", client=client)

    def handle(self, request):
        self.requests.append(request)
        return self.response

    def test_jpeg_and_webp_send_only_the_url_and_caption_for_a_draft(self):
        for suffix, size in ((".jpeg", (1080, 1920)), (".webp", (1920, 1080))):
            with self.subTest(suffix=suffix):
                path = self.photo.with_suffix(suffix)
                Image.new("RGB", size).save(path)
                url = "https://cdn.example/photos/" + path.name
                self.requests.clear()
                result = self.api.publish(path, "Grüße 🐦 #natur", url)
                self.assertEqual(len(self.requests), 1)
                request = self.requests[0]
                self.assertEqual(request.method, "POST")
                self.assertEqual(str(request.url), "https://open.tiktokapis.com/v2/post/publish/content/init/")
                self.assertEqual(request.headers["authorization"], "Bearer test-secret-token")
                self.assertEqual(request.headers["content-type"], "application/json; charset=UTF-8")
                self.assertEqual(json.loads(request.content), {
                    "media_type": "PHOTO", "post_mode": "MEDIA_UPLOAD",
                    "post_info": {"description": "Grüße 🐦 #natur"},
                    "source_info": {"source": "PULL_FROM_URL", "photo_cover_index": 0, "photo_images": [url]},
                })
                self.assertEqual(result["status"], "processing")
                self.assertEqual(result["remote_id"], self.publish_id)
                self.assertNotIn(url, str(result))
                self.assertNotIn("test-secret-token", str(result))

    def test_missing_url_stays_local_and_has_no_upload_id(self):
        for suffix in (".jpg", ".webp", ".png"):
            path = self.photo.with_suffix(suffix)
            Image.new("RGB", (32, 48)).save(path)
            result = self.api.publish(path, "")
            self.assertEqual(result["status"], "needs_action")
            self.assertEqual(result["remote_id"], "")
        self.assertEqual(self.requests, [])

    def test_invalid_urls_are_rejected_offline_without_echoing_credentials(self):
        for url in ("http://cdn.example/a.jpg", "file:///a.jpg", "https:///a.jpg",
                    "https://viewer:secret@cdn.example/a.jpg", "https://@cdn.example/a.jpg",
                    "https://localhost/a.jpg", "https://foo.local/a.jpg", "https://foo.internal/a.jpg",
                    "https://127.0.0.1/a.jpg", "https://[::1]/a.jpg", "https://[bad/a.jpg",
                    "https://cdn.example:8080/a.jpg", "https://cdn.example:bad/a.jpg",
                    "https://cdn.example/a.jpg#secret", "https://cdn.example/\na.jpg"):
            with self.subTest(url=url), self.assertRaises(IntegrationError) as error:
                self.api.publish(self.photo, "", url)
            self.assertNotIn("secret", str(error.exception))
        self.assertEqual(self.requests, [])

    def test_rejects_bad_image_data_extension_dimensions_and_file_size_before_init(self):
        png = self.photo.with_suffix(".png")
        Image.new("RGB", (32, 48)).save(png)
        with self.assertRaisesRegex(IntegrationError, "JPEG"):
            self.api.publish(png, "", self.photo_url)
        for data in (b"", b"not an image", png.read_bytes(), self.photo.read_bytes()[:-10]):
            self.photo.write_bytes(data)
            with self.assertRaises(IntegrationError):
                self.api.publish(self.photo, "", self.photo_url)
        for size in ((1081, 1081), (1921, 1080)):
            Image.new("RGB", size).save(self.photo)
            with self.assertRaisesRegex(IntegrationError, "1080p"):
                self.api.publish(self.photo, "", self.photo_url)
        with self.photo.open("wb") as file:
            file.truncate(20_000_001)
        with self.assertRaisesRegex(IntegrationError, "20 MB"):
            self.api.publish(self.photo, "", self.photo_url)
        self.assertEqual(self.requests, [])

    def test_caption_limit_counts_utf16_units_without_truncating(self):
        caption = "🐦" * 2000
        with self.assertRaisesRegex(IntegrationError, "4000"):
            self.api.publish(self.photo, caption + "a", self.photo_url)
        self.assertEqual(self.requests, [])
        self.api.publish(self.photo, caption, self.photo_url)
        self.assertEqual(json.loads(self.requests[0].content)["post_info"], {"description": caption})

    def test_rejects_errors_and_malformed_success_without_leaking_provider_text(self):
        for code, message in (("url_ownership_unverified", "verifizieren"), ("scope_not_authorized", "video.upload")):
            self.response = httpx.Response(403, json={"error": {
                "code": code, "message": "test-secret-token https://cdn.example/a.jpg?sig=secret"}})
            with self.assertRaisesRegex(IntegrationError, message) as error:
                self.api.publish(self.photo, "", self.photo_url)
            self.assertNotIn("secret", str(error.exception))
        for data in (None, {}, {"publish_id": 42}, {"publish_id": "x" * 65},
                     {"publish_id": self.photo_url}, {"publish_id": "test-secret-token"}):
            self.response = httpx.Response(200, json={"data": data, "error": {"code": "ok"}})
            with self.assertRaises(IntegrationError):
                self.api.publish(self.photo, "", self.photo_url)

    def test_never_follows_a_redirect_from_tiktok(self):
        self.response = httpx.Response(307, headers={"Location": "https://other.example/"})
        with self.assertRaises(IntegrationError):
            self.api.publish(self.photo, "", self.photo_url)
        self.assertEqual(len(self.requests), 1)

    def test_poll_reuses_upload_id_without_posting_or_reinitializing(self):
        for state, expected in (("PROCESSING_DOWNLOAD", "processing"), ("PROCESSING_UPLOAD", "processing"),
                                ("SEND_TO_USER_INBOX", "needs_action"), ("PUBLISH_COMPLETE", "published"),
                                ("FAILED", "failed")):
            with self.subTest(state=state):
                self.response = httpx.Response(200, json={"data": {"status": state}, "error": {"code": "ok"}})
                result = self.api.resume_publish(self.publish_id)
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["remote_id"], self.publish_id)
                request = self.requests[-1]
                self.assertEqual(request.method, "POST")
                self.assertEqual(str(request.url), "https://open.tiktokapis.com/v2/post/publish/status/fetch/")
                self.assertEqual(json.loads(request.content), {"publish_id": self.publish_id})
        self.assertEqual(len(self.requests), 5)

    def test_unknown_status_and_invalid_upload_ids_are_not_successes(self):
        with self.assertRaises(IntegrationError):
            self.api.resume_publish("https://other.example/")
        self.assertEqual(self.requests, [])
        self.response = httpx.Response(200, json={"data": {"status": "UNKNOWN"}, "error": {"code": "ok"}})
        with self.assertRaises(IntegrationError):
            self.api.resume_publish(self.publish_id)

    def test_download_failure_has_guidance_without_exposing_returned_urls(self):
        self.response = httpx.Response(200, json={
            "data": {"status": "FAILED", "fail_reason": "photo_pull_failed", "photo_url": self.photo_url},
            "error": {"code": "ok"},
        })
        result = self.api.resume_publish(self.publish_id)
        self.assertEqual(result["status"], "failed")
        self.assertIn("Weiterleitung", result["message"])
        self.assertNotIn(self.photo_url, str(result))
