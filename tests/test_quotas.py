from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import threading
import unittest

from social.app.core import quotas


DAY = datetime(2026, 6, 1, 21, 59, tzinfo=timezone.utc)
MIDNIGHT = DAY + timedelta(minutes=1)


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "private"

    def reserve(self, name, handle="one", *, avatar="A", story="", part=1, now=DAY):
        asset = self.tmp / name
        asset.write_text(name)
        return quotas.reserve(self.root, avatar, handle, kind="story" if story else "image",
                              story=story, part=part, asset=asset, now=now)

    def test_story_slots_are_per_handle_and_shared_across_accounts(self):
        self.assertEqual(quotas.summary(self.root, "A", DAY), {"stories": 0, "images": 0})
        self.assertFalse(self.root.exists())
        first = self.reserve("a", " @One ", avatar=" A ", story=" Trip ")
        quotas.finish(self.root, first, state="submitted")
        self.reserve("b", "two", story="trip")
        self.reserve("c", story="trip", part=2)
        for handle in ("one", "two"):
            with self.assertRaisesRegex(ValueError, "Tageslimit"):
                self.reserve("d", handle, avatar="a", story="extra")
        self.assertEqual(quotas.summary(self.root, "a", DAY), {"stories": 2, "images": 0})
        self.reserve("e")
        self.reserve("f", "three", avatar="B", story="extra")
        self.assertEqual(quotas.summary(self.root, "B", DAY), {"stories": 1, "images": 0})

    def test_order_and_unique_parts_survive_midnight_and_uncertain_outcomes(self):
        with self.assertRaisesRegex(ValueError, "Teil 1"):
            self.reserve("a", story="trip", part=2)
        token = self.reserve("a", story="trip")
        with self.assertRaisesRegex(ValueError, "ungeklärt"):
            self.reserve("b", story="trip", part=2)
        quotas.finish(self.root, token, state="unknown")
        with self.assertRaisesRegex(ValueError, "ungeklärt"):
            self.reserve("b", story="trip", part=2, now=MIDNIGHT)
        quotas.finish(self.root, token, state="submitted")
        for part in (1, 3):
            with self.assertRaisesRegex(ValueError, "Teil 2"):
                self.reserve("b", story="trip", part=part, now=MIDNIGHT)
        self.reserve("b", story="trip", part=2, now=MIDNIGHT)
        self.assertEqual(quotas.summary(self.root, "A", MIDNIGHT)["stories"], 1)

    def test_renamed_duplicate_is_blocked_on_same_account_across_days(self):
        token = self.reserve("a")
        quotas.finish(self.root, token, state="submitted")
        copy = self.tmp / "other"
        copy.write_bytes((self.tmp / "a").read_bytes())
        with self.assertRaisesRegex(ValueError, "Datei"):
            quotas.reserve(self.root, "B", "@ONE", kind="story", story="trip", part=1,
                           asset=copy, now=MIDNIGHT)
        self.reserve("a", "two")

    def test_image_budget_resets_at_berlin_midnight_winter_and_summer(self):
        for before in (DAY, datetime(2026, 12, 1, 22, 59, tzinfo=timezone.utc)):
            after = before + timedelta(minutes=1)
            for index in range(5):
                token = self.reserve(f"{before.month}-{index}", ("one", "two")[index % 2],
                                     part=0, now=before)
                quotas.finish(self.root, token, state="unknown" if index == 0 else "submitted")
            with self.assertRaisesRegex(ValueError, "Tageslimit"):
                self.reserve("extra", "two", now=before)
            self.assertEqual(quotas.summary(self.root, "A", before)["images"], 5)
            self.assertEqual(quotas.summary(self.root, "A", after)["images"], 0)
            self.reserve(f"after-{before.month}", now=after)
            self.assertEqual(quotas.summary(self.root, "A", after)["images"], 1)

    def test_only_explicit_release_permits_retry(self):
        token = self.reserve("a", story="trip")
        quotas.finish(self.root, token, state="unknown")
        with self.assertRaisesRegex(ValueError, "Datei"):
            self.reserve("a", story="trip", now=MIDNIGHT)
        quotas.finish(self.root, token, state="released")
        self.assertEqual(quotas.summary(self.root, "A", DAY)["stories"], 0)
        retry = self.reserve("a", story="trip")
        self.assertNotEqual(token, retry)
        with self.assertRaises(ValueError):
            quotas.finish(self.root, token, state="submitted")
        quotas.finish(self.root, retry, state="submitted", receipt="provider-response")
        quotas.finish(self.root, retry, state="submitted")
        with self.assertRaises(ValueError):
            quotas.finish(self.root, retry, state="released")
        for path in self.root.iterdir():
            self.assertNotIn(b"provider-response", path.read_bytes())

    def test_invalid_metadata_does_not_consume_quota(self):
        for kind, story, part in (("story", "", 1), ("video", "trip", 1), ("story", "../slug", 1),
                                  ("story", "trip", 0), ("image", "trip", 1), ("image", "", 2)):
            with self.subTest(kind=kind, story=story, part=part), self.assertRaises(ValueError):
                quotas.reserve(self.root, "A", "one", kind=kind, story=story, part=part,
                               asset=self.tmp / "missing", now=DAY)
        with self.assertRaises(ValueError):
            quotas.finish(self.root, "missing", state="submitted")
        with self.assertRaises(ValueError):
            quotas.finish(self.root, "missing", state="error")
        self.assertEqual(quotas.summary(self.root, "A", DAY), {"stories": 0, "images": 0})

    def test_summary_reads_existing_ledger_without_writing(self):
        self.reserve("a")
        path, = self.root.iterdir()
        before = path.stat()
        self.assertEqual(quotas.summary(self.root, "A", DAY), {"stories": 0, "images": 1})
        after = path.stat()
        self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
        self.assertEqual(before.st_ctime_ns, after.st_ctime_ns)

    def test_concurrent_reservations_cannot_overbook_last_image_slot(self):
        for index in range(4):
            self.reserve(str(index))
        barrier = threading.Barrier(6, timeout=10)

        def reserve_last(index):
            barrier.wait()
            try:
                return self.reserve(f"last-{index}", ("one", "two")[index % 2])
            except ValueError as exc:
                self.assertIn("Tageslimit", str(exc))
                return None

        with ThreadPoolExecutor(max_workers=6) as pool:
            tokens = list(pool.map(reserve_last, range(6)))
        self.assertEqual(sum(bool(token) for token in tokens), 1)
        self.assertEqual(quotas.summary(self.root, "A", DAY)["images"], 5)
