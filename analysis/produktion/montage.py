"""Aus nummerierten Sechs-Sekunden-Szenen ein Hochformat-MP4 schneiden.

python montage.py ORDNER AUSGABE.mp4 [--anzahl 12]
Die optionale Sollzahl deckt auch fehlende Szenen am Ende der Reihe auf.
Eingaben von 5 bis 7,5 s werden bild- und tonsynchron auf 6 s angepasst.
Erforderlich sind FFmpeg und ffprobe.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

SECONDS, FPS, RATE = 6, 24, 48_000
WIDTH, HEIGHT = 1080, 1920
LOCAL_MP4 = ["-protocol_whitelist", "file", "-f", "mov"]


def clips(folder: Path, expected: int | None) -> list[Path]:
    files = sorted(
        (p for p in folder.iterdir() if re.fullmatch(r"[0-9]+\.mp4", p.name, re.I)),
        key=lambda p: int(p.stem),
    )
    if not files:
        raise ValueError(f"In {folder} fehlen die Szenen 01.mp4, 02.mp4 usw.")
    for i, path in enumerate(files, 1):
        if int(path.stem) != i:
            raise ValueError(f"Lücke oder doppelte Nummer. Erwartet wurde {i:02}.mp4, gefunden {path.name}.")
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"{path} fehlt oder ist leer.")
    if expected is not None and len(files) != expected:
        raise ValueError(f"{len(files)} von {expected} erwarteten Szenen gefunden.")
    return files


def probe(path: Path) -> tuple[dict, dict]:
    fields = "codec_type,codec_name,duration,width,height,avg_frame_rate,nb_frames,sample_rate,channels"
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", *LOCAL_MP4, "-show_entries", f"stream={fields}",
        "-of", "json", str(path),
    ])
    streams = json.loads(raw)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if not video or not audio:
        raise ValueError(f"{path} braucht eine Bild- und eine Tonspur.")
    return video, audio


def cut_point(path: Path, duration: float) -> float:
    """Am Szenenende höchstens 250 ms nachgewiesene Stille einsparen."""
    if duration <= SECONDS:
        return duration
    metadata = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", *LOCAL_MP4, "-i", str(path),
        "-map", "0:a:0", "-af",
        "asetpts=PTS-STARTPTS,silencedetect=n=-42dB:d=0.08,ametadata=mode=print:file=-",
        "-f", "null", "-",
    ], text=True)
    # Nur eine bis zum Dateiende offene Stille ist verwertbar. Wortpausen
    # bleiben unangetastet, nach dem letzten Laut bleiben mindestens 60 ms.
    events = re.findall(r"^lavfi\.silence_(start|end)=(.+)$", metadata, re.M)
    if events and events[-1][0] == "start":
        return min(duration, max(SECONDS, duration - 0.25, float(events[-1][1]) + 0.06))
    return duration


def scene_filters(i: int, path: Path) -> tuple[str, str]:
    video, audio = probe(path)
    if not video.get("height") or abs(video["width"] / video["height"] - WIDTH / HEIGHT) > 0.025:
        raise ValueError(f"{path} hat kein 9:16-Hochformat.")
    lengths = [float(s.get("duration", 0)) for s in (video, audio)]
    if not all(5 <= value <= 7.5 for value in lengths):
        raise ValueError(f"{path} liegt außerhalb von 5 bis 7,5 s (Bild und Ton in Sekunden {lengths}).")

    # Beide Spuren gemeinsam auf das Raster bringen. Bei ungleichen Längen
    # das letzte Bild halten bzw. den Ton mit Stille auffüllen.
    end = cut_point(path, max(lengths))
    tempo = end / SECONDS
    video_filter = (
        f"[{i}:v:0]settb=AVTB,setpts=(PTS-STARTPTS)/{tempo},fps={FPS},"
        f"tpad=stop_mode=clone:stop_duration={SECONDS},trim=end_frame={SECONDS * FPS},"
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={WIDTH}:{HEIGHT},setsar=1,format=yuv420p[v{i}]"
    )
    # Die kurzen Blenden liegen innerhalb der Szene. atempo behält die
    # Tonhöhe bei und bekommt für seinen letzten Block etwas Nachlauf.
    stretch = f"apad=pad_dur=0.1,atempo={tempo}," if tempo != 1 else ""
    audio_filter = (
        f"[{i}:a:0]asetpts=PTS-STARTPTS,atrim=end={end},aresample={RATE},aformat=channel_layouts=stereo,"
        f"afade=t=in:d=0.008,afade=t=out:st={min(end, lengths[1]) - 0.008:.6f}:d=0.008,"
        f"{stretch}apad=whole_len={SECONDS * RATE},atrim=end_sample={SECONDS * RATE},"
        f"asetpts=N/SR/TB[a{i}]"
    )
    return video_filter, audio_filter


def montage(folder: Path, output: Path, expected: int | None = None) -> None:
    files = clips(folder.resolve(), expected)
    if output.suffix.lower() != ".mp4" or (
        output.parent.resolve() == folder.resolve() and output.stem.isdecimal()
    ):
        raise ValueError("Eine separate MP4-Ausgabedatei angeben.")
    filters = []
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_complex_threads", "2"]
    for i, path in enumerate(files):
        filters.extend(scene_filters(i, path))
        command.extend([*LOCAL_MP4, "-threads", "1", "-i", str(path)])
    inputs = "".join(f"[v{i}][a{i}]" for i in range(len(files)))
    filters.append(f"{inputs}concat=n={len(files)}:v=1:a=1[v][a]")
    command.extend([
        "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
        "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264",
        "-threads:v", "6", "-preset", "fast", "-crf", "17", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
    ])

    duration = SECONDS * len(files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".montage-", dir=output.parent.resolve()) as temp:
        staged = Path(temp) / "film.mp4"
        subprocess.run([*command, str(staged)], check=True)
        video, audio = probe(staged)
        if not (
            video["codec_name"] == "h264" and video["avg_frame_rate"] == f"{FPS}/1"
            and (video["width"], video["height"]) == (WIDTH, HEIGHT)
            and int(video["nb_frames"]) == FPS * duration
            and audio["codec_name"] == "aac" and int(audio["sample_rate"]) == RATE
            and audio["channels"] == 2
            and all(abs(float(s["duration"]) - duration) < 0.025 for s in (video, audio))
        ):
            raise ValueError("Prüfung der fertigen Bild- oder Tonspur fehlgeschlagen.")
        staged.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ordner", type=Path)
    parser.add_argument("ausgabe", type=Path)
    parser.add_argument("--anzahl", type=int, help="Erwartete Anzahl der Szenen laut Drehbuch")
    args = parser.parse_args()
    try:
        montage(args.ordner, args.ausgabe, args.anzahl)
    except subprocess.CalledProcessError as exc:
        parser.exit(1, f"Montage abgebrochen. {exc.cmd[0]} meldet Fehlercode {exc.returncode}.\n")
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Montage abgebrochen. {exc}\n")
    print(args.ausgabe.resolve())
