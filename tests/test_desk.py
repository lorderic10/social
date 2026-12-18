import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from social.app.core import desk, team


class DeskTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = root / "Redaktion #1" / ".agents"
        self.enterContext(patch.object(team, "AGENTS", self.root))
        self.file = self.root / "Richard" / "analysis" / "creators.csv"
        self.file.parent.mkdir(parents=True)
        self.team = self.root / "team.json"
        self.config = {"Richard": {"language": "de", "handles": ["fruit.story"]},
                       "Jorge": {"language": "es", "handles": ["es.story"]},
                       "Catherine": {"language": "en", "handles": ["en.story"]}}
        self.team.write_text(json.dumps(self.config))
        self.row = dict(handle="@test", platform="TikTok", category="Küche", followers="12", views="",
                        checked="2026-12-17", source="https://example.org/", language_evidence="Bio",
                        ai_evidence="KI")
        for name in ("Jorge", "Catherine"):
            directory = self.root / name / "analysis"
            directory.mkdir(parents=True)
            (directory / "creators.csv").write_text(",".join(self.row) + "\n", encoding="utf-8")

    def write(self, *rows):
        with self.file.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.row)
            writer.writeheader()
            writer.writerows(self.row | row for row in rows)

    def test_regenerate_local_paths_and_latest_check(self):
        self.write({}, {"handle": "earlier", "checked": "2026-12-09"})
        path = desk.build()
        self.assertEqual(self.root / "index.html", path)
        html = path.read_text(encoding="utf-8")
        for expected in ("<b>17.12.2026</b>", "09.12.2026", "Richard/avatar.png",
                         "Richard/analysis/README.md", "Richard/analysis/creators.csv",
                         "../profiles/fruit.story/index.html", "../profiles/fruit.story/profile.png"):
            self.assertIn(expected, html)
        self.assertNotIn(str(self.root), html)
        self.assertNotIn("@@test", html)
        self.write({"handle": "neu"})
        updated = desk.build().read_text(encoding="utf-8")
        self.assertIn("@neu", updated)
        self.assertNotIn("@earlier", updated)
        self.assertEqual(updated, desk.build().read_text(encoding="utf-8"))

    def test_each_metric_ranks_only_its_numeric_values(self):
        self.write({"handle": "small", "followers": "9", "views": "9999"},
                   {"handle": "big", "followers": "10000", "views": "1000"},
                   {"handle": "zero", "followers": "0"},
                   {"handle": "video", "followers": "", "views": "920000"},
                   {"handle": "open", "followers": ""})
        html = desk.build().read_text(encoding="utf-8")
        followers, views, unknown = html.split("</section>")[0].split("<table ")[1:]
        self.assertLess(followers.index("@big"), followers.index("@small"))
        self.assertLess(followers.index("@small"), followers.index("@zero"))
        self.assertIn(">10.000<", followers)
        self.assertNotIn("@video", followers)
        self.assertLess(views.index("@video"), views.index("@small"))
        self.assertLess(views.index("@small"), views.index("@big"))
        self.assertNotIn("@zero", views)
        self.assertIn("@open", unknown)
        self.assertNotIn("@open", followers + views)

    def test_multiple_sources_quoted_text_and_multiline_notes(self):
        url = "https://example.org/?a=b&c=%2C#page=1"
        self.write({"source": f"{url} | https://example.com | {url} | ",
                    "ai_evidence": 'Zwei, "drei"\nhttps://ai.example.org/video',
                    "language_evidence": "Bio auf Deutsch"})
        html = desk.build().read_text(encoding="utf-8")
        self.assertEqual(1, html.count('href="https://example.org/?a=b&amp;c=%2C#page=1"'))
        self.assertIn('href="https://example.com"', html)
        self.assertIn('href="https://ai.example.org/video"', html)
        self.assertIn('Zwei, &quot;drei&quot;\n', html)
        self.assertIn("Bio auf Deutsch", html)

    def test_untrusted_fields_cannot_inject_html_or_script_urls(self):
        self.write({"handle": '"><img src=x>', "platform": "<script>alert(1)</script>",
                    "category": '"><svg onload=alert(1)>', "ai_evidence": "</script><iframe>",
                    "language_evidence": "https://example.org/\"><script>",
                    "source": "javascript:alert(1) | file:///etc/passwd | //example.com | https://["})
        html = desk.build().read_text(encoding="utf-8")
        self.assertEqual(html.count("<script>"), 1)
        for bad in ("<svg", "<img src=x>", "<iframe>", "javascript:", "file:///", 'href="//'):
            self.assertNotIn(bad, html)
        self.assertIn("Quelle offen", html)
        self.assertIn("Content-Security-Policy", html)
        self.assertIn("&lt;script&gt;", html)

    def test_invalid_csv_preserves_existing_page(self):
        self.write({})
        index = desk.build()
        original = index.read_bytes()
        valid = self.file.read_text(encoding="utf-8-sig")
        for invalid in (valid.replace("12,", "-12,"), valid.replace("2026-", "invalid-"),
                        valid.replace("source,", "views,"), valid.rstrip() + ",extra"):
            self.file.write_text(invalid, encoding="utf-8")
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "creators.csv.*Zeile"):
                desk.build()
            self.assertEqual(original, index.read_bytes())

    def test_reject_unsafe_local_paths(self):
        self.write({})
        for name, handle in (("../Richard", "ok"), ("Richard", "bad/../../x"), ("Richard", "es.story")):
            config = self.config | {name: {"language": "de", "handles": [handle]}}
            self.team.write_text(json.dumps(config))
            with self.subTest(name=name, handle=handle), self.assertRaises(ValueError):
                desk.build()

    def test_empty_research_still_has_local_controls(self):
        self.write()
        html = desk.build().read_text(encoding="utf-8")
        self.assertIn("Follower <b>0</b>", html)
        self.assertIn("Videoaufrufe <b>0</b>", html)
        self.assertIn("Richard/analysis/README.md", html)

    def test_only_two_most_recent_valid_daily_analyses_per_editor_are_linked(self):
        self.write()
        for name in self.config:
            for stamp in ("2026-01-30", "2026-02-01", "2025-12-31", "2026-02-30", "2026-W06-5"):
                path = self.root / name / "analysis" / f"{stamp}.md"
                path.write_text("Only link this document", encoding="utf-8")
        html = desk.build().read_text(encoding="utf-8")
        for name in self.config:
            first = html.index(f"{name}/analysis/2026-02-01.md")
            second = html.index(f"{name}/analysis/2026-01-30.md")
            self.assertLess(first, second)
        for missing in ("2025-12-31.md", "2026-02-30.md", "2026-W06-5.md", "Only link this document"):
            self.assertNotIn(missing, html)

    def test_projects_follow_new_folders_without_copying_symlinks_or_private_files(self):
        self.write()
        profile = self.root.parent / "profiles" / "fruit.story"
        (profile / "posts" / "Käse #1 & Obst").mkdir(parents=True)
        (profile / "posts" / "private.txt").touch()
        (profile / "posts" / ".hidden").mkdir()
        (profile / "reels").mkdir()
        try:
            (profile / "reels" / "alias").symlink_to(profile / "posts", target_is_directory=True)
        except OSError:
            pass
        path = desk.build()
        html = path.read_text(encoding="utf-8")
        self.assertIn("../profiles/fruit.story/posts/K%C3%A4se%20%231%20%26%20Obst/", html)
        self.assertIn("Käse #1 &amp; Obst", html)
        for missing in ("/alias/", "private.txt", "/.hidden/", "/reels/today/"):
            self.assertNotIn(missing, html)
        (profile / "reels" / "today").mkdir()
        self.assertIn("../profiles/fruit.story/reels/today/", desk.build().read_text(encoding="utf-8"))

    def test_only_active_profile_per_editor_has_project_and_media_links(self):
        self.write()
        handles = {"Richard": "frucht.gefluester", "Jorge": "luzdelosobjetos", "Catherine": "pocketplanetrepair"}
        for name, handle in handles.items():
            self.config[name]["handles"] = [handle]
        self.team.write_text(json.dumps(self.config))
        profiles = self.root.parent / "profiles"
        for handle in (*handles.values(), "inactive"):
            (profiles / handle / "posts" / "draft").mkdir(parents=True)
            for filename in ("post.md", "post.png", "post.webp", "private.json"):
                (profiles / handle / "posts" / "draft" / filename).touch()
        html = desk.build().read_text(encoding="utf-8")
        for name, handle in handles.items():
            panel = html.split(f'<section id="{name}"')[1].split("</section>")[0]
            self.assertEqual(panel.count('class="profile"'), 1)
            self.assertIn(f"../profiles/{handle}/index.html", panel)
            for filename in ("post.md", "post.png", "post.webp"):
                self.assertIn(f"../profiles/{handle}/posts/draft/{filename}", panel)
        self.assertNotIn("inactive", html)
        self.assertNotIn("private.json", html)

    def test_latest_available_shortcuts_and_legacy_project_files(self):
        self.write()
        profile = self.root.parent / "profiles" / "fruit.story"
        for file in ("posts/legacy/POST.md", "reels/old/PRODUKTION.md", "reels/guion/guion.md",
                     "posts/2026-12-17/post.webp", "posts/2026-12-18/post.md",
                     "reels/2026-12-17/storyboard.md", "reels/2026-12-18/storyboard.md"):
            path = profile / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        try:
            (profile / "posts/2026-12-18/post.png").symlink_to(self.file)
        except OSError:
            pass
        html = desk.build().read_text(encoding="utf-8")
        latest = html.split('<div class="latest">', 1)[1].split("</div>", 1)[0]
        for file in ("posts/2026-12-17/post.webp", "posts/2026-12-18/post.md", "reels/2026-12-18/storyboard.md"):
            self.assertIn(file, latest)
        for file in ("legacy/POST.md", "old/PRODUKTION.md", "guion/guion.md", "2026-12-17/storyboard.md"):
            self.assertNotIn(file, latest)
            self.assertIn(file, html)
        self.assertNotIn("/post.png", html)
