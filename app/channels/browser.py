"""Visible account setup helpers; provider verification remains with the user.

Each account gets a separate, non-persistent Chromium context. Cookies and login
sessions live in memory only and disappear when this application is closed.
Playwright's synchronous API is used exclusively on one dedicated thread.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
import time
import webbrowser


EMAIL_PROVIDERS = {
    "proton": {"name": "Proton Mail", "domain": "proton.me",
               "signup_url": "https://account.proton.me/mail/signup?plan=free",
               "inbox_url": "https://mail.proton.me/", "imap_host": None, "imap_port": None},
    "tuta": {"name": "Tuta", "domain": "tuta.com",
             "signup_url": "https://app.tuta.com/signup", "inbox_url": "https://app.tuta.com/",
             "imap_host": None, "imap_port": None},
    "mailbox": {"name": "mailbox.org", "domain": "mailbox.org",
                "signup_url": "https://register.mailbox.org/", "inbox_url": "https://office.mailbox.org/",
                "imap_host": "imap.mailbox.org", "imap_port": 993},
    "outlook": {"name": "Outlook.com", "domain": "outlook.com",
                "signup_url": "https://outlook.live.com/mail/?prompt=create_account",
                "inbox_url": "https://outlook.live.com/mail/", "imap_host": None, "imap_port": None},
}

SOCIAL_PROVIDERS = {
    "tiktok": {"name": "TikTok", "signup_url": "https://www.tiktok.com/signup/phone-or-email/email",
               "home_url": "https://www.tiktok.com/"},
    "instagram": {"name": "Instagram", "signup_url": "https://www.instagram.com/accounts/emailsignup/",
                  "home_url": "https://www.instagram.com/"},
    "facebook": {"name": "Facebook", "signup_url": "https://www.facebook.com/r.php",
                 "home_url": "https://www.facebook.com/"},
}

_DOMAINS = {
    "proton": ("proton.me", "protonmail.com"), "tuta": ("tuta.com", "tutanota.com"),
    "outlook": ("signup.live.com", "login.live.com", "login.microsoftonline.com"),
    "mailbox": ("mailbox.org",), "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",), "facebook": ("facebook.com",),
}


def _trusted(url: str, provider: str) -> bool:
    parsed = urlparse(url)
    if provider == "outlook":
        # Outlook redirects to Microsoft identity pages. Never fill forms inside webmail.
        return parsed.scheme == "https" and parsed.netloc.lower() in _DOMAINS[provider]
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == domain or host.endswith("." + domain)
                                            for domain in _DOMAINS[provider])


def _wait_for_inputs(page, provider: str, selectors: list[tuple[str, str]], timeout_ms: int = 8000) -> bool:
    """Let provider SPAs mount their form while pumping Playwright's event loop."""
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        try:
            frames = page.frames
        except Exception:
            return False
        for frame in frames:
            if not _trusted(frame.url, provider):
                continue
            for selector, value in selectors:
                if not value:
                    continue
                try:
                    matches = frame.locator(selector)
                    for index in range(min(matches.count(), 4)):
                        field = matches.nth(index)
                        if field.is_visible() and field.is_editable():
                            return True
                except Exception:
                    continue
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            # Called exclusively on the dedicated browser worker. Unlike a
            # Python sleep, this also lets Playwright receive new frame events.
            page.wait_for_timeout(min(200, remaining * 1000))
        except Exception:
            return False
    return False


class BrowserAssistant:
    """Call from any background worker; all browser operations retain affinity."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)  # deliberately never stores browser profiles
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="social-browser")
        self._playwright = None
        self._browser = None
        self._contexts = {}
        self._closed = False

    def signup(self, kind: str, record: dict, password: str, email_address: str = "") -> dict:
        return self._dispatch(kind, record, password, email_address, signup=True)

    def open(self, kind: str, record: dict, password: str = "") -> dict:
        return self._dispatch(kind, record, password, "", signup=False)

    def _dispatch(self, kind, record, password, email_address, signup):
        if self._closed:
            raise RuntimeError("Der Browser-Assistent ist bereits geschlossen.")
        providers = EMAIL_PROVIDERS if kind in ("email", "mail") else SOCIAL_PROVIDERS if kind == "social" else None
        if providers is None:
            raise ValueError("Unbekannter Kontotyp.")
        provider = record.get("provider") if kind in ("email", "mail") else record.get("platform", record.get("provider"))
        if provider not in providers:
            raise ValueError("Unbekannter Anbieter.")
        info = providers[provider]
        url = info["signup_url"] if signup else info.get("inbox_url", info.get("home_url"))
        if provider == "tiktok" and not signup and record.get("login_method") == "qr":
            url = "https://www.tiktok.com/login/qrcode"
        return self._executor.submit(self._show, provider, kind, dict(record), password,
                                     email_address, url, signup).result()

    def _show(self, provider, kind, record, password, email_address, url, signup):
        try:
            if self._browser is None or not self._browser.is_connected():
                from playwright.sync_api import sync_playwright
                if self._playwright is None:
                    self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.launch(headless=False)
                self._contexts.clear()
        except Exception:
            # No secret is passed in the URL, clipboard or external browser call.
            try:
                opened = webbrowser.open(url, new=1, autoraise=True)
            except Exception:
                opened = False
            return {"status": "needs_action", "url": url, "managed_window": False,
                    "message": ("Der isolierte Browser ist nicht verfügbar. "
                                + ("Die Anbieterseite wurde im Standardbrowser geöffnet. " if opened else "Öffne die angezeigte Anbieterseite manuell. ")
                                + "Zugangsdaten dort selbst eingeben. Für automatische Formularhilfe: "
                                "Playwright installieren und 'python -m playwright install chromium' ausführen."
                                + (" Die erfolgreiche Registrierung anschließend bestätigen." if signup else ""))}

        key = (provider, str(record.get("id") or record.get("address") or record.get("name")))
        context = self._contexts.get(key)
        try:
            if context is None:
                context = self._browser.new_context(accept_downloads=False)
                self._contexts[key] = context
            pages = [page for page in context.pages if not page.is_closed()]
            page = pages[0] if pages else context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.bring_to_front()
        except Exception:
            return {"status": "needs_action", "url": url, "managed_window": self._has_open_windows(),
                    "message": "Die Anbieterseite konnte nicht vollständig geladen werden. Prüfe das Browserfenster und versuche es erneut."}

        if provider == "tiktok" and not signup and record.get("login_method") == "qr":
            return {"status": "needs_action", "url": url, "managed_window": True,
                    "message": "Mit dem iPhone den QR-Code in TikTok bestätigen und das aktive Profil prüfen."}
        address = str(record.get("address", "")) if kind in ("email", "mail") else str(email_address or record.get("email_address") or "")
        username = str(record.get("username") or record.get("name") or address.split("@")[0])
        # Selectors intentionally omit birth dates, legal names and consent fields.
        # We never guess these facts, accept contracts or interact with CAPTCHAs.
        selectors = {
            "proton": [('#username, input[name="username"]', username if signup else address),
                       ('input[type="password"]', password)],
            "tuta": [('input[autocomplete="username"], input[type="email"], input[name="mailAddress"]', address or username),
                     ('input[type="password"]', password)],
            "mailbox": [('input[name="localpart"], input[name="username"]', username if signup else address),
                        ('input[type="password"]', password)],
            "outlook": [
                ('#MemberName, input[name="MemberName"], input[name="usernameInput"]', username),
                ('input[name="Password"], input[autocomplete="new-password"]', password),
            ] if signup else [
                ('input[name="loginfmt"], input[autocomplete="username"]', address),
                ('input[name="passwd"], input[autocomplete="current-password"]', password),
            ],
            "instagram": [('input[name="emailOrPhone"]', address), ('input[name="username"]', username),
                          ('input[name="password"], input[type="password"]', password)],
            "facebook": [('input[name="reg_email__"], input[name="email"]', address),
                         ('input[name="reg_passwd__"], input[name="pass"]', password)],
            "tiktok": [('input[name="email"], input[type="email"]', address),
                       ('input[type="password"]', password)],
        }
        _wait_for_inputs(page, provider, selectors[provider])
        filled = 0
        for frame in page.frames:
            # A provider may embed an unrelated CAPTCHA/payment frame. Never fill it.
            if not _trusted(frame.url, provider):
                continue
            for selector, value in selectors[provider]:
                if not value:
                    continue
                try:
                    matches = frame.locator(selector)
                    for index in range(min(matches.count(), 4)):
                        field = matches.nth(index)
                        if field.is_visible() and field.is_editable():
                            field.fill(value, timeout=1200)
                            filled += 1
                except Exception:
                    continue
        return {"status": "needs_action" if signup else "opened", "url": url, "managed_window": True,
                "message": ((f"{filled} Formularfelder wurden vorbereitet. " if filled else "Das Anbieterfenster ist geöffnet. ")
                            + ("Prüfe die Eingaben und schließe Registrierung, CAPTCHA, Verifikation und gegebenenfalls Tarifauswahl im Browser ab. "
                               "Danach die erfolgreiche Kontoerstellung bestätigen."
                               if signup else "Anmeldung und gegebenenfalls Zwei-Faktor-Prüfung im Browser abschließen.")
                            + " Die isolierte Browsersitzung bleibt bis zum Schließen des Fensters oder zum Programmende geöffnet.")}

    def has_open_windows(self) -> bool:
        """Check live pages on the same thread that owns the Playwright event loop."""
        return not self._closed and self._executor.submit(self._has_open_windows).result()

    def _has_open_windows(self) -> bool:
        if self._browser is None or not self._browser.is_connected():
            return False
        for context in self._contexts.values():
            for page in context.pages:
                try:
                    # A synchronous API call processes queued close/disconnect events.
                    page.wait_for_timeout(1)
                    if not page.is_closed():
                        return True
                except Exception:
                    continue
        return False

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self._executor.submit(self._stop).result()
        finally:
            self._executor.shutdown(wait=True)

    def _stop(self):
        try:
            if self._browser is not None:
                self._browser.close()
        finally:
            if self._playwright is not None:
                self._playwright.stop()
            self._contexts.clear()
            self._browser = self._playwright = None
