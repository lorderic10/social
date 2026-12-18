# Social

[Redaktionsübersicht](.agents/index.html) · [Drei Sprachkanäle und Zeitplan](.agents/README.md) · [Bedienung](USAGE.md) · [Profile und Medien](profiles/README.md) · [ElevenLabs](USAGE.md#elevenlabs) · [API-Details](API_NOTES.md)

Im VS-Code-Chat verwaltest du Konten, entwirfst Beiträge und produzierst kurze Videos. Der [Accountmanager](.agents/skills/social-account-manager/SKILL.md) nutzt dafür die lokale CLI. Starte die Befehle im Elternordner von `social/`. Ist dieser Ordner selbst in VS Code geöffnet, wechsle einmal mit `cd ..` nach oben.

```bash
social/.venv/bin/python -m social --check
social/.venv/bin/python -m social --help
```

[Installation und Tresor einrichten](USAGE.md#einmalig-einrichten)

## Wo liegt was?

| Pfad | Aufgabe |
| --- | --- |
| [.agents](.agents/README.md) | Sprachprofile, Rollen, Erinnerungen und automatische Tagesentwürfe |
| [app/cli](app/cli/) | Befehle, Argumente und verdeckte Eingabe von Schlüsseln |
| [app/core](app/core/) | Konten, Tresor, Inhaltsstatus und Profilablage |
| [app/channels](app/channels/) | Mail, Outlook, Browserhilfe und Social-Plattformen |
| [app/ai](app/ai/) | Modellkatalog, API-Aufrufe, Vidu und ElevenLabs |
| [app/requirements.txt](app/requirements.txt) | Python-Abhängigkeiten der Anwendung |
| [profiles](profiles/) | Je Kanal ein Ordner mit Profilentwürfen, Reels und Posts |
| [analysis](analysis/) | Recherche, Konzepte und zugehörige Produktionsversuche |
| [tests](tests/) | Offline-Tests der Anwendung |

`__main__.py` hält den Aufruf `python -m social` stabil. Zugangsdaten liegen im separaten lokalen Tresor. Die Profilordner enthalten normale Dateien, die du im Editor öffnen und bearbeiten kannst.
