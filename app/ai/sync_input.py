"""Local media checks and multipart inputs for ElevenLabs LipSync."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .providers import AIError

MAX_BYTES = 3 * 1024**3
VIDEO = {".mp4": ("mov", "video/mp4"), ".mov": ("mov", "video/quicktime")}
AUDIO = {".wav": ("wav", "audio/wav"), ".mp3": ("mp3", "audio/mpeg"), ".m4a": ("mov", "audio/mp4")}


def _local(path: Path, formats: dict) -> Path:
    path = Path(path)
    if (path.suffix.lower() not in formats or str(path).startswith(("//", "\\\\"))
            or ":" in str(path).removeprefix(path.drive)):
        raise AIError(f"Bitte eine lokale Datei wählen ({', '.join(formats)}).")
    try:
        path = path.expanduser().absolute()
        if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
            raise AIError("LipSync benötigt eine nicht leere Datei mit höchstens 3 GiB.")
    except (OSError, RuntimeError):
        raise AIError("Die lokale Mediendatei ist nicht lesbar.") from None
    return path


def _run(tool: str, source: Path, *args: str) -> bytes:
    # Pin the demuxer and disable network protocols even for renamed playlists.
    demuxer, _ = (VIDEO | AUDIO)[source.suffix.lower()]
    command = [tool, "-v", "error", "-protocol_whitelist", "file", "-f", demuxer, "-i", str(source), *args]
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=True, timeout=180).stdout
    except FileNotFoundError:
        raise AIError(f"Für LipSync fehlt {tool}. Bitte FFmpeg installieren.") from None
    except (OSError, subprocess.SubprocessError):
        raise AIError(f"{tool} konnte die Mediendatei nicht verarbeiten.") from None


def _probe(path: Path) -> dict:
    raw = _run("ffprobe", path, "-of", "json", "-show_entries",
               "stream=codec_type,width,height,duration:stream_disposition=attached_pic:format=duration")
    tracks = {}
    try:
        data = json.loads(raw)
        for track in data["streams"]:
            kind = track.get("codec_type")
            if kind not in ("audio", "video") or track.get("disposition", {}).get("attached_pic"):
                continue
            seconds = float(track.get("duration", data.get("format", {}).get("duration")))
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError
            tracks.setdefault(kind, {**track, "seconds": seconds})
    except (TypeError, KeyError, ValueError, AttributeError):
        raise AIError("Die Laufzeit der Mediendatei ist ungültig.") from None
    return tracks


def _check_offset(audio: Path | None, offset: float) -> None:
    if not math.isfinite(offset) or not 0 <= offset < 3600 or (offset and audio is None):
        raise AIError("Ein Tonversatz erfordert eine separate Tonspur und einen gültigen Start ab 0 Sekunden.")


def inspect_media(video: Path, audio: Path | None, offset: float = 0.0) -> dict:
    """Check that the speech fits without shortening or retiming it."""
    _check_offset(audio, offset)
    video = _local(video, VIDEO)
    tracks = _probe(video)
    picture = tracks.get("video", {})
    width, height = picture.get("width", 0), picture.get("height", 0)
    if not all(type(v) is int and v > 0 for v in (width, height)):
        raise AIError("Eine lesbare Videospur fehlt.")
    limit = 900 if min(width, height) > 1080 or max(width, height) > 1920 else 3600
    if picture["seconds"] > limit:
        raise AIError(f"Für diese Auflösung sind höchstens {limit // 60} Minuten erlaubt.")
    if audio is not None:
        audio = _local(audio, AUDIO)
        tracks = _probe(audio)
        if "video" in tracks:
            raise AIError("Bitte eine reine Audiodatei als separate Tonspur angeben.")
    if "audio" not in tracks:
        raise AIError("Eine Tonspur fehlt. Bitte eine separate Audiodatei angeben.")
    seconds = tracks["audio"]["seconds"]
    if offset + seconds > picture["seconds"] + 1e-6:
        raise AIError("Die Tonspur einschließlich Startversatz ist länger als das Video.")
    return {"video_seconds": picture["seconds"], "audio_seconds": seconds, "offset": offset,
            "width": width, "height": height, "video_bytes": video.stat().st_size,
            "audio_bytes": audio.stat().st_size if audio else None}


@contextmanager
def upload_files(video: Path, audio: Path | None, offset: float = 0.0):
    """Open previously inspected files only for the lifetime of the request."""
    _check_offset(audio, offset)
    with ExitStack() as stack:
        video = _local(video, VIDEO)
        if audio is not None:
            audio = _local(audio, AUDIO)
            if offset:
                delayed = Path(stack.enter_context(TemporaryDirectory())) / "speech.wav"
                delay = f"aresample=48000,adelay={round(offset * 48000)}S:all=1"
                _run("ffmpeg", audio, "-n", "-map", "0:a:0", "-af", delay, "-map_metadata", "-1",
                     "-c:a", "pcm_s16le", "-fs", str(MAX_BYTES + 1), str(delayed))
                audio = _local(delayed, AUDIO)
        files = {}
        for name, path, formats in (("video", video, VIDEO), ("audio", audio, AUDIO)):
            if path is not None:
                ext = path.suffix.lower()
                try:
                    stream = stack.enter_context(path.open("rb"))
                except OSError:
                    raise AIError("Die Mediendatei konnte nicht zum Lesen geöffnet werden.") from None
                files[f"{name}_file"] = (name + ext, stream, formats[ext][1])
        yield files
