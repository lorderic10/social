"""Konto- und Postfachbefehle für den Agenten im Editor."""
from __future__ import annotations

from ..channels.browser import EMAIL_PROVIDERS, SOCIAL_PROVIDERS
from .common import content_summary, read_secret, show_credentials


def _record(records, record_id):
    for record in records:
        if record["id"] == record_id:
            return record
    raise ValueError("Eintrag nicht gefunden.")


def _email_show(service, args):
    email = _record(service.list_emails(), args.id)
    accounts = [a for a in service.list_accounts() if a["email_id"] == args.id]
    overview = {**email, "accounts": accounts}
    if args.with_inbox:
        from ..channels.integrations import IntegrationError
        try:
            overview["inbox"] = service.fetch_inbox(args.id)
        except IntegrationError as exc:
            overview["inbox_error"] = str(exc)
    return overview


def _account_show(service, args):
    account = _record(service.list_accounts(), args.id)
    content = [content_summary(item) for item in service.list_content()
               if item.get("account_id") == args.id or args.id in item.get("published", {})]
    return {**account, "content": content}


def _email_add(service, args):
    password = "" if args.provider == "outlook" else read_secret("Passwort des Postfachs")
    return service.add_email(args.address, args.provider, password,
                             args.imap_host, args.imap_port, args.imap_username)


def _email_update(service, args):
    fields = {k: getattr(args, k) for k in ("address", "imap_host", "imap_port", "imap_username", "imap_ca_file")
              if getattr(args, k) is not None}
    if args.password:
        fields["password"] = read_secret("Neues Passwort des Postfachs")
    if args.imap_password:
        fields["imap_password"] = read_secret("Separates IMAP-Passwort")
    if not fields:
        raise ValueError("Mindestens eine E-Mail-Einstellung angeben. Optionen stehen unter email update --help.")
    return service.update_email(args.id, **fields)


def _account_add(service, args):
    return service.create_account(args.name, args.platform, args.email, args.description,
                                  password="" if args.qr else read_secret("Passwort des Social-Media-Kontos"),
                                  existing=True, qr=args.qr)


def _account_update(service, args):
    fields = {k: getattr(args, k) for k in ("name", "description", "profile_picture", "remote_id")
              if getattr(args, k) is not None}
    if args.password:
        fields["password"] = read_secret("Neues Kontopasswort")
    if args.access_token:
        fields["access_token"] = read_secret("Plattform-Zugriffstoken")
    if not fields:
        raise ValueError("Mindestens eine Kontoeinstellung angeben. Optionen stehen unter account update --help.")
    return service.update_account(args.id, **fields)


def _command(commands, name, help_text, run, *, record=False):
    parser = commands.add_parser(name, help=help_text, description=help_text)
    if record:
        parser.add_argument("id", metavar="ID", help="Lokale ID aus der Listenansicht")
    parser.set_defaults(run=run)
    return parser


def register(subparsers):
    email = subparsers.add_parser("email", help="Postfächer und Anmeldungen verwalten")
    mail = email.add_subparsers(dest="email_command", required=True)
    _command(mail, "list", "Gespeicherte Postfächer auflisten", lambda s, a: s.list_emails())
    show = _command(mail, "show", "Postfach mit verknüpften Social-Konten anzeigen", _email_show, record=True)
    show.add_argument("--with-inbox", action="store_true", help="Zusätzlich den aktuellen Posteingang abrufen")
    create = _command(mail, "create", "Neue Postfächer beim Anbieter registrieren", lambda s, a: s.create_emails(a.name, a.provider))
    create.add_argument("--provider", choices=EMAIL_PROVIDERS, nargs="+", action="extend", required=True, help="Ein oder mehrere Mailanbieter")
    create.add_argument("--name", default="", help="Gewünschter Adressname (sonst zufällig)")
    add = _command(mail, "add", "Bestehendes Postfach aufnehmen. Outlook benötigt nur die Adresse.", _email_add)
    add.add_argument("address", metavar="ADRESSE")
    add.add_argument("--provider", choices=EMAIL_PROVIDERS, required=True)
    add.add_argument("--imap-host", default="", help="Abweichender IMAP-Server")
    add.add_argument("--imap-port", type=int, help="IMAP-Port (Standard 993)")
    add.add_argument("--imap-username", default="", help="Abweichender IMAP-Anmeldename")
    update = _command(mail, "update", "Postfach- oder IMAP-Einstellungen ändern", _email_update, record=True)
    update.add_argument("--address", help="Tatsächliche E-Mail-Adresse")
    update.add_argument("--imap-host", help="IMAP-Server")
    update.add_argument("--imap-port", type=int, help="IMAP-Port")
    update.add_argument("--imap-username", help="IMAP-Anmeldename")
    update.add_argument("--imap-ca-file", help="Pfad zum CA-Zertifikat einer lokalen Mail-Bridge")
    update.add_argument("--password", action="store_true", help="Neues Postfachpasswort verdeckt eingeben")
    update.add_argument("--imap-password", action="store_true", help="Separates IMAP-Passwort verdeckt eingeben")
    confirm = _command(mail, "confirm", "Eine erfolgreich abgeschlossene Registrierung bestätigen",
                       lambda s, a: s.confirm_email(a.id, a.address), record=True)
    confirm.add_argument("--address", default="", help="Die tatsächlich erhaltene Adresse")
    _command(mail, "signup", "Registrierungsfenster erneut öffnen",
             lambda s, a: s.start_email_signup(a.id), record=True)
    _command(mail, "open", "Postfach im Browser öffnen", lambda s, a: s.open_inbox(a.id), record=True)
    connect = _command(mail, "connect", "Lesenden Zugriff auf Outlook im Microsoft-Anmeldefenster erlauben",
                       lambda s, a: s.connect_outlook(a.id, a.client_id), record=True)
    connect.add_argument("--client-id", required=True, help="Anwendungs-ID der eigenen Microsoft-Entra-App")
    _command(mail, "disconnect", "Gespeicherte Microsoft-Anmeldung für dieses Postfach lokal entfernen",
             lambda s, a: s.disconnect_outlook(a.id), record=True)
    _command(mail, "inbox", "Nachrichten per IMAP oder Microsoft Graph abrufen", lambda s, a: s.fetch_inbox(a.id), record=True)
    _command(mail, "credentials", "Zugangsdaten im interaktiven Terminal einsehen",
             lambda s, a: show_credentials(s.email_credentials(a.id)), record=True)
    delete = _command(mail, "delete", "Zugangsdaten als Text exportieren und das Postfach lokal entfernen",
                      lambda s, a: {"export_path": s.delete_email(a.id, a.export_dir)}, record=True)
    delete.add_argument("--export-dir", default="", help="Vorhandener Ordner für den Export (Standard: Schreibtisch)")

    account = subparsers.add_parser("account", help="Social-Media-Konten und ihre Statistiken verwalten")
    social = account.add_subparsers(dest="account_command", required=True)
    _command(social, "list", "Social-Konten auflisten", lambda s, a: s.list_accounts())
    _command(social, "show", "Kanal, Beiträge, lokale Inhalte und Statistiken anzeigen", _account_show, record=True)
    for name, description, run in (("create", "Neues Social-Konto beim Anbieter registrieren",
                                    lambda s, a: s.create_account(a.name, a.platform, a.email, a.description)),
                                   ("add", "Ein bereits bestehendes Social-Konto aufnehmen", _account_add)):
        parser = _command(social, name, description, run)
        parser.add_argument("name", metavar="NAME", help="Kontoname")
        parser.add_argument("--platform", required=True, choices=SOCIAL_PROVIDERS)
        parser.add_argument("--email", required=True, metavar="MAIL-ID", help="Lokale ID eines aktiven Postfachs")
        parser.add_argument("--description", required=True, help="Kanalbeschreibung für künftige Inhalte")
        if name == "add":
            parser.add_argument("--qr", action="store_true", help="Bestehendes TikTok-Konto ohne Passwort per QR anmelden")
    update = _command(social, "update", "Lokales Kanalprofil oder Plattformzugang ändern", _account_update, record=True)
    update.add_argument("--name", help="Kontoname")
    update.add_argument("--description", help="Lokale Kanalbeschreibung für künftige Inhalte")
    update.add_argument("--profile-picture", metavar="DATEI",
                        help="Profilbild (PNG oder JPEG) nur lokal hinterlegen, ohne Upload zur Plattform")
    update.add_argument("--remote-id", help="Konto- bzw. Seiten-ID beim Anbieter")
    update.add_argument("--access-token", action="store_true", help="Plattform-Zugriffstoken verdeckt eingeben")
    update.add_argument("--password", action="store_true", help="Neues Kontopasswort verdeckt eingeben")
    _command(social, "signup", "Registrierungsfenster erneut öffnen",
             lambda s, a: s.start_account_signup(a.id), record=True)
    _command(social, "open", "Social-Konto im Browser öffnen", lambda s, a: s.open_account(a.id), record=True)
    _command(social, "confirm", "Eine erfolgreich abgeschlossene Registrierung bestätigen",
             lambda s, a: s.confirm_account(a.id), record=True)
    _command(social, "sync", "Aktuelle Beiträge und Statistiken beim Anbieter abrufen", lambda s, a: s.sync_account(a.id), record=True)
    _command(social, "credentials", "Zugangsdaten im interaktiven Terminal einsehen",
             lambda s, a: show_credentials(s.account_credentials(a.id)), record=True)
    delete = _command(social, "delete", "Zugangsdaten als Text exportieren und das Konto lokal entfernen",
                      lambda s, a: {"export_path": s.delete_account(a.id, a.export_dir)}, record=True)
    delete.add_argument("--export-dir", default="", help="Vorhandener Ordner für den Export (Standard: Schreibtisch)")
