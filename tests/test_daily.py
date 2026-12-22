import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from filelock import FileLock

from social.app.core import daily


DAY = "2026-03-29"
TEAM = {
    "Richard": {"language": "de", "handles": ["apfel"]},
    "Jorge": {"language": "es", "handles": ["luz"]},
    "Catherine": {"language": "en", "handles": ["planet"]},
}


def draft():
    return {"analysis": "Test [1]", "sources": ["https://example.org/a?x=3&y=4"],
            "memory": "Observation", "story": "blue-door", "title": "The Door",
            "image_title": "Sky", "image_prompt": "Blue sky", "image_caption": "AI sky",
            "parts": [{"script": f"Scene {i}", "prompt": f"Prompt {i}", "caption": f"AI {i}"}
                      for i in (1, 2)]}


def reply(command, **kwargs):
    output = Path(command[command.index("--output-last-message") + 1])
    output.write_text(json.dumps(draft()), encoding="utf-8")


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.agents = self.tmp / ".agents"
        self.base = self.agents / "Richard"
        self.work = self.base / "work" / DAY
        self.enterContext(patch.object(daily, "AGENTS", self.agents))
        self.enterContext(patch.object(daily, "roster", return_value=TEAM))
        self.enterContext(patch.object(daily, "prompt", side_effect=lambda name: f"INTRO {name}"))
        self.which = self.enterContext(patch.object(daily.shutil, "which", return_value="/test/codex"))
        self.process = self.enterContext(patch.object(daily.subprocess, "run", side_effect=reply))

    def invoke(self, day=DAY, avatar="Richard"):
        return daily.run(execute=True, avatar=avatar, day=day)["avatars"]["Richard"]

    def test_minute_film_has_six_scenes_and_one_shared_caption(self):
        config = TEAM["Richard"] | {"video_format": "minute"}
        result = draft() | {"story_caption": "Was würdest du tun? KI-Film",
                            "parts": [{"script": f"Szene {i}", "prompt": f"Bild {i}"} for i in range(6)]}
        with (
            patch.object(daily, "roster", return_value={"Richard": config}),
            patch.object(daily, "_generate", return_value=result) as generate,
        ):
            self.assertEqual(self.invoke()["status"], "complete")
            self.assertIn("60-Sekunden-Film", generate.call_args.args[0])
            self.assertTrue(generate.call_args.kwargs["minute"])
            self.assertEqual(self.invoke()["status"], "skipped")
        clips = json.loads((self.work / "vidu.json").read_text())
        self.assertEqual([x["duration"] for x in clips], [10] * 6)
        root = self.tmp / "profiles/apfel/reels" / f"{DAY}-blue-door"
        self.assertEqual((root / "caption.txt").read_text().strip(), result["story_caption"])
        self.assertFalse((root / "caption-1.txt").exists())
        self.assertIn("Szene 6 · 10 s", (root / "storyboard.md").read_text())
        from PIL import Image
        image = self.tmp / "scene.png"
        Image.new("RGB", (72, 128)).save(image)
        with patch.object(daily, "_illustration", return_value=image):
            self.which.return_value = None
            self.assertEqual(Path(daily._post("Richard", DAY, "apfel")).read_bytes(), image.read_bytes())
        with self.assertRaises(ValueError):
            daily._validate(draft(), minute=True)
        with self.assertRaises(ValueError):
            daily._validate(result, minute=False)
        for change in ({"parts": result["parts"][:2]}, {"story_caption": "x" * 2201}):
            with self.assertRaises(ValueError):
                daily._validate(result | change, minute=True)

    def test_preview_and_invalid_input_have_no_side_effects(self):
        plan = daily.run(day=DAY)
        self.assertEqual(list(plan["avatars"]), list(TEAM))
        self.assertTrue(all(entry["status"] == "planned" for entry in plan["avatars"].values()))
        with self.assertRaises(ValueError):
            daily.run(avatar="../Richard")
        for day in ("20260329", "2026-02-29", "../x"):
            with self.assertRaises(ValueError):
                daily.run(day=day)
        self.which.assert_not_called()
        self.process.assert_not_called()
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_context_cli_and_persisted_outputs(self):
        for file in ("memory/2026-03-28.md", "analysis/creators.csv", "work/metrics.json",
                     "analysis/2026-03-31.md"):
            path = self.base / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(file)
        for handle in ("apfel", "birne", "luz"):
            path = self.tmp / "profiles" / handle
            path.mkdir(parents=True)
            (path / "bio.txt").write_text(f"Bio {handle}")
        with patch.dict(os.environ, SOCIAL_MASTER_PASSWORD="test-secret", OTHER_TOKEN="test-secret"):
            result = self.invoke(avatar="richard")
        self.assertEqual(result["status"], "complete")
        command, = self.process.call_args.args
        kwargs = self.process.call_args.kwargs
        self.assertEqual(command[:2], ["/test/codex", "exec"])
        for flag in ("gpt-6.1-terra", 'web_search="live"', "--ephemeral", "--output-schema"):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
        self.assertNotIn("test-secret", str(kwargs))
        self.assertFalse(Path(kwargs["cwd"]).exists())
        self.assertGreater(kwargs["timeout"], 0)
        for value in ("INTRO Richard", "Bio apfel", "2026-03-28", "creators.csv", "metrics.json"):
            self.assertIn(value, kwargs["input"])
        for value in ("Bio luz", "Bio birne", "2026-03-31", "beide Kanäle"):
            self.assertNotIn(value, kwargs["input"])
        self.assertIn("https://example.org/", (self.base / "analysis" / f"{DAY}.md").read_text())
        self.assertIn("Observation", (self.base / "memory" / f"{DAY}.md").read_text())
        self.assertEqual(json.loads((self.work / "vidu.json").read_text()), [
            {"handle": result["video"], "story": f"{DAY}-blue-door", "part": i, "duration": 6,
             "prompt": f"Prompt {i}"} for i in (1, 2)])
        reel = self.tmp / "profiles" / result["video"] / "reels" / f"{DAY}-blue-door"
        self.assertIn("Scene 2", (reel / "storyboard.md").read_text())
        self.assertEqual((reel / "caption-1.txt").read_text().strip(), "AI 1")
        image = self.tmp / "profiles" / result["image"] / "posts" / f"{DAY}-image"
        self.assertIn("AI sky", (image / "post.md").read_text())
        self.assertEqual(self.invoke()["status"], "skipped")
        self.process.assert_called_once()
        self.assertEqual(self.invoke(day="2026-03-30")["video"], result["image"])

    def test_parallel_timeout_isolated_from_other_agents(self):
        ready = threading.Barrier(3, timeout=5)

        def generate(command, **kwargs):
            ready.wait()
            if "INTRO Jorge" in kwargs["input"]:
                raise subprocess.TimeoutExpired(command, 5)
            reply(command, **kwargs)

        self.process.side_effect = generate
        result = daily.run(execute=True, day=DAY)
        self.assertFalse(result["ok"])
        self.assertEqual([entry["status"] for entry in result["avatars"].values()],
                         ["complete", "error", "complete"])
        self.assertFalse((self.agents / "Jorge" / "work" / DAY / "vidu.json").exists())

    def test_single_handle_can_receive_both_drafts(self):
        limited = {"Richard": {"language": "de", "handles": ["apfel"]}}
        with patch.object(daily, "roster", return_value=limited):
            result = self.invoke()
        self.assertEqual(result["status"], "complete")
        self.assertEqual((result["video"], result["image"]), ("apfel", "apfel"))

    def test_archived_work_never_creates_images_on_another_channel(self):
        self.assertEqual(self.invoke()["status"], "complete")
        changed = {"Richard": {"language": "de", "handles": ["birne"]}}
        with patch.object(daily, "roster", return_value=changed), patch.object(daily, "_post") as generate:
            result = daily.run(execute=True, images=True, day=DAY)
            self.assertEqual(result["avatars"]["Richard"], {"status": "archived"})
            generate.assert_not_called()
        self.assertFalse((self.tmp / "profiles" / "birne").exists())

    def test_image_and_story_share_one_channel_and_rerun_skips_generator(self):
        from PIL import Image
        image = self.tmp / "source.png"
        Image.new("RGB", (72, 128)).save(image)
        with patch.object(daily, "_illustration", return_value=image) as generate:
            self.which.side_effect = lambda name: "/test/codex" if name == "codex" else None
            for expected in ("complete", "skipped"):
                result = daily.run(execute=True, images=True, avatar="Richard", day=DAY)["avatars"]["Richard"]
                self.assertEqual(result["status"], expected)
                self.assertEqual(Path(result["post"]), self.tmp / "profiles/apfel/posts" / f"{DAY}-image/post.png")
                self.assertEqual(Path(result["post"]).read_bytes(), image.read_bytes())
            generate.assert_called_once_with("Blue sky")
            self.process.assert_called_once()

    def test_bad_json_and_codex_exit_do_not_leak_responses(self):
        def malformed(command, **kwargs):
            output = Path(command[command.index("--output-last-message") + 1])
            output.write_text("invalid model response")

        for failure in (malformed, subprocess.CalledProcessError(1, ["codex"], stderr="private details")):
            self.process.side_effect = failure
            result = self.invoke()
            self.assertEqual(result["status"], "error")
            self.assertNotIn("invalid model response", str(result))
            self.assertNotIn("private details", str(result))
            self.assertFalse((self.work / "draft.json").exists())

    def test_malformed_results_and_existing_files_fail_closed(self):
        for update in ({"sources": []}, {"sources": ["file:///etc"]}, {"parts": [{}]},
                       {"story": "../path"}, {"extra": "unrequested"}, {"image_caption": ""}):
            with self.subTest(update=update), patch.object(daily, "_generate", return_value=draft() | update):
                self.assertEqual(self.invoke()["status"], "error")
                self.assertFalse((self.work / "draft.json").exists())
        existing = self.base / "analysis" / f"{DAY}.md"
        existing.parent.mkdir()
        existing.write_text("manual edit")
        self.assertEqual(self.invoke()["status"], "error")
        self.assertEqual(existing.read_text(), "manual edit")
        self.assertFalse((self.work / "vidu.json").exists())

    def test_busy_and_interrupted_delivery_reuse_draft(self):
        self.work.mkdir(parents=True)
        with FileLock(self.work / ".daily.lock"):
            self.assertEqual(self.invoke()["status"], "busy")
        self.process.assert_not_called()
        write = daily.private_write

        def interrupted(path, text):
            if path.name == "vidu.json":
                raise OSError("interruption")
            write(path, text)

        with patch.object(daily, "private_write", side_effect=interrupted):
            self.assertEqual(self.invoke()["status"], "error")
        self.assertTrue((self.work / "draft.json").exists())
        self.assertEqual(self.invoke()["status"], "complete")
        self.process.assert_called_once()

    def test_reject_symlinked_output_and_find_extension_binary(self):
        self.which.return_value = None
        binary = self.tmp / ".vscode/extensions/openai.chatgpt-1/bin/linux-x86_64/codex"
        binary.parent.mkdir(parents=True)
        binary.touch(mode=0o700)
        with patch.object(Path, "home", return_value=self.tmp):
            self.assertEqual(daily._codex(), str(binary))
        self.base.mkdir(parents=True)
        try:
            (self.base / "work").symlink_to(self.tmp, target_is_directory=True)
        except OSError:
            self.skipTest("Keine Berechtigung für symbolische Links")
        self.assertEqual(self.invoke()["status"], "error")
        self.assertFalse((self.tmp / DAY).exists())
        self.process.assert_not_called()
