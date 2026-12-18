"""Offline tests for historical requests and the three single-account teams."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from social.app.channels.browser import BrowserAssistant
from social.app.core import onboarding, quotas, team


HANDLE = "studio.test"
TEAM = {
    "Richard": {"language": "de", "handles": [HANDLE]},
    "Jorge": {"language": "es", "handles": ["luz"]},
    "Catherine": {"language": "en", "handles": ["cloud"]},
}


class OnboardingTests(unittest.TestCase):
    def test_progress_only_reads_unfinished_requests_and_returns_public_fields(self):
        service = Mock(spec_set=["vault"])
        rows = [{"handle": "legacy", "state": state, "updated_at": "2026-03-20",
                 "id": "private", "email_id": "private", "other": "sensitive"}
                for state in ("waiting", "paused", "uncertain", "confirmed")]
        service.vault.list.return_value = deepcopy(rows)
        expected = [{"handle": "legacy", "state": state, "updated_at": "2026-03-20"}
                    for state in ("waiting", "paused", "uncertain")]
        self.assertEqual(onboarding.progress(service), {"pending": expected})
        self.assertEqual(service.mock_calls, [call.vault.list("team_invite")])
        self.assertEqual(service.vault.list.return_value, rows)

    def test_no_prior_requests(self):
        service = Mock(spec_set=["vault"])
        service.vault.list.return_value = []
        self.assertEqual(onboarding.progress(service), {"pending": []})
        self.assertEqual(service.mock_calls, [call.vault.list("team_invite")])


class TeamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.agents = self.tmp / ".agents"
        self.agents.mkdir()
        self.mapping = self.agents / "team.json"
        self.mapping.write_text(json.dumps(TEAM))
        self.enterContext(patch.object(team, "AGENTS", self.agents))
        self.enterContext(patch.object(team, "MANAGER", self.agents))
        self.account = {"id": "test", "name": "@Studio.Test", "platform": "tiktok", "status": "active"}
        self.accounts = [self.account]
        self.service = Mock(data_dir=self.tmp / "data")
        self.service.list_accounts.return_value = self.accounts
        self.service.vault.list.side_effect = {"team_invite": [], "account": self.accounts}.__getitem__

    def test_roster_requires_one_unique_handle_per_language_and_renders_prompt(self):
        self.assertEqual(team.owner("@STUDIO.TEST"), "Richard")
        self.assertEqual(team.owner("unknown", required=False), "")
        intro = self.agents / "Richard" / "memory"
        intro.mkdir(parents=True)
        (intro / "INTRO.md").write_text("Einleitung")
        (self.agents / "SUB_ROLE.md").write_text("$avatar $language $handles $intro")
        self.assertEqual(team.prompt("Richard"), "Richard de @studio.test Einleitung")
        for invalid in ({"handles": []}, {"handles": ["a", "b"]}, {"handles": ["luz"]},
                        {"handles": ["../path"]}, {"handles": ["a..b"]}, {"language": "es"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                data = deepcopy(TEAM)
                data["Richard"].update(invalid)
                self.mapping.write_text(json.dumps(data))
                team.roster()

    def test_status_is_scoped_to_one_profile_and_its_daily_quota(self):
        self.accounts.append({"name": "other", "platform": "tiktok", "status": "active"})
        self.accounts.append({"name": "luz", "platform": "instagram", "status": "active"})
        asset = self.tmp / "draft"
        asset.write_bytes(b"test")
        quotas.reserve(self.service.data_dir / "team", "Richard", HANDLE, kind="image",
                       story="", part=0, asset=asset)
        status = team.status(self.service)
        self.assertEqual(status["onboarding"], {"pending": []})
        self.assertEqual(status["avatars"]["Richard"]["accounts"], {HANDLE: "active"})
        self.assertEqual(status["avatars"]["Richard"]["today"], {"stories": 0, "images": 1})
        self.assertEqual(status["avatars"]["Jorge"]["accounts"], {"luz": "draft"})
        self.assertEqual(status["avatars"]["Jorge"]["today"]["images"], 0)

    def test_account_normalizes_handle_and_rejects_pending_or_ambiguous_mappings(self):
        self.assertEqual(team.account(self.service, "@STUDIO.TEST")["id"], "test")
        self.account["status"] = "pending"
        with self.assertRaises(ValueError):
            team.account(self.service, HANDLE)
        self.account["status"] = "active"
        self.accounts.append({**self.account, "id": "second", "name": HANDLE})
        with self.assertRaises(ValueError):
            team.account(self.service, HANDLE)

    def test_existing_qr_account_requires_manual_login_and_skips_autofill(self):
        self.account["login_method"] = "qr"
        assistant = BrowserAssistant(self.tmp)
        self.addCleanup(assistant.close)
        assistant._browser = Mock()
        assistant._browser.new_context.return_value.pages = []
        with patch("social.app.channels.browser._wait_for_inputs") as autofill:
            result = assistant.open("social", team.account(self.service, HANDLE))
        self.assertEqual(result["url"], "https://www.tiktok.com/login/qrcode")
        self.assertEqual(result["status"], "needs_action")
        self.assertIn("QR", result["message"])
        autofill.assert_not_called()

    def test_ambiguous_profiles_are_flagged_without_sync(self):
        self.account.update(access_token="secret", stats={"views": 42})
        self.accounts.append({**self.account, "id": "second", "name": HANDLE})
        status = team.status(self.service)
        self.assertEqual(status["avatars"]["Richard"]["accounts"][HANDLE], "ambiguous")
        self.assertEqual(team.metrics(self.service, sync=True)["Richard"][HANDLE], "ambiguous")
        self.service.sync_account.assert_not_called()
        text = (self.agents / "Richard" / "work" / "metrics.json").read_text()
        self.assertNotIn("views", text)
        self.assertNotIn("secret", text)

    def test_metrics_filter_secrets_and_mark_failed_sync_stale(self):
        self.account.update(stats={"followers": 20, "label": "private", "flag": True},
                            posts=[{"stats": {"views": 42}, "caption": "private"}], last_synced_at="2026-03-20")
        self.service.sync_account.side_effect = ValueError("private")
        self.assertEqual(team.metrics(self.service, sync=True)["Richard"][HANDLE], "no_api")
        self.service.sync_account.assert_not_called()
        self.account["access_token"] = "test-secret"
        self.assertEqual(team.metrics(self.service, sync=True)["Richard"][HANDLE], "stale")
        self.service.sync_account.assert_called_once_with("test")
        text = (self.agents / "Richard" / "work" / "metrics.json").read_text()
        self.assertEqual(json.loads(text), {HANDLE: {"state": "stale", "last_synced_at": "2026-03-20",
            "stats": {"followers": 20}, "posts": [{"views": 42}]}})
        self.assertNotIn("private", text)
        self.assertNotIn("test-secret", text)
