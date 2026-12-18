"""Zerlegt die zehn Drehbücher in deterministische Sechs-Sekunden-Aufträge."""
from dataclasses import dataclass
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "media" / "h3-nc"
MODEL = "MiniMax-H3-NC"

# Ergänzende Sachaufnahmen mit Dialogen aus dem Off für den Postkartenfilm.
DETAILS = {
    (10,2): "Slowly dolly past a coiled mooring rope and reveal the empty berth at a little seaside harbor in peach sunset light. Only a green buoy is bobbing on the gently rippling water. Follow a ripple towards the empty horizon. No people or ships in the shot.",
    (10,4): "Tight macro still life on a wooden kitchen table. A scratched old brass carousel token spins on a pale blue checked tablecloth and settles next to a scallop-edged postcard. Hold sharp focus on the single five pointed star stamped into the token. Late afternoon golden light. Objects only.",
    (10,7): "Track quickly past three wooden mooring posts on a deserted blue twilight pier. Tilt up to a perfectly round luminous full moon over the harbor. The moon has no chip or notch. Warm fairground lights and a red railing are reflected in the dark tide. Environment only.",
    (10,13): "Onboard point of view from the red bow of a tiny wooden carousel boat. Ride in a circle past painted blue waves, a glowing cream plywood moon with a small notch in its edge and a carved white wooden swan. The same moon sweeps past a second time. Golden fairground bulbs, rich blue night. No cast members in frame.",
}

VOICE = {
    "Nele":"the woman in violet and gold, warm slightly raspy female voice",
    "Isa":"the woman in black velvet, soft female voice",
    "Herr Perl":"the director in the white suit, mature male voice",
    "Kurt":"the male pufferfish, fast salesman voice", "Mira":"the shell lady, calm alto",
    "Zitronendame":"the old lemon woman", "Oskar":"the peach, male TV host",
    "Vivi":"the turquoise dragonfly on the warm side, clear female voice",
    "Lili":"the dragonfly on the cold side, shy female voice", "Motte":"the moth behind the camera",
    "Bruno":"the bread bear in red shorts, deep male voice", "Dr. Eis":"the sundae, cool male voice",
    "Oma":"the pastry grandma in a headscarf", "Piet":"the asparagus announcer with a megaphone",
    "Publikum":"the entire crowd", "Hinnerk":"the elderly father with a rough bass voice",
    "Jule":"the yellow pear postwoman with a young adult female voice",
    "Jule aus dem Off":"a young female voice offscreen",
}


def dialog(rede):
    if rede=="—":
        return "No speech or narration."
    lines = []
    for zeit, name, wort in re.findall(r"\+([\d,]+) (.*?) „(.*?)“", rede):
        label, _, note = name.partition(", ")
        manner = {"flüsternd":"whispers","ganz leise":"whispers","laut":"calls out"}.get(note,"says")
        lines.append(f'At {zeit.replace(",", ".")}s {VOICE[label]} {manner} in German: "{wort}"')
    if not lines or len(lines)!=rede.count("„"):
        raise ValueError(f"Sprechtext prüfen: {rede}")
    return "Only the quoted words are spoken. German lip sync. " + " ".join(lines)


@dataclass(frozen=True)
class Film:
    nummer: int
    titel: str
    dateiname: str
    regie: str
    szenen: tuple[tuple[str, str, str], ...]
    anschluss: str

    @property
    def ordner(self):
        return MEDIA / self.dateiname

    def prompt(self, nr: int, bilder: int = 0) -> str:
        if not 1 <= nr <= len(self.szenen):
            raise ValueError("Unbekannte Szene")
        bild, rede, ton = self.szenen[nr - 1]
        for datei in Path(__file__).parent.glob("*.json"):
            reihe = json.loads(datei.read_text(encoding="utf-8")).get(f"{self.nummer:02d}")
            if reihe:
                if len(reihe) != len(self.szenen):
                    raise ValueError(f"Szenenanzahl in {datei.name} stimmt nicht.")
                vorgabe = ("Only use the reference images for visual continuity of the characters, "
                           "materials and setting. Follow the new action and camera framing. " if bilder else "")
                speech = ("No speech, no narration." if rede=="—" else
                          "Spoken German, exactly as quoted, lip-synced. Do not speak role names "
                          "or directions. Cues in seconds: " + rede)
                einstellung=reihe[nr-1]
                if self.nummer>=5:
                    speech=dialog(rede)
                    ton=(Path(__file__).parent / f"ton-{self.nummer:02d}.txt").read_text(
                        encoding="utf-8").splitlines()[nr-1]
                if (self.nummer,nr) in DETAILS:
                    return (DETAILS[self.nummer,nr]+" Cinematic family film, handcrafted 3D animation. "
                            "Vertical composition. No lettering. Sounds: "+ton+"\n"
                            "Offscreen dialogue only. "+speech.replace("German lip sync. ","")
                            .replace("the yellow pear postwoman with a young adult female voice","a young woman")
                            .replace("the elderly father with a rough bass voice","her elderly father"))
                if self.nummer in (5,6):
                    einstellung+=(" Match the animated human dancers from the reference: Nele wears violet "
                                 "over yellow pleats with a violet leaf fascinator, Isa wears a black gown "
                                 "with red leaf fascinator. Follow the described shadow movements precisely.")
                return (einstellung + "\n" + vorgabe +
                        "Six seconds of fluid cinematic stylized 3D character animation. "
                        "Expressive eyes and faces, lively natural movement, tactile materials, "
                        "vertical full-frame composition. No subtitles, captions, logos or borders.\n"
                        + "Background sound effects only: " + ton + "\n" + speech)
        stimmen = ("Keinerlei gesprochene Worte." if rede == "—" else
                   "Deutsch, lippensynchron. Nur wörtliche Rede zwischen „“ sprechen. "
                   "Rollen und Regieangaben bleiben stumm. " + rede)
        referenz = ""
        if bilder:
            referenz = ("Nutze die Referenzbilder für Figuren, Kleidung, Material und Farbgebung. "
                        "Die Einstellung und Handlung bestimmt der aktuelle Szenentext.\n")
        # Nur die sichtbare Ausgangslage beschreiben. Dialoge anderer Szenen
        # würden die Audioausgabe verfälschen.
        vorlauf = ""
        if nr > 1:
            vorlauf = ("Vorheriger Zustand, bereits geschehen und nicht erneut zeigen: "
                       + self.szenen[nr - 2][0] + "\n")
        beginn = (nr - 1) * 6
        return (
            "Hochwertiger 3D-Animationsfilm im Hochformat, glaubwürdiges Gewicht, klare mimische "
            "Reaktionen und saubere Bewegungsabläufe. Randloses Bild ohne Untertitel, Logos, "
            "Titelkarten, Erzähler oder Abspann. Figuren nur zeigen, wenn die Szene es verlangt.\n"
            f"{self.regie}\n{referenz}"
            f"Kontinuität für den gesamten Film: {self.anschluss}\n{vorlauf}"
            f"Jetzt ausschließlich diese sechs Sekunden erzeugen, Filmsekunden {beginn} bis {beginn+6}. "
            "Alle +Zeiten sind Sekunden ab Clipbeginn. Keine weiteren Handlungen vorwegnehmen.\n"
            f"Bild: {bild}\nSprache: {stimmen}\nGeräusche und Musik leise unter den Stimmen: {ton}"
        )


def laden(nummer: int) -> Film:
    quelle, = (ROOT / "prompts").glob(f"{nummer:02d}-*.md")
    titel, formatangabe, text = quelle.read_text(encoding="utf-8").strip().split("\n\n", 2)
    regie, plan = text.split("## Regie und wörtliches Sprechskript", 1)
    tabelle, anschluss = plan.rsplit("\n## ", 1)
    szenen = []
    for zeile in tabelle.splitlines():
        if not re.match(r"^\| \d+–", zeile):
            continue
        zeit, bild, rede, ton = (s.strip() for s in zeile.strip("|").split("|"))
        start, ende = map(int, zeit.split("–"))
        if start != len(szenen) * 6 or ende != start + 6 or not (bild and rede and ton):
            raise ValueError(f"{quelle.name} hat ein fehlerhaftes Zeitfenster.")
        szenen.append((bild, rede, ton))
    if not szenen or not formatangabe.startswith(f"**{len(szenen)*6} Sekunden"):
        raise ValueError(f"Laufzeit in {quelle.name} stimmt nicht.")
    regie = re.sub(r"(?m)^(?:## |\* )", "", regie.replace("**", "")).strip()
    return Film(nummer, titel.split(" · ", 1)[1], quelle.stem, regie, tuple(szenen),
                anschluss.split("\n", 1)[1].strip().replace("**", ""))
