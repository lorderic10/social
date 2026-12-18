"""Documented IMAP and platform APIs. No private signup/social endpoints.

Meta uses Facebook Login: Instagram professional account ID + authorized token;
Facebook requires a Page ID + Page access token, not a personal profile.
TikTok uploads are drafts that the user must finish in the TikTok inbox.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from html import unescape
import imaplib
import ipaddress
import mimetypes
from pathlib import Path
import re
import ssl
import time
from urllib.parse import quote, urlparse

import httpx

from .browser import EMAIL_PROVIDERS


class IntegrationError(RuntimeError):
    """Actionable, credential-redacted integration error."""


def _redact(message: str, *secrets: str) -> str:
    text = str(message)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[geschützt]").replace(quote(secret, safe=""), "[geschützt]")
    return re.sub(r"(?i)((?:access_token|upload_token|authorization|password)\s*[=:]\s*)[^&\s,;]+", r"\1[geschützt]", text)[:1000]


def mail_text(content: str, is_html: bool) -> str:
    if is_html:
        content = re.sub(r"(?is)<(script|style).*?</\1>", "", content)
        content = unescape(re.sub(r"<[^>]*>", " ", content))
    return content[:100000]


def _mail_body(message):
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        content = part.get_content()
        if not isinstance(content, str):
            return ""
        return mail_text(content, part.get_content_type() == "text/html")
    except (LookupError, UnicodeError, ValueError):
        return "Der Nachrichteninhalt konnte nicht dekodiert werden."


def _peek_mail(connection, identifier: bytes, section: str) -> bytes | None:
    status, raw = connection.uid("fetch", identifier, f"(BODY.PEEK[{section}])")
    if status != "OK":
        return None
    return next((item[1] for item in raw if isinstance(item, tuple) and isinstance(item[1], bytes)), None)


def fetch_inbox(record: dict, password: str, limit: int = 30, *, recipient: str = "") -> list[dict]:
    """Fetch recent messages read-only, optionally matching a specific recipient."""
    provider = record.get("provider")
    if provider not in EMAIL_PROVIDERS:
        raise IntegrationError("Unbekannter E-Mail-Anbieter.")
    if provider == "outlook":
        raise IntegrationError("Outlook benötigt die Microsoft-Anmeldung über 'email connect'.")
    if provider == "tuta":
        raise IntegrationError("Tuta bietet kein IMAP an. Öffne den Posteingang im Anbieter-Browser.")
    host = record.get("imap_host") or EMAIL_PROVIDERS[provider]["imap_host"]
    if provider == "proton" and not host:
        raise IntegrationError("Proton benötigt die lokal installierte Proton Mail Bridge (kostenpflichtiger Tarif) und deren eigene IMAP-Zugangsdaten. Alternativ den Anbieter-Browser öffnen.")
    if provider == "proton" and host not in ("localhost", "127.0.0.1", "::1"):
        raise IntegrationError("Proton-IMAP ist nur über die lokale Proton Mail Bridge verfügbar.")
    if not host:
        raise IntegrationError("Kein IMAP-Server konfiguriert.")
    try:
        port = int(record.get("imap_port") or EMAIL_PROVIDERS[provider]["imap_port"] or 1143)
        limit = max(1, min(int(limit), 200))
        context = ssl.create_default_context(cafile=record.get("imap_ca_file") or None)
    except (ValueError, OSError):
        raise IntegrationError("IMAP-Port oder TLS-Zertifikat ist ungültig.") from None
    username = record.get("imap_username") or record.get("address")
    secret = record.get("imap_password") or password
    if not username or not secret:
        raise IntegrationError("E-Mail-Adresse und IMAP-Passwort fehlen.")
    connection = None
    try:
        if provider == "proton" and port == 1143:
            connection = imaplib.IMAP4(host, port, timeout=20)
            status, _ = connection.starttls(ssl_context=context)
            if status != "OK":
                raise IntegrationError("Die Proton Mail Bridge konnte STARTTLS nicht aktivieren.")
        else:
            connection = imaplib.IMAP4_SSL(host, port, ssl_context=context, timeout=20)
        connection.login(username, secret)
        status, _ = connection.select("INBOX", readonly=True)
        if status != "OK":
            raise IntegrationError("Der IMAP-Posteingang konnte nicht geöffnet werden.")
        status, data = connection.uid("search", None, "ALL")
        if status != "OK":
            raise IntegrationError("Der IMAP-Posteingang konnte nicht durchsucht werden.")
        identifiers = data[0].split() if data and isinstance(data[0], bytes) else []
        messages = []
        parser = BytesParser(policy=policy.default)
        for identifier in reversed(identifiers[-limit:]):
            if recipient:
                raw_headers = _peek_mail(connection, identifier, "HEADER.FIELDS (TO DELIVERED-TO)")
                if not raw_headers:
                    continue
                headers = parser.parsebytes(raw_headers, headersonly=True)
                addresses = headers.get_all("To", []) + headers.get_all("Delivered-To", [])
                if not any(address.casefold() == recipient.casefold() for _, address in getaddresses(addresses)):
                    continue
            payload = _peek_mail(connection, identifier, "")
            if payload is None:
                continue
            message = parser.parsebytes(payload)
            messages.append({"id": identifier.decode("ascii", errors="replace"),
                             "subject": str(message.get("Subject", "(Ohne Betreff)")),
                             "sender": str(message.get("From", "")), "date": str(message.get("Date", "")),
                             "body": _mail_body(message)})
        return messages
    except IntegrationError:
        raise
    except Exception as exc:
        raise IntegrationError("IMAP-Abruf fehlgeschlagen: " + _redact(str(exc), secret, password)) from None
    finally:
        if connection is not None:
            try:
                connection.logout()
            except Exception:
                pass


def _iso_time(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    return str(value or "")


def _counts(item, fields):
    return {field: item[field] for field in fields if field in item}


_TIKTOK_PHOTO_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
_TIKTOK_UPLOAD_ID = re.compile(r"[a-zA-Z0-9_.~-]{1,64}")
_TIKTOK_DRAFT_ERRORS = {
    "access_token_invalid": "Bitte den TikTok-Zugriff erneuern.",
    "scope_not_authorized": "Für TikTok-Entwürfe die Berechtigung video.upload erteilen.",
    "url_ownership_unverified": "Domain oder URL-Präfix der Foto-Adresse für die TikTok-App verifizieren.",
    "app_version_check_failed": "Bitte die TikTok-App aktualisieren.",
    "spam_risk_too_many_pending_share": "Offene Entwürfe in der TikTok-App abschließen oder verwerfen.",
    "rate_limit_exceeded": "Zu viele Anfragen an TikTok. Bitte später erneut versuchen.",
}


def validate_tiktok_photo(path: Path, caption: str, public_url: str) -> dict | None:
    """Check a photo before reserving quota. Return a manual fallback if no URL was supplied."""
    if not public_url:
        return {"status": "needs_action", "remote_id": "", "url": "https://www.tiktok.com/tiktokstudio/upload",
                "message": "Das Foto manuell in TikTok hochladen oder für JPEG und WebP eine öffentliche HTTPS-Adresse "
                           "auf einer für die App verifizierten Domain oder unter einem verifizierten URL-Präfix angeben."}
    expected = _TIKTOK_PHOTO_FORMATS.get(path.suffix.lower())
    if not expected:
        raise IntegrationError("TikTok-Fotoentwürfe erfordern JPEG oder WebP.")

    # TikTok fetches the image and verifies domain ownership. Never contact the
    # supplied host here or forward the account's credentials to it.
    try:
        parsed = urlparse(public_url)
        host = (parsed.hostname or "").encode("idna").decode("ascii").lower()
        port = parsed.port
    except ValueError:
        raise IntegrationError("Ungültige HTTPS-Adresse für das TikTok-Foto.") from None
    if (parsed.scheme != "https" or parsed.username is not None or port not in (None, 443)
            or len(host) > 253
            or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})", host)
            or host.endswith((".localhost", ".local", ".internal", ".localdomain", ".home.arpa"))
            or re.search(r"[\\#\s\x00-\x1f\x7f]", public_url)):
        raise IntegrationError("TikTok benötigt eine öffentliche HTTPS-Adresse ohne Zugangsdaten "
                               "auf einer für die App verifizierten Domain oder unter einem verifizierten URL-Präfix.")
    try:
        units = len(caption.encode("utf-16-le")) // 2
    except UnicodeError:
        raise IntegrationError("Die TikTok-Beschreibung enthält ungültige Unicode-Zeichen.") from None
    if units > 4000:
        raise IntegrationError("Die TikTok-Beschreibung darf höchstens 4000 UTF-16-Codeeinheiten enthalten.")
    from PIL import Image

    try:
        if not 0 < path.stat().st_size <= 20_000_000:
            raise IntegrationError("Das TikTok-Foto muss eine nicht leere Datei mit höchstens 20 MB sein.")
        with Image.open(path, formats=(expected,)) as image:
            short, long = sorted(image.size)
            if short > 1080 or long > 1920:
                raise IntegrationError("TikTok erlaubt Fotos bis 1080p (1080 × 1920 oder 1920 × 1080 Pixel).")
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise IntegrationError("Die Bilddatei muss ein gültiges JPEG- oder WebP-Foto mit passender Endung sein.") from None
    return None


class SocialAPI:
    """Synchronous adapter for platform statistics and publishing."""

    def __init__(self, platform: str, access_token: str, remote_id: str, client=None, *, api_version="v24.0"):
        if platform not in ("instagram", "facebook", "tiktok"):
            raise IntegrationError("Unbekannte Social-Media-Plattform.")
        if not access_token:
            raise IntegrationError("Ein API-Zugriffstoken mit den benötigten Berechtigungen fehlt.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(remote_id or "")):
            raise IntegrationError("Eine gültige Plattform-Konto-ID bzw. Facebook-Seiten-ID fehlt.")
        if not re.fullmatch(r"v\d+\.\d+", api_version):
            raise IntegrationError("Ungültige Meta-API-Version.")
        self.platform, self.access_token, self.remote_id = platform, access_token, str(remote_id)
        self.base = f"https://graph.facebook.com/{api_version}"
        self.client = client if client is not None else httpx.Client(timeout=30, follow_redirects=False)
        self._owns_client = client is None

    def close(self):
        if self._owns_client:
            self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _request(self, method, url, *, authenticated=True, binary=False, error_messages=None, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        if authenticated:
            headers["Authorization"] = "Bearer " + self.access_token
        try:
            response = self.client.request(method, url, headers=headers, timeout=90 if binary else 30,
                                           follow_redirects=False, **kwargs)
            if binary:
                if not 200 <= response.status_code < 300:
                    raise IntegrationError(f"Video-Upload fehlgeschlagen (HTTP {response.status_code}).")
                return {}
            try:
                payload = response.json()
            except ValueError:
                raise IntegrationError(f"Die Plattform lieferte keine gültige JSON-Antwort (HTTP {response.status_code}).") from None
            if not isinstance(payload, dict):
                raise IntegrationError("Unerwartetes Antwortformat der Plattform.")
            error = payload.get("error")
            failed = isinstance(error, dict) and error.get("code") not in (None, "ok", 0)
            if not 200 <= response.status_code < 300 or failed:
                if error_messages is not None:
                    # The platform may echo URLs and credentials in its free text.
                    code = error.get("code") if isinstance(error, dict) else None
                    detail = error_messages.get(str(code), "Die Plattform hat die Anfrage abgelehnt.")
                    raise IntegrationError(f"{self.platform}: HTTP {response.status_code}: {detail}")
                detail = error.get("message", "Berechtigungen und Token prüfen.") if isinstance(error, dict) else "Berechtigungen und Token prüfen."
                raise IntegrationError(f"{self.platform}: HTTP {response.status_code}: " + _redact(detail, self.access_token))
            return payload
        except IntegrationError:
            raise
        except Exception as exc:
            if error_messages is not None:
                raise IntegrationError("Verbindungsfehler. Vor einem erneuten Upload den Status beim Anbieter prüfen.") from None
            raise IntegrationError("Plattform-Anfrage fehlgeschlagen: " + _redact(str(exc), self.access_token)) from None

    def _graph(self, method, path, **kwargs):
        return self._request(method, f"{self.base}/{path}", **kwargs)

    def sync(self) -> dict:
        if self.platform == "tiktok":
            profile = self._request("GET", "https://open.tiktokapis.com/v2/user/info/", params={
                "fields": "open_id,display_name,username,bio_description,follower_count,following_count,likes_count,video_count"}).get("data", {}).get("user", {})
            videos = self._request("POST", "https://open.tiktokapis.com/v2/video/list/", params={
                "fields": "id,title,share_url,create_time,view_count,like_count,comment_count,share_count"}, json={"max_count": 20}).get("data", {}).get("videos", [])
            posts = [{"remote_id": str(item["id"]), "title": item.get("title", ""), "url": item.get("share_url", ""),
                      "created_at": _iso_time(item.get("create_time")),
                      "stats": _counts(item, ("view_count", "like_count", "comment_count", "share_count"))} for item in videos]
            stats = _counts(profile, ("follower_count", "following_count", "likes_count", "video_count"))
        elif self.platform == "instagram":
            profile = self._graph("GET", self.remote_id, params={"fields": "id,username,name,followers_count,follows_count,media_count"})
            media = self._graph("GET", f"{self.remote_id}/media", params={"fields": "id,caption,permalink,timestamp,like_count,comments_count,media_type", "limit": 25}).get("data", [])
            posts = [{"remote_id": str(item["id"]), "title": item.get("caption", ""), "url": item.get("permalink", ""),
                      "created_at": item.get("timestamp", ""), "stats": _counts(item, ("like_count", "comments_count"))} for item in media]
            stats = _counts(profile, ("followers_count", "follows_count", "media_count"))
        else:
            profile = self._graph("GET", self.remote_id, params={"fields": "id,name,fan_count,followers_count,link"})
            media = self._graph("GET", f"{self.remote_id}/posts", params={"fields": "id,message,permalink_url,created_time,reactions.limit(0).summary(true),comments.limit(0).summary(true),shares", "limit": 25}).get("data", [])
            posts = []
            for item in media:
                counts = {}
                for field in ("reactions", "comments"):
                    value = item.get(field, {}).get("summary", {}).get("total_count")
                    if value is not None:
                        counts[field] = value
                if "count" in item.get("shares", {}):
                    counts["shares"] = item["shares"]["count"]
                posts.append({"remote_id": str(item["id"]), "title": item.get("message", ""), "url": item.get("permalink_url", ""),
                              "created_at": item.get("created_time", ""), "stats": counts})
            stats = _counts(profile, ("fan_count", "followers_count"))
        return {"profile": profile, "posts": posts, "stats": stats}

    def publish(self, path: Path, caption: str, public_url: str = "") -> dict:
        path = Path(path)
        if not path.is_file():
            raise IntegrationError("Die Mediendatei existiert nicht.")
        media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if self.platform == "tiktok" and (media_type.startswith("image/") or path.suffix.lower() in _TIKTOK_PHOTO_FORMATS):
            fallback = validate_tiktok_photo(path, caption, public_url)
            if fallback is not None:
                return fallback
            return self._tiktok_photo(caption, public_url)
        if not media_type.startswith(("image/", "video/")):
            raise IntegrationError("Bitte eine Bild- oder Videodatei auswählen.")
        if self.platform == "tiktok":
            return self._tiktok_upload(path, media_type)
        if self.platform == "instagram":
            return self._instagram_publish(path, media_type, caption, public_url)
        video = media_type.startswith("video/")
        with path.open("rb") as file:
            result = self._graph("POST", f"{self.remote_id}/{'videos' if video else 'photos'}",
                                 data={"description" if video else "caption": caption},
                                 files={"source": (path.name, file, media_type)})
        remote_id = str(result.get("post_id") or result.get("id") or "")
        if not remote_id:
            raise IntegrationError("Facebook hat keine Beitrags-ID zurückgegeben; Veröffentlichung im Browser prüfen, bevor erneut hochgeladen wird.")
        return {"remote_id": remote_id, "url": "https://www.facebook.com/" + remote_id,
                "status": "processing" if video else "published",
                "message": "Video wurde zur Verarbeitung übermittelt." if video else "Bild wurde veröffentlicht."}

    def _instagram_publish(self, path, media_type, caption, public_url):
        parsed = urlparse(public_url)
        host = parsed.hostname or ""
        local = host.lower() in ("localhost", "") or host.lower().endswith((".localhost", ".local"))
        try:
            local = local or not ipaddress.ip_address(host).is_global
        except ValueError:
            pass
        if parsed.scheme != "https" or local or parsed.username or parsed.password:
            return {"status": "needs_action", "remote_id": "", "url": "https://www.instagram.com/",
                    "message": "Instagram benötigt eine öffentlich erreichbare HTTPS-URL der Mediendatei und ein Professional-Konto. URL angeben oder die Datei im Anbieter-Browser veröffentlichen."}
        video = media_type.startswith("video/")
        fields = {"caption": caption, "video_url" if video else "image_url": public_url}
        if video:
            fields["media_type"] = "REELS"
        elif media_type != "image/jpeg":
            raise IntegrationError("Instagram Content Publishing benötigt JPEG-Bilder. Bild vorher als JPEG exportieren.")
        container = self._graph("POST", f"{self.remote_id}/media", data=fields).get("id")
        if not container:
            raise IntegrationError("Instagram hat keine Mediencontainer-ID zurückgegeben.")
        # Images also have asynchronous processing. Poll a bounded interval, then
        # keep the container ID so callers can report processing without reupload.
        for attempt in range(15):
            state = self._graph("GET", str(container), params={"fields": "status_code,status"})
            status = state.get("status_code")
            if status == "FINISHED":
                break
            if status in ("ERROR", "EXPIRED"):
                raise IntegrationError("Instagram-Medienverarbeitung fehlgeschlagen: " + _redact(state.get("status", status), self.access_token))
            if attempt < 14:
                time.sleep(2)
        else:
            return {"status": "processing", "remote_id": str(container), "url": "https://www.instagram.com/",
                    "message": "Instagram verarbeitet den Container noch. Er ist noch nicht veröffentlicht. Den Veröffentlichungsstatus später erneut prüfen, um den fertigen Container freizugeben."}
        return self._publish_instagram_container(str(container))

    def resume_publish(self, remote_id: str) -> dict:
        """Check a TikTok upload or finish an existing Instagram container."""
        if self.platform == "tiktok":
            return self._tiktok_status(remote_id)
        if self.platform != "instagram":
            raise IntegrationError("Das Fortsetzen der API-Veröffentlichung wird hier für Instagram-Mediencontainer unterstützt. Andere Uploads bitte im Anbieter-Dashboard prüfen.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(remote_id or "")):
            raise IntegrationError("Eine gültige Instagram-Container-ID fehlt.")
        state = self._graph("GET", remote_id, params={"fields": "status_code,status"})
        status = state.get("status_code")
        if status == "FINISHED":
            return self._publish_instagram_container(remote_id)
        if status in ("ERROR", "EXPIRED"):
            raise IntegrationError("Instagram-Medienverarbeitung fehlgeschlagen: " + _redact(state.get("status", status), self.access_token))
        if status == "PUBLISHED":
            return {"status": "needs_action", "remote_id": remote_id, "url": "https://www.instagram.com/",
                    "message": "Instagram meldet diesen Container bereits als veröffentlicht. Den Beitrag im Anbieter-Browser prüfen und die Kontobeiträge aktualisieren; der Container wird nicht erneut veröffentlicht."}
        return {"status": "processing", "remote_id": remote_id, "url": "https://www.instagram.com/",
                "message": "Instagram verarbeitet den Mediencontainer noch. Den Veröffentlichungsstatus später erneut prüfen."}

    def _publish_instagram_container(self, container):
        result = self._graph("POST", f"{self.remote_id}/media_publish", data={"creation_id": container})
        remote_id = str(result.get("id") or "")
        if not remote_id:
            raise IntegrationError("Instagram hat keine Beitrags-ID zurückgegeben; Veröffentlichung im Anbieter-Browser prüfen.")
        # The publish succeeded; a separate permalink lookup must never turn it
        # into a retryable upload error and cause a duplicate post.
        try:
            url = self._graph("GET", remote_id, params={"fields": "permalink"}).get("permalink", "")
        except IntegrationError:
            url = ""
        return {"status": "published", "remote_id": remote_id, "url": url, "message": "Instagram-Beitrag wurde veröffentlicht."}

    def _tiktok_draft_request(self, endpoint: str, body: dict) -> dict:
        payload = self._request("POST", f"https://open.tiktokapis.com/v2/post/publish/{endpoint}/",
                                headers={"Content-Type": "application/json; charset=UTF-8"},
                                json=body, error_messages=_TIKTOK_DRAFT_ERRORS)
        data, error = payload.get("data"), payload.get("error")
        if not isinstance(data, dict) or not isinstance(error, dict) or error.get("code") != "ok":
            raise IntegrationError("Unerwartete Antwort von TikTok. Vor einem erneuten Upload den Posteingang prüfen.")
        return data

    def _tiktok_photo(self, caption: str, public_url: str) -> dict:
        data = self._tiktok_draft_request("content/init", {
            "media_type": "PHOTO", "post_mode": "MEDIA_UPLOAD",
            "post_info": {"description": caption},
            "source_info": {"source": "PULL_FROM_URL", "photo_images": [public_url], "photo_cover_index": 0},
        })
        publish_id = data.get("publish_id")
        if not isinstance(publish_id, str) or not _TIKTOK_UPLOAD_ID.fullmatch(publish_id) or publish_id == self.access_token:
            raise IntegrationError("TikTok hat keine gültige Upload-ID zurückgegeben. Vor einem erneuten Upload den Posteingang prüfen.")
        return {"status": "processing", "remote_id": publish_id, "url": "https://www.tiktok.com/",
                "message": "TikTok ruft das Foto für einen Entwurf ab. Status später prüfen. Es wurde nichts veröffentlicht."}

    def _tiktok_status(self, publish_id: str) -> dict:
        if not isinstance(publish_id, str) or not _TIKTOK_UPLOAD_ID.fullmatch(publish_id):
            raise IntegrationError("Eine gültige TikTok-Upload-ID fehlt.")
        data = self._tiktok_draft_request("status/fetch", {"publish_id": publish_id})
        state = data.get("status")
        if state in ("PROCESSING_UPLOAD", "PROCESSING_DOWNLOAD"):
            status, message = "processing", "TikTok überträgt die Datei noch. Status später erneut prüfen."
        elif state == "SEND_TO_USER_INBOX":
            status, message = "needs_action", "Den Entwurf im TikTok-Posteingang öffnen, prüfen und selbst veröffentlichen."
        elif state == "PUBLISH_COMPLETE":
            status, message = "published", "TikTok bestätigt die Veröffentlichung des Entwurfs."
        elif state == "FAILED":
            status, message = "failed", "TikTok konnte den Upload nicht abschließen."
            if data.get("fail_reason") == "photo_pull_failed":
                message = "TikTok konnte das Foto nicht abrufen. HTTPS-Adresse und Erreichbarkeit ohne Weiterleitung prüfen."
            elif data.get("fail_reason") == "picture_size_check_failed":
                message = "TikTok hat die Auflösung abgelehnt. Die Abmessungen der bereitgestellten Datei prüfen."
            elif data.get("fail_reason") == "file_format_check_failed":
                message = "TikTok hat das Dateiformat der bereitgestellten Datei abgelehnt."
        else:
            raise IntegrationError("TikTok hat keinen bekannten Upload-Status zurückgegeben.")
        return {"status": status, "remote_id": publish_id, "url": "https://www.tiktok.com/", "message": message}

    def _tiktok_upload(self, path, media_type):
        if media_type not in ("video/mp4", "video/quicktime", "video/webm"):
            return {"status": "needs_action", "remote_id": "", "url": "https://www.tiktok.com/tiktokstudio/upload",
                    "message": "Diese Datei bitte manuell in TikTok hochladen. Die API unterstützt hier MP4-, MOV- und WebM-Videos sowie JPEG- und WebP-Fotos als Entwürfe."}
        size = path.stat().st_size
        if size <= 0:
            raise IntegrationError("Die Videodatei ist leer.")
        chunk = min(size, 10 * 1024 * 1024)
        # TikTok requires floor(size/chunk), with trailing bytes merged into
        # the final chunk (a separate tiny trailing chunk is invalid).
        count = size // chunk
        if count > 1000 or size > 4 * 1024**3:
            raise IntegrationError("Die Videodatei ist für den TikTok-Upload zu groß.")
        result = self._request("POST", "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/", json={
            "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}})
        data = result.get("data", {})
        upload_url = data.get("upload_url", "")
        parsed = urlparse(upload_url)
        host = parsed.hostname or ""
        if parsed.scheme != "https" or not (host == "tiktokapis.com" or host.endswith(".tiktokapis.com")) or parsed.username or parsed.password:
            raise IntegrationError("TikTok hat keine vertrauenswürdige Upload-URL zurückgegeben.")
        publish_id = str(data.get("publish_id") or "")
        if not publish_id:
            raise IntegrationError("TikTok hat keine Upload-ID zurückgegeben.")
        with path.open("rb") as file:
            offset = 0
            for index in range(count):
                length = size - offset if index == count - 1 else chunk
                payload = file.read(length)
                if len(payload) != length:
                    raise IntegrationError("Die Videodatei wurde während des Uploads verändert.")
                self._request("PUT", upload_url, authenticated=False, binary=True, content=payload,
                              headers={"Content-Type": media_type,
                                       "Content-Range": f"bytes {offset}-{offset + len(payload) - 1}/{size}"})
                offset += len(payload)
        return {"status": "needs_action", "remote_id": publish_id, "url": "https://www.tiktok.com/",
                "message": "Das Video wurde als TikTok-Entwurf hochgeladen. In TikTok die Posteingangs-Benachrichtigung öffnen, Beschreibung ergänzen und den Beitrag selbst veröffentlichen. Es ist noch kein öffentlicher Beitrag."}
