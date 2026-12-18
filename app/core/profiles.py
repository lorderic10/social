"""Local profile folders and non-destructive copies of managed media."""
from __future__ import annotations

from hashlib import file_digest
from io import BytesIO
import os
from pathlib import Path, PureWindowsPath
import re
import shutil


ROOT = Path(__file__).resolve().parents[2] / "profiles"


def _name(value: str) -> str:
    if (not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}", value)
            or ".." in value or value.endswith(".") or PureWindowsPath(value).is_reserved()):
        raise ValueError("Ungültiger Name. Erlaubt sind Buchstaben, Ziffern, Unterstriche, Bindestriche und Punkte.")
    return value


def _checked(path: Path) -> Path:
    # Check ancestors too, e.g. a legacy reel link pointing into a different profile.
    if path.is_symlink() or path.resolve() != path.absolute():
        raise ValueError("Symbolische Links und Pfadwechsel sind in der Profilablage unzulässig.")
    return path


def _create(path: Path, source) -> None:
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            shutil.copyfileobj(source, stream, length=1024**2)
    except OSError:
        path.unlink(missing_ok=True)
        raise


def _picture(path: Path) -> bytes:
    from PIL import Image

    source = _checked(path.expanduser())
    if not source.is_file():
        raise ValueError("Die Profilbilddatei existiert nicht.")
    limit = 30 * 1024**2
    with source.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Bitte eine lokale Bilddatei bis 30 MiB auswählen.")
    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as image:
            image.load()
            if image.format == "PNG":
                return data
            png = BytesIO()
            image.convert("RGB").save(png, "PNG")
            return png.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Bitte ein gültiges PNG oder JPEG als Profilbild auswählen.") from None


def init_profile(handle: str, picture: Path | None = None) -> Path:
    handle = _name(handle.removeprefix("@"))
    data = _picture(picture) if picture is not None else None
    folder = ROOT / handle
    for path in (ROOT, folder, folder / "reels", folder / "posts"):
        _checked(path).mkdir(mode=0o700, exist_ok=True)
    avatar = _checked(folder / "profile.png")
    if data is not None:
        if not avatar.exists():
            _create(avatar, BytesIO(data))
        elif not avatar.is_file() or avatar.stat().st_size != len(data) or avatar.read_bytes() != data:
            raise ValueError("profile.png ist bereits mit anderem Inhalt vorhanden.")
    files = {
        "posts/.gitkeep": "",
        "reels/.gitkeep": "",
        "bio.txt": "",
        "README.md": f"# @{handle}\n\n[Profilvorschau](index.html) · [Bio](bio.txt) · [Reels](reels/) · [Posts](posts/)\n",
        "index.html": f"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>@{handle} · Profil</title>
<style>
body{{margin:10vh auto;padding:1rem;max-width:48rem;font:1.1rem/1.5 system-ui;color:#30122f;background:#fff9ec}}
h1{{overflow-wrap:anywhere}}a{{color:#8e2144}}object{{border-radius:50%;object-fit:cover}}
</style>
<main>
<object type="image/png" data="profile.png" width="128" height="128">Profilentwurf</object>
<h1>@{handle}</h1>
<nav><a href="bio.txt">Bio</a> · <a href="reels/">Reels</a> · <a href="posts/">Posts</a></nav>
</main>
</html>
""",
    }
    for filename, text in files.items():
        target = _checked(folder / filename)
        if not target.exists():
            _create(target, BytesIO(text.encode("utf-8")))
        elif not target.is_file():
            raise ValueError(f"{filename} muss eine reguläre Datei sein.")
    return folder


def _media(path: str, root: Path) -> Path:
    source = _checked(Path(path))
    if not source.is_relative_to(root) or not source.is_file():
        raise ValueError("Keine lokale Datei im Medienordner des Tresors gefunden.")
    return source


def _missing(source: Path, target: Path) -> bool:
    if not _checked(target).exists():
        return True
    if target.is_file() and not target.samefile(source):
        with source.open("rb") as original, target.open("rb") as copy:
            if file_digest(original, "sha256").digest() == file_digest(copy, "sha256").digest():
                return False
    raise ValueError(f"{target.name} ist bereits belegt. Bitte einen anderen Dateistamm wählen.")


def export_content(service, content_id: str, *, reel: str | None = None, post: str | None = None,
                   name: str | None = None) -> dict:
    if (reel is None) == (post is None):
        raise ValueError("Bitte entweder --reel oder --post angeben.")
    slug = _name(reel if reel is not None else post)
    record = service.get_content(content_id)
    account_id = record.get("account_id")
    account = next((a for a in service.list_accounts() if a["id"] == account_id), None)
    if not account_id or not account:
        raise ValueError("Dem Inhalt ist kein vorhandenes Konto zugeordnet.")
    media = service.data_dir / "media"
    source = _media(record.get("path") or "", media)
    if not re.fullmatch(r"\.[a-zA-Z0-9]{1,10}", source.suffix):
        raise ValueError("Die Mediendatei hat keine gültige Dateiendung.")
    stem = _name(source.stem if name is None else name)
    sources = {"path": source}
    if record.get("timing_path"):
        timing = _media(record["timing_path"], media)
        if timing.suffix.lower() != ".json" or source.suffix.lower() == ".json":
            raise ValueError("Die Zeitmarken benötigen eine eigene JSON-Datei.")
        sources["timing_path"] = timing

    profile = init_profile(account.get("username") or account["name"])
    folder = _checked(profile / ("reels" if reel is not None else "posts") / slug)
    folder.mkdir(mode=0o700, exist_ok=True)
    targets = {"path": folder / (stem + source.suffix), "timing_path": folder / (stem + ".json")}
    # Check both names before copying either file.
    pending = [key for key, path in sources.items() if _missing(path, targets[key])]
    for key in pending:
        with sources[key].open("rb") as stream:
            _create(targets[key], stream)
    return {"handle": profile.name, **{key: str(targets[key]) for key in sources}}
