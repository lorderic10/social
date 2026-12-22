# Drei TikTok-Redaktionen

Die [Übersicht](index.html) öffnet lokal im Browser. Wähle eine Redaktion für ihre Ranglisten, Quellen, aktuellen Beiträge und älteren Projekte. Die Ranglisten trennen Follower und Aufrufe einzelner Videos. Sie sind eine Stichprobe. Die Tagesanalysen enthalten neue Beobachtungen und nennen die Grenzen der verfügbaren Quellen.

| Redaktion | Einziges Zielprofil | Stand bei der Umstellung am 18.12.2026 |
| --- | --- | --- |
| [Richard · Deutsch](Richard/memory/INTRO.md) | [@frucht.gefluester](../profiles/frucht.gefluester/README.md) | Bestehendes Konto |
| [Jorge · Spanisch](Jorge/memory/INTRO.md) | [@luzdelosobjetos](../profiles/luzdelosobjetos/README.md) | Lokaler Profilentwurf |
| [Catherine · Englisch](Catherine/memory/INTRO.md) | [@pocketplanetrepair](../profiles/pocketplanetrepair/README.md) | Lokaler Profilentwurf |

[team.json](team.json) ordnet jeder Sprache genau ein Profil zu. Frühere Entwürfe bleiben erhalten. Die pausierte Anfrage zum Mitternachtsfundbüro bleibt als historischer Eintrag im Tresor. Der Teamablauf kann weder Aliasse erzeugen noch Einladungen verschicken.

## Was täglich passiert

Der [Benutzer-Timer](skills/social-account-manager/systemd/social-redaktion.timer) startet den [Dienst](skills/social-account-manager/systemd/social-redaktion.service) um 09:00 Uhr Berliner Zeit. Ist der Benutzer-Dienst inaktiv, holt systemd einen verpassten Termin beim nächsten Start nach. Er arbeitet im Ordner `~/ai`. Er benötigt die eingerichtete Codex-Anmeldung, das lokale Python-Environment und für WebP zusätzlich FFmpeg. Er nutzt das Codex-Kontingent für drei parallele Recherchen mit GPT‑6.1 Terra und je eine Bildgenerierung pro Sprache.

1. `team metrics --sync` aktualisiert verfügbare Kennzahlen bestätigter Konten mit hinterlegtem TikTok-Token. Fehlt der Token, bleibt der letzte bekannte Stand gekennzeichnet. Die Redaktionen können ohne Kennzahlen weiterarbeiten.
2. `team daily --execute --images` erstellt pro Redaktion eine Tagesanalyse mit Quellen in `analysis/`, eine Notiz in `memory/`, einen Videoentwurf und ein Bild mit Beitragstext im selben Profil. Richard plant für [Sagenhaft fruchtig](../profiles/frucht.gefluester/STRATEGIE.md) einen zusammenhängenden 60-Sekunden-Film aus sechs Szenen mit einer gemeinsamen Caption. Jorge und Catherine behalten je zwei sechssekündige Teile mit separaten Captions. Das Bild liegt unter `posts/JJJJ-MM-TT-image/`, die Skripte unter `reels/JJJJ-MM-TT-titel/` und die Vidu-Prompts unter `work/JJJJ-MM-TT/vidu.json`. Fertige Tagesaufträge werden übersprungen.
3. `team desk` aktualisiert die [Übersicht](index.html). Der Timer startet keine bezahlten Vidu-Aufträge, Registrierungen oder Uploads.

Die [Leitung](skills/social-account-manager/MAIN_ROLE.md) koordiniert die [Einzelrollen](skills/social-account-manager/SUB_ROLE.md) und den verbundenen Chat. Im Projektstamm kannst du Status und Entwürfe prüfen.

```bash
social/.venv/bin/python -m social team status
social/.venv/bin/python -m social team daily
social/.venv/bin/python -m social team vidu Richard --day 2026-12-18
systemctl --user list-timers social-redaktion.timer
journalctl --user -u social-redaktion.service -n 40
```

Zum Anhalten künftiger Termine dient `systemctl --user disable --now social-redaktion.timer`. Mit `systemctl --user enable --now "$PWD/social/.agents/skills/social-account-manager/systemd/social-redaktion.timer"` lässt sich der Timer im Projektstamm wieder aktivieren, solange der Dienst verknüpft ist.

## Vor dem ersten Upload

Der Eigentümer richtet jedes fehlende Profil selbst in TikTok ein. Bei einer Sperre wartet die Redaktion. Der gewünschte Handle ist erst nach der Bestätigung sicher. Bei einer Abweichung zuerst Kontozuordnung, Arbeitsordner und Profiltexte abgleichen. Nur bereits eingerichtete Konten mit einer bestehenden, aktiven Postfach-ID lokal einbinden. Passwörter und Codes bleiben aus Telegram heraus.

```bash
social/.venv/bin/python -m social account add luzdelosobjetos --platform tiktok --email MAIL-ID --description "$(cat social/profiles/luzdelosobjetos/bio.txt)" --qr
social/.venv/bin/python -m social team browser luzdelosobjetos
```

Der QR-Code öffnet eine temporäre Browseranmeldung. API-Zugriff erfordert separat erteilte Berechtigungen. Für jedes Ziel gelten täglich maximal zwei Geschichten mit fortlaufend nummerierten Teilen und fünf Bilder. Die Grenzen gelten für die hier erfassten Uploads. Vor manuellen Uploads den Platz mit `team reserve` reservieren und anschließend mit `team finish` quittieren. Die App kann eigenständige Uploads auf dem Telefon nicht erkennen.

Für Vidu prüft `team vidu NAME --day DATUM` beide Teile lokal. Nur mit `--credits N` und bestätigtem Konto startet die Produktion, sofern die Schätzung innerhalb des Auftragsbudgets liegt. Überprüfe die Ergebnisse und die KI-Kennzeichnung vor der Veröffentlichung. [Anleitung zu Vidu](../USAGE.md#vidu-q3-turbo)
