# Social-Konten im VS-Code-Chat verwalten

Öffne das Repository in VS Code und sprich mit dem Accountmanager im vorhandenen Codex-Chat. Das dort gewählte Modell arbeitet über den [Projekt-Skill](.agents/skills/social-account-manager/SKILL.md) mit deinen lokalen Daten. Dafür brauchst du keinen zusätzlichen Anbieter-Key in `social`.

## Redaktion für Deutsch, Spanisch und Englisch

Die [Redaktionsübersicht](.agents/index.html) zeigt Analysen, Quellen und lokale Beiträge. Die [Anleitung](.agents/README.md) erklärt den Tageslauf, die Anmeldung per QR-Code und die Upload-Limits.

## Einmalig einrichten

Führe die Befehle im integrierten Terminal im Repository-Stamm aus. Falls du direkt den Unterordner `social/` in VS Code geöffnet hast, wechsle im Terminal mit `cd ..` in den Elternordner. Verwende Python 3.11 oder neuer.

Für Linux und macOS gelten folgende Befehle.

```bash
python -m venv social/.venv
source social/.venv/bin/activate
python -m pip install -r social/app/requirements.txt
python -m social --check
```

Unter Windows verwendest du PowerShell.

```powershell
py -3 -m venv social/.venv
.\social\.venv\Scripts\Activate.ps1
python -m pip install -r social/app/requirements.txt
python -m social --check
```

Für die automatische Formularhilfe im sichtbaren Browser installiere zusätzlich Chromium mit `python -m playwright install chromium`. Falls sich Chromium nicht öffnen lässt, versucht die Anwendung den Standardbrowser zu öffnen oder gibt die Anbieter-URL zur manuellen Eingabe aus.

**Tresor verbinden.** Öffne im Repository-Stamm die VS-Code-Befehlspalette und wähle **Tasks: Run Task** (deutsch **Aufgaben: Aufgabe ausführen**) → **Social: Tresor mit Chat verbinden**. Alternativ führe im eigenen Terminal `social/.venv/bin/python -m social vault connect` aus, unter Windows `.\social\.venv\Scripts\python.exe -m social vault connect`. Gib dort dein vorhandenes Master-Passwort verdeckt ein. Beim ersten Start legst du ein Master-Passwort mit mindestens zwölf Zeichen fest. Anschließend kannst du im Chat nach den verknüpften Konten fragen.

`vault connect` prüft das Passwort und hinterlegt es für diesen Datenordner im Systemschlüsselbund. Unter Linux verwendet die Anwendung den Secret Service der Desktop-Sitzung, unter macOS die Keychain und unter Windows den Windows-Anmeldedatenspeicher. Agent und Terminal benötigen Zugriff auf denselben Schlüsselbund und Datenordner. [Dokumentation zum Systemschlüsselbund](https://keyring.readthedocs.io/en/latest/)

- `python -m social vault status` zeigt Speicherort und Einrichtungsstatus des Tresors.
- Ohne Schlüsselbund kannst du einen neuen Tresor im persönlichen Terminal mit `python -m social vault init` anlegen. Bei einem vorhandenen Tresor führe gleich den gewünschten Befehl aus, etwa `python -m social account list`. Das Terminal fragt das Master-Passwort ab.
- Für automatisierte Aufrufe kann der Agentenprozess `SOCIAL_MASTER_PASSWORD` aus seiner Startumgebung erben. Eine allein im integrierten Terminal gesetzte Variable gilt für dessen Kindprozesse. Gib Passwörter, Zugriffstoken und API-Schlüssel ausschließlich über die vorgesehenen verdeckten Eingaben oder den Secret-Speicher deiner Laufzeitumgebung weiter. Halte sie aus Chat, Befehlsargumenten und Projektdateien heraus.
- `python -m social vault forget` entfernt ausschließlich den hinterlegten Schlüsselbundeintrag für diesen Datenordner. Bewahre dein Master-Passwort für den nächsten Zugriff auf.

## Aufträge im Chat

- **„Lege ein Postfach für Sternenstudio an.“** Wähle einen oder mehrere Anbieter und optional den Adressnamen. Der Agent bereitet die Anmeldung vor. Captcha, Verifikation und Tarifwahl schließt du im Anbieterfenster ab. Bestätige danach die tatsächliche Adresse. Bestehende Postfächer und Social-Konten kannst du ebenfalls aufnehmen.
- **„Zeige mir die verknüpften Kanäle und die letzten Mails.“** Die Übersicht enthält die zugeordneten Konten und auf Wunsch bis zu 30 Nachrichten per IMAP oder Microsoft Graph. Der Web-Posteingang lässt sich separat öffnen.
- **„Lege mit diesem Postfach einen Instagram-Kanal über Astronomie an. Erstelle einen Videoentwurf.“** Der Agent verknüpft das aktive Postfach, speichert die Kanalbeschreibung und nutzt sie für den Entwurf. Eine Veröffentlichung beauftragst du für einen bestimmten Inhalt und Zielkanal.
- **„Vergleiche meine aktuellen Beiträge.“** Mit berechtigtem Plattform-Token lassen sich bis zu 20 TikTok-Videos bzw. 25 Instagram- oder Facebook-Beiträge pro Abfrage synchronisieren.
- **„Merke dir deutsche Untertitel für künftige Clips.“** Der Agent ergänzt die Präferenz in der lokalen `MEMORY.md`. Sie steht späteren Chats zur Verfügung.

## Direkter Zugriff über die CLI

`python -m social` zeigt alle Gruppen, `python -m social email create --help` die Argumente eines Befehls. Die Beispiele verwenden die aktivierte Projektumgebung. Ersetze die Platzhalter durch IDs aus den Listen.

```bash
python -m social email list
python -m social email show MAIL-ID --with-inbox
python -m social account list
python -m social account sync KONTO-ID
python -m social content import film.mp4 --account KONTO-ID
python -m social content list --account KONTO-ID
python -m social memory read
```

**Passwörter und Token** gibst du im persönlichen Terminal ein. `account add` und `email add` fragen benötigte Passwörter verdeckt ab. Für bestehende Outlook-Postfächer genügt die Adresse. `account update KONTO-ID --access-token` fragt den Plattform-Token ab, `--remote-id` setzt die Meta-Konto- bzw. Seiten-ID. Für die persönliche Anzeige gespeicherter Zugänge gibt es `email credentials MAIL-ID` und `account credentials KONTO-ID`.

Mit `python -m social account update KONTO-ID --description "Beschreibung" --profile-picture bild.png` hinterlegst du die Kanalbeschreibung und eine private Kopie des Profilbilds (PNG oder JPEG) lokal in `social`. Die öffentliche Profilseite änderst du in TikTok unter **Profil bearbeiten**.

**Externe KI-Anbieter** sind optional. `settings providers` listet die verfügbaren Modelle auf. Chat unterstützen OpenAI, Claude (Anthropic), DeepSeek und MiniMax, Bilder OpenAI und MiniMax, Videos MiniMax und [Vidu](#vidu-q3-turbo). [ElevenLabs](#elevenlabs) übernimmt Stimmen, Geräusche, Musik und Lip-Sync. Solche API-Aufrufe nutzen deinen Anbieter-Key und können Kosten auslösen. [API-Anbindungen](API_NOTES.md)

```bash
python -m social settings set-key minimax
python -m social settings model video minimax
python -m social settings show
```

`settings model video minimax` wählt das Standardmodell Hailuo 2.3. Für **MiniMax H3-NC** mit Ton, sechs Sekunden Laufzeit und 768P im Hochformat 9:16 verwendest du die folgende Befehlsfolge. Nur der Aufruf von `content generate` startet eine neue kostenpflichtige Videogenerierung.

```bash
python -m social settings model video minimax MiniMax-H3-NC
python -m social content generate video "Eine Möwe landet im Abendlicht auf einem Strandkorb." --account KONTO-ID
python -m social content poll INHALT-ID
```

Setze für `INHALT-ID` die lokale `id` aus der Antwort von `content generate` ein. Bei `generating` wiederholst du nur `content poll` mit derselben ID. Bei `ready` steht der lokale Dateipfad in `path`. Auch nach einem Modellwechsel fragt die Anwendung laufende Aufträge mit dem ursprünglich gewählten Modell ab. Ein Abruf veröffentlicht nichts.

`chat send` und `chat history` bedienen den separaten API-Chat mit eigenem Verlauf.

### Vidu Q3 Turbo

Im VS-Code-Chat kannst du zum Beispiel sagen „Prüfe für diese Szene mit dem Bild `figur.png` die Vidu-Kosten. Bleib beim Probelauf.“ Die Option `--provider vidu` gilt für einen einzelnen Auftrag. Deine bisherige Modellauswahl bleibt erhalten.

**Lokal testen** geht ohne API-Key. Der folgende Aufruf benötigt auch keinen Tresor. Er schickt keine Daten an Vidu und legt keinen Auftrag an.

```bash
python -m social content generate video "Eine Möwe landet auf einem Strandkorb." --provider vidu --dry-run
```

Für eine Bildreferenz ergänze `--reference-image figur.png`. Du kannst die Option für bis zu sieben lokale JPEG-, PNG- oder WebP-Dateien wiederholen. Die CLI prüft die Bilder mit Pillow. Bei einer älteren Installation aktualisiere die aktive Umgebung mit `python -m pip install -r social/app/requirements.txt`. Mit `--account KONTO-ID` bezieht die Prüfung auch die Kanalbeschreibung aus dem Tresor ein.

Die Voreinstellung erzeugt **6 Sekunden im Hochformat 9:16 mit 540p, Ton und Off-Peak**. Für Querformat ergänze bei `content generate video` die Option `--aspect-ratio 16:9`. Die Schätzung steht in `video_options.estimated_credits`. Nach der [Vidu-Preisliste](https://platform.vidu.com/docs/pricing) vom 17.12.2026 sind das mit Referenzen **12 Credits**, bei reinem Text **24 Credits**. Die Abrechnung von Vidu ist maßgeblich. Off-Peak kann [bis zu 48 Stunden](https://platform.vidu.com/docs/api-reference/video-models/vidu-q3/reference-to-video) dauern.

| Option | Wirkung |
| --- | --- |
| `--duration 8` | Länge in Sekunden, 1 bis 16 bei Text oder 3 bis 16 mit Referenzbildern |
| `--resolution 720p` | Wähle 540p, 720p oder 1080p |
| `--no-off-peak` | Normaltarif statt Off-Peak |
| `--no-audio --no-off-peak` | Stummes Video zum Normaltarif. Off-Peak erfordert Ton. |

**API-Zugang einrichten.** Erstelle in der [Vidu Open Platform](https://platform.vidu.com/) unter [API Key Management](https://platform.vidu.com/docs/faq) einen Schlüssel. Gib ihn im persönlichen VS-Code-Terminal verdeckt ein. Die zweite Zeile ruft Guthaben und Auslastung ab.

```bash
python -m social settings set-key vidu
python -m social settings balance vidu
```

**Kostenpflichtig erstellen.** Ersetze den Bildpfad durch deine Datei oder lasse die Bildoption für einen reinen Textauftrag weg. Ohne `--dry-run` übermittelt die CLI die Beschreibung und die ausgewählten Bilder an Vidu.

```bash
python -m social content generate video "Die Möwe vom Bild landet auf einem Strandkorb." --provider vidu --reference-image figur.png
python -m social content poll INHALT-ID
```

Verwende die lokale `id` aus der Antwort. Bei `generating` wiederholst du nur `content poll`. Der Vidu-Status steht in `provider_status`, der gemeldete Verbrauch, soweit verfügbar, in `credits`. Bei `ready` liegt die MP4 unter `path`. Auch nach einem fehlgeschlagenen Download kannst du denselben Auftrag erneut abrufen. Bei einem Verbindungsabbruch während der Auftragserstellung prüfe zuerst die Vidu-Konsole auf einen bereits angelegten Auftrag.

Optional macht `python -m social settings model video vidu` Vidu zum Standard für künftige Videoaufträge. Mit `python -m social settings model video minimax MiniMax-H3-NC` wählst du wieder H3-NC.

### Profilordner

Für Medien verwenden wir [profiles/HANDLE](profiles/README.md). `profile init` erzeugt das lokale Grundgerüst mit `README.md`, `index.html`, `bio.txt`, `reels/` und `posts/`. Mit `--picture bild.png` kommt `profile.png` hinzu. Bestehende Dateien bleiben erhalten. Die Befehle ändern keine öffentlichen Profile.

```bash
python -m social profile init frucht.gefluester
python -m social account list
python -m social content list --account KONTO-ID
python -m social profile export INHALT-ID --reel ring-am-strand --name teil-1
python -m social profile export BILD-ID --post hochzeit --name titel
```

`profile export` bestimmt den Handle über das zugeordnete Konto. Gib für neue Aufträge deshalb `--account KONTO-ID` an. Die private Kopie bleibt im Datenordner. Der Export übernimmt die Dateiendung und ggf. die Zeitmarken. Bei abweichendem Inhalt im Ziel wähle einen neuen Dateistamm. Aktualisiere danach die lokale Vorschau und die Projektliste im Profil.

### ElevenLabs

Gib den Schlüssel über die verdeckte Abfrage im eigenen Terminal ein. Er wird verschlüsselt im bestehenden Tresor gespeichert. Die API-Funktionen hängen von deinem Tarif und den Berechtigungen des Schlüssels ab.

```bash
python -m social settings set-key elevenlabs
python -m social audio voices
python -m social audio voices --search German --limit 20
python -m social settings balance elevenlabs
```

Die Stimmenliste durchsucht die im Konto verfügbaren Stimmen. Falls die Suche nach „German“ leer bleibt, sieh die ungefilterte Liste durch. Mit `--page-token TOKEN` blätterst du anhand von `next_page_token` weiter. Die Guthabenabfrage zeigt verbrauchte und verfügbare Einheiten aus dem Abo. `settings remove-key elevenlabs` entfernt den Schlüssel lokal.

#### Sprache, Geräusche und Musik

Wähle für jede Figur eine eigene `voice_id` und behalte sie über die Folgen hinweg bei. Für emotionale Dialoge ist `eleven_v3` mit Deutsch voreingestellt. Für einen ruhigeren Vergleich eignet sich `--model eleven_multilingual_v2` mit automatischer Spracherkennung. Für schnelle Entwürfe steht `--model eleven_flash_v2_5` bereit. [Sprachmodelle](https://elevenlabs.io/docs/overview/models)

Mit `audio dialogue` erzeugst du mehrere Rollen in einem Durchgang. Standard ist [Eleven v4](https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue), alternativ kannst du `--model eleven_v3` verwenden. Wiederhole `--line` in der gewünschten Reihenfolge. Die CLI begrenzt eine Szene auf zehn verschiedene Stimmen und insgesamt 2000 Zeichen. Die Zeitdatei enthält die verfügbaren Sprechersegmente mit Start und Ende in Sekunden. Für Einstellungen mit nur einem sichtbaren Mund lässt sich jede Zeile auch separat erzeugen.

**Alle Beispiele mit `--dry-run` bleiben lokal.** Ohne diese Option erzeugt jeder Aufruf von `speech`, `dialogue`, `sfx`, `music` oder `lipsync` einen potenziell kostenpflichtigen Auftrag. Ersetze `STIMMEN-ID`, `STELLA-ID` und `BRUNO-ID` durch echte Stimmen-IDs und ergänze für die Produktion `--account KONTO-ID`.

```bash
python -m social audio speech "Bruno, wer ist die Frau im Brautkleid?" --voice STIMMEN-ID --dry-run
python -m social audio dialogue --line STELLA-ID "Wem gehört der Ring?" --line BRUNO-ID "Das kann ich erklären." --dry-run
python -m social audio sfx "Ein kleiner Goldring fällt auf eine Muschel." --duration 1.5 --dry-run
python -m social audio sfx "Leise Brandung am Sandstrand" --duration 6 --loop --dry-run
python -m social audio music "Verspielter Hochzeitsmarsch mit Pizzicato und Marimba" --duration 30 --dry-run
```

Bei `ready` verweist `path` auf die MP3-Datei. Sprache erhält zusätzlich die von ElevenLabs gelieferten Zeichenzeitmarken unter `timing_path`. Fehlen sie, bleibt das Audio mit einer Warnung erhalten. Die Zeitmarken helfen bei Untertiteln und Schnitt. Die Musik wird instrumental erzeugt.

#### Lippenbewegungen mit der finalen Stimme synchronisieren

1. Nimm eine kurze Szene mit einer einzigen sprechenden Figur und deutlich sichtbarem Mund. Produziere zuerst den endgültigen deutschen Satz. Ändere nach dem Lip-Sync weder Wortlaut noch Tempo.
2. Wähle den einzelnen Vidu-Clip und eine saubere Sprachspur. Prüfe Start und Länge mit `--dry-run`. `ffprobe` aus FFmpeg muss im Suchpfad liegen. Bei einem positiven `--offset` fügt `ffmpeg` vor dem Upload vorübergehend Stille ein. Die Sprachaufnahme bleibt unverändert.
3. Für einen echten Test entferne `--dry-run` und gib `--account KONTO-ID` an. ElevenLabs erhält das Quellvideo und ggf. eine separate Tonspur, die den Originalton ersetzt. Ohne `--audio` wird die Tonspur des Videos verwendet. Nimm die lokale `id` aus der Antwort für `content poll`.

Dieser Offline-Test verwendet die vorhandene erste Szene und eine alte Sprachaufnahme, um das Timing zu prüfen.

```bash
python -m social audio lipsync social/profiles/frucht.gefluester/reels/ring-am-strand/szenen/01.mp4 --audio social/profiles/frucht.gefluester/reels/ring-am-strand/ton/00.wav --offset 0.82 --dry-run
```

Für die neue Fassung verwende die MP3 aus `audio speech`. Ermittle den Einsatz für diese Aufnahme neu. Beispiel für einen echten Auftrag mit einem bereits vorbereiteten Clip und einer neuen Sprachdatei.

```bash
python -m social audio lipsync szene-01.mp4 --audio stella.mp3 --offset 0.3 --account KONTO-ID
python -m social content poll INHALT-ID
python -m social profile export INHALT-ID --reel neue-folge --name szene-01-sync
```

Wiederhole bei `generating` oder einem fehlgeschlagenen Download nur `content poll` mit derselben lokalen ID. Bei `ready` ist der Film gespeichert. Kontrolliere den Mund bei M, B und P, den ersten Laut und die Sprechpausen. Animierte Früchte sind ein schwieriger Fall für die Gesichtserkennung. Teste eine einzelne Nahaufnahme vor einer ganzen Folge. Nutze bei schlechter Erkennung ein Reaktionsbild oder einen Kommentar aus dem Off. Mische Geräusche und Musik erst danach zu. [Technische Grenzen](API_NOTES.md#elevenlabs)

### Outlook mit TikTok verknüpfen

Trage die bei TikTok verwendete Adresse ein. Das funktioniert auch mit Outlook.de, Hotmail und Live. Für ein bereits gespeichertes Postfach findest du die lokale `id` über `email list`. Setze sie im zweiten Befehl für `MAIL-ID` ein und ersetze Name und Kanalbeschreibung.

```bash
python -m social email add name@outlook.com --provider outlook
python -m social account add DEIN_USERNAME --platform tiktok --email MAIL-ID --description "Kurze KI-Geschichten"
```

`python -m social email open MAIL-ID` öffnet Outlook im Browser. Eine neue Adresse legst du mit `email create --provider outlook --name WUNSCHNAME` an. Schließe die Registrierung bei Microsoft ab und bestätige sie mit `email confirm MAIL-ID --address TATSÄCHLICHE-ADRESSE`.

#### Optionaler Lesezugriff für den Chat

Für `email inbox` und `email show --with-inbox` meldest du dich einmal über Microsoft an. Für die TikTok-Zuordnung und das Öffnen des Web-Postfachs kannst du diesen Abschnitt überspringen.

1. Registriere eine Anwendung in Microsoft Entra. Wähle als Kontotyp Konten in beliebigen Organisationsverzeichnissen und persönliche Microsoft-Konten. Kopiere die **Anwendungs-ID (Client)** aus der Übersicht. [App-Registrierung](https://learn.microsoft.com/de-de/entra/identity-platform/quickstart-register-app)
2. Wähle unter **Authentifizierung** die Plattform **Mobile Anwendungen und Desktopanwendungen** und hinterlege `http://localhost` als Umleitungs-URI. Die Anmeldung läuft im Browser auf demselben Rechner wie die CLI. [Browseranmeldung mit MSAL](https://learn.microsoft.com/en-us/entra/msal/python/getting-started/acquiring-tokens)
3. Füge bei **API-Berechtigungen** die delegierten Microsoft-Graph-Berechtigungen `User.Read` für die Zuordnung zum richtigen Postfach und `Mail.Read` zum Lesen von Nachrichten hinzu. [Profil lesen](https://learn.microsoft.com/de-de/graph/api/user-get?view=graph-rest-1.0) · [Nachrichten abrufen](https://learn.microsoft.com/de-de/graph/api/user-list-messages?view=graph-rest-1.0)
4. Ersetze `APP-ID` durch die Anwendungs-ID und bestätige den Zugriff im Microsoft-Anmeldefenster.

```bash
python -m social email connect MAIL-ID --client-id APP-ID
python -m social email inbox MAIL-ID
```

Die Microsoft-Anmeldung liegt pro Postfach verschlüsselt im Tresor. `email disconnect MAIL-ID` entfernt sie lokal. Ein Wechsel der gespeicherten Adresse entfernt sie ebenfalls. Die Anmeldetoken sind vom Textdatei-Export ausgenommen.

### Voraussetzungen der Mail- und Social-Anbieter

| Anbieter | Zugriff über die lokalen Werkzeuge |
| --- | --- |
| Proton Mail | Web-Posteingang. Für IMAP eine lokale Proton Mail Bridge mit deren Zugangsdaten, Port für TLS und vertrauenswürdigem Zertifikat einrichten. |
| Tuta | Der Posteingang wird im Browser geöffnet. |
| mailbox.org | Web-Posteingang oder IMAP über TLS mit `imap.mailbox.org:993`, bei Bedarf mit App-Passwort. IMAP-Daten änderst du mit `email update`. |
| Outlook.com | Web-Posteingang mit `email open`. Für den Abruf im Chat die [Microsoft-Anmeldung einrichten](#optionaler-lesezugriff-für-den-chat). |
| Instagram | Berechtigtes Professional-Konto mit Meta-Seitenverknüpfung, Token und Konto-ID. Für die Veröffentlichung muss die Mediendatei über eine öffentliche HTTPS-URL erreichbar sein. Übergebe sie mit `content publish INHALT-ID --account KONTO-ID --public-url URL`. Bilder müssen JPEG sein. Einen ausstehenden Container schließt `content poll-publication INHALT-ID --account KONTO-ID` ab. |
| Facebook | Statistik und Uploads für autorisierte Seiten mit Seiten-ID und Page Access Token. Videos können nach dem Upload noch verarbeitet werden. Persönliche Profile öffnest du im Browser. |
| TikTok | Die Display-API liefert Profil- und Videostatistiken im Umfang der Tokenberechtigungen. Der Upload mit `video.upload` erstellt einen Entwurf. Öffne anschließend die Benachrichtigung im TikTok-Posteingang, um den Beitrag fertigzustellen und zu veröffentlichen. |

## Speicherort, Export und Tests

Der Datenordner liegt unter `$XDG_DATA_HOME/social-manager` oder `~/.local/share/social-manager`, unter Windows in `%LOCALAPPDATA%\SocialManager`. Für einen anderen Speicherort übergib `--data-dir` vor der Befehlsgruppe oder verwende `SOCIAL_DATA_DIR`. Mit deinem bisherigen Datenordner und Master-Passwort hast du Zugriff auf alle gespeicherten Konten, Modelle, API-Keys und Entwürfe.

- `vault.sqlite3` speichert Zugangsdaten und Metadaten verschlüsselt. Der Schlüssel wird aus dem Master-Passwort mit scrypt abgeleitet.
- `MEMORY.md` und die Dateien in `media/` sind normale lokale Dateien. Lege Datensicherungen des gesamten Datenordners an, wenn alle Social-Befehle beendet sind.
- Beim lokalen Löschen eines Postfachs oder Kontos schreibt die Anwendung zuerst eine Textdatei mit **unverschlüsselten Zugangsdaten** auf den Schreibtisch. Ein anderer vorhandener Ordner lässt sich mit `--export-dir` oder `SOCIAL_DESKTOP_DIR` wählen. Wenn der Export scheitert, bleibt der Eintrag erhalten. Einem Postfach zugeordnete Social-Konten müssen zuerst aus der lokalen Liste entfernt werden. Die Löschung betrifft nur die lokalen Einträge.

`python -m social --check` prüft die Python-Abhängigkeiten der Agentenwerkzeuge.

```bash
python -m unittest discover -s social/tests -v
```

Die Tests verwenden temporäre Datenordner und simulierte Anbieterantworten. Live-Registrierungen, Medienerzeugung und Veröffentlichung erfordern eigene Anbieterzugänge.
