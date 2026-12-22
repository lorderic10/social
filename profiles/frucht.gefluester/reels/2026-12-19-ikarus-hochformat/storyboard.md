# Ikarus – Der Flug zur Sonne

Richard · @frucht.gefluester · 19. Dezember 2026 · Lokaler Entwurf

[Film mit Untertiteln](ikarus-hochformat-mit-untertiteln.mp4) · [Film ohne Untertitel](ikarus-hochformat.mp4) · [Beitragstext](caption.txt) · [Untertitel als SRT](ikarus-hochformat.de.srt)

## Neudreh im Hochformat

| Zeit | Bild und Ton |
| --- | --- |
| 00–08 s | Aufstieg über die Klippen Kretas. Eine Möwe über dem Balkon zieht den Blick des roten Apfels Ikarus und seines Vaters Daidalos, einer grünen Birne, auf sich. Die Blutorange erzählt aus dem Off. |
| 08–17 s | Bienenwachs, Holz und Federn in der Werkstatt. [Daidalos warnt seinen Sohn](sync/03.mp4) mit Blick zur Kamera. |
| 17–27 s | Sprung von der Klippe. Die Kamera fliegt vor Ikarus her. [Er lacht und ruft](sync/05.mp4) „Wir fliegen wirklich, Digga Bro Alter ey!“ |
| 27–37 s | Ikarus fliegt durch die Wolken auf die Sonne zu. [Daidalos ruft](sync/07.mp4) „Ikarus, Digga Bro Alter ey, nicht höher!“ |
| 37–47 s | Der Chor verstummt. Das Wachs schmilzt, einzelne Federn reißen ab. Ikarus erschrickt, kippt rückwärts und stürzt. |
| 47–57 s | Die Kamera taucht mit Ikarus durch die Wasseroberfläche. Ein [Tigerhai in orangefarbenen Turnschuhen](hai.png) schwimmt von unten heran und verschluckt ihn in einem Stück. |
| 57–68 s | Daidalos sucht über dem Meer. Zu Hause liegen seine Flügel abgelegt auf der Werkbank. Er legt eine Hand darauf und [sagt mit brüchiger Stimme](sync/13.mp4) „Ich hab ihm doch gesagt… Digga Bro Alter ey.“ |
| 68–74 s | Die Erzählerin spricht über Freiheit und Grenzen. Eine weiße Feder treibt auf dem Wasser im Sonnenuntergang. Schwarzblende. |

## Aufnahme und Synchronisation

Die Figuren und Stimmen stammen aus der [ersten Fassung](../2026-12-18-ikarus/storyboard.md). Sämtliche bewegten Bilder wurden neu für 9:16 produziert. [Referenzen](referenz.md) · [Vidu-Prompts](vidu.json) · [Rohmaterial](szenen/)

Die vier sprechenden Figurenaufnahmen zeigen den Mund durchgehend. Die fünf bisherigen Sprachaufnahmen und die Musik wurden übernommen. Die zusätzliche Zeile des Vaters spricht wieder Arthur Holm. Die zweite Lesart mit hörbarem Schluchzen ist im Film zu hören. Liam spricht Ikarus und Sarah die Erzählerin.

Die [Sprachbearbeitung](sprache.py) beschleunigt anhand der [Wortzeiten](sprechzeiten.json) in jeder der sechs Zeilen ausschließlich „Digga Bro Alter ey“ um den Faktor 1,5. Der separate Lip-Sync-Test mit ElevenLabs scheiterte an der Ablehnung des API-Schlüssels. Für den fertigen Film setzt die [lokale Synchronisation](synchron.py) sichtbare Öffnungen, Verschlüsse und Rundungen der animierten Münder auf die passenden Silben der fertigen Tonspur. Zwischen benachbarten Videobildern werden Bewegungen interpoliert. Die Annäherung ist silbenweise, einzelne Lautformen können abweichen.

## Technische Angaben

- Vidu Q3 Turbo, 16 Einstellungen einschließlich zweier Ergänzungen, 154 Credits. Das ElevenLabs-Kontingent sank während der Produktion um 55 Einheiten.
- Jeder Originalframe hat 528 × 960 Pixel. Für das exakte Seitenverhältnis ergänzt der [Schnitt](schnitt.py) an beiden Seiten sechs reflektierte Randpixel und skaliert auf 1080 × 1920. Alle Bildinhalte bleiben erhalten.
- 74 Sekunden, 1.776 Bilder bei 24 Bildern pro Sekunde, H.264, AAC-Stereo mit 48 kHz. Beide Dateien wurden vollständig dekodiert und haben identische Tonspuren mit −16,3 LUFS und −1,4 dBTP.
- Der lokale Export benötigt Python, NumPy, FFmpeg mit libass, FFprobe, Lato und EB Garamond. Die vorhandenen Aufnahmen im Ordner [sync](sync/) und die fertigen Stimmen in [ton](ton/) reichen für `python3 schnitt.py` einschließlich [Tonmischung](mischung.py). Für eine erneute Synchronisation zuerst `python3 sprache.py`, dann `python3 synchron.py` mit OpenCV ausführen. Die Skripte ersetzen lokale Exporte und benötigen keine Anbieteraufrufe.
