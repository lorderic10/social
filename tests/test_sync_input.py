"""Offline tests for the ElevenLabs video and speech inputs."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from social.app.ai import sync_input
from social.app.ai.providers import AIError
from social.app.ai.sync_input import inspect_media, upload_files


class MediaLimits(unittest.TestCase):
    def setUp(self):
        self.video = Path(self.enterContext(tempfile.TemporaryDirectory())) / "private.mp4"
        self.video.write_bytes(b"test")

    def test_bad_path_size_or_offset_does_not_run_tools(self):
        with patch.object(sync_input, "_run") as run:
            for path in (Path("https://example.org/a.mp4"), self.video.parent, self.video.with_suffix(".avi")):
                with self.subTest(path=path), self.assertRaises(AIError):
                    inspect_media(path, None)
            for offset in (-1, float("nan"), float("inf"), .1):
                with self.subTest(offset=offset), self.assertRaises(AIError):
                    inspect_media(self.video, None, offset)
            with patch.object(sync_input, "MAX_BYTES", 3), self.assertRaisesRegex(AIError, "3 GiB"):
                inspect_media(self.video, None)
            run.assert_not_called()

    def test_landscape_and_portrait_limits(self):
        for width, height, limit in ((1080, 1920, 3600), (1920, 1080, 3600),
                                     (2160, 3840, 900), (3840, 2160, 900)):
            with self.subTest(width=width), patch.object(sync_input, "_run") as run:
                video = {"codec_type": "video", "width": width, "height": height, "duration": limit}
                data = {"streams": [video, {"codec_type": "audio", "duration": 1}]}
                run.return_value = json.dumps(data)
                self.assertEqual(inspect_media(self.video, None)["video_seconds"], limit)
                for bad in (limit + .01, "nan", "inf", "0", "N/A"):
                    video["duration"] = bad
                    run.return_value = json.dumps(data)
                    with self.assertRaises(AIError):
                        inspect_media(self.video, None)

    def test_ffprobe_unavailable_and_constrained_input(self):
        with patch("subprocess.run", side_effect=FileNotFoundError) as run:
            with self.assertRaisesRegex(AIError, "ffprobe"):
                inspect_media(self.video, None)
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("-f") + 1], "mov")
        self.assertEqual(command[command.index("-protocol_whitelist") + 1], "file")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg fehlt")
class LocalSamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.video, cls.silent, cls.audio = root / "privat.mp4", root / "stumm.mov", root / "name.wav"
        tone = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1"]
        picture = ["-f", "lavfi", "-i", "color=blue:s=64x96:r=25:d=2"]
        for inputs, target in ((picture + tone + ["-c:v", "mpeg4"], cls.video),
                               (picture + ["-c:v", "mpeg4"], cls.silent), (tone, cls.audio)):
            subprocess.run(["ffmpeg", "-v", "error", *inputs, str(target)], check=True)

    def test_embedded_or_separate_speech(self):
        data = inspect_media(self.video, None)
        self.assertEqual((data["video_seconds"], data["audio_seconds"]), (2, 1))
        with upload_files(self.video, None) as files:
            self.assertEqual(list(files), ["video_file"])
            name, stream, mime = files["video_file"]
            self.assertEqual((name, mime), ("video.mp4", "video/mp4"))
            self.assertEqual(stream.read(), self.video.read_bytes())
        self.assertTrue(stream.closed)
        with self.assertRaisesRegex(AIError, "Tonspur"):
            inspect_media(self.silent, None)
        with self.assertRaisesRegex(AIError, "länger"):
            inspect_media(self.silent, self.audio, 1.01)
        self.assertEqual(inspect_media(self.silent, self.audio, 1)["offset"], 1)

    def test_offset_preserves_every_original_sample_and_deletes_temporary_wav(self):
        before = self.audio.read_bytes()
        with wave.open(str(self.audio)) as source:
            samples = source.readframes(source.getnframes())
        inspect_media(self.silent, self.audio, .25)
        with self.assertRaisesRegex(RuntimeError, "Abbruch"):
            with upload_files(self.silent, self.audio, .25) as files:
                name, stream, mime = files["audio_file"]
                self.assertEqual((name, mime), ("audio.wav", "audio/wav"))
                temporary = Path(stream.name)
                with wave.open(stream) as result:
                    self.assertEqual(result.getframerate(), 48000)
                    self.assertEqual(result.readframes(12000), bytes(24000))
                    self.assertEqual(result.readframes(48000), samples)
                raise RuntimeError("Abbruch")
        self.assertFalse(temporary.exists())
        self.assertTrue(stream.closed)
        self.assertEqual(self.audio.read_bytes(), before)

    def test_bad_media_and_renamed_audio_fail(self):
        broken = self.audio.with_name("damaged.mp4")
        for contents in (b"not a video", self.audio.read_bytes()):
            broken.write_bytes(contents)
            with self.assertRaises(AIError):
                inspect_media(broken, self.audio)
