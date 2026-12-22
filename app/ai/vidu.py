"""Vidu Q3 Turbo request validation, cost estimates and response parsing."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from .providers import AIError, VIDU_Q3_TURBO

MAX_REQUEST_BYTES = 20_000_000
# Estimated credits per second (standard, off-peak). See API_NOTES.md.
RATES = {
    "text2video": {"540p": (7, 4), "720p": (12, 6), "1080p": (13, 7)},
    "reference2video": {"540p": (4, 2), "720p": (10, 5), "1080p": (13, 7)},
}
ASPECT_RATIOS = ("9:16", "16:9")
RESOLUTIONS = tuple(RATES["text2video"])
SIZE_ERROR = "Die Vidu-Anfrage darf einschließlich Base64-Bildern höchstens 20 MB groß sein."


def _data_url(path: Path, remaining: int) -> str:
    from PIL import Image

    path = Path(path).expanduser()
    try:
        if not path.is_file():
            raise AIError("Bitte eine lokale Bilddatei als Referenz angeben.")
        with path.open("rb") as source:
            data = source.read(remaining * 3 // 4 + 1)
    except OSError:
        raise AIError("Das Vidu-Referenzbild konnte nicht gelesen werden.") from None
    if len(data) * 4 > remaining * 3:
        raise AIError(SIZE_ERROR)
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            width, height = image.size
            mime = Image.MIME[image.format]
            image.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise AIError("Vidu benötigt ein gültiges JPEG-, PNG- oder WebP-Bild.") from None
    if min(width, height) < 128 or max(width, height) >= 4 * min(width, height):
        raise AIError("Vidu-Referenzen benötigen mindestens 128 Pixel pro Seite und ein Seitenverhältnis zwischen 1:4 und 4:1.")
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def prepare(prompt: str, model: str, *, reference_images: tuple[Path, ...] = (),
            duration: int = 6, resolution: str = "540p", off_peak: bool = True,
            aspect_ratio: str = "9:16",
            audio: bool = True) -> tuple[dict, dict]:
    """Return the API payload and a separate, persistable summary for the CLI."""
    if model != VIDU_Q3_TURBO:
        raise AIError(f"Vidu unterstützt hier das Modell {VIDU_Q3_TURBO}.")
    if not prompt.strip() or len(prompt) > 5000:
        raise AIError("Vidu benötigt 1 bis 5000 Zeichen einschließlich Kanalkontext.")
    if len(reference_images) > 7:
        raise AIError("Vidu erlaubt höchstens sieben Referenzbilder.")
    minimum = 3 if reference_images else 1
    if type(duration) is not int or not minimum <= duration <= 16:
        raise AIError(f"Die Videolänge muss bei Vidu zwischen {minimum} und 16 Sekunden liegen.")
    if aspect_ratio not in ASPECT_RATIOS:
        raise AIError("Bitte 9:16 oder 16:9 für Vidu wählen.")
    if resolution not in RESOLUTIONS:
        raise AIError("Bitte 540p, 720p oder 1080p für Vidu wählen.")
    if not isinstance(audio, bool) or not isinstance(off_peak, bool):
        raise AIError("Bitte Ton und Off-Peak jeweils aktivieren oder deaktivieren.")
    if off_peak and not audio:
        raise AIError("Vidu Off-Peak erfordert Ton. Für ein stummes Video zusätzlich --no-off-peak wählen (Normaltarif).")

    mode = "reference2video" if reference_images else "text2video"
    options = {"duration": duration, "resolution": resolution, "aspect_ratio": aspect_ratio,
               "off_peak": off_peak, "audio": audio}
    payload = {"model": model, "prompt": prompt, **options}
    if reference_images:
        # Data URLs contain only unescaped ASCII. Reserve the entire JSON
        # envelope first, then bound each read by the remaining Base64 budget.
        envelope = {**payload, "images": [""] * len(reference_images)}
        remaining = MAX_REQUEST_BYTES - len(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))
        payload["images"] = []
        for path in reference_images:
            if remaining <= 0:
                raise AIError(SIZE_ERROR)
            url = _data_url(path, remaining)
            remaining -= len(url)
            if remaining < 0:
                raise AIError(SIZE_ERROR)
            payload["images"].append(url)
    standard, discounted = RATES[mode][resolution]
    return payload, {**options, "mode": mode, "reference_count": len(reference_images),
                     "estimated_credits": duration * (discounted if off_peak else standard)}


def task_status(response: dict) -> dict:
    """Only keep known states and numeric usage. Responses can echo the full input."""
    state = response.get("state")
    result = {}
    if state in ("created", "queueing"):
        result["status"] = "queued"
    elif state == "processing":
        result["status"] = "in_progress"
    elif state == "success":
        result["status"] = "completed"
    elif state in ("cancelled", "canceled") or (state == "failed" and response.get("err_code") == "UserCancelled"):
        result.update(status="cancelled", error="Der Vidu-Videoauftrag wurde abgebrochen.")
    elif state == "failed":
        message = ("Das Vidu-Guthaben reicht für diesen Auftrag nicht aus."
                   if response.get("err_code") == "CreditInsufficient" else "Vidu konnte das Video nicht erzeugen.")
        result.update(status="failed", error=message)
    else:
        raise AIError("Vidu hat einen unbekannten Videostatus geliefert.")
    result["provider_status"] = state
    credits = response.get("credits")
    if type(credits) is int and credits >= 0:
        result["credits"] = credits
    return result


def balance(response: dict) -> dict:
    rows = response.get("remains", response.get("remaining_credits"))
    if not isinstance(rows, list):
        raise AIError("Vidu hat keinen gültigen Guthabenstand geliefert.")
    remains = []
    for row in rows:
        if not isinstance(row, dict) or type(row.get("credit_remain")) is not int:
            raise AIError("Vidu hat einen ungültigen Guthabenstand geliefert.")
        entry = {key: row[key] for key in ("credit_remain", "queue_count", "concurrency_limit", "current_concurrency")
                 if type(row.get(key)) is int}
        if row.get("type") in ("test", "metered", "concurrent"):
            entry["type"] = row["type"]
        remains.append(entry)
    return {"provider": "vidu", "remains": remains}
