"""Vidu wire format and failure cases. All provider and CDN requests are local mocks."""
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from social.app.ai import vidu
from social.app.ai.client import AIClient, AIError
from social.app.ai.providers import VIDU_Q3_TURBO

KEY = "test-vidu-secret"


class ViduTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.requests = []
        self.responses = []
        http = self.enterContext(httpx.Client(transport=httpx.MockTransport(self.respond)))
        self.client = AIClient("vidu", KEY, VIDU_Q3_TURBO, http)
        self.enterContext(patch("social.app.ai.client.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("8.8.8.8", 443)),
        ]))

    def respond(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, httpx.Response):
            return response
        return httpx.Response(200, json=response)

    def test_text_to_video_default_body_and_reported_credits(self):
        self.responses.append({"task_id": 123, "state": "created", "credits": 23, "prompt": KEY})
        job = self.client.start_video("Meer " + KEY, VIDU_Q3_TURBO)
        self.assertEqual(job["remote_id"], "123")
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["video_options"]["estimated_credits"], 24)
        self.assertEqual(job["credits"], 23)
        self.assertNotIn(KEY, str(job))
        request, = self.requests
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), "https://api.vidu.com/ent/v2/text2video")
        self.assertEqual(request.headers["authorization"], "Token " + KEY)
        self.assertEqual(json.loads(request.content), {
            "model": "viduq3-turbo", "prompt": "Meer [API-Key entfernt]", "aspect_ratio": "9:16",
            "off_peak": True, "audio": True, "resolution": "540p", "duration": 6,
        })

    def test_reference_binary_format_and_larger_than_chat_limit(self):
        image = self.root / "source.webp"
        Image.new("RGB", (192, 256), "olive").save(image)
        self.responses.append({"task_id": "job_2", "state": "created"})
        self.client.MAX_REQUEST_BYTES = 100
        job = self.client.start_video("Ufer", VIDU_Q3_TURBO, reference_images=(image,),
                                      resolution="720p", duration=3, aspect_ratio="16:9")
        self.assertEqual(job["video_options"]["aspect_ratio"], "16:9")
        self.assertEqual(json.loads(self.requests[0].content)["aspect_ratio"], "16:9")
        self.assertEqual(job["video_options"]["estimated_credits"], 15)
        self.assertNotIn("data:image", str(job))
        request, = self.requests
        self.assertEqual(request.url.path, "/ent/v2/reference2video")
        expected = "data:image/webp;base64," + base64.b64encode(image.read_bytes()).decode("ascii")
        self.assertEqual(json.loads(request.content)["images"], [expected])

    def test_reject_invalid_requests_before_upload(self):
        missing = self.root / "missing.jpg"
        invalid = self.root / "broken.png"
        invalid.write_bytes(b"not an image")
        small, wide = self.root / "too-small.png", self.root / "too-wide.png"
        Image.new("RGB", (127, 128)).save(small)
        Image.new("RGB", (512, 128)).save(wide)
        for options in ({"aspect_ratio": "3:7"}, {"duration": 0}, {"duration": 17}, {"duration": True}, {"audio": False},
                        {"resolution": "4k"}, {"off_peak": "yes"}, {"reference_images": (missing,) * 8},
                        {"reference_images": (missing,), "duration": 2}):
            with self.subTest(options=options), self.assertRaises(AIError):
                self.client.start_video("Ufer", VIDU_Q3_TURBO, **options)
        for path in (invalid, missing, small, wide, self.root):
            with self.subTest(path=path), self.assertRaises(AIError):
                self.client.start_video("Meer", VIDU_Q3_TURBO, reference_images=(path,))
        with self.assertRaisesRegex(AIError, "5000"):
            self.client.start_video("a" * 5001, VIDU_Q3_TURBO)
        with self.assertRaises(AIError):
            self.client.start_video("Ufer", "viduq3-pro")
        with self.assertRaises(AIError):
            self.client.chat([], "", [], lambda *_: "")
        with self.assertRaises(AIError):
            self.client.generate_image("Meer", VIDU_Q3_TURBO, self.root)
        self.assertEqual(self.requests, [])

    def test_size_limit_includes_prompt_json_and_all_images(self):
        image = self.root / "image.png"
        Image.new("RGB", (128, 128)).save(image)
        options = {"reference_images": (image, image)}
        payload, _ = vidu.prepare("Möwe", VIDU_Q3_TURBO, **options)
        size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        with patch.object(vidu, "MAX_REQUEST_BYTES", size - 1), self.assertRaisesRegex(AIError, "20 MB"):
            self.client.start_video("Möwe", VIDU_Q3_TURBO, **options)
        self.assertEqual(self.requests, [])

    def test_poll_completed_does_not_send_credentials_to_cdn(self):
        self.client.client.cookies.set("session", "private")
        url = "https://cdn.example.org/file.mp4?signature=temporary"
        self.responses.extend([
            {"id": "42", "state": "queueing"},
            {"id": "42", "state": "processing"},
            {"id": "42", "state": "success", "creations": [{"url": url}], "credits": 12},
            httpx.Response(200, content=b"video data"),
        ])
        for status in ("queued", "in_progress", "completed"):
            result = self.client.poll_video("42", self.root)
            self.assertEqual(result["status"], status)
        self.assertEqual(Path(result["path"]).read_bytes(), b"video data")
        self.assertNotIn("signature", str(result))
        self.assertEqual(result["credits"], 12)
        for request in self.requests[:-1]:
            self.assertEqual(str(request.url), "https://api.vidu.com/ent/v2/tasks/42/creations")
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["authorization"], "Token " + KEY)
        cdn = self.requests[-1]
        self.assertEqual(str(cdn.url), url)
        self.assertNotIn("authorization", cdn.headers)
        self.assertNotIn("cookie", cdn.headers)

    def test_poll_rejects_mismatched_tasks_and_unsafe_or_missing_urls(self):
        for response in (
            {"id": "different", "state": "processing"}, {"state": "unknown"}, {},
            {"state": "success", "creations": []}, {"state": "success", "creations": [None]},
            {"state": "success", "creations": [{"url": "https://127.0.0.1/clip"}]},
            {"state": "success", "creations": [{"url": "http://cdn.example.org/clip"}]},
        ):
            self.responses.append(response)
            with self.subTest(response=response), self.assertRaises(AIError):
                self.client.poll_video("job", self.root)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertTrue(all(r.url.host == "api.vidu.com" for r in self.requests))

    def test_terminal_errors_do_not_echo_arbitrary_fields(self):
        for state, code, expected in (("failed", KEY, "failed"), ("failed", "UserCancelled", "cancelled"),
                                      ("cancelled", "", "cancelled")):
            self.responses.append({"state": state, "err_code": code, "message": KEY, "credits": KEY})
            result = self.client.poll_video("42", self.root)
            self.assertEqual(result["status"], expected)
            self.assertNotIn(KEY, str(result))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_bad_ids_are_rejected(self):
        for remote_id in ("../job", "job/1", None, True, "", "a" * 201):
            with self.subTest(remote_id=remote_id):
                self.responses.append({"task_id": remote_id})
                with self.assertRaises(AIError):
                    self.client.start_video("Ufer", VIDU_Q3_TURBO)
                with self.assertRaises(AIError):
                    self.client.poll_video(remote_id, self.root)
        self.assertTrue(all(r.method == "POST" for r in self.requests))

    def test_no_retry_on_provider_error_or_ambiguous_timeout(self):
        for response, text in (
            (httpx.Response(400, json={"code": "CreditInsufficient", "message": KEY}), "Guthaben"),
            (httpx.Response(401, json={"message": KEY}), "API-Key"),
            (httpx.ReadTimeout(KEY), "Vidu-Konsole"),
        ):
            self.responses.append(response)
            with self.assertRaisesRegex(AIError, text) as caught:
                self.client.start_video("Strand", VIDU_Q3_TURBO)
            self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(len(self.requests), 3)

    def test_balance_whitelists_numeric_totals(self):
        self.responses.extend([
            {"remaining_credits": [{"type": "test", "credit_remain": 3, "other": KEY,
                                     "queue_count": KEY}], "packages": [{"name": KEY}]},
            {"remains": [{"credit_remain": KEY}]},
        ])
        self.assertEqual(self.client.balance(), {"provider": "vidu", "remains": [{"type": "test", "credit_remain": 3}]})
        with self.assertRaises(AIError):
            self.client.balance()
