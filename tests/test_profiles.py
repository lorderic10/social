import argparse
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from social.app.cli import profiles
from social.app.core import profiles as folders


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.tmp / "profiles"
        self.enterContext(patch.object(folders, "ROOT", self.root))
        self.parser = argparse.ArgumentParser()
        profiles.register(self.parser.add_subparsers(required=True))
        self.service = Mock(data_dir=self.tmp / "vault")
        self.service.list_accounts.return_value = [{"id": "target", "name": "@frucht.gefluester"}]
        self.media = self.service.data_dir / "media"
        self.media.mkdir(parents=True)
        self.source = self.media / "stella.mp3"
        self.source.write_bytes(b"audio")
        self.record = {"account_id": "target", "path": str(self.source)}
        self.service.get_content.return_value = self.record
        self.profile = self.root / "frucht.gefluester"

    def invoke(self, *args):
        parsed = self.parser.parse_args(["profile", *args])
        service = self.service if getattr(parsed, "requires_vault", lambda _: True)(parsed) else None
        return parsed.run(service, parsed)

    def test_init_has_no_vault_dependency_and_preserves_local_edits(self):
        args = self.parser.parse_args(["profile", "init", "frucht.gefluester"])
        self.assertFalse(args.requires_vault(args))
        result = self.invoke("init", "@frucht.gefluester")
        self.assertEqual(result, {"handle": "frucht.gefluester", "path": str(self.profile)})
        self.assertEqual({p.name for p in self.profile.iterdir()},
                         {"bio.txt", "README.md", "index.html", "reels", "posts"})
        for filename in ("bio.txt", "README.md", "index.html"):
            (self.profile / filename).write_text("Eigener Text", encoding="utf-8")
        self.assertEqual(result, self.invoke("init", "frucht.gefluester"))
        for filename in ("bio.txt", "README.md", "index.html"):
            self.assertEqual((self.profile / filename).read_text(encoding="utf-8"), "Eigener Text")
        self.assertFalse(self.service.mock_calls)

    def test_picture_format_validation_and_no_overwrite(self):
        picture = self.tmp / "bild.jpg"
        action = ("init", "frucht.gefluester", "--picture", str(picture))
        picture.write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "PNG"):
            self.invoke(*action)
        Image.new("RGB", (32, 32), "red").save(picture)
        self.invoke(*action)
        self.invoke(*action)
        target = self.profile / "profile.png"
        self.assertTrue(target.read_bytes().startswith(b"\x89PNG"))
        before = target.read_bytes()
        Image.new("RGB", (32, 32), "blue").save(picture, "PNG")
        with self.assertRaisesRegex(ValueError, "profile.png"):
            self.invoke(*action)
        self.assertEqual(before, target.read_bytes())

    def test_export_reel_with_timing_and_repeat(self):
        timing = self.media / "times.json"
        timing.write_text("[]")
        self.record["timing_path"] = str(timing)
        action = ("export", "voice-id", "--reel", "ring-am-strand", "--name", "szene-01")
        result = self.invoke(*action)
        self.service.get_content.assert_called_once_with("voice-id")
        folder = self.profile / "reels" / "ring-am-strand"
        self.assertEqual(result, {"handle": "frucht.gefluester", "path": str(folder / "szene-01.mp3"),
                                  "timing_path": str(folder / "szene-01.json")})
        self.assertEqual(result, self.invoke(*action))
        self.assertEqual((folder / "szene-01.mp3").read_bytes(), b"audio")
        self.assertEqual((folder / "szene-01.json").read_text(), "[]")
        (folder / "szene-01.mp3").unlink()
        (folder / "szene-01.json").write_text("[0]")
        with self.assertRaisesRegex(ValueError, "belegt"):
            self.invoke(*action)
        self.assertFalse((folder / "szene-01.mp3").exists())
        self.assertEqual((folder / "szene-01.json").read_text(), "[0]")

    def test_post_default_name_and_independent_copy(self):
        action = ("export", "id", "--post", "folge-1")
        result = self.invoke(*action)
        target = self.profile / "posts" / "folge-1" / self.source.name
        self.assertEqual(result, {"handle": "frucht.gefluester", "path": str(target)})
        target.write_bytes(b"edited")
        self.assertEqual(self.source.read_bytes(), b"audio")
        with self.assertRaisesRegex(ValueError, "belegt"):
            self.invoke(*action)
        self.assertEqual(target.read_bytes(), b"edited")

    def test_reject_unknown_account_missing_file_and_wrong_target_count(self):
        for args in ([], ["--post", "a", "--reel", "b"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                self.invoke("export", "id", *args)
        self.record["account_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "Konto"):
            self.invoke("export", "id", "--reel", "a")
        self.record["account_id"] = "target"
        self.source.unlink()
        with self.assertRaisesRegex(ValueError, "Datei"):
            self.invoke("export", "id", "--reel", "a")
        self.assertFalse(self.root.exists())

    def test_reject_traversal_and_invalid_names(self):
        for bad in ("", ".", "..", ".env", "a..b", "../x", "/tmp", "a\\b", "a:b", "x.", "con", "a<script>"):
            for args in (("init", bad), ("export", "id", "--reel", bad),
                         ("export", "id", "--post", "a", "--name", bad)):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    self.invoke(*args)
        self.service.list_accounts.return_value[0]["name"] = "../invalid"
        with self.assertRaises(ValueError):
            self.invoke("export", "id", "--post", "a")
        self.assertFalse(self.root.exists())

    def test_reject_symlinks_and_sources_outside_vault(self):
        action = ("export", "id", "--reel", "episode")
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        other = outside / "test.mp3"
        other.write_bytes(b"outside")
        link = self.media / "link.mp3"
        try:
            link.symlink_to(other)
        except OSError:
            self.skipTest("Keine Berechtigung für symbolische Links")
        for path in (other, link):
            self.record["path"] = str(path)
            with self.assertRaises(ValueError):
                self.invoke(*action)
        self.record["path"] = str(self.source)
        for path in (self.root, self.profile, self.profile / "reels", self.profile / "reels" / "episode"):
            path.symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                self.invoke(*action)
            path.unlink()
            path.mkdir()
        (path / self.source.name).symlink_to(other)
        with self.assertRaises(ValueError):
            self.invoke(*action)
        self.assertEqual(list(outside.iterdir()), [other])
        self.assertEqual(other.read_bytes(), b"outside")
