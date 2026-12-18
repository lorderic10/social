"""Local media folders per social handle."""
from pathlib import Path

from ..core.profiles import export_content, init_profile


def _init(_service, args):
    profile = init_profile(args.handle, args.picture)
    return {"handle": profile.name, "path": str(profile)}


def _export(service, args):
    return export_content(service, args.id, reel=args.reel, post=args.post, name=args.name)


def register(subparsers):
    profile = subparsers.add_parser("profile", help="Lokale Profile und Medienordner verwalten.")
    actions = profile.add_subparsers(required=True)
    init = actions.add_parser("init", help="Lokalen Profilordner ohne Tresor anlegen oder ergänzen.")
    init.add_argument("handle", metavar="HANDLE", help="Kontoname mit oder ohne @")
    init.add_argument("--picture", type=Path, metavar="PFAD", help="Lokales Profilbild als PNG oder JPEG")
    init.set_defaults(run=_init, requires_vault=lambda _: False)

    export = actions.add_parser("export", help="Arbeitskopie eines Inhalts im zugeordneten Profil ablegen.")
    export.add_argument("id", metavar="INHALT-ID", help="Lokale ID aus content list")
    destination = export.add_mutually_exclusive_group(required=True)
    destination.add_argument("--reel", metavar="SLUG", help="Projektordner unter reels/")
    destination.add_argument("--post", metavar="SLUG", help="Projektordner unter posts/")
    export.add_argument("--name", metavar="DATEISTAMM", help="Neuer Dateiname ohne Endung")
    export.set_defaults(run=_export)
