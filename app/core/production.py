"""Review and submit one explicit, bounded Vidu story. The ledger lives in the vault."""
from __future__ import annotations

from datetime import date
import hashlib
import json

from . import profiles, team


def _clips(avatar: str, day: str) -> list:
    if avatar not in team.roster() or (day and day != date.fromisoformat(day).isoformat()):
        raise ValueError("Unbekannte Redaktion oder ungültiger Tag.")
    source = profiles._checked(team.AGENTS / avatar / "work" / day / "vidu.json")
    rows = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not 2 <= len(rows) <= 8:
        raise ValueError("Pro Produktion sind zwei bis acht Teile möglich.")
    for index, row in enumerate(rows, 1):
        if (not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                for k in ("handle", "story", "prompt")) or type(row.get("part")) is not int
                or row["part"] != index or type(row.get("duration")) is not int
                or (row["handle"], row["story"]) != (rows[0]["handle"], rows[0]["story"])
                or team.owner(row["handle"]) != avatar or row["handle"] not in team.roster()[avatar]["handles"]):
            raise ValueError("Die Videoaufträge passen nicht zum Avatar oder zur Reihenfolge.")
        profiles._name(row["story"])
    return rows


def render(service, avatar: str, *, day: str = "", budget: int = 0) -> dict:
    if type(budget) is not int or budget < 0:
        raise ValueError("Ungültiges Vidu-Budget.")
    rows = _clips(avatar, day)
    handle, story = rows[0]["handle"], rows[0]["story"]
    account_id = team.account(service, handle)["id"] if budget else ""
    requests = [dict(kind="video", provider="vidu", account_id=account_id, prompt=row["prompt"],
                     duration=row["duration"], resolution="540p", off_peak=True, audio=True) for row in rows]
    previews = [service.generate_content(**req, dry_run=True)["video_options"] for req in requests]
    total = sum(v["estimated_credits"] for v in previews)
    result = {"avatar": avatar, "handle": handle, "story": story, "dry_run": not budget,
              "estimated_credits": total, "clips": previews}
    if not budget:
        return result
    if budget < total:
        raise ValueError(f"Vidu-Schätzung von {total} Credits liegt über dem Auftragsbudget.")
    if not service.get_settings()["providers"]["vidu"].get("has_key"):
        raise ValueError("Kein Vidu-Schlüssel hinterlegt.")
    # Never resubmit the same story/part on timeout, a changed prompt or a process crash.
    jobs = {r["part"]: r for r in service.vault.list("team_video")
            if r["handle"] == handle and r["story"] == story}
    completed = []
    for row, req in zip(rows, requests):
        part = row["part"]
        digest = hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()
        if part in jobs:
            job = jobs[part]
            if job["digest"] != digest or not job.get("content_id"):
                raise ValueError(f"Teil {part} geändert oder Übermittlung unklar. Erst im Anbieter-Dashboard prüfen.")
            item = service.get_content(job["content_id"])
        else:
            job = service.vault.put("team_video", {"handle": handle, "story": story, "part": part, "digest": digest})
            item = service.generate_content(**req)
            service.vault.put("team_video", {**job, "content_id": item["id"]})
        completed.append({"part": part, "content_id": item["id"], "status": item["status"]})
        if item["status"] in ("failed", "error", "cancelled"):
            break
    return {**result, "jobs": completed}
