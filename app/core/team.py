"""One authoritative map between editorial identities and TikTok profiles."""
from __future__ import annotations

import json
from pathlib import Path
import re
from string import Template

from . import profiles, quotas
from .storage import private_write

AGENTS = Path(__file__).resolve().parents[2] / ".agents"
MANAGER = AGENTS / "skills" / "social-account-manager"
LANGUAGES = {"Richard": "de", "Jorge": "es", "Catherine": "en"}


def roster() -> dict:
    entries = json.loads((AGENTS / "team.json").read_text(encoding="utf-8"))
    seen = set()
    if not isinstance(entries, dict) or set(entries) != set(LANGUAGES):
        raise ValueError("Die drei Redaktionsrollen fehlen in team.json.")
    for name, row in entries.items():
        if not isinstance(row, dict) or row.get("language") != LANGUAGES[name]:
            raise ValueError(f"Falsche Sprachzuordnung für {name}.")
        handles = row.get("handles")
        if not isinstance(handles, list) or len(handles) != 1:
            raise ValueError(f"{name} braucht genau ein Konto.")
        for handle in handles:
            if (not isinstance(handle, str) or not re.fullmatch(r"[a-z0-9_][a-z0-9._]{0,23}", handle)
                    or handle.endswith(".") or ".." in handle or handle in seen):
                raise ValueError(f"Ungültiges oder doppelt zugeordnetes Konto für {name}.")
            seen.add(handle)
    return entries


def owner(handle: str, *, required=True) -> str:
    for name, cfg in roster().items():
        if handle.removeprefix("@").casefold() in cfg["handles"]:
            return name
    if required:
        raise ValueError("Kein zugeordnetes TikTok-Konto.")
    return ""


def prompt(avatar: str) -> str:
    cfg = roster().get(avatar)
    if not cfg:
        raise ValueError("Unbekannte Redaktion.")
    intro = profiles._checked(AGENTS / avatar / "memory" / "INTRO.md")
    return Template((MANAGER / "SUB_ROLE.md").read_text(encoding="utf-8")).substitute(
        avatar=avatar, language=cfg["language"], handles=", ".join("@"+h for h in cfg["handles"]),
        intro=intro.read_text(encoding="utf-8").strip())


def _accounts(rows):
    result = {}
    for row in rows:
        if row["platform"] == "tiktok":
            key = row["name"].removeprefix("@").casefold()
            result[key] = row if key not in result else {"status": "ambiguous"}
    return result


def account(service, handle: str) -> dict:
    handle = handle.removeprefix("@").casefold()
    owner(handle)
    row = _accounts(service.list_accounts()).get(handle)
    if not row or row.get("status") != "active":
        raise ValueError(f"@{handle} ist noch kein eindeutig bestätigtes TikTok-Konto.")
    return row


def status(service) -> dict:
    from .onboarding import progress
    accounts = _accounts(service.list_accounts())
    result = {}
    for avatar, cfg in roster().items():
        result[avatar] = {"accounts": {h: accounts.get(h, {}).get("status", "draft") for h in cfg["handles"]},
                          "today": quotas.summary(service.data_dir / "team", avatar)}
    return {"avatars": result, "onboarding": progress(service)}


def metrics(service, *, sync=False) -> dict:
    """Supply private editorial jobs with numeric KPIs only, never raw profile data."""
    result = {}
    accounts = _accounts(service.vault.list("account"))
    def numbers(row):
        return {k: v for k, v in (row.get("stats") or {}).items() if type(v) in (float, int)}
    for avatar, cfg in roster().items():
        data = {}
        for h in cfg["handles"]:
            row = accounts.get(h)
            if not row or row["status"] not in ("active", "ambiguous"):
                continue
            if row["status"] == "ambiguous":
                data[h] = {"state": "ambiguous"}
                continue
            state = "stored" if row.get("access_token") else "no_api"
            if sync and row.get("access_token"):
                try:
                    row = service.sync_account(row["id"])
                    state = "synced"
                except (ValueError, RuntimeError, OSError):
                    state = "stale"
            data[h] = {"state": state, "last_synced_at": row.get("last_synced_at"),
                       "stats": numbers(row), "posts": [numbers(p) for p in row.get("posts", [])[:40]]}
        path = profiles._checked(AGENTS / avatar / "work" / "metrics.json")
        private_write(path, json.dumps(data, ensure_ascii=False, indent=2))
        result[avatar] = {h: row["state"] for h, row in data.items()}
    return result
