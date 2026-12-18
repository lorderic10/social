"""Local TikTok submission limits shared by the accounts of each avatar."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime
from hashlib import file_digest, sha256
from pathlib import Path
import re
import sqlite3
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


STORY_LIMIT = 2
IMAGE_LIMIT = 5


def _day(now: datetime | None) -> str:
    # Naive test times denote local wall time in Berlin.
    try:
        berlin = ZoneInfo("Europe/Berlin")
    except ZoneInfoNotFoundError:
        raise ValueError("Zeitzone Europe/Berlin fehlt. Bitte tzdata installieren.") from None
    if now is None:
        now = datetime.now(berlin)
    elif now.tzinfo is not None:
        now = now.astimezone(berlin)
    return now.date().isoformat()


def _key(name: str) -> str:
    name = name.strip().removeprefix("@").strip().casefold()
    if not name or name.startswith("@"):
        raise ValueError("Avatar und Kontoname müssen angegeben werden.")
    return name


def _path(root: Path) -> Path:
    path = root / "quotas.sqlite3"
    if root.is_symlink() or path.is_symlink():
        raise ValueError("Die Ablage für Tageslimits darf kein symbolischer Link sein.")
    return path


@contextmanager
def _ledger(root: Path):
    path = _path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        path.chmod(0o600)
        # Serialize the quota and sequence checks with the subsequent write.
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS reservations (
            token TEXT PRIMARY KEY, day TEXT NOT NULL, avatar TEXT NOT NULL,
            handle TEXT NOT NULL, story TEXT NOT NULL, part INTEGER NOT NULL,
            digest TEXT NOT NULL, state TEXT NOT NULL, receipt_hash TEXT
        )""")
        yield db


def _usage(db, avatar, day):
    # A nonempty slug identifies a story. Each other row is one image.
    stories = set()
    images = 0
    for handle, story in db.execute(
        "SELECT handle, story FROM reservations WHERE avatar=? AND day=? AND state!='released'",
        (avatar, day),
    ):
        if story:
            stories.add((handle, story))
        else:
            images += 1
    return stories, images


def summary(root: Path, avatar: str, now: datetime | None = None) -> dict:
    """Include pending and uncertain submissions in the daily counts."""
    avatar = _key(avatar)
    path = _path(root)
    empty = {"stories": 0, "images": 0}
    if not path.exists():
        return empty
    with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=15)) as db:
        # A concurrent first reservation may not have committed its schema yet.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
            return empty
        stories, images = _usage(db, avatar, _day(now))
        return {"stories": len(stories), "images": images}


def reserve(root: Path, avatar: str, handle: str, *, kind: str, story: str, part: int,
            asset: Path, now: datetime | None = None) -> str:
    """Reserve before sending. A crash leaves the reservation in place."""
    avatar, handle = _key(avatar), _key(handle)
    story = story.strip().casefold()
    if kind == "story":
        if not re.fullmatch(r"[a-z0-9_][a-z0-9_.-]{0,99}", story):
            raise ValueError("Bitte einen gültigen Story-Slug angeben.")
        if type(part) is not int or part < 1:
            raise ValueError("Story-Teile beginnen mit 1.")
    elif kind == "image":
        if story or type(part) is not int or part not in (0, 1):
            raise ValueError("Pro Einreichung ist genau ein Bild ohne Story zulässig.")
        part = 0
    else:
        raise ValueError("Bitte 'story' oder 'image' angeben.")
    with asset.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()

    with _ledger(root) as db:
        day = _day(now)
        if db.execute("SELECT 1 FROM reservations WHERE handle=? AND digest=? AND state!='released'",
                      (handle, digest)).fetchone():
            raise ValueError("Diese Datei ist für das Konto bereits reserviert oder eingereicht.")
        stories, images = _usage(db, avatar, day)
        if kind == "story":
            if (handle, story) not in stories and len(stories) >= STORY_LIMIT:
                raise ValueError(f"Tageslimit von {STORY_LIMIT} Storys pro Avatar erreicht.")
            # Sequence and duplicate checks span days, even when today's quota reset.
            last = db.execute(
                "SELECT part, state FROM reservations WHERE handle=? AND story=? AND state!='released' "
                "ORDER BY part DESC LIMIT 1", (handle, story),
            ).fetchone()
            if last and last[1] != "submitted":
                raise ValueError("Der vorherige Story-Teil ist noch ungeklärt.")
            expected = last[0] + 1 if last else 1
            if part != expected:
                raise ValueError(f"Als Nächstes ist Story-Teil {expected} zulässig.")
        elif images >= IMAGE_LIMIT:
            raise ValueError(f"Tageslimit von {IMAGE_LIMIT} Bildern pro Avatar erreicht.")
        token = uuid.uuid4().hex
        db.execute(
            "INSERT INTO reservations (token, day, avatar, handle, story, part, digest, state) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'reserved')",
            (token, day, avatar, handle, story, part, digest),
        )
        return token


def finish(root: Path, token: str, *, state: str, receipt: str = "") -> None:
    """Only release after verifying that no submission occurred."""
    if state not in ("submitted", "unknown", "released"):
        raise ValueError("Ungültiger Reservierungsstatus.")
    with _ledger(root) as db:
        row = db.execute("SELECT state FROM reservations WHERE token=?", (token,)).fetchone()
        if not row:
            raise ValueError("Reservierung nicht gefunden.")
        if row[0] == state:
            return
        if row[0] not in ("reserved", "unknown"):
            raise ValueError("Die Reservierung ist bereits abgeschlossen.")
        # Never persist raw provider responses or credentials in this ledger.
        receipt_hash = sha256(receipt.encode()).hexdigest() if receipt else None
        db.execute("UPDATE reservations SET state=?, receipt_hash=? WHERE token=?",
                   (state, receipt_hash, token))
