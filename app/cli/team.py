"""Operations for the three editorial avatars."""
from __future__ import annotations

from pathlib import Path
from ..core import quotas, team


def _handle(value):
    return value.removeprefix("@").lower()


def _run(service, args):
    action = args.command
    if action == "desk":
        from ..core.desk import build
        return {"index": str(build())}
    if action == "prompt":
        return {"prompt": team.prompt(args.avatar)}
    if action == "daily":
        from ..core.daily import run
        return run(avatar=args.avatar, day=args.day, execute=args.execute, images=args.images)
    if action == "status":
        return team.status(service)
    if action == "metrics":
        return team.metrics(service, sync=args.sync)
    if action == "browser":
        return service.open_account(team.account(service, args.handle)["id"])
    if action == "reserve":
        team.account(service, args.handle)
        return {"reservation": quotas.reserve(service.data_dir / "team", team.owner(args.handle),
                args.handle, asset=args.asset, kind=args.kind, story=args.story, part=args.part)}
    if action == "finish":
        quotas.finish(service.data_dir / "team", args.reservation, state=args.state, receipt=args.receipt)
        return {"state": args.state}
    if action == "vidu":
        from ..core.production import render
        return render(service, args.avatar, day=args.day, budget=args.credits)
    raise ValueError("Unbekannter Redaktionsbefehl.")


def register(groups):
    root = groups.add_parser("team", help="Mehrsprachige Redaktion mit einem TikTok-Kanal pro Sprache")
    commands = root.add_subparsers(dest="command", required=True)

    def command(name, help_text, *, local=False):
        parser = commands.add_parser(name, help=help_text, description=help_text)
        parser.set_defaults(run=_run, requires_vault=lambda args: not local)
        return parser

    command("desk", "Lokale Redaktionsübersicht aktualisieren", local=True)
    command("prompt", "Einsatzbereiten Rollenprompt anzeigen", local=True).add_argument("avatar", choices=team.LANGUAGES)
    day = command("daily", "Tagesauftrag planen und optional ausführen", local=True)
    day.add_argument("--avatar", choices=team.LANGUAGES, default="")
    day.add_argument("--day", default="", metavar="YYYY-MM-DD")
    day.add_argument("--execute", action="store_true", help="Codex-Aufträge zur Recherche und Erstellung starten")
    day.add_argument("--images", action="store_true", help="Mit --execute auch je ein PNG pro Redaktion generieren")
    vidu = command("vidu", "Zweiteiler prüfen, mit Credits einmalig beauftragen", local=True)
    vidu.add_argument("avatar", choices=team.LANGUAGES)
    vidu.add_argument("--day", default="", help="Datum des Tagesauftrags, ohne Datum die Pilotgeschichte")
    vidu.add_argument("--credits", type=int, default=0, help="Obergrenze der Kreditschätzung. 0 prüft nur lokal.")
    vidu.set_defaults(requires_vault=lambda args: args.credits > 0)
    command("status", "Kontostatus, Anmeldesperre und heutige Auslastung")
    command("metrics", "Lokalen Kennzahlenstand für die Analyse exportieren").add_argument("--sync", action="store_true")
    command("browser", "Bestätigtes Konto im Browser öffnen").add_argument("handle", type=_handle)
    reserve = command("reserve", "Vor einem manuellen Upload einen Platz reservieren")
    reserve.add_argument("handle", type=_handle)
    reserve.add_argument("kind", choices=("story", "image"))
    reserve.add_argument("asset", type=Path)
    reserve.add_argument("--story", default="")
    reserve.add_argument("--part", type=int, default=0)
    finish = command("finish", "Manuellen Upload quittieren oder nach Prüfung freigeben")
    finish.add_argument("reservation")
    finish.add_argument("state", choices=("submitted", "unknown", "released"))
    finish.add_argument("--receipt", default="")
