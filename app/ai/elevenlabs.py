"""ElevenLabs audio synthesis, character timing and asynchronous video lip sync."""
from __future__ import annotations

import base64
import json
import math
from pathlib import Path
import re

from .client import AIClient
from .providers import AIError, DIALOGUE_MODELS, ELEVEN_MUSIC, ELEVEN_SFX, ELEVEN_SYNC, PROVIDERS, SPEECH_LIMITS
from .sync_input import MAX_BYTES as SYNC_LIMIT, upload_files

DEFAULT_VOICE_MODEL = PROVIDERS["elevenlabs"]["default_model"]
MP3 = {"output_format": "mp3_44100_128"}
MAX_AUDIO = 64 * 1024 * 1024


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", value):
        raise AIError("Ungültige Stimmen- oder Auftrags-ID für ElevenLabs.")
    return value


def subscription(client: AIClient) -> dict:
    data = client._json("GET", "/v1/user/subscription")
    count, limit = data.get("character_count"), data.get("character_limit")
    if any(type(n) is not int or n < 0 for n in (count, limit)):
        raise AIError("ElevenLabs hat keine gültigen Angaben zum Verbrauch geliefert.")
    return {"provider": "elevenlabs", "character_count": count, "character_limit": limit,
            "remaining": max(0, limit - count)}


def voices(client: AIClient, *, search: str = "", limit: int = 20, page_token: str = "") -> dict:
    if not 1 <= limit <= 100:
        raise AIError("Bitte zwischen 1 und 100 Stimmen pro Seite wählen.")
    params = {"page_size": limit}
    if search:
        params["search"] = search
    if page_token:
        params["next_page_token"] = page_token
    page = client._json("GET", "/v2/voices", params=client._redact(params))
    if not isinstance(page.get("voices"), list):
        raise AIError("ElevenLabs hat keine gültige Stimmenliste geliefert.")
    rows = []
    for voice in page["voices"]:
        if not isinstance(voice, dict) or not isinstance(voice.get("name"), str):
            raise AIError("ElevenLabs hat ungültige Stimmdaten geliefert.")
        labels = voice.get("labels") or {}
        rows.append({"voice_id": _identifier(voice.get("voice_id")), "name": voice["name"],
                     "labels": {k: v for k, v in labels.items() if isinstance(v, str)}
                     if isinstance(labels, dict) else {}})
    token = page.get("next_page_token")
    return client._redact({"voices": rows, "has_more": bool(page.get("has_more")),
                           "next_page_token": token if isinstance(token, str) else None})


def prepare(kind: str, text: str, *, voice: str = "", model: str = DEFAULT_VOICE_MODEL,
            language: str | None = None, duration: float | None = None, loop: bool = False) -> tuple[str, dict]:
    """Build the same validated request for local previews and paid calls."""
    if not text.strip():
        raise AIError("Bitte einen Text für ElevenLabs eingeben.")
    if kind == "speech":
        if model not in SPEECH_LIMITS or len(text) > SPEECH_LIMITS[model]:
            raise AIError("Bitte Sprachmodell und Zeichenlimit prüfen.")
        payload = {"text": text, "model_id": model}
        if model == "eleven_multilingual_v2":
            if language is not None:
                raise AIError("Multilingual v2 erkennt die Sprache selbst. Bitte --language weglassen.")
        else:
            if language is not None and not re.fullmatch("[a-z]{2}", language):
                raise AIError("Bitte einen zweistelligen Sprachcode wie de angeben.")
            payload["language_code"] = language or "de"
        return f"/v1/text-to-speech/{_identifier(voice)}/with-timestamps", payload
    if kind == "sfx":
        payload = {"text": text, "model_id": ELEVEN_SFX, "loop": loop}
        if duration is not None:
            if not 0.5 <= duration <= 30:
                raise AIError("Geräusche benötigen 0,5 bis 30 Sekunden.")
            payload["duration_seconds"] = duration
        return "/v1/sound-generation", payload
    if kind == "music":
        seconds = 30 if duration is None else duration
        if not 3 <= seconds <= 600 or len(text) > 4100:
            raise AIError("Für Musik bitte 3 bis 600 Sekunden und maximal 4100 Zeichen angeben.")
        return "/v1/music", {"prompt": text, "model_id": ELEVEN_MUSIC, "force_instrumental": True,
                             "music_length_ms": round(seconds * 1000)}
    raise AIError("Unbekannte Audiofunktion.")


def dialogue(lines: list, model: str, language: str) -> tuple[str, dict]:
    if model not in DIALOGUE_MODELS or not re.fullmatch("[a-z]{2}", language):
        raise AIError("Bitte Dialogmodell und Sprachcode prüfen.")
    inputs = [{"voice_id": _identifier(voice), "text": text} for voice, text in lines]
    if not inputs or any(not item["text"].strip() for item in inputs):
        raise AIError("Jede Dialogzeile benötigt einen Sprechtext.")
    if len({item["voice_id"] for item in inputs}) > 10 or sum(len(item["text"]) for item in inputs) > 2000:
        raise AIError("Bitte den Dialog in Szenen mit höchstens zehn Stimmen und 2000 Zeichen aufteilen.")
    return "/v1/text-to-dialogue/with-timestamps", {"inputs": inputs, "model_id": model, "language_code": language}


def _alignment(body: dict) -> dict:
    for key in ("alignment", "normalized_alignment"):
        data = body.get(key)
        if not isinstance(data, dict):
            continue
        chars = data.get("characters")
        starts = data.get("character_start_times_seconds")
        ends = data.get("character_end_times_seconds")
        if not all(isinstance(v, list) and v for v in (chars, starts, ends)):
            continue
        if len(chars) == len(starts) == len(ends) and all(
            isinstance(c, str) and type(s) in (float, int) and type(e) in (float, int)
            and 0 <= s <= e < math.inf for c, s, e in zip(chars, starts, ends)
        ):
            return {"characters": chars, "character_start_times_seconds": starts,
                    "character_end_times_seconds": ends}
    return {}


def _segments(body: dict, inputs: list) -> list:
    segments = body.get("voice_segments")
    if not isinstance(segments, list):
        return []
    result = []
    for row in segments:
        if not isinstance(row, dict):
            return []
        index = row.get("dialogue_input_index")
        start, end = row.get("start_time_seconds"), row.get("end_time_seconds")
        if not (type(index) is int and 0 <= index < len(inputs)
                and row.get("voice_id") == inputs[index]["voice_id"]
                and type(start) in (float, int) and type(end) in (float, int) and 0 <= start <= end < math.inf):
            return []
        result.append({"voice_id": row["voice_id"], "dialogue_input_index": index,
                       "start_time_seconds": start, "end_time_seconds": end})
    return result


def _write(client: AIClient, path: Path, data: bytes) -> None:
    stream = client._private_file(path)
    try:
        with stream:
            stream.write(data)
    except OSError:
        path.unlink(missing_ok=True)
        raise


def synthesize(client: AIClient, endpoint: str, payload: dict, directory: Path) -> dict:
    timing = {}
    speech = endpoint.endswith("/with-timestamps")
    if speech:
        body = client._json("POST", endpoint, params=MP3, json=payload)
        encoded = body.get("audio_base64")
        if not isinstance(encoded, str) or len(encoded) > MAX_AUDIO * 4 // 3 + 4:
            raise AIError("ElevenLabs hat keine gültigen Audiodaten geliefert.")
        try:
            audio = base64.b64decode(encoded, validate=True)
        except ValueError:
            raise AIError("Ungültige Sprachdaten von ElevenLabs.") from None
        timing = _alignment(body)
        if "inputs" in payload:
            segments = _segments(body, payload["inputs"])
            if segments:
                timing["voice_segments"] = segments
    else:
        audio = client._request("POST", endpoint, params=MP3, json=payload).content
    if len(audio) < 4 or len(audio) > MAX_AUDIO or not (
            audio.startswith(b"ID3") or audio[0] == 0xff and audio[1] & 0xe0 == 0xe0):
        raise AIError("ElevenLabs hat keine gültige MP3-Datei geliefert.")
    path = client._output_path(directory, "mp3")
    _write(client, path, audio)
    result = {"path": str(path), "status": "ready"}
    if timing:
        meta = path.with_suffix(".json")
        try:
            _write(client, meta, json.dumps(client._redact(timing), ensure_ascii=False).encode("utf-8"))
            end = max(timing.get("character_end_times_seconds", []) +
                      [s["end_time_seconds"] for s in timing.get("voice_segments", [])])
            result.update(timing_path=str(meta), speech_end_seconds=end)
        except (OSError, UnicodeError):
            result["warning"] = "Die Stimme wurde gespeichert. Die Zeitmarken konnten nicht gespeichert werden."
    elif speech:
        result["warning"] = "Die Stimme wurde gespeichert. ElevenLabs hat keine gültigen Zeitmarken geliefert."
    return result


def _job(data: dict, expected: str = "") -> dict:
    job_id = _identifier(data.get("lipsync_id"))
    if expected and job_id != expected:
        raise AIError("ElevenLabs hat einen anderen Lip-Sync-Auftrag geliefert.")
    state = data.get("status")
    if state not in ("preparing", "queued", "processing", "completed", "failed"):
        raise AIError("Unbekannter Lip-Sync-Status von ElevenLabs.")
    result = {"remote_id": job_id, "provider_status": state, "status": "generating"}
    if state == "failed":
        result.update(status="failed", error="ElevenLabs konnte die Lippenbewegungen nicht anpassen.")
    return result


def start_lipsync(client: AIClient, video: Path, audio: Path | None, offset: float) -> dict:
    with upload_files(video, audio, offset) as files:
        return _job(client._json("POST", "/v1/lipsync", data={"model_id": ELEVEN_SYNC}, files=files))


def poll_lipsync(client: AIClient, job_id: str, directory: Path) -> dict:
    data = client._json("GET", f"/v1/lipsync/{_identifier(job_id)}")
    result = _job(data, job_id)
    if result["provider_status"] == "completed":
        outputs = data.get("outputs")
        url = outputs.get("synced_video") if isinstance(outputs, dict) else None
        if not isinstance(url, str) or not url:
            raise AIError("ElevenLabs hat keine Downloadadresse für das Video geliefert.")
        path = client._output_path(directory, "mp4")
        client._download(url, path, SYNC_LIMIT)
        result.update(path=str(path), status="completed")
    return result
