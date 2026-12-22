"""Agent-facing commands for media, provider settings and persistent memory."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from ..ai.providers import PROVIDERS
from ..ai.vidu import ASPECT_RATIOS, RESOLUTIONS
from .common import content_summary, read_secret


def _action(group, name, help_text, run):
    parser = group.add_parser(name, help=help_text, description=help_text)
    parser.set_defaults(run=run)
    return parser


def _content_list(service, args):
    return [
        content_summary(item)
        for item in service.list_content()
        if not args.account or item.get("account_id") == args.account or args.account in item.get("published", {})
    ]


def _providers(_service, _args):
    return {name: {"chat": config.get("chat", True),
                   **{key: config[key] for key in ("name", "default_model", "image_models", "video_models",
                                                   "audio_models", "dialogue_models", "lipsync_models") if key in config}}
            for name, config in PROVIDERS.items()}


def _generate(service, args):
    return service.generate_content(
        args.prompt, args.kind, args.account, provider=args.provider,
        reference_images=tuple(args.reference_image), duration=args.duration, resolution=args.resolution,
        aspect_ratio=args.aspect_ratio, off_peak=args.off_peak, audio=args.audio, dry_run=args.dry_run,
    )


def _set_model(service, args):
    settings = {}
    if args.kind == "chat":
        if not PROVIDERS[args.provider].get("chat", True):
            raise ValueError(f"{args.provider} unterstützt hier keinen Chat.")
        model = args.model or service.get_settings()["providers"][args.provider]["model"]
        settings["providers"] = {args.provider: {"model": model}}
    else:
        models = PROVIDERS[args.provider][f"{args.kind}_models"]
        if not models:
            raise ValueError(f"{args.provider} unterstützt diesen Medientyp nicht.")
        model = args.model or models[0]
    settings[f"{args.kind}_provider"] = args.provider
    settings[f"{args.kind}_model"] = model
    service.save_settings(settings)
    return service.get_settings()


def _set_key(service, args):
    key = read_secret(f"API-Schlüssel für {PROVIDERS[args.provider]['name']}").strip()
    if not key:
        raise ValueError("Der API-Schlüssel ist leer.")
    service.save_settings({}, {args.provider: key})
    return {"provider": args.provider, "has_key": True}


def _remove_key(service, args):
    service.save_settings({}, {args.provider: None})
    return {"provider": args.provider, "has_key": False}


def _write_memory(service, args):
    from ..core.service import MEMORY_MAX_BYTES

    if args.file == "-":
        data = sys.stdin.buffer.read(MEMORY_MAX_BYTES + 1)
    else:
        with Path(args.file).expanduser().open("rb") as source:
            data = source.read(MEMORY_MAX_BYTES + 1)
    if len(data) > MEMORY_MAX_BYTES:
        raise ValueError("MEMORY.md darf maximal 128 KB groß sein.")
    service.write_memory(data.decode("utf-8"))
    return {"saved": True}


def register(subparsers):
    content = subparsers.add_parser("content", help="Entwürfe, Medien und Veröffentlichungen verwalten.")
    actions = content.add_subparsers(required=True)
    listing = _action(actions, "list", "Lokale Inhalte mit Status und Statistiken auflisten.", _content_list)
    listing.add_argument("--account", default="", help="Nur Inhalte für dieses Konto oder dort veröffentlichte Beiträge.")
    show = _action(actions, "show", "Inhalt mit Pfad, Text und Veröffentlichungen anzeigen.",
                   lambda s, a: s.get_content(a.id))
    show.add_argument("id", help="Inhalts-ID")
    add = _action(actions, "import", "Bild, Video oder Textdatei als lokalen Entwurf übernehmen.",
                  lambda s, a: s.import_content(a.file, a.account, a.title))
    add.add_argument("file", metavar="DATEI")
    add.add_argument("--account", default="", help="Zielkanal (Konto-ID)")
    add.add_argument("--title", default="", help="Titel des Entwurfs")
    generate = _action(actions, "generate", "Entwurf über einen KI-Anbieter erstellen (kostenpflichtiger API-Aufruf).",
                       _generate)
    generate.set_defaults(requires_vault=lambda a: not (a.dry_run and a.provider == "vidu" and not a.account))
    generate.add_argument("kind", choices=("text", "image", "video"))
    generate.add_argument("prompt", help="Beschreibung des gewünschten Inhalts")
    generate.add_argument("--account", default="", help="Kanalbeschreibung dieses Kontos einbeziehen.")
    video = generate.add_argument_group("Video")
    video.add_argument("--provider", choices=[p for p, cfg in PROVIDERS.items() if cfg["video_models"]],
                       default="", help="Videoanbieter nur für diesen Auftrag auswählen.")
    video.add_argument("--reference-image", type=Path, action="append", default=[], metavar="DATEI",
                       help="Lokales Referenzbild mitsenden. Wiederholbar für Vidu und MiniMax H3-NC.")
    vidu = generate.add_argument_group("Vidu Q3 Turbo")
    vidu.add_argument("--aspect-ratio", choices=ASPECT_RATIOS, help="Seitenverhältnis (Vorgabe 9:16).")
    vidu.add_argument("--duration", type=int, metavar="SEKUNDEN", help="1–16 Sekunden, mit Referenzen 3–16 (Vorgabe 6).")
    vidu.add_argument("--resolution", choices=RESOLUTIONS, help="Auflösung (Vorgabe 540p).")
    vidu.add_argument("--off-peak", action=argparse.BooleanOptionalAction,
                      help="Günstigerer Tarif mit bis zu 48 Stunden Wartezeit (Vorgabe aktiv).")
    vidu.add_argument("--audio", action=argparse.BooleanOptionalAction,
                      help="Ton erzeugen (Vorgabe aktiv). Ohne Ton zusätzlich --no-off-peak wählen.")
    vidu.add_argument("--dry-run", action="store_true", help="Eingaben lokal prüfen und Credits schätzen, ohne API-Aufruf.")
    poll = _action(actions, "poll", "Laufenden Videoauftrag abfragen und fertiges Video speichern.",
                   lambda s, a: s.poll_content(a.id))
    poll.add_argument("id", help="Inhalts-ID des Videoauftrags")
    publish = _action(actions, "publish", "Inhalt zum angegebenen Konto hochladen oder veröffentlichen.",
                      lambda s, a: s.publish_content(a.id, a.account, a.caption, a.public_url,
                                                     story=a.story, part=a.part))
    publish.add_argument("id", help="Inhalts-ID")
    publish.add_argument("--account", required=True, help="Zielkonto (Konto-ID)")
    publish.add_argument("--caption", default="", help="Beitragstext")
    publish.add_argument("--public-url", default="", help="HTTPS-Medienadresse für Instagram oder TikTok-Foto (verifizierte Domain)")
    publish.add_argument("--story", default="", help="Stabiler Storyname für TikTok-Videos der Redaktion")
    publish.add_argument("--part", type=int, default=0, help="Fortlaufender Story-Teil ab 1")
    resume = _action(actions, "poll-publication", "Status von TikTok oder Instagram abfragen.",
                     lambda s, a: s.poll_publication(a.id, a.account))
    resume.add_argument("id", help="Inhalts-ID")
    resume.add_argument("--account", required=True, help="Konto-ID des laufenden Uploads")

    settings = subparsers.add_parser("settings", help="API-Anbieter, Modellwahl und Schlüssel für social verwalten.")
    actions = settings.add_subparsers(required=True)
    _action(actions, "show", "Gespeicherte Modelle und Schlüsselstatus anzeigen.", lambda s, a: s.get_settings())
    providers = _action(actions, "providers", "Unterstützte Anbieter und Modellvorgaben anzeigen.", _providers)
    providers.set_defaults(requires_vault=lambda _: False)
    balance = _action(actions, "balance", "Verfügbare API-Credits und Auslastung abrufen.",
                      lambda s, a: s.provider_balance(a.provider))
    balance.add_argument("provider", choices=("vidu", "elevenlabs"))
    model = _action(actions, "model", "Anbieter und Modell für die API-Aufrufe von social auswählen.", _set_model)
    model.add_argument("kind", choices=("chat", "image", "video"))
    model.add_argument("provider", choices=PROVIDERS)
    model.add_argument("model", nargs="?", help="Modell-ID, ohne Angabe gilt die Vorgabe des Anbieters.")
    set_key = _action(actions, "set-key", "API-Schlüssel verdeckt im Terminal eingeben und verschlüsselt ablegen.", _set_key)
    set_key.add_argument("provider", choices=PROVIDERS)
    remove = _action(actions, "remove-key", "API-Schlüssel eines Anbieters aus dem Tresor entfernen.", _remove_key)
    remove.add_argument("provider", choices=PROVIDERS)

    memory = subparsers.add_parser("memory", help="Dauerhafte Kanalziele und Präferenzen in MEMORY.md verwalten.")
    actions = memory.add_subparsers(required=True)
    _action(actions, "read", "Inhalt von MEMORY.md lesen.", lambda s, a: s.read_memory())
    append = _action(actions, "append", "Eine Notiz in MEMORY.md ergänzen.", lambda s, a: s.append_memory(a.note))
    append.add_argument("note", metavar="NOTIZ")
    write = _action(actions, "write", "MEMORY.md durch UTF-8-Text aus einer Datei oder Pipe ersetzen.", _write_memory)
    write.add_argument("file", metavar="DATEI", help="Dateipfad oder - für die Standardeingabe")

    chat = subparsers.add_parser("chat", help="Optionalen API-Chat mit eigenem Verlauf nutzen.")
    actions = chat.add_subparsers(required=True)
    send = _action(actions, "send", "Nachricht an das konfigurierte Chatmodell senden (API-Aufruf).",
                   lambda s, a: s.chat(a.message, a.account))
    send.add_argument("message", metavar="NACHRICHT")
    send.add_argument("--account", default="", help="Kontext dieses Kontos verwenden.")
    _action(actions, "history", "Gespeicherten Verlauf des API-Chats anzeigen.", lambda s, a: s.chat_history())
    _action(actions, "clear", "Gespeicherten Verlauf des API-Chats löschen.", lambda s, a: s.clear_chat())
