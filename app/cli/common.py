"""Terminal I/O and local authentication for the VS Code agent commands."""
from __future__ import annotations

import getpass
import json
import os
from pathlib import Path
import sys
import warnings


def content_summary(item: dict) -> dict:
    """Keep full text and generation prompts in the individual content detail."""
    return {key: value for key, value in item.items() if key not in {"body", "prompt"}}


def read_secret(label: str) -> str:
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError(f"{label} bitte im persönlichen VS-Code-Terminal verdeckt eingeben.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(f"{label}: ")
        except (getpass.GetPassWarning, EOFError):
            raise ValueError("Verdeckte Eingabe nicht möglich. Bitte ein interaktives Terminal öffnen.") from None


def show_credentials(credentials: dict) -> None:
    if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
        raise ValueError("Zugangsdaten lassen sich nur im persönlichen Terminal anzeigen.")
    print(json.dumps(credentials, ensure_ascii=False, indent=2), file=sys.stderr)


def _system_keyring():
    # Select a native backend explicitly. Third-party plugins can include plaintext stores.
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Backend
    elif sys.platform == "darwin":
        from keyring.backends.macOS import Keyring as Backend
    else:
        from keyring.backends.SecretService import Keyring as Backend
    return Backend()


def keyring_password(directory: Path, action: str, password: str | None = None):
    service_name = "social-account-manager"
    account = str(directory.resolve())
    try:
        backend = _system_keyring()
        if action == "get":
            return backend.get_password(service_name, account)
        if action == "set":
            backend.set_password(service_name, account, password)
        elif action == "forget" and backend.get_password(service_name, account) is not None:
            backend.delete_password(service_name, account)
    except Exception:
        raise ValueError("Systemschlüsselbund nicht erreichbar. Prüfe den Schlüsselbund der Desktop-Sitzung "
                         "oder übergib SOCIAL_MASTER_PASSWORD über die Prozessumgebung.") from None


def master_password(directory: Path) -> str:
    password = os.environ.get("SOCIAL_MASTER_PASSWORD")
    if password:
        return password
    try:
        password = keyring_password(directory, "get")
    except ValueError:
        if not sys.stdin.isatty():
            raise
    if password:
        return password
    if not sys.stdin.isatty():
        raise ValueError("Tresor gesperrt. Bitte im persönlichen VS-Code-Terminal 'python -m social vault connect' ausführen.")
    return read_secret("Master-Passwort")
