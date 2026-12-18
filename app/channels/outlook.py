"""Delegated Microsoft sign-in and read-only Outlook inbox access."""
from __future__ import annotations

from uuid import UUID

import httpx
import msal

from .integrations import IntegrationError, mail_text


SCOPES = ["User.Read", "Mail.Read"]
CONNECT_HINT = "Bitte 'email connect MAIL-ID --client-id APP-ID' ausführen oder mit 'email open MAIL-ID' im Browser öffnen."


def _graph_get(path: str, token: str, params: dict) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Prefer": 'outlook.body-content-type="text"'}
    try:
        response = httpx.get(
            "https://graph.microsoft.com/v1.0/me" + path,
            params=params, headers=headers, timeout=30, follow_redirects=False, trust_env=False,
        )
    except httpx.HTTPError:
        raise IntegrationError("Microsoft Graph ist nicht erreichbar.") from None
    if response.status_code in (401, 403):
        raise IntegrationError("Microsoft hat den Lesezugriff abgelehnt. " + CONNECT_HINT)
    if response.status_code != 200:
        raise IntegrationError(f"Microsoft Graph meldet HTTP {response.status_code}.")
    try:
        data = response.json()
    except ValueError:
        raise IntegrationError("Microsoft Graph lieferte ungültiges JSON.") from None
    if not isinstance(data, dict):
        raise IntegrationError("Unerwartete Antwort von Microsoft Graph.")
    return data


def _application(client_id: str, cache: msal.SerializableTokenCache):
    return msal.PublicClientApplication(
        client_id, authority="https://login.microsoftonline.com/common", token_cache=cache, timeout=20,
    )


def authorize(address: str, client_id: str) -> dict:
    """Bind one fresh MSAL cache to the mailbox the user selected."""
    try:
        client_id = str(UUID(client_id.strip()))
    except ValueError:
        raise ValueError("Die Microsoft-Anwendungs-ID muss eine UUID sein.") from None
    cache = msal.SerializableTokenCache()
    try:
        app = _application(client_id, cache)
        result = app.acquire_token_interactive(scopes=SCOPES, login_hint=address, timeout=300)
    except Exception:
        # MSAL exceptions can contain the authorization request or token response.
        raise IntegrationError("Microsoft-Anmeldung fehlgeschlagen. Prüfe Client-ID, Browser und Verbindung.") from None
    if not result or not result.get("access_token"):
        raise IntegrationError("Die Microsoft-Anmeldung wurde abgebrochen oder der Zugriff abgelehnt.")

    profile = _graph_get("", result["access_token"], {"$select": "mail,userPrincipalName,proxyAddresses"})
    addresses = [profile.get("mail"), profile.get("userPrincipalName")]
    for alias in profile.get("proxyAddresses") or []:
        if isinstance(alias, str) and alias.lower().startswith("smtp:"):
            addresses.append(alias[5:])
    if address.casefold() not in {a.casefold() for a in addresses if isinstance(a, str)}:
        raise IntegrationError("Die Microsoft-Anmeldung passt nicht zur gespeicherten Postfachadresse. "
                               "Bitte das zugehörige Konto wählen oder die Hauptadresse verwenden.")
    return {"client_id": client_id, "cache": cache.serialize()}


def acquire_token(auth: dict | None) -> tuple[str, dict | None]:
    """Refresh silently, returning new encrypted-vault data only when it changed."""
    if not auth:
        raise IntegrationError("Outlook ist noch nicht mit Microsoft verbunden. " + CONNECT_HINT)
    cache = msal.SerializableTokenCache()
    try:
        cache.deserialize(auth["cache"])
        app = _application(auth["client_id"], cache)
        accounts = app.get_accounts()
        result = app.acquire_token_silent(SCOPES, account=accounts[0]) if len(accounts) == 1 else None
    except Exception:
        raise IntegrationError("Die Microsoft-Anmeldung konnte nicht geladen oder erneuert werden. " + CONNECT_HINT) from None
    if not result or not result.get("access_token"):
        raise IntegrationError("Outlook benötigt eine erneute Anmeldung. " + CONNECT_HINT)
    updated = {**auth, "cache": cache.serialize()} if cache.has_state_changed else None
    return result["access_token"], updated


def read_inbox(token: str) -> list[dict]:
    data = _graph_get("/mailFolders/inbox/messages", token, {
        "$select": "id,subject,from,receivedDateTime,body",
        "$orderby": "receivedDateTime desc",
        "$top": 30,
    })
    if not isinstance(data.get("value"), list):
        raise IntegrationError("Microsoft Graph hat keine gültige Nachrichtenliste geliefert.")
    messages = []
    for item in data["value"]:
        sender = (item.get("from") or {}).get("emailAddress") or {}
        body = item.get("body") or {}
        messages.append({
            "id": item["id"],
            "subject": item.get("subject") or "(Ohne Betreff)",
            "sender": sender.get("address") or sender.get("name") or "",
            "date": item.get("receivedDateTime") or "",
            "body": mail_text(body.get("content") or "", body.get("contentType", "").lower() == "html"),
        })
    return messages
