# Fruchtgeflüster · [@frucht.gefluester](https://www.tiktok.com/@frucht.gefluester)

[Profilvorschau und Videos](index.html) · [Bildentwurf](profile.png) · [Bio-Entwurf](bio.txt) · [Reels](reels/) · [Posts](posts/)

Erdbeere, Banane und Avocado streiten um Liebe, Erbe und Rache. Die deutschsprachigen, KI-animierten 3D-Kurzfilme erzählen jede Geschichte in zwei bis vier Teilen. Eine Wendung und eine Frage am Schluss laden das Publikum ein, selbst zu urteilen. Geplant sind tägliche Folgen. Bild und Bio sind lokale Entwürfe.

Die erste Geschichte verlegt das [Konzept Fruchtgeflüster](../../analysis/concepts/01-fruchtgefluester/konzept.md) an den Strand. In der [TikTok-Stichprobe vom 16.12.2026](../../analysis/tiktok-dezember-2026.csv) erreichten Obstdramen auf mehreren Kanälen Millionen Aufrufe.

## Folge 01 · Der geklaute Ring

| Teil | Handlung | Beitragstext |
| --- | --- | --- |
| [1 · Der Antrag](reels/ring-am-strand/teil-1.mp4) | Eine Krabbe klaut Stellas Verlobungsring und führt sie zu einer wartenden Braut. | [Text 1](reels/ring-am-strand/caption-1.txt) |
| [2 · Die Abrechnung](reels/ring-am-strand/teil-2.mp4) | Die Krabbe zeigt den beiden Frauen, wie viele Bräute Bruno wirklich hat. Die Frauen feiern, Bruno spült. | [Text 2](reels/ring-am-strand/caption-2.txt) |

### Stand am 17.12.2026

Beide 30-Sekunden-Videos sind auf **@frucht.gefluester** mit der TikTok-Kennzeichnung „KI-generierter Inhalt“ veröffentlicht. Nach der Prüfung zeigte die [Beitragsübersicht in TikTok Studio](https://www.tiktok.com/tiktokstudio/content) für beide die Sichtbarkeit „Alle“. Die Video-IDs sind bei den jeweiligen lokalen Inhalten hinterlegt.

1. [Der Antrag auf TikTok](https://www.tiktok.com/@frucht.gefluester/video/7720066499779546390) · 01:41 Uhr MEZ
2. [Die Abrechnung auf TikTok](https://www.tiktok.com/@frucht.gefluester/video/7720067177268645142) · 01:43 Uhr MEZ

### Produktion

- Die [vier Originalfiguren](reels/ring-am-strand/bildprompts.md) wurden mit dem integrierten Bildgenerator erstellt. Die [Figurenreferenz Stella](reels/ring-am-strand/stella.png) bleibt im Projekt erhalten, auch wenn sich das Profilbild ändert.
- [Zehn Szenen](reels/ring-am-strand/szenen.json) mit Vidu Q3 Turbo, 540p, Off-Peak und Ton. 10 × 12 Credits = **120 Credits**. Die Auftragskennungen bleiben lokal.
- Die deutsche Synchronfassung kombiniert ausgewählte Originalgeräusche und kurze Ausrufe aus Vidu mit lokal erzeugten Figurendialogen. Das [Piper-Modell Thorsten Emotional](https://huggingface.co/rhasspy/piper-voices/blob/main/de/de_DE/thorsten_emotional/medium/MODEL_CARD) stellt mehrere Sprechstile bereit. Der Mix passt Tonhöhe und Tempo an die Rollen an. Die Lippenbewegungen sind stellenweise nur annähernd synchron. [Dialog](reels/ring-am-strand/dialog.py) · [Originalmusik](reels/ring-am-strand/musik/strand.py) · [Mischung](reels/ring-am-strand/mix.py)
- [Schnitt](reels/ring-am-strand/schnitt.py) mit FFmpeg, 1080 × 1920 hochskaliert, 24 Bilder pro Sekunde, H.264, deutsche Untertitel im Bild, AAC-Stereo mit 48 kHz. Beide Dateien wurden vollständig dekodiert und auf je 720 Bilder und 30,000 Sekunden geprüft.

## 2026-12-18

[Das rote Siegel](reels/2026-12-18-das-rote-siegel/storyboard.md) · [Der letzte Platz](posts/2026-12-18-image/post.md) · [Bild](posts/2026-12-18-image/post.png)
