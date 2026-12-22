"""Vidu commands against a temporary vault and simulated HTTP responses."""

import argparse
from functools import partial
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from social.app.cli import content
from social.app.ai.client import AIClient
from social.app.core.service import AppService


class ViduCommandTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.service = AppService(self.root / "vault")
        self.service.setup("local test password")
        self.addCleanup(self.service.close)
        self.parser = argparse.ArgumentParser()
        content.register(self.parser.add_subparsers(required=True))
        self.requests = []
        self.responses = []
        client = self.enterContext(httpx.Client(transport=httpx.MockTransport(self.respond)))
        self.enterContext(patch("social.app.ai.client.AIClient", partial(AIClient, client=client)))
        self.enterContext(patch("social.app.ai.client.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("8.8.8.8", 443)),
        ]))

    def respond(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        return response if isinstance(response, httpx.Response) else httpx.Response(200, json=response)

    def invoke(self, *argv):
        args = self.parser.parse_args(argv)
        return args.run(self.service, args)

    def test_existing_settings_accept_vidu_key_and_preserve_minimax(self):
        providers = self.invoke("settings", "providers")
        self.assertIn("viduq3-turbo", providers["vidu"]["video_models"])
        self.assertFalse(providers["vidu"]["image_models"])
        self.service.save_settings({"video_model": "MiniMax-H3-NC"}, {"minimax": "existing-secret"})
        old = self.service.vault.get("settings", "main")
        old["providers"].pop("vidu", None)
        self.service.vault.put("settings", old, "main")

        self.assertFalse(self.invoke("settings", "show")["providers"]["vidu"]["has_key"])
        with patch.object(content, "read_secret", return_value="vidu-test-secret"):
            self.assertTrue(self.invoke("settings", "set-key", "vidu")["has_key"])
        settings = self.invoke("settings", "show")
        self.assertNotIn("vidu-test-secret", str(settings))
        self.assertEqual(settings["video_model"], "MiniMax-H3-NC")
        self.assertTrue(settings["providers"]["minimax"]["has_key"])

        self.responses.append({"remains": [{"type": "metered", "credit_remain": 123, "queue_count": 0,
                                            "concurrency_limit": 5, "current_concurrency": 0}]})
        balance = self.invoke("settings", "balance", "vidu")
        self.assertEqual(balance["remains"][0]["credit_remain"], 123)
        request, = self.requests
        self.assertEqual((request.method, request.url.path), ("GET", "/ent/v2/credits"))
        self.assertEqual(request.headers["authorization"], "Token vidu-test-secret")
        self.invoke("settings", "remove-key", "vidu")
        self.assertFalse(self.invoke("settings", "show")["providers"]["vidu"]["has_key"])
        with self.assertRaises(ValueError):
            self.invoke("settings", "balance", "vidu")
        self.assertEqual(len(self.requests), 1)

    def test_landscape_preview(self):
        result = self.invoke("content", "generate", "video", "Meer", "--provider", "vidu",
                             "--aspect-ratio", "16:9", "--dry-run")
        self.assertEqual(result["video_options"]["aspect_ratio"], "16:9")

    def test_dry_run_estimates_both_modes_without_key_network_or_saved_job(self):
        image = self.root / "boat.png"
        Image.new("RGB", (256, 256), "blue").save(image)
        for mode, credits, args in [
            ("text2video", 24, ()),
            ("reference2video", 12, ("--reference-image", str(image))),
        ]:
            with self.subTest(mode=mode):
                result = self.invoke("content", "generate", "video", "Boot", "--provider", "vidu", "--dry-run", *args)
                self.assertIs(result["dry_run"], True)
                self.assertEqual((result["provider"], result["model"]), ("vidu", "viduq3-turbo"))
                self.assertEqual(result["video_options"]["mode"], mode)
                self.assertEqual(result["video_options"]["estimated_credits"], credits)
        self.assertEqual(self.invoke("content", "list"), [])
        self.assertEqual(self.requests, [])

    def test_single_job_override_passes_both_reference_images_without_changing_defaults(self):
        self.service.save_settings({}, {"vidu": "test-key"})
        before = self.invoke("settings", "show")
        first, second = self.root / "first.png", self.root / "second.jpg"
        Image.new("RGB", (256, 256), "red").save(first)
        Image.new("RGB", (256, 256), "blue").save(second)
        self.responses.append({"task_id": "123", "state": "created", "credits": 12})
        job = self.invoke("content", "generate", "video", "Zwei Boote", "--provider", "vidu",
                          "--reference-image", str(first), "--reference-image", str(second),
                          "--duration", "5", "--resolution", "720p", "--no-off-peak", "--no-audio")
        self.assertEqual(self.invoke("settings", "show"), before)
        self.assertEqual((job["provider"], job["model"]), ("vidu", "viduq3-turbo"))
        saved = self.invoke("content", "show", job["id"])
        self.assertEqual(saved["video_options"]["reference_count"], 2)
        self.assertGreater(saved["video_options"]["estimated_credits"], 0)
        self.assertNotIn("data:image/", str(saved))
        request, = self.requests
        self.assertEqual(request.url.path, "/ent/v2/reference2video")
        body = json.loads(request.content)
        first_data, second_data = body["images"]
        self.assertTrue(first_data.startswith("data:image/png;"))
        self.assertTrue(second_data.startswith("data:image/jpeg;"))
        self.assertEqual((body["duration"], body["resolution"]), (5, "720p"))
        self.assertIs(body["off_peak"], False)
        self.assertIs(body["audio"], False)

    def test_poll_after_switching_provider_saves_private_video(self):
        self.service.save_settings({}, {"vidu": "test-key"})
        self.invoke("settings", "model", "video", "vidu")
        self.responses.extend([
            {"task_id": "456", "state": "created", "credits": 12},
            {"id": "456", "state": "processing"},
            {"id": "456", "state": "success", "creations": [{"url": "https://media.example.org/clip.mp4"}]},
            httpx.Response(200, content=b"test video", headers={"Content-Type": "video/mp4"}),
        ])
        job = self.invoke("content", "generate", "video", "Am Hafen", "--off-peak", "--audio")
        self.assertEqual((job["status"], job["remote_id"]), ("generating", "456"))
        self.assertEqual(self.requests[0].url.path, "/ent/v2/text2video")
        body = json.loads(self.requests[0].content)
        self.assertIs(body["off_peak"], True)
        self.assertIs(body["audio"], True)
        self.invoke("settings", "model", "video", "minimax")
        pending = self.invoke("content", "poll", job["id"])
        self.assertEqual(pending["status"], "generating")
        self.invoke("content", "poll", job["id"])
        saved = self.invoke("content", "show", job["id"])
        self.assertEqual(self.requests[1].url.path, "/ent/v2/tasks/456/creations")
        self.assertEqual((saved["status"], saved["provider"], saved["model"]), ("ready", "vidu", "viduq3-turbo"))
        self.assertEqual(saved["credits"], 12)
        path = Path(saved["path"])
        self.assertEqual(path.suffix, ".mp4")
        self.assertEqual(path.read_bytes(), b"test video")
        if os.name != "nt":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_interrupted_download_can_be_retried_after_reopening_vault(self):
        class Interrupted(httpx.SyncByteStream):
            def __iter__(self):
                yield b"partial"
                raise httpx.ReadError("interrupted")

        self.service.save_settings({}, {"vidu": "test-key"})
        self.responses.extend([
            {"task_id": "77", "state": "created"},
            {"id": "77", "state": "success", "creations": [{"url": "https://cdn.example.org/old.mp4"}]},
            httpx.Response(200, stream=Interrupted()),
            {"id": "77", "state": "success", "creations": [{"url": "https://cdn.example.org/new.mp4"}]},
            httpx.Response(200, content=b"complete"),
        ])
        job = self.invoke("content", "generate", "video", "Meer", "--provider", "vidu")
        with self.assertRaisesRegex(ValueError, "Download"):
            self.invoke("content", "poll", job["id"])
        folder = self.service.data_dir / "media" / job["id"]
        self.assertEqual(list(folder.iterdir()), [])
        self.service.close()
        self.service = AppService(self.root / "vault")
        self.addCleanup(self.service.close)
        self.service.unlock("local test password")
        self.assertEqual(self.invoke("content", "show", job["id"])["status"], "generating")
        saved = self.invoke("content", "poll", job["id"])
        self.assertEqual(Path(saved["path"]).read_bytes(), b"complete")
        self.assertEqual(saved["status"], "ready")
        self.assertEqual(sum(r.method == "POST" for r in self.requests), 1)
        with self.assertRaises(ValueError):
            self.invoke("content", "poll", job["id"])

    def test_unsupported_combinations_never_contact_a_provider(self):
        self.service.save_settings({}, {"vidu": "test-key", "minimax": "other-key", "openai": "chat-key"})
        before = self.invoke("settings", "show")
        for args in [
            ("settings", "model", "chat", "vidu"),
            ("settings", "model", "image", "vidu"),
            ("content", "generate", "image", "Hafen", "--provider", "vidu"),
            ("content", "generate", "text", "Hafen", "--duration", "5"),
            ("content", "generate", "video", "Hafen", "--provider", "minimax", "--off-peak"),
            ("content", "generate", "video", "Hafen", "--provider", "vidu", "--no-audio"),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.invoke(*args)
        self.assertEqual(self.invoke("settings", "show"), before)
        self.assertEqual(self.requests, [])
