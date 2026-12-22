# Ikarus – Der Flug zur Sonne

Richard · Fruchtgeflüster · 18. Dezember 2026 · Lokaler Entwurf

[Film mit Untertiteln](ikarus-mit-untertiteln.mp4) · [Kinofassung](ikarus.mp4) · [Deutsche Untertitel](ikarus.de.srt) · [Beitragstext](caption.txt)

## Besetzung

| Rolle | Figur | Stimme |
| --- | --- | --- |
| Ikarus | Roter Apfel mit grünem Blatt und weißem Chiton | Liam |
| Daidalos | Ältere grüne Birne mit grauem Bart und beigefarbenem Leinengewand | Arthur Holm |
| Erzählerin | Blutorange, ausschließlich aus dem Off | Sarah |

## Drehbuch und Schnitt

Nach dem bereitgestellten Drehbuch zum griechischen Mythos. Die Figuren bleiben auch beim wiederkehrenden Einschub ernst. Ikarus erhält für den ersten Flug eine eigene Sprechzeile.

### 00:00–00:08 · Die Gefangenschaft

Die Kamera steigt vom Meer zum Palast auf den Klippen Kretas. Auf dem Balkon folgt Ikarus mit den Augen einer Möwe. Hinter ihm tritt Daidalos ins Bild.

**Erzählerin** „Gefangen auf Kreta suchten Daidalos und sein Sohn Ikarus, Digga Bro Alter ey, einen Weg in die Freiheit.“

### 00:08–00:17 · Die Erfindung

Ein goldener Tropfen Wachs trifft die Holzstrebe. Daidalos trägt seine Flügel schon. Auf der Werkbank liegt das zweite Paar. Er legt die Hand auf die Schulter seines Sohnes. Ikarus dreht sich zu ihm.

**Daidalos** „Flieg nicht zu nah an die Sonne, mein Sohn, Digga Bro Alter ey, sonst schmilzt das Wachs.“

### 00:17–00:27 · Der Sprung

Die beiden springen. Mit dem ersten großen Orchesterschlag öffnen sich die Flügel. Ikarus streift die Gischt, lacht und steigt über die Möwen hinaus.

**Ikarus** „Wir fliegen wirklich, Digga Bro Alter ey!“

### 00:27–00:38 · Der Rausch

Die Kamera schwenkt von Ikarus’ Gesicht hinter seine Flügel. Die Sonne füllt das Bild. Daidalos streckt die Hand nach dem viel zu weit entfernten Apfel aus.

**Daidalos** „Ikarus, Digga Bro Alter ey, nicht höher!“

### 00:38–00:49 · Der Zerfall

Der Chor bricht ab. Das Wachs quillt zwischen zwei Federkielen hervor. Erst lösen sich einzelne Federn, dann zerfällt der Flügel. Ikarus kippt rückwärts und verschwindet in den Wolken.

### 00:49–01:00 · Der Fall

Eine weiße Fontäne und Kreise auf dem Wasser. Unter der Oberfläche sinkt ein Schatten, helle Federn steigen auf. Daidalos kreist über dem Meer. Eine einzelne Feder treibt vor der untergehenden Sonne. Schwarzblende.

**Erzählerin** „Ikarus berührte die Freiheit, Digga Bro Alter ey, doch im Rausch vergaß er ihre Grenzen.“

## Produktion

- Die [Figurenreferenz](referenz.png) entstand mit dem [Bildprompt](referenz.md). Vidu Q3 Turbo erzeugte [zehn Clips](szenen/) nach den [Szenenanweisungen](vidu.json) im Off-Peak-Tarif mit insgesamt 120 Credits.
- Die fünf [Sprechzeilen](dialog.json) wurden einzeln mit ElevenLabs v3 erzeugt. [Aufnahmen und Zeitmarken](ton/) liegen mit der [Orchesterspur](ton/musik.mp3) und ihrer [Vorgabe](musik.txt) im Projekt. Die [Tonmischung](mischung.py) ergänzt Lyra, Flöte, Wind und ausgewählte Geräusche aus den Clips. Die Dialoge sind nachvertont. Die Lippen wurden nicht separat animiert.
- Der [Schnitt](schnitt.py) nutzt die 540p-Quellen mit 960 × 528 Pixeln, wählt den 16:9-Ausschnitt und skaliert auf 1920 × 1080. Beide Exporte enthalten 1.440 Bilder bei 24 Bildern pro Sekunde und 60 Sekunden AAC-Stereo mit 48 kHz. Die geprüfte Lautheit beträgt −16,0 LUFS, der Spitzenpegel −1,4 dBTP.
- Für einen neuen lokalen Export im Projektordner `python3 schnitt.py` ausführen. Er benötigt NumPy, FFmpeg mit libass, FFprobe, EB Garamond und Lato und ersetzt die beiden MP4-Dateien und die SRT-Datei. Der Schnitt führt keine Anbieteraufrufe aus.
