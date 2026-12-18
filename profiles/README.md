# Profile und Medien

[Fruchtgeflüster](frucht.gefluester/README.md) · [Luz de los Objetos](luzdelosobjetos/README.md) · [Pocket Planet Repair](pocketplanetrepair/README.md) · [Badeurlaub](badeurlaub.92/README.md) · [CLI](../USAGE.md#profilordner)

Für jedes Konto gibt es genau einen Arbeitsordner mit dem Handle ohne `@`. Verwende für jedes Reel oder jeden zusammengehörigen Mehrteiler einen kurzen eigenen Projektnamen. Einzelne Bild- oder Textbeiträge gehören nach `posts/`.

```text
profiles/
  frucht.gefluester/
    README.md
    index.html
    bio.txt
    profile.png
    reels/
      ring-am-strand/
        teil-1.mp4
        caption-1.txt
        teil-2.mp4
        caption-2.txt
        szenen/
        ton/
        musik/
    posts/
```

- Halte in der **README** die Kanalidee, zugehörige Projekte, lokale Inhalts-IDs und bestätigte Beitragslinks fest. Die HTML-Seite ist eine lokale Vorschau. Bio und Profilbild sind Entwürfe, bis der Plattformstand bestätigt ist.
- Lege Drehbuch, Referenzen, Originalclips, Tonspuren, Untertitel, Schnitt und fertige Dateien beim **Projekt** ab. Verwende für die MP3 und ihre Zeitmarken denselben Dateistamm.
- Mit **`profile export`** übernimmst du Inhalte aus der privaten Medienablage. Bearbeitungen in diesem Ordner verändern die archivierte Datei nicht. Bei einer neuen Schnittfassung importierst du die finale Datei mit `content import`. Bereits veröffentlichte Fassungen behalten ihre Inhalts-ID.
- **„Der geklaute Ring“** ist nur bei [@frucht.gefluester](frucht.gefluester/reels/ring-am-strand/) enthalten. Der frühere Pfad im Ordner von Badeurlaub ist ein Kompatibilitätslink. Ignoriere symbolische Links beim Zählen und Zuordnen von Projekten.

Speichere hier keine API-Schlüssel, Passwörter, Sitzungsdaten oder signierten Downloadadressen.
