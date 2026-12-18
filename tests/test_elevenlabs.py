"""CLI through temporary vault and mocked HTTP. No credentials or billable calls."""
import base64
from functools import partial
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from social.app.ai.client import AIClient
from social.app.cli.main import _parser
from social.app.core.service import AppService

KEY = "synthetic-elevenlabs-secret"
MP3 = b"ID3mock"
SPEECH = {"audio_base64": base64.b64encode(MP3).decode(), "alignment": {
    "characters": ["J", "a"], "character_start_times_seconds": [0.0, 0.1],
    "character_end_times_seconds": [0.1, 0.4]}}


class ElevenLabsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.app = AppService(self.root / "vault")
        self.addCleanup(self.app.close)
        self.app.setup("a synthetic unlock phrase")
        self.app.save_settings({}, {"elevenlabs": KEY})
        self.parser = _parser()
        self.requests = []
        self.queue = []
        client = self.enterContext(httpx.Client(transport=httpx.MockTransport(self.respond)))
        self.enterContext(patch("social.app.ai.client.AIClient", partial(AIClient, client=client)))
        self.enterContext(patch("social.app.ai.client.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("8.8.8.8", 443))]))
        self.enterContext(patch("social.app.core.profiles.ROOT", self.root / "profiles"))

    def respond(self, request):
        self.requests.append(request)
        if request.url.host == "api.elevenlabs.io":
            self.assertEqual(request.headers["xi-api-key"], KEY)
            self.assertNotIn("authorization", request.headers)
            self.assertNotIn(KEY, str(request.url))
            self.assertNotIn(KEY.encode(), request.content)
        else:
            self.assertEqual(request.url.host, "cdn.example.org")
            for h in ("authorization", "cookie", "xi-api-key"):
                self.assertNotIn(h, request.headers)
        reply = self.queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)

    def invoke(self, *argv):
        args = self.parser.parse_args(argv)
        result = args.run(self.app, args)
        self.assertNotIn(KEY, str(result))
        return result

    def test_existing_vault_key_setup_and_key_removal(self):
        self.app.save_settings({"video_provider": "vidu"}, {"vidu": "test-existing"})
        old = self.app.vault.get("settings", "main")
        del old["providers"]["elevenlabs"]
        self.app.vault.put("settings", old, "main")
        self.assertFalse(self.invoke("settings", "show")["providers"]["elevenlabs"]["has_key"])
        with patch("social.app.cli.content.read_secret", return_value=KEY):
            self.invoke("settings", "set-key", "elevenlabs")
        settings = self.invoke("settings", "show")
        self.assertTrue(settings["providers"]["elevenlabs"]["has_key"])
        self.assertTrue(settings["providers"]["vidu"]["has_key"])
        self.assertEqual(settings["video_provider"], "vidu")
        providers = self.invoke("settings", "providers")
        self.assertIn("eleven_v3", providers["elevenlabs"]["audio_models"])
        for kind in ("chat", "video", "image"):
            with self.assertRaises(ValueError):
                self.invoke("settings", "model", kind, "elevenlabs")
        self.invoke("settings", "remove-key", "elevenlabs")
        with self.assertRaisesRegex(ValueError, "API-Key"):
            self.invoke("audio", "voices")
        self.assertFalse(self.requests)

    def test_voices_and_quota_restrict_returned_fields(self):
        self.queue.extend([{"voices": [{"voice_id": "id123", "name": "Anna " + KEY,
                                       "labels": {"accent": "German"}, "sensitive": "ignored"}],
                            "has_more": True, "next_page_token": "next"},
                           {"character_count": 15, "character_limit": 100, "billing": "ignored"}])
        page = self.invoke("audio", "voices", "--search", "German", "--limit", "3", "--page-token", "xyz")
        self.assertEqual(page["voices"][0]["voice_id"], "id123")
        self.assertEqual(page["next_page_token"], "next")
        self.assertNotIn("ignored", str(page))
        self.assertEqual(self.requests[0].url.path, "/v2/voices")
        self.assertEqual(dict(self.requests[0].url.params), {"page_size": "3", "search": "German",
                                                             "next_page_token": "xyz"})
        quota = self.invoke("settings", "balance", "elevenlabs")
        self.assertEqual(quota["remaining"], 85)
        self.assertNotIn("billing", quota)
        self.assertEqual(self.requests[-1].url.path, "/v1/user/subscription")

    def test_dry_runs_without_unlocked_vault_and_preflight_validation(self):
        self.app.close()
        for cmd in (("speech", "Hallo", "--voice", "123"), ("sfx", "Wind"), ("music", "Tanz")):
            args = self.parser.parse_args(["audio", *cmd, "--dry-run"])
            self.assertFalse(args.requires_vault(args))
            self.assertTrue(args.run(self.app, args)["dry_run"])
        for cmd in (("speech", "", "--voice", "1"), ("speech", "Text", "--voice", "../abc"),
                    ("speech", "x"*5001, "--voice", "1"), ("sfx", "Wind", "--duration", "nan"),
                    ("sfx", "x", "--duration", "31"), ("music", "x", "--duration", "1"),
                    ("lipsync", "missing.mp4"), ("speech", "Text", "--voice", "1",
                    "--language", "de", "--model", "eleven_multilingual_v2")):
            with self.subTest(cmd=cmd[:1]), self.assertRaises(ValueError):
                self.invoke("audio", *cmd, "--dry-run")
        self.assertFalse(self.requests)

    def test_speech_with_timing_saved_privately_and_exported_to_account(self):
        email = self.app.add_email("tester@tuta.com", "tuta", "mail-password")
        account = self.app.create_account("frucht.gefluester", "tiktok", email["id"], "Kanaltext",
                                          "account-password", existing=True)
        self.queue.append(SPEECH)
        voice = self.invoke("audio", "speech", "Ja", "--voice", "voice1", "--account", account["id"])
        request, = self.requests
        self.assertEqual(request.url.path, "/v1/text-to-speech/voice1/with-timestamps")
        self.assertEqual(json.loads(request.content), {"text": "Ja", "model_id": "eleven_v3", "language_code": "de"})
        self.assertEqual(voice["kind"], "audio")
        self.assertEqual(voice["speech_end_seconds"], .4)
        self.assertEqual(Path(voice["path"]).read_bytes(), MP3)
        self.assertNotIn("audio_base64", str(voice))
        if os.name == "posix":
            for k in ("path", "timing_path"):
                self.assertEqual(Path(voice[k]).stat().st_mode & 0o777, 0o600)
        result = self.invoke("profile", "export", voice["id"], "--reel", "test", "--name", "stella")
        self.assertEqual(Path(result["path"]), self.root / "profiles/frucht.gefluester/reels/test/stella.mp3")
        self.assertEqual(json.loads(Path(result["timing_path"]).read_text()), SPEECH["alignment"])
        with self.assertRaisesRegex(ValueError, "Tonspur"):
            self.invoke("content", "publish", voice["id"], "--account", account["id"])

    def test_dialogue_keeps_speaker_order_and_times_even_without_character_alignment(self):
        segments = [{"voice_id": voice, "dialogue_input_index": index,
                     "start_time_seconds": index * 1.1, "end_time_seconds": index * 1.1 + .9}
                    for index, voice in enumerate(("id1", "id2"))]
        self.queue.append({"audio_base64": SPEECH["audio_base64"], "voice_segments": segments})
        args = ("audio", "dialogue", "--line", "id1", "Ja?", "--line", "id2", "Nein!")
        preview = self.invoke(*args, "--dry-run")
        self.assertEqual(preview["audio_options"]["characters"], 8)
        self.assertFalse(self.requests)
        result = self.invoke(*args)
        request, = self.requests
        self.assertEqual(request.url.path, "/v1/text-to-dialogue/with-timestamps")
        self.assertEqual(json.loads(request.content), {"model_id": "eleven_v4", "language_code": "de",
                         "inputs": [{"text": "Ja?", "voice_id": "id1"}, {"text": "Nein!", "voice_id": "id2"}]})
        self.assertEqual(json.loads(Path(result["timing_path"]).read_text())["voice_segments"], segments)
        self.assertEqual(result["speech_end_seconds"], 2)

    def test_dialogue_validation_precedes_billing(self):
        with self.assertRaisesRegex(ValueError, "zehn"):
            self.invoke("audio", "dialogue", *[arg for i in range(11) for arg in ("--line", str(i), "Hi")])
        for voice, text in (("bad/voice", "Hi"), ("ok", "   "), ("ok", "x" * 2001)):
            with self.assertRaises(ValueError):
                self.invoke("audio", "dialogue", "--line", voice, text)
        self.assertFalse(self.requests)
        self.assertFalse(self.app.list_content())

    def test_multilingual_speech_keeps_audio_without_timestamps(self):
        self.queue.append({"audio_base64": SPEECH["audio_base64"]})
        result = self.invoke("audio", "speech", "Ja", "--voice", "id", "--model", "eleven_multilingual_v2")
        self.assertNotIn("language_code", json.loads(self.requests[0].content))
        self.assertIn("warning", result)
        self.assertNotIn("timing_path", result)
        self.assertEqual(Path(result["path"]).read_bytes(), MP3)

    def test_audio_survives_timing_io_error(self):
        self.queue.append(SPEECH)
        output = self.root / "existing.mp3"
        output.with_suffix(".json").write_text("unrelated")
        with patch.object(AIClient, "_output_path", return_value=output):
            result = self.invoke("audio", "speech", "Ja", "--voice", "id")
        self.assertIn("warning", result)
        self.assertEqual(output.read_bytes(), MP3)
        self.assertEqual(output.with_suffix(".json").read_text(), "unrelated")

    def test_music_and_effects_are_separate_audio_tracks(self):
        self.queue.extend([httpx.Response(200, content=MP3), httpx.Response(200, content=MP3)])
        music = self.invoke("audio", "music", "Möwen", "--duration", "7.5")
        fx = self.invoke("audio", "sfx", "Wind", "--loop", "--duration", "3")
        self.assertEqual([r.url.path for r in self.requests], ["/v1/music", "/v1/sound-generation"])
        self.assertEqual(json.loads(self.requests[0].content), {"prompt": "Möwen", "model_id": "music_v2_5",
                                                               "music_length_ms": 7500, "force_instrumental": True})
        self.assertEqual(json.loads(self.requests[1].content), {"text": "Wind", "model_id": "eleven_text_to_sound_v3",
                                                               "duration_seconds": 3, "loop": True})
        self.assertNotEqual(fx["path"], music["path"])
        self.assertEqual(Path(fx["path"]).read_bytes(), MP3)

    def test_broken_audio_and_failed_requests_do_not_expose_secrets_or_retry(self):
        self.queue.extend([httpx.Response(401, text=KEY), {"audio_base64": "!bad!"},
                           {"audio_base64": "aGVsbG8="}, httpx.ReadTimeout(KEY)])
        for expected in ("API-Key", "Sprachdaten", "MP3", "Verlauf"):
            with self.assertRaisesRegex(ValueError, expected) as failure:
                self.invoke("audio", "speech", "Hi", "--voice", "abc")
            self.assertNotIn(KEY, str(failure.exception))
        self.assertEqual(len(self.requests), 4)
        self.assertTrue(all(r["status"] == "failed" for r in self.invoke("content", "list")))
        self.assertFalse(list((self.app.data_dir / "media").rglob("*.mp3")))

    def _start_sync(self):
        video, audio = self.root / "privat.mp4", self.root / "sprache.wav"
        video.write_bytes(b"clip")
        audio.write_bytes(b"tone")
        self.queue.append(httpx.Response(202, json={"lipsync_id": "job1", "status": "preparing"}))
        with patch("social.app.ai.sync_input.inspect_media", return_value={"video_seconds": 6}):
            job = self.invoke("audio", "lipsync", str(video), "--audio", str(audio))
        self.assertEqual(job["kind"], "video")
        self.assertEqual(job["remote_id"], "job1")
        self.assertEqual(job["status"], "generating")
        request = self.requests[0]
        self.assertEqual(request.url.path, "/v1/lipsync")
        for part in (b"video_file", b"audio_file", b"clip", b"tone", b"eleven_lipsync_v1"):
            self.assertIn(part, request.content)
        self.assertNotIn(b"privat.mp4", request.content)
        return job["id"]

    def test_lipsync_same_job_polled_downloads_without_auth(self):
        record = self._start_sync()
        complete = {"lipsync_id": "job1", "status": "completed",
                    "outputs": {"synced_video": "https://cdn.example.org/done.mp4?signature=temporary"}}
        self.queue.extend([{"lipsync_id": "job1", "status": "queued"}, complete,
                           httpx.Response(500), complete, httpx.Response(200, content=b"video")])
        self.assertEqual(self.invoke("content", "poll", record)["status"], "generating")
        with self.assertRaisesRegex(ValueError, "heruntergeladen"):
            self.invoke("content", "poll", record)
        self.assertEqual(self.invoke("content", "show", record)["status"], "generating")
        result = self.invoke("content", "poll", record)
        self.assertEqual(result["status"], "ready")
        self.assertNotIn("signature", str(result))
        self.assertEqual(Path(result["path"]).read_bytes(), b"video")
        self.assertEqual(self.requests[1].url.path, "/v1/lipsync/job1")
        self.assertEqual(sum(r.method == "POST" for r in self.requests), 1)
        with self.assertRaises(ValueError):
            self.invoke("content", "poll", record)

    def test_lipsync_rejects_mismatches_and_private_urls_then_records_failure(self):
        record = self._start_sync()
        self.queue.extend([{"lipsync_id": "other", "status": "completed"},
                           {"lipsync_id": "job1", "status": "completed",
                            "outputs": {"synced_video": "https://127.0.0.1/file"}},
                           {"lipsync_id": "job1", "status": "failed", "error": {"message": KEY}}])
        for expected in ("anderen", "Lokale"):
            with self.assertRaisesRegex(ValueError, expected):
                self.invoke("content", "poll", record)
        failed = self.invoke("content", "poll", record)
        self.assertEqual(failed["status"], "failed")
        self.assertNotIn(KEY, str(failed))
        self.assertEqual(len(self.requests), 4)
