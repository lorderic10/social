"""Local command interface used by the account manager in the editor."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from .common import keyring_password, master_password, read_secret


def _parser():
    from . import accounts, audio, content, profiles, team

    parser = argparse.ArgumentParser(
        prog="python -m social",
        description="Werkzeuge für den Accountmanager im VS-Code-Chat. Bedienung und Beispiele: social/USAGE.md",
    )
    parser.add_argument("--data-dir", type=Path, help="Abweichender Tresorordner (auch SOCIAL_DATA_DIR)")
    parser.add_argument("--check", action="store_true", help="Installation der Agentenwerkzeuge prüfen")
    groups = parser.add_subparsers(dest="group", metavar="GRUPPE")
    vault = groups.add_parser("vault", help="Tresor im VS-Code-Terminal einrichten und für den Agenten entsperren")
    commands = vault.add_subparsers(dest="action", required=True)
    for name, description in (
        ("status", "Speicherort und Einrichtungsstatus ohne Entsperren anzeigen"),
        ("connect", "Tresor öffnen oder anlegen und das Master-Passwort für den Chat im Systemschlüsselbund speichern"),
        ("init", "Neuen Tresor mit Master-Passwort anlegen"),
        ("forget", "Gespeichertes Master-Passwort aus dem Systemschlüsselbund entfernen"),
    ):
        commands.add_parser(name, help=description, description=description)
    accounts.register(groups)
    content.register(groups)
    profiles.register(groups)
    audio.register(groups)
    team.register(groups)
    return parser


def _configure_vault(service, action):
    if action == "forget":
        keyring_password(service.data_dir, "forget")
        return {"remembered": False}
    exists = service.initialized
    if exists and action == "init":
        raise ValueError("Ein Tresor besteht bereits. Für den VS-Code-Chat 'vault connect' verwenden.")
    password = os.environ.get("SOCIAL_MASTER_PASSWORD")
    if not password:
        if action == "connect" and sys.stdin.isatty():
            print(f"Der Systemschlüsselbund speichert das Master-Passwort für den Tresor in {service.data_dir}.",
                  file=sys.stderr)
        password = read_secret("Master-Passwort" if exists else "Neues Master-Passwort")
        if not exists and password != read_secret("Neues Master-Passwort wiederholen"):
            raise ValueError("Die Master-Passwörter stimmen nicht überein.")
    if exists:
        service.unlock(password)
    else:
        service.setup(password)
    if action == "connect":
        try:
            keyring_password(service.data_dir, "set", password)
        except ValueError as exc:
            raise ValueError(f"Tresor vorhanden. Das Hinterlegen für den Chat ist fehlgeschlagen. {exc}") from None
    return {"data_dir": str(service.data_dir), "initialized": True, "remembered": action == "connect"}


def _wait_for_browser(service):
    if not service.has_open_windows():
        return
    print("Schließe die Anbieterfenster nach der Eingabe. Strg+C beendet die Browserhilfe.", file=sys.stderr, flush=True)
    while service.has_open_windows():
        time.sleep(0.5)


def _output(value):
    print(json.dumps({"ok": True} if value is None else value, ensure_ascii=False, indent=2), flush=True)


def _execute(args):
    from filelock import FileLock, Timeout
    from ..core.service import AppService, default_data_dir

    service = AppService(args.data_dir or default_data_dir())
    try:
        if args.group == "vault" and args.action == "status":
            _output({"data_dir": str(service.data_dir), "initialized": service.initialized})
            return 0
        if hasattr(args, "requires_vault") and not args.requires_vault(args):
            result = args.run(service, args)
            _output(result)
            return int(isinstance(result, dict) and result.get("ok") is False)
        if args.group != "vault" and not service.initialized:
            raise ValueError("Tresor fehlt. Bitte im persönlichen VS-Code-Terminal 'python -m social vault connect' ausführen.")
        service.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Each CLI call has its own AppService. Serialize multi-step operations such
        # as checking a pending publication and uploading it to the same channel.
        with FileLock(service.data_dir / ".command.lock", mode=0o600, timeout=5):
            if args.group == "vault":
                result = _configure_vault(service, args.action)
            else:
                service.unlock(master_password(service.data_dir))
                result = args.run(service, args)
        _output(result)
        _wait_for_browser(service)
        return 0
    except Timeout:
        raise ValueError("Der Tresor wird gerade von einem anderen Social-Befehl verwendet. Bitte dessen Abschluss abwarten.") from None
    finally:
        service.close()


def main(argv=None) -> int:
    try:
        parser = _parser()
        args = parser.parse_args(argv)
        if args.check:
            if args.group:
                parser.error("--check ist ein eigenständiger Aufruf.")
            from filelock import FileLock
            from PIL import Image
            import keyring
            import msal
            from ..ai.client import PROVIDERS
            from ..ai import elevenlabs
            from ..channels.browser import EMAIL_PROVIDERS, SOCIAL_PROVIDERS
            from ..channels.integrations import SocialAPI
            from ..core.service import AppService
            print(f"Bereit: {len(EMAIL_PROVIDERS)} Mailanbieter, {len(SOCIAL_PROVIDERS)} Social-Plattformen, {len(PROVIDERS)} KI-Anbieter.")
            return 0
        if not args.group:
            parser.print_help()
            return 0
        return _execute(args)
    except ImportError as exc:
        print(f"Abhängigkeit fehlt: {exc}. Verwende die Projektumgebung aus social/USAGE.md.", file=sys.stderr)
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
    except KeyboardInterrupt:
        return 130
    return 1
