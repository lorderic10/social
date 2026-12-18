"""Small synchronous provider adapters with a bounded, application-owned tool loop.

Only explicitly declared functions can be called. The client has no browser, shell,
filesystem or credential-reading tools. See API_NOTES.md for protocol references.
"""

from __future__ import annotations

import base64
import binascii
import copy
from contextlib import closing
import ipaddress
import json
import os
import re
import socket
import uuid
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlparse

import httpx

from . import vidu
from .providers import AIError, MINIMAX_H3_NC, PROVIDERS


class AIClient:
    MAX_TOOL_ROUNDS = 8
    MAX_TOOL_CALLS = 32
    MAX_REQUEST_BYTES = 2 * 1024 * 1024
    MAX_H3_REQUEST_BYTES = 64_000_000
    MAX_TOOL_ARGUMENT_BYTES = 32 * 1024
    MAX_TOOL_RESULT_BYTES = 128 * 1024
    MAX_IMAGE_BYTES = 30 * 1024 * 1024
    MAX_VIDEO_BYTES = 512 * 1024 * 1024

    def __init__(self, provider: str, api_key: str, model: str,
                 client: httpx.Client | None = None):
        if provider not in PROVIDERS:
            raise AIError("Unbekannter KI-Anbieter.")
        if not isinstance(api_key, str) or not api_key.strip():
            raise AIError("Bitte zuerst einen API-Key für den Anbieter speichern.")
        if not isinstance(model, str) or not model.strip():
            raise AIError("Bitte eine Modell-ID angeben.")
        self.provider = provider
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.base_url = PROVIDERS[provider]["base_url"]
        # A caller may start several jobs with different explicit video models.
        # Across CLI invocations the persisted job supplies self.model instead.
        self._video_models: dict[str, str] = {}
        self._owns_client = client is None
        self.client = client or httpx.Client(timeout=180, trust_env=False)

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> AIClient:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _redact(self, value: Any) -> Any:
        if isinstance(value, str):
            return value.replace(self.api_key, "[API-Key entfernt]")
        if isinstance(value, dict):
            return {self._redact(k): self._redact(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._redact(v) for v in value]
        return value

    def _headers(self) -> dict[str, str]:
        if self.provider == "elevenlabs":
            return {"xi-api-key": self.api_key}
        if self.provider == "anthropic":
            return {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        if self.provider == "vidu":
            return {"Authorization": f"Token {self.api_key}"}
        return {"Authorization": f"Bearer {self.api_key}"}

    def _request(self, method: str, endpoint: str, *, video_v2: bool = False,
                 **kwargs: Any) -> httpx.Response:
        base_url = PROVIDERS[self.provider]["video_v2_url"] if video_v2 else self.base_url
        if "json" in kwargs:
            kwargs["json"] = self._redact(kwargs["json"])
            try:
                request_size = len(json.dumps(kwargs["json"], ensure_ascii=False).encode("utf-8"))
            except (TypeError, ValueError, UnicodeError):
                raise AIError("Die KI-Anfrage enthält ungültige Daten.") from None
            if self.provider == "vidu":
                if request_size > vidu.MAX_REQUEST_BYTES:
                    raise AIError(vidu.SIZE_ERROR)
            elif video_v2:
                if request_size > self.MAX_H3_REQUEST_BYTES:
                    raise AIError("Die Videoanfrage ist zu groß. Bitte kleinere Referenzbilder verwenden.")
            elif request_size > self.MAX_REQUEST_BYTES:
                raise AIError("Die KI-Anfrage ist zu groß. Bitte den Chat leeren oder den Auftrag eingrenzen.")
        try:
            response = self.client.request(
                method, base_url + endpoint, headers=self._headers(),
                follow_redirects=False, timeout=180, auth=None, **kwargs,
            )
        except httpx.TimeoutException:
            if self.provider == "vidu" and method == "POST":
                raise AIError("Vidu hat nicht rechtzeitig geantwortet. Vor einem neuen Auftrag den Status in der Vidu-Konsole prüfen.") from None
            if self.provider == "elevenlabs" and method == "POST":
                raise AIError("Zeitüberschreitung bei ElevenLabs. Der Auftrag könnte bereits berechnet worden sein. "
                              "Vor einem erneuten Start den Verlauf bei ElevenLabs prüfen.") from None
            raise AIError("Der KI-Anbieter antwortet zu langsam. Bitte später erneut versuchen.") from None
        except httpx.HTTPError:
            if self.provider == "elevenlabs" and method == "POST":
                raise AIError("Verbindungsabbruch bei ElevenLabs. Vor einem erneuten Start den Verlauf prüfen.") from None
            raise AIError("Der KI-Anbieter ist nicht erreichbar. Bitte die Verbindung prüfen.") from None
        if response.status_code >= 300:
            if self.provider == "vidu" and response.status_code == 400:
                try:
                    error = response.json()
                except ValueError:
                    error = {}
                if isinstance(error, dict) and error.get("code") == "CreditInsufficient":
                    raise AIError("Das Vidu-Guthaben reicht für diesen Auftrag nicht aus.")
            messages = {
                400: "Der Anbieter hat die Anfrage abgelehnt. Bitte Modell-ID und Eingaben prüfen.",
                401: "Der API-Key wurde nicht akzeptiert.",
                402: "Das Guthaben beim KI-Anbieter reicht für diesen Auftrag nicht aus.",
                403: "Für dieses Modell oder diese Funktion fehlt die Berechtigung.",
                404: "Modell oder API-Endpunkt ist nicht verfügbar.",
                422: "Der Anbieter konnte die Eingaben nicht verarbeiten. Bitte den Auftrag prüfen.",
                429: "Anbieterlimit erreicht. Bitte Guthaben und Rate-Limits prüfen.",
            }
            # Never surface arbitrary provider bodies: they can echo prompts or keys.
            raise AIError(messages.get(response.status_code,
                          f"Fehler beim KI-Anbieter (HTTP {response.status_code})."))
        return response

    def _json(self, method: str, endpoint: str, **kwargs: Any) -> dict:
        try:
            body = self._request(method, endpoint, **kwargs).json()
        except (ValueError, UnicodeError) as exc:
            if isinstance(exc, AIError):
                raise
            raise AIError("Der KI-Anbieter hat ungültige Daten geliefert.") from None
        if not isinstance(body, dict):
            raise AIError("Der KI-Anbieter hat eine unerwartete Antwort geliefert.")
        if body.get("error") and not (self.provider == "elevenlabs" and endpoint.startswith("/v1/lipsync")
                                      and body.get("status") == "failed"):
            raise AIError("Der KI-Anbieter hat die Anfrage nicht abgeschlossen.")
        base_resp = body.get("base_resp") or {}
        if not isinstance(base_resp, dict):
            raise AIError("Der KI-Anbieter hat eine unerwartete Antwort geliefert.")
        if base_resp.get("status_code", 0) != 0:
            raise AIError("MiniMax hat die Anfrage abgelehnt. Bitte Modell, Guthaben und Eingaben prüfen.")
        return body

    def balance(self) -> dict:
        if self.provider == "elevenlabs":
            from .elevenlabs import subscription
            return subscription(self)
        if self.provider != "vidu":
            raise AIError("Die Guthabenabfrage ist nur für Vidu und ElevenLabs verfügbar.")
        return vidu.balance(self._json("GET", "/credits"))

    @staticmethod
    def _functions(tools: list[dict]) -> list[dict]:
        functions = []
        for tool in tools:
            function = tool.get("function", tool)
            if tool.get("type", "function") != "function" or not isinstance(function, dict):
                raise AIError("Nur freigegebene Anwendungsfunktionen sind erlaubt.")
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", function.get("name", "")):
                raise AIError("Ungültiger Werkzeugname.")
            functions.append({"name": function["name"],
                              "description": function.get("description", ""),
                              "parameters": copy.deepcopy(function.get("parameters", {"type": "object", "properties": {}}))})
        if len({f["name"] for f in functions}) != len(functions):
            raise AIError("Werkzeugnamen müssen eindeutig sein.")
        return functions

    def chat(self, messages: list[dict], system: str, tools: list[dict],
             execute_tool: Callable[[str, dict], str | dict]) -> str:
        if not PROVIDERS[self.provider].get("chat", True):
            raise AIError("Dieser Anbieter unterstützt hier keinen Chat.")
        functions = self._functions(tools)
        allowed = {f["name"] for f in functions}
        calls_executed = 0

        def run_tool(name: str, arguments: str | dict) -> tuple[str, bool]:
            nonlocal calls_executed
            calls_executed += 1
            if calls_executed > self.MAX_TOOL_CALLS:
                raise AIError("Die maximale Zahl der Agentenaktionen wurde erreicht. Bitte Auftrag eingrenzen.")
            if name not in allowed:
                return json.dumps({"error": "Unbekanntes oder nicht freigegebenes Werkzeug."}), True
            try:
                serialized = arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)
                if len(serialized.encode("utf-8")) > self.MAX_TOOL_ARGUMENT_BYTES:
                    return json.dumps({"error": "Die Werkzeugargumente sind zu groß. Bitte Auftrag eingrenzen."}), True
                parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
                if not isinstance(parsed, dict):
                    raise ValueError("arguments must be an object")
            except (ValueError, TypeError):
                return json.dumps({"error": "Werkzeugargumente müssen ein JSON-Objekt sein."}), True
            try:
                result = self._redact(execute_tool(name, parsed))
                output = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                if len(output.encode("utf-8")) > self.MAX_TOOL_RESULT_BYTES:
                    return json.dumps({"error": "Das Werkzeugergebnis ist zu groß. Bitte eine kleinere Auswahl anfordern."}), True
                return output, False
            except Exception:
                # Tool exceptions may contain credentials or database content.
                return json.dumps({"error": "Die Anwendungsfunktion konnte nicht ausgeführt werden."}), True

        history = copy.deepcopy(messages)
        if self.provider == "openai":
            return self._chat_responses(history, system, functions, run_tool)
        if self.provider == "anthropic":
            return self._chat_anthropic(history, system, functions, run_tool)
        return self._chat_compatible(history, system, functions, run_tool)

    def _chat_responses(self, history: list, system: str, functions: list,
                        run_tool: Callable) -> str:
        for turn in range(self.MAX_TOOL_ROUNDS + 1):
            body = {"model": self.model, "instructions": system, "input": history,
                    "store": False, "include": ["reasoning.encrypted_content"]}
            if functions:
                body["tools"] = [{"type": "function", **f, "strict": False} for f in functions]
            response = self._json("POST", "/responses", json=body)
            output = response.get("output", [])
            if not isinstance(output, list) or any(not isinstance(item, dict) for item in output):
                raise AIError("Der KI-Anbieter hat keine gültige Chatantwort geliefert.")
            calls = [item for item in output if item.get("type") == "function_call"]
            if not calls:
                text = "\n".join(part.get("text", part.get("refusal", ""))
                                 for item in output if item.get("type") == "message"
                                 for part in item.get("content", [])
                                 if part.get("type") in ("output_text", "refusal"))
                return self._final_text(text, response.get("status") == "incomplete")
            if turn == self.MAX_TOOL_ROUNDS:
                break
            # Keep reasoning/encrypted items alongside function calls when store=False.
            history.extend(output)
            for call in calls:
                if not call.get("call_id") or not call.get("name"):
                    raise AIError("Der Anbieter hat einen unvollständigen Werkzeugaufruf geliefert.")
                result, _ = run_tool(call["name"], call.get("arguments", "{}"))
                history.append({"type": "function_call_output", "call_id": call["call_id"], "output": result})
        raise AIError("Die maximale Zahl der Agentenschritte wurde erreicht. Bitte Auftrag eingrenzen.")

    def _chat_anthropic(self, history: list, system: str, functions: list,
                        run_tool: Callable) -> str:
        for turn in range(self.MAX_TOOL_ROUNDS + 1):
            body = {"model": self.model, "system": system, "messages": history, "max_tokens": 8192}
            if functions:
                body["tools"] = [{"name": f["name"], "description": f["description"], "input_schema": f["parameters"]}
                                 for f in functions]
            response = self._json("POST", "/messages", json=body)
            content = response.get("content", [])
            if not isinstance(content, list) or any(not isinstance(item, dict) for item in content):
                raise AIError("Der KI-Anbieter hat keine gültige Chatantwort geliefert.")
            calls = [block for block in content if block.get("type") == "tool_use"]
            if not calls:
                return self._final_text("\n".join(block.get("text", "") for block in content
                                                 if block.get("type") == "text"),
                                        response.get("stop_reason") == "max_tokens")
            if turn == self.MAX_TOOL_ROUNDS:
                break
            history.append({"role": "assistant", "content": content})
            results = []
            for call in calls:
                if not call.get("id") or not call.get("name"):
                    raise AIError("Der Anbieter hat einen unvollständigen Werkzeugaufruf geliefert.")
                output, is_error = run_tool(call["name"], call.get("input", {}))
                results.append({"type": "tool_result", "tool_use_id": call["id"],
                                "content": output, "is_error": is_error})
            history.append({"role": "user", "content": results})
        raise AIError("Die maximale Zahl der Agentenschritte wurde erreicht. Bitte Auftrag eingrenzen.")

    def _chat_compatible(self, history: list, system: str, functions: list,
                         run_tool: Callable) -> str:
        history.insert(0, {"role": "system", "content": system})
        for turn in range(self.MAX_TOOL_ROUNDS + 1):
            body = {"model": self.model, "messages": history}
            if functions:
                body["tools"] = [{"type": "function", "function": f} for f in functions]
            response = self._json("POST", "/chat/completions", json=body)
            try:
                choice = response["choices"][0]
                message = choice["message"]
                calls = message.get("tool_calls") or []
            except (KeyError, IndexError, TypeError, AttributeError):
                raise AIError("Der KI-Anbieter hat keine gültige Chatantwort geliefert.") from None
            if not isinstance(calls, list) or any(not isinstance(item, dict) for item in calls):
                raise AIError("Der KI-Anbieter hat ungültige Werkzeugaufrufe geliefert.")
            if not calls:
                # Some MiniMax versions put reasoning in <think> tags. Preserve it
                # in the protocol, but keep it out of the user-facing answer.
                answer = re.sub(r"<think>.*?</think>", "", message.get("content") or "", flags=re.S)
                return self._final_text(answer, choice.get("finish_reason") == "length")
            if turn == self.MAX_TOOL_ROUNDS:
                break
            # In particular retain DeepSeek reasoning_content and MiniMax think tags.
            history.append(message)
            for call in calls:
                function = call.get("function", {})
                if not call.get("id") or not function.get("name"):
                    raise AIError("Der Anbieter hat einen unvollständigen Werkzeugaufruf geliefert.")
                output, _ = run_tool(function["name"], function.get("arguments", "{}"))
                history.append({"role": "tool", "tool_call_id": call["id"], "content": output})
        raise AIError("Die maximale Zahl der Agentenschritte wurde erreicht. Bitte Auftrag eingrenzen.")

    def _final_text(self, text: str, truncated: bool = False) -> str:
        if truncated:
            raise AIError("Das Ausgabelimit des Modells wurde erreicht. Bitte Auftrag eingrenzen.")
        if not text.strip():
            raise AIError("Das Modell hat keine Textantwort geliefert. Bitte erneut versuchen.")
        return self._redact(text.strip())

    @staticmethod
    def _validate_download_url(url: str) -> str:
        try:
            parsed = urlparse(url)
        except ValueError:
            raise AIError("Der Anbieter hat eine ungültige Downloadadresse geliefert.") from None
        hostname = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not hostname or parsed.username or parsed.password:
            raise AIError("Der Anbieter hat keine sichere Downloadadresse geliefert.")
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith((".localhost", ".local", ".internal")):
            raise AIError("Lokale Downloadadressen sind nicht erlaubt.")
        try:
            if not ipaddress.ip_address(hostname).is_global:
                raise AIError("Lokale Downloadadressen sind nicht erlaubt.")
        except ValueError as exc:
            if isinstance(exc, AIError):
                raise
        try:
            port = parsed.port
        except ValueError:
            raise AIError("Der Anbieter hat eine ungültige Downloadadresse geliefert.") from None
        if port not in (None, 443):
            raise AIError("Die Downloadadresse verwendet einen unerwarteten Port.")
        try:
            addresses = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        except OSError:
            raise AIError("Die Downloadadresse des Anbieters ist nicht erreichbar.") from None
        if not addresses or any(not ipaddress.ip_address(address[4][0]).is_global for address in addresses):
            raise AIError("Lokale Downloadadressen sind nicht erlaubt.")
        return url

    def _download(self, url: str, destination: Path, limit: int) -> None:
        url = self._validate_download_url(url)
        size = 0
        try:
            # Build an unauthenticated request directly: never inherit client-level
            # credentials/cookies and never forward provider auth to a media CDN.
            request = httpx.Request("GET", url)
            with closing(self.client.send(request, stream=True, follow_redirects=False, auth=None)) as response:
                if response.status_code != 200:
                    raise AIError("Die erzeugte Mediendatei konnte nicht heruntergeladen werden.")
                with self._private_file(destination) as target:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > limit:
                            raise AIError("Die erzeugte Mediendatei überschreitet das Downloadlimit.")
                        target.write(chunk)
                if size == 0:
                    raise AIError("Der Anbieter hat eine leere Mediendatei geliefert.")
        except (httpx.HTTPError, httpx.InvalidURL):
            destination.unlink(missing_ok=True)
            raise AIError("Der Download der Mediendatei ist fehlgeschlagen.") from None
        except Exception:
            destination.unlink(missing_ok=True)
            raise

    @staticmethod
    def _private_file(path: Path):
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        return os.fdopen(descriptor, "wb")

    @staticmethod
    def _output_path(output_dir: Path, extension: str) -> Path:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        return output_dir / f"{uuid.uuid4().hex}.{extension}"

    def generate_image(self, prompt: str, model: str, output_dir: Path) -> dict:
        if self.provider not in ("openai", "minimax"):
            raise AIError("Dieser Anbieter unterstützt hier keine Bilderzeugung. Bitte OpenAI oder MiniMax wählen.")
        if not prompt.strip() or not model.strip():
            raise AIError("Bitte Bildbeschreibung und Modell-ID angeben.")
        if self.provider == "openai":
            response = self._json("POST", "/images/generations", json={"model": model, "prompt": prompt,
                                                                        "n": 1, "size": "1024x1024"})
            try:
                image = response["data"][0]
            except (KeyError, TypeError, IndexError):
                raise AIError("Der Anbieter hat kein Bild geliefert.") from None
            encoded, url = image.get("b64_json"), image.get("url")
        else:
            response = self._json("POST", "/image_generation", json={"model": model, "prompt": prompt,
                                                                       "n": 1, "response_format": "url", "aspect_ratio": "1:1"})
            urls = (response.get("data") or {}).get("image_urls") or []
            encoded, url = None, urls[0] if urls else None
        path = self._output_path(output_dir, "png")
        if encoded:
            if len(encoded) > (self.MAX_IMAGE_BYTES * 4 // 3) + 8:
                raise AIError("Die Bilddatei ist zu groß.")
            try:
                data = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                raise AIError("Der Anbieter hat ungültige Bilddaten geliefert.") from None
            if not data or len(data) > self.MAX_IMAGE_BYTES:
                raise AIError("Die Bilddatei ist leer oder zu groß.")
            with self._private_file(path) as target:
                target.write(data)
        elif url:
            self._download(url, path, self.MAX_IMAGE_BYTES)
        else:
            raise AIError("Der Anbieter hat kein Bild geliefert.")
        with path.open("rb") as image_file:
            signature = image_file.read(12)
        extension = None
        if signature.startswith(b"\x89PNG\r\n\x1a\n"):
            extension = "png"
        elif signature.startswith(b"\xff\xd8\xff"):
            extension = "jpg"
        elif signature.startswith(b"RIFF") and signature[8:12] == b"WEBP":
            extension = "webp"
        if extension is None:
            path.unlink(missing_ok=True)
            raise AIError("Der Anbieter hat kein unterstütztes Bildformat geliefert.")
        if extension != path.suffix[1:]:
            path = path.rename(path.with_suffix("." + extension))
        return {"path": str(path), "remote_id": response.get("id"),
                "metadata": {"provider": self.provider, "model": model}}

    @staticmethod
    def _h3_content(prompt: str, reference_images: tuple[Path, ...]) -> list[dict]:
        if len(prompt) > 7000:
            raise AIError("MiniMax H3-NC erlaubt höchstens 7000 Zeichen einschließlich Kanalkontext.")
        if len(reference_images) > 3:
            raise AIError("Bitte höchstens drei JPEG-Referenzbilder angeben.")
        content = [{"type": "text", "text": prompt}]
        for path in reference_images:
            try:
                if not path.is_file():
                    raise AIError("Das Referenzbild ist keine lesbare Datei.")
                with path.open("rb") as source:
                    data = source.read(30_000_001)
            except OSError:
                raise AIError("Das Referenzbild konnte nicht gelesen werden.") from None
            if len(data) > 30_000_000 or not data.startswith(b"\xff\xd8\xff"):
                raise AIError("Bitte ein JPEG-Referenzbild mit höchstens 30 MB angeben.")
            url = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
            content.append({"type": "image_url", "role": "reference_image", "image_url": {"url": url}})
        return content

    def start_video(self, prompt: str, model: str, *, reference_images: tuple[Path, ...] = (),
                    **options: Any) -> dict:
        if self.provider not in ("openai", "minimax", "vidu"):
            raise AIError("Dieser Anbieter unterstützt hier keine Videoerzeugung. Bitte MiniMax oder Vidu wählen.")
        if not prompt.strip() or not model.strip():
            raise AIError("Bitte Videobeschreibung und Modell-ID angeben.")
        model = model.strip()
        if options and self.provider != "vidu":
            raise AIError("Diese Videooptionen sind nur für Vidu verfügbar.")
        if reference_images and self.provider != "vidu" and (self.provider != "minimax" or model != MINIMAX_H3_NC):
            raise AIError("Für Referenzbilder bitte MiniMax-H3-NC oder Vidu wählen.")
        details = {}
        if self.provider == "vidu":
            payload, summary = vidu.prepare(prompt, model, reference_images=reference_images, **options)
            response = self._json("POST", "/" + summary["mode"], json=payload)
            remote_id = response.get("task_id")
            details = vidu.task_status({"state": "created", **response})
            details["video_options"] = summary
            status = details.pop("status")
        elif self.provider == "openai":
            # Historical real endpoint, retained for explicitly configured models.
            # OpenAI removed the public Sora API on 2026-09-24; no default offered.
            response = self._json("POST", "/videos", json={"model": model, "prompt": prompt,
                                                            "seconds": "4", "size": "720x1280"})
            remote_id, status = response.get("id"), response.get("status", "queued")
        elif model == MINIMAX_H3_NC:
            response = self._json("POST", "/video_generation", video_v2=True, json={
                "model": model, "content": self._h3_content(prompt, reference_images),
                "duration": 6, "resolution": "768P", "ratio": "9:16", "generate_audio": True,
            })
            remote_id, status = response.get("task_id"), "queued"
        else:
            response = self._json("POST", "/video_generation", json={"model": model, "prompt": prompt,
                                                                       "duration": 6})
            remote_id, status = response.get("task_id"), "queued"
        if type(remote_id) not in (str, int) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", str(remote_id)):
            raise AIError("Der Anbieter hat keine Videoauftrags-ID geliefert.")
        self._video_models[str(remote_id)] = model
        return {"remote_id": str(remote_id), "status": status, **details}

    def _poll_vidu(self, remote_id: str, output_dir: Path) -> dict:
        response = self._json("GET", f"/tasks/{remote_id}/creations")
        if any(str(response[key]) != remote_id for key in ("id", "task_id") if key in response):
            raise AIError("Vidu hat einen anderen Videoauftrag geliefert.")
        result = vidu.task_status(response)
        if result["status"] == "completed":
            creations = response.get("creations")
            first = creations[0] if isinstance(creations, list) and creations else None
            url = first.get("url") if isinstance(first, dict) else None
            if not isinstance(url, str) or not url:
                raise AIError("Vidu hat keine Downloadadresse geliefert.")
            path = self._output_path(output_dir, "mp4")
            self._download(url, path, self.MAX_VIDEO_BYTES)
            result["path"] = str(path)
        return result

    def _poll_minimax_h3(self, remote_id: str, output_dir: Path) -> dict:
        response = self._json("GET", "/query/video_generation/" + remote_id, video_v2=True)
        task = response.get("task")
        if not isinstance(task, dict) or str(task.get("id", remote_id)) != remote_id:
            raise AIError("MiniMax hat keine passende Videoaufgabe geliefert.")
        status = task.get("status")
        if status in ("queued", "running"):
            return {"status": "queued" if status == "queued" else "in_progress"}
        if status == "failed":
            return {"status": "failed", "error": "MiniMax konnte das Video nicht erzeugen."}
        if status == "cancelled":
            return {"status": "cancelled", "error": "Der MiniMax-Videoauftrag wurde abgebrochen."}
        if status != "succeeded":
            raise AIError("MiniMax hat einen unbekannten Videostatus geliefert.")
        content = task.get("content")
        url = content.get("url") if isinstance(content, dict) else None
        if not isinstance(url, str) or not url:
            raise AIError("MiniMax hat keine Downloadadresse geliefert.")
        path = self._output_path(output_dir, "mp4")
        self._download(url, path, self.MAX_VIDEO_BYTES)
        return {"status": "completed", "path": str(path)}

    def poll_video(self, remote_id: str, output_dir: Path) -> dict:
        if type(remote_id) not in (str, int) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", str(remote_id)):
            raise AIError("Ungültige Videoauftrags-ID.")
        if self.provider == "elevenlabs":
            from .elevenlabs import poll_lipsync
            return poll_lipsync(self, str(remote_id), output_dir)
        if self.provider == "vidu":
            return self._poll_vidu(str(remote_id), output_dir)
        if self.provider == "openai":
            endpoint = "/videos/" + quote(str(remote_id), safe="")
            response = self._json("GET", endpoint)
            status = response.get("status", "queued")
            if status == "completed":
                content = self._request("GET", endpoint + "/content")
                if not content.content or len(content.content) > self.MAX_VIDEO_BYTES:
                    raise AIError("Die Videodatei ist leer oder zu groß.")
                path = self._output_path(output_dir, "mp4")
                with self._private_file(path) as target:
                    target.write(content.content)
                return {"status": "completed", "path": str(path)}
            if status == "failed":
                return {"status": "failed", "error": "Der Anbieter konnte das Video nicht erzeugen."}
            return {"status": status}
        if self.provider != "minimax":
            raise AIError("Dieser Anbieter unterstützt hier keine Videoerzeugung.")
        if self._video_models.get(str(remote_id), self.model) == MINIMAX_H3_NC:
            return self._poll_minimax_h3(str(remote_id), output_dir)
        response = self._json("GET", "/query/video_generation", params={"task_id": remote_id})
        status = response.get("status")
        if status == "Fail":
            return {"status": "failed", "error": "MiniMax konnte das Video nicht erzeugen."}
        if status != "Success":
            mapping = {"Preparing": "queued", "Queueing": "queued", "Processing": "in_progress"}
            if status not in mapping:
                raise AIError("MiniMax hat einen unbekannten Videostatus geliefert.")
            return {"status": mapping[status]}
        file_id = response.get("file_id")
        if not file_id:
            raise AIError("MiniMax hat keine Videodatei geliefert.")
        file_response = self._json("GET", "/files/retrieve", params={"file_id": file_id})
        url = (file_response.get("file") or {}).get("download_url")
        if not url:
            raise AIError("MiniMax hat keine Downloadadresse geliefert.")
        path = self._output_path(output_dir, "mp4")
        self._download(url, path, self.MAX_VIDEO_BYTES)
        return {"status": "completed", "path": str(path)}
