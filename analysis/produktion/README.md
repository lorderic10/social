# Zehn Kurzfilme für @badeurlaub.92

Die [lokale Galerie](../media/h3-nc/index.html) im Browser öffnen, einen Film wählen und die Wiedergabe starten. Die Galerie spielt anschließend die weiteren Filme der Reihe nach ab. Über „Drehbuch“ lässt sich die jeweilige Vorlage öffnen.

Alle zehn Filme liegen als lokale Entwürfe in `social`. Die MP4-Dateien haben eine deutsche Stereotonspur. Das Ausgangsmaterial von MiniMax H3-NC wurde in 768p erzeugt und für die Ausgabe auf 1080 × 1920 Pixel bei 24 Bildern pro Sekunde skaliert.

| Nr. | Film als MP4 | Laufzeit | Vorlage |
|---|---|---:|---|
| 01 | [Der Suppensprint](../media/h3-nc/01-suppensprint.mp4) | 1:12 | [Drehbuch](../prompts/01-suppensprint.md) |
| 02 | [Jede Nacht fehlt ein Stück von ihm](../media/h3-nc/02-der-kuerzeste-leuchtturmwaerter.mp4) | 1:18 | [Drehbuch](../prompts/02-der-kuerzeste-leuchtturmwaerter.md) |
| 03 | [Wer hat meinem Koffer einen Balkon gebaut?](../media/h3-nc/03-der-koffer.mp4) | 1:06 | [Drehbuch](../prompts/03-der-koffer.md) |
| 04 | [Die letzte Liege](../media/h3-nc/04-die-letzte-liege.mp4) | 0:18 | [Drehbuch](../prompts/04-die-letzte-liege.md) |
| 05 | [Die Frau ohne Schatten · Teil 1](../media/h3-nc/05-schattenraub.mp4) | 1:18 | [Drehbuch](../prompts/05-schattenraub.md) |
| 06 | [Der dritte Schatten · Teil 2](../media/h3-nc/06-der-letzte-tanz.mp4) | 1:12 | [Drehbuch](../prompts/06-der-letzte-tanz.md) |
| 07 | [Stille für einen Euro](../media/h3-nc/07-die-stille.mp4) | 1:12 | [Drehbuch](../prompts/07-die-stille.md) |
| 08 | [Der Spiegel lügt live](../media/h3-nc/08-der-blinde-spiegel.mp4) | 1:12 | [Drehbuch](../prompts/08-der-blinde-spiegel.md) |
| 09 | [Der kleinste Turm am Strand](../media/h3-nc/09-der-sandburgpokal.mp4) | 1:12 | [Drehbuch](../prompts/09-der-sandburgpokal.md) |
| 10 | [Eine Postkarte von morgen](../media/h3-nc/10-post-von-morgen.mp4) | 1:24 | [Drehbuch](../prompts/10-post-von-morgen.md) |
| | **Gesamtlaufzeit** | **11:24** | |

## Schnitt und Abweichungen

Die Originalclips und ihre Auftragsdaten liegen in den gleichnamigen Unterordnern der [Galerie](../media/h3-nc/). Die fertigen MP4-Dateien enthalten zusätzliche Bild- und Tonkorrekturen. Ein erneuter Durchlauf von `montage.py` aus den Rohclips ergibt nur den Rohschnitt.

- In einzelnen Szenen wechseln Stimmen, Figurenmerkmale und Requisiten. Film 04 endet auf dem Weg zum Wasser. Die Ankunft am Floß fehlt. In Film 05 und 06 erscheinen die Tänzerinnen als Menschen.
- In Film 07 ab Sekunde 60, in Film 09 ab Sekunde 42 und in Film 10 ab Sekunde 72 geben Sprechblasen fehlende Dialoge wieder. In Film 08 sind einzelne Nahaufnahmen nach dem Zuschnitt etwas weicher.
- Für Film 10 entstanden drei alternative Einstellungen mit Dialogen aus dem Off. Nach 113 erfolgreich erzeugten Clips reichte das API-Guthaben für die zweite Karussellrunde nicht mehr aus. [Diese sechs Sekunden](../media/h3-nc/10-post-von-morgen/schnitt/13.mp4) verwenden neue Ausschnitte und Ton aus den übrigen H3-NC-Clips. Der [Schnittordner](../media/h3-nc/10-post-von-morgen/schnitt/) enthält auch die bearbeitete Postkarte, die aufgerichtete Hafenaufnahme und den korrigierten Kalender.
