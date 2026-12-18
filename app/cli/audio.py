"""ElevenLabs CLI. Paid operations support a fully local dry run."""
from pathlib import Path

from ..ai.providers import DIALOGUE_MODELS, SPEECH_LIMITS, PROVIDERS


def _generate(service, args):
    options = {}
    if args.operation == "speech":
        options.update(voice=args.voice, model=args.model, language=args.language)
    elif args.operation == "dialogue":
        options.update(lines=args.line, model=args.model, language=args.language)
    elif args.operation == "lipsync":
        options.update(video=args.video, audio=args.audio, offset=args.offset)
    else:
        options["duration"] = args.duration
        if args.operation == "sfx":
            options["loop"] = args.loop
    return service.generate_audio(args.operation, getattr(args, "text", ""), account_id=args.account,
                                  dry_run=args.dry_run, **options)


def register(groups):
    audio = groups.add_parser("audio", help="ElevenLabs für Stimmen, Geräusche, Musik und Lip-Sync.")
    actions = audio.add_subparsers(dest="operation", required=True)
    voices = actions.add_parser("voices", help="Verfügbare Stimmen und IDs im ElevenLabs-Konto suchen.")
    voices.add_argument("--search", default="", help="Name, Beschreibung oder Merkmal der Stimme")
    voices.add_argument("--limit", default=20, type=int, help="Seitengröße von 1 bis 100")
    voices.add_argument("--page-token", default="", help="next_page_token der vorherigen Seite")
    voices.set_defaults(run=lambda s, a: s.voices(search=a.search, limit=a.limit, page_token=a.page_token))

    def command(name, help_text):
        parser = actions.add_parser(name, help=help_text, description=help_text + " Ohne --dry-run kostenpflichtig.")
        parser.set_defaults(run=_generate, requires_vault=lambda a: not a.dry_run or bool(a.account))
        parser.add_argument("--account", default="", help="Lokale Konto-ID für die Profilablage")
        parser.add_argument("--dry-run", action="store_true", help="Nur lokal prüfen, ohne Upload oder Gebühren.")
        if name not in ("lipsync", "dialogue"):
            parser.add_argument("text", help="Sprechtext" if name == "speech" else "Beschreibung des Klangs")
        return parser

    speech = command("speech", "Sprache mit Zeitmarken als MP3 und JSON erzeugen.")
    speech.add_argument("--voice", required=True, help="Stimmen-ID aus audio voices")
    speech.add_argument("--model", choices=SPEECH_LIMITS, default=PROVIDERS["elevenlabs"]["default_model"])
    speech.add_argument("--language", help="Sprachcode, standardmäßig de. Bei Multilingual v2 weglassen.")
    dialogue = command("dialogue", "Eine Szene mit bis zu zehn Stimmen und Zeitmarken erzeugen.")
    dialogue.add_argument("--line", action="append", nargs=2, required=True, metavar=("STIMMEN-ID", "TEXT"),
                          help="Für jede Äußerung in der Reihenfolge des Dialogs wiederholen.")
    dialogue.add_argument("--model", choices=DIALOGUE_MODELS, default=DIALOGUE_MODELS[0])
    dialogue.add_argument("--language", default="de", help="Sprachcode, standardmäßig de")
    effects = command("sfx", "Geräusche und Atmosphäre erzeugen.")
    effects.add_argument("--duration", type=float, help="Länge in Sekunden (0,5 bis 30, sonst automatisch)")
    effects.add_argument("--loop", action="store_true", help="Für nahtlose Wiederholung erzeugen.")
    music = command("music", "Instrumentale Hintergrundmusik erzeugen.")
    music.add_argument("--duration", type=float, default=30, help="Länge in Sekunden (3 bis 600, Vorgabe 30)")
    sync = command("lipsync", "Mundbewegungen eines Videos an seine Tonspur oder eine neue Stimme anpassen.")
    sync.add_argument("video", type=Path, help="Lokales Quellvideo (MP4 oder MOV)")
    sync.add_argument("--audio", type=Path, help="Separate Sprachaufnahme (MP3, WAV oder M4A) ersetzt den Videoton.")
    sync.add_argument("--offset", type=float, default=0, help="Stille vor der externen Aufnahme in Sekunden")
