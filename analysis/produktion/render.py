"""Szenen über MiniMax H3-NC erstellen, laufende Aufträge sicher fortsetzen."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from filelock import FileLock

from social.app.ai.client import AIError
from social.app.cli.common import master_password
from social.app.core.service import AppService, default_data_dir
from .drehbuch import DETAILS, MODEL, MEDIA, laden

# Einstellungsnummern mit gut erkennbaren Figuren zur Wiederverwendung
# im gleichen Film. Der zweite Schattenteil bezieht sich auf das vorige Ende.
ANKER = {1:2, 2:1, 3:2, 4:1, 5:8, 6:1, 7:2, 8:2, 9:2, 10:3}
BILDER = {
    1: [(2, 1.2)], 2: [(1, 1.5), (1, 4.9)], 3: [(2, 4.4)],
    4: [(1, 1.3), (1, 2.9), (1, 4.3)], 5: [(8, 2.5), (8, 4.6)],
    6: [(1, 1.4), (1, 4.2)], 7: [(2, 1.2), (2, 4.5)],
    8: [(2, 1.5), (2, 4.0)], 9: [(2, 1.0), (2, 4.1)],
    10: [(3, 3.0), (3, 4.7)],
}


def datei(i, s, endung="mp4"):
    return laden(i).ordner / f"{s:02d}.{endung}"


def bild(i, s, sekunde):
    src = datei(i,s)
    dest = src.with_suffix(f".{int(sekunde * 100):03}.jpg")
    if not dest.exists():
        tmp = dest.with_suffix(".tmp.jpg")
        subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-ss",str(sekunde),
                        "-i",str(src),"-frames:v","1","-q:v","2",str(tmp)],check=True)
        tmp.replace(dest)
    return dest


def referenzen(i, s):
    if (i,s) in DETAILS:
        return ()
    if i == 6 and s == 1:
        return (bild(5,13,4.0), bild(5,8,2.5))
    if s == ANKER[i] or (i,s)==(7,1):
        return ()
    bilder = [bild(i, n, sec) for n,sec in BILDER[i]]
    if i == 7 and datei(7,1).is_file():
        return (bild(7,1,4.2), *bilder)
    if i == 10 and s in (9,10) and datei(10,1).is_file():
        return (*bilder, bild(10,1,3.0))
    if len(bilder)<3 and s>1 and s-1 != ANKER[i] and datei(i,s-1).is_file():
        bilder.append(bild(i,s-1,4.85))
    return tuple(bilder)


def zustand(i, s):
    path = datei(i, s, "json")
    return json.loads(path.read_text()) if path.exists() else {}


def speichern(i, s, daten):
    path = datei(i, s, "json")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=2))
    tmp.replace(path)


def verbinden():
    app = AppService(default_data_dir())
    try:
        with FileLock(app.data_dir / ".command.lock", mode=0o600, timeout=5):
            app.unlock(master_password(app.data_dir))
            return app._ai_client("video", "minimax", MODEL)
    finally:
        app.close()


def starten(client, i, s):
    refs = referenzen(i,s)
    text = laden(i).prompt(s,len(refs))
    if (i,s)==(4,2):
        text += ("\nDie Handtücher liegen bereits gestapelt auf der Liege. Ella nimmt den Stapel "
                 "und hängt ihn über den Schirmständer. Das kleine Gesicht ist schon im Stoff, "
                 "wacht beim Hochklappen auf und spricht mit müder Stimme.")
    elif (i,s)==(4,3):
        text += ("\nKein Handtuch auf der Liege. Zwei kleine Augen und ein Mund in der Mittelnaht "
                 "sind sichtbar. Zuerst watschelt die Liege selbstständig zum Meer hinaus.")
    daten = dict(status="submitting", model=MODEL, references=[x.name for x in refs],
                 sha256=hashlib.sha256(text.encode()).hexdigest())
    # Niemals nach einem Verbindungsabbruch ungeprüft erneut Kosten verursachen.
    speichern(i,s,daten)
    status = []
    def merken(response):
        if response.request.method == "POST":
            status.append(response.status_code)
    client.client.event_hooks["response"].append(merken)
    try:
        daten.update(client.start_video(text,MODEL,reference_images=refs))
    except AIError:
        if status and status[-1] in (400,401,402,403,404,422,429):
            daten.update(status="rejected", http=status[-1])
            speichern(i,s,daten)
        raise
    finally:
        client.client.event_hooks["response"].remove(merken)
    speichern(i,s,daten)
    print(f"Start {i:02}/{s:02} · {daten['remote_id']} · {len(refs)} Referenzen", flush=True)


def abrufen(client,i,s):
    daten = zustand(i,s)
    ergebnis = client.poll_video(daten["remote_id"], datei(i,s).parent)
    status = ergebnis["status"]
    if status=="completed":
        Path(ergebnis["path"]).replace(datei(i,s))
    if status!=daten["status"]:
        daten["status"]=status
        speichern(i,s,daten)
        print(f"{i:02}/{s:02} · {status}",flush=True)
    return status


def bereit(i,s):
    if (i,s)==(6,1):
        return datei(5,13).is_file() and datei(5,8).is_file()
    if (i,s)==(7,1):
        return True
    return s==ANKER[i] or datei(i,ANKER[i]).is_file()


def lauf(auswahl, parallel):
    aktiv, offen = [], []
    for i,s in auswahl:
        if datei(i,s).exists():
            continue
        daten = zustand(i,s)
        if daten.get("remote_id") and daten["status"] not in ("failed","cancelled"):
            aktiv.append((i,s))
        elif not daten or daten.get("status")=="rejected":
            offen.append((i,s))
        else:
            raise SystemExit(f"{i:02}/{s:02} · {daten['status']} vor erneutem Start prüfen.")
    sperre, fehler, spaeter = False, {}, 0
    with verbinden() as client:
        while aktiv or offen:
            for i,s in aktiv.copy():
                try:
                    status = abrufen(client,i,s)
                except (AIError,OSError) as exc:
                    fehler[i,s] = fehler.get((i,s),0)+1
                    print(f"{i:02}/{s:02} · Abruf {fehler[i,s]} · {exc}",flush=True)
                    if fehler[i,s]>=5:
                        sperre=True
                        aktiv.remove((i,s))
                    continue
                fehler.pop((i,s),None)
                if status in ("failed","cancelled","completed"):
                    aktiv.remove((i,s))
                    if status!="completed":
                        sperre=True
            if time.monotonic()>=spaeter and not sperre:
                for i,s in offen.copy():
                    if len(aktiv)>=parallel:
                        break
                    if not bereit(i,s):
                        continue
                    try:
                        starten(client,i,s)
                    except (AIError,OSError,subprocess.CalledProcessError) as exc:
                        print(f"{i:02}/{s:02} · {exc}",flush=True)
                        if zustand(i,s).get("http")==429 and fehler.get("limit",0)<4:
                            fehler["limit"]=fehler.get("limit",0)+1
                            spaeter=time.monotonic()+30*fehler["limit"]
                            break
                        sperre=True
                        break
                    aktiv.append((i,s))
                    offen.remove((i,s))
            if not aktiv and (sperre or not offen or not any(bereit(*k) for k in offen)):
                break
            time.sleep(10)
    abschluss=sum(datei(*x).exists() for x in auswahl)
    print(f"{abschluss}/{len(auswahl)} in dieser Auswahl fertig.",flush=True)
    return 0 if abschluss==len(auswahl) else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("auswahl",nargs="+",help="Filmnummer oder Film/Szene")
    parser.add_argument("--parallel",type=int,choices=range(1,21),default=6)
    parser.add_argument("--start",action="store_true",help="Neue MiniMax-Aufträge kostenpflichtig starten.")
    args=parser.parse_args()
    liste=[]
    for eintrag in args.auswahl:
        film, _, nr=eintrag.partition("/")
        i=int(film)
        if i not in ANKER:
            parser.error("Die Filmnummer muss zwischen 1 und 10 liegen.")
        alle=range(1,len(laden(i).szenen)+1)
        if nr:
            if int(nr) not in alle:
                parser.error("Ungültige Szenennummer.")
            liste.append((i,int(nr)))
        else:
            liste.extend((i,s) for s in alle)
    auswahl=list(dict.fromkeys(liste))
    if not args.start:
        for i,s in auswahl:
            print(f"{i:02}/{s:02}", "lokal" if datei(i,s).exists() else zustand(i,s).get("status","offen"))
        return 0
    os.umask(0o077)
    MEDIA.mkdir(parents=True,exist_ok=True)
    with FileLock(MEDIA/".render.lock",timeout=1,mode=0o600):
        return lauf(auswahl,args.parallel)


if __name__=="__main__":
    raise SystemExit(main())
