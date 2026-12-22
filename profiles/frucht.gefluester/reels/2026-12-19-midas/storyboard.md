# Midas – Das goldene Brot

Sagenhaft fruchtig · Richard · 19. Dezember 2026 · Lokaler Entwurf

[Film mit Untertiteln](midas-mit-untertiteln.mp4) · [Film ohne Untertitel](midas.mp4) · [Untertitel](midas.de.srt) · [Diskussionsbeitrag](caption.txt)

## Regie

Die Mandarine Midas trägt einen roten Umhang und eine Goldkrone. Als Dionysos tritt eine violette Weintraube mit Weinlaubkranz auf. Eine Blutorange erzählt. Der wiederkehrende Ausdruck „Vallah“ klingt zu Beginn selbstsicher und am Ende erleichtert.

| Zeit | Handlung |
| --- | --- |
| 00–05 s | Midas hebt eine einzelne Goldmünze ins Licht. Im Hintergrund des Marktes fegt der kleine Holzstock bei einem Töpferstand. Die Erzählstimme führt den Wunsch ein. |
| 05–10 s | [Midas](sync/02.mp4) wünscht sich, dass alles, was er anfasst, zu Gold wird. |
| 10–13 s | [Dionysos](sync/03.mp4) erfüllt den Wunsch. |
| 13–18 s | Midas tippt einen Tonkrug an. Von seinem Finger aus überzieht Gold den ganzen Krug. |
| 18–23 s | Eine Berührung macht das frische Brot zu einem Goldklumpen. |
| 23–27 s | Selbst der klare Wasserstrahl aus dem Krug wird golden. Die Musik bricht ab. |
| 27–31 s | [Midas](sync/07.mp4) hält das goldene Brot hoch und fragt, wie er es essen soll. |
| 31–35 s | [Midas](sync/08.mp4) kniet vor dem Tempel und bittet um Erlösung. |
| 35–39 s | [Dionysos](sync/09.mp4) schickt ihn zum Fluss Paktolos. |
| 39–45 s | Goldstaub rieselt aus Midas’ Händen in den Fluss. |
| 45–49 s | Er hebt einen Kiesel auf. Der Stein bleibt grau. |
| 49–54 s | [Midas](sync/12.mp4) wünscht sich nur noch ein Stück Brot. |
| 54–60 s | Die Kruste bricht, Krümel fallen auf den Tisch. Midas beißt hinein und schließt die Augen. |

## Material und Schnitt

- [Figuren und Markt](referenz.md) · [Szenenanweisungen](vidu.json) · [13 Originalclips](szenen/). Vidu Q3 Turbo, 540p mit Referenz, 120 Credits.
- [Dialoge](dialog.json) · [Aussprachevarianten](aussprache.json) · [Wortzeiten](sprechzeiten.json) · [Orchester](musik.txt). ElevenLabs v3 mit Arthur Holm für Midas, George für Dionysos und Sarah als Erzählerin. Die Sprechvorlage von Midas nutzt „Wallah“ für den W-Laut. Die Untertitel schreiben durchgehend „Vallah“.
- [Sprachspuren](sprache.py) und [lokale Synchronisation](synchron.py). Die sechs Figurenaufnahmen richten sich nach den Silben der finalen deutschen Stimmen. Zwischenbilder werden aus benachbarten Videobildern interpoliert. Die Mundformen stimmen näherungsweise mit den Lauten überein.
- [Mischung](mischung.py) und [Schnitt](schnitt.py). Die Hochformatquellen mit 528 × 960 Pixeln werden um jeweils sechs reflektierte Randpixel links und rechts erweitert und auf 1080 × 1920 skaliert. Beide MP4-Dateien haben 1.440 Bilder, 24 Bilder pro Sekunde, 60 Sekunden Laufzeit und identische AAC-Stereospuren mit 48 kHz. Die geprüfte Lautheit beträgt −15,1 LUFS bei −1,4 dBTP.
- Für den lokalen Neuschnitt im Projektordner genügt mit den vorhandenen Zwischenfassungen `python3 schnitt.py`. Für erneute Synchronisation vorher `python3 sprache.py` und `python3 synchron.py` ausführen. Verwendet werden NumPy, OpenCV, FFmpeg mit libass, FFprobe, Lato und EB Garamond. Die Skripte ersetzen lokale Exporte und lösen keine Anbieteraufträge aus.
