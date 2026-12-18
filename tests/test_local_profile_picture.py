import argparse
import os
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from social.app.cli import accounts
from social.app.core.service import AppService


class LocalProfilePictureTests(unittest.TestCase):
    def test_account_picture_is_private_validated_and_local(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = AppService(root / "data")
        self.addCleanup(app.close)
        app.setup("temporary master password")
        email = app.add_email("studio@tuta.com", "tuta", "mail-password")
        account = app.create_account("Studio", "tiktok", email["id"], "Obstdrama", "secret", existing=True)
        parser = argparse.ArgumentParser()
        accounts.register(parser.add_subparsers(required=True))

        def update(source):
            args = parser.parse_args(["account", "update", account["id"], "--profile-picture", str(source)])
            return args.run(app, args)

        source = root / "avatar"
        for fmt, suffix in (("JPEG", ".jpg"), ("PNG", ".png")):
            Image.new("RGB", (128, 128), "red").save(source, fmt)
            saved = update(source)
            target = Path(saved["profile_picture"])
            self.assertEqual(target.parent, app.data_dir / "media")
            self.assertEqual(target.suffix, suffix)
            self.assertEqual(target.read_bytes(), source.read_bytes())
            if os.name != "nt":
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(saved, {**account, "profile_picture": str(target)})
        source.write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "PNG"):
            update(source)
        self.assertEqual(app.list_accounts()[0]["profile_picture"], str(target))
        self.assertEqual(app.list_content(), [])
