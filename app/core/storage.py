"""Password protected, authenticated local storage. No plaintext credentials on disk."""
from __future__ import annotations

import base64
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import uuid
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


class VaultError(ValueError):
    pass


class Vault:
    def __init__(self, directory: Path):
        self.directory = Path(directory).expanduser().resolve()
        self.path = self.directory / "vault.sqlite3"
        self._cipher: Fernet | None = None
        self._lock = threading.RLock()

    @property
    def initialized(self) -> bool:
        if not self.path.exists():
            return False
        try:
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True)) as db:
                return db.execute("SELECT 1 FROM metadata WHERE key='verifier'").fetchone() is not None
        except sqlite3.DatabaseError as exc:
            raise VaultError("Der Tresor ist beschädigt oder keine gültige Datenbank.") from exc

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _derive(password: str, salt: bytes) -> Fernet:
        key = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode("utf-8"))
        return Fernet(base64.urlsafe_b64encode(key))

    def setup(self, password: str) -> None:
        if len(password) < 12:
            raise VaultError("Das Master-Passwort muss mindestens 12 Zeichen lang sein.")
        with self._lock:
            if self.initialized:
                raise VaultError("Ein Tresor besteht bereits. Bitte entsperren.")
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.directory.chmod(0o700)
            salt = secrets.token_bytes(16)
            cipher = self._derive(password, salt)
            with self._connect() as db:
                db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value BLOB NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, id TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(kind,id))")
                db.execute("INSERT INTO metadata VALUES ('salt', ?)", (salt,))
                db.execute("INSERT INTO metadata VALUES ('verifier', ?)", (cipher.encrypt(b"social-vault-v1"),))
            self.path.chmod(0o600)
            self._cipher = cipher

    def unlock(self, password: str) -> None:
        with self._lock:
            if not self.initialized:
                raise VaultError("Bitte zuerst einen neuen Tresor anlegen.")
            with self._connect() as db:
                meta = dict(db.execute("SELECT key,value FROM metadata"))
            try:
                cipher = self._derive(password, meta["salt"])
                if cipher.decrypt(meta["verifier"]) != b"social-vault-v1":
                    raise InvalidToken
            except (InvalidToken, KeyError, ValueError) as exc:
                raise VaultError("Falsches Master-Passwort oder beschädigter Tresor.") from exc
            self._cipher = cipher

    def close(self) -> None:
        with self._lock:
            self._cipher = None

    def _require_cipher(self) -> Fernet:
        if self._cipher is None:
            raise VaultError("Der Tresor ist gesperrt.")
        return self._cipher

    def _decode(self, kind: str, record_id: str, payload: bytes) -> dict:
        try:
            obj = json.loads(self._require_cipher().decrypt(payload))
            if obj["kind"] != kind or obj["id"] != record_id:
                raise InvalidToken
            return obj["value"]
        except (InvalidToken, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise VaultError("Die Integritätsprüfung eines Tresoreintrags ist fehlgeschlagen.") from exc

    def get(self, kind: str, record_id: str) -> dict:
        with self._lock:
            self._require_cipher()
            with self._connect() as db:
                row = db.execute("SELECT payload FROM records WHERE kind=? AND id=?", (kind, record_id)).fetchone()
            if row is None:
                raise ValueError("Eintrag nicht gefunden.")
            return self._decode(kind, record_id, row[0])

    def list(self, kind: str) -> list[dict]:
        with self._lock:
            self._require_cipher()
            with self._connect() as db:
                rows = db.execute("SELECT id,payload FROM records WHERE kind=? ORDER BY rowid", (kind,)).fetchall()
            return [self._decode(kind, record_id, payload) for record_id, payload in rows]

    def put(self, kind: str, value: dict[str, Any], record_id: str | None = None) -> dict:
        with self._lock:
            record_id = record_id or value.get("id") or uuid.uuid4().hex
            value = {**value, "id": record_id}
            payload = self._require_cipher().encrypt(json.dumps({"kind": kind, "id": record_id, "value": value}, ensure_ascii=False).encode())
            with self._connect() as db:
                db.execute("INSERT INTO records VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload", (kind, record_id, payload))
            return value

    def delete(self, kind: str, record_id: str) -> None:
        with self._lock:
            self._require_cipher()
            with self._connect() as db:
                db.execute("DELETE FROM records WHERE kind=? AND id=?", (kind, record_id))

    def clear(self, kind: str) -> None:
        with self._lock:
            self._require_cipher()
            with self._connect() as db:
                db.execute("DELETE FROM records WHERE kind=?", (kind,))


def private_write(path: Path, text: str) -> None:
    """Replace a UTF-8 file atomically, with private permissions from creation."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
