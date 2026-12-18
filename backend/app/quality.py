"""On-demand checks for a finished local export. Never accept a client-supplied filesystem path."""
import json
import math
import re
import subprocess
import threading
from pathlib import Path

from fastapi import HTTPException

_SCAN = threading.Lock()


def caption_check(path: Path, duration: float) -> tuple[str, str]:
    """Flag probable overflow from layout metadata or the portable subtitle track."""
    ass = path.with_suffix(".ass")
    srt = path.with_suffix(".srt")
    if path.name == "short.mp4":
        ass, srt = (path.with_name(f"captions.{ext}") for ext in ("ass", "srt"))
    track = ass if ass.is_file() else srt
    if not track.is_file() or track.is_symlink():
        return "unknown", "No caption sidecar available to check."
    if track.stat().st_size > 4_000_000:
        return "unknown", "Caption file exceeds the scan limit."
    text = track.read_text(encoding="utf-8-sig", errors="replace")
    cues = []
    missing_font = False
    if track == ass:
        from .pipeline.fonts import pil_font

        width = re.search(r"PlayResX:\s*(\d+)", text)
        canvas = int(width[1]) if width else 1080
        styles = {}
        for row in text.splitlines():
            if row.startswith("Style:"):
                fields = row[6:].strip().split(",")
                if len(fields) >= 3:
                    styles[fields[0]] = pil_font(fields[1], min(500, max(1, int(float(fields[2])))))
            elif row.startswith("Dialogue:"):
                fields = row.split(",", 9)
                if len(fields) < 10:
                    continue
                lines = re.sub(r"\{[^}]*\}", "", fields[-1]).split(r"\N")
                font = styles.get(fields[3])
                if font is None:
                    missing_font = True
                if font and any(font.getlength(line) > canvas * 0.94 for line in lines):
                    return "warn", f"Caption near {fields[1]} may exceed the frame width."
                cues.append((fields[2], lines))
    else:
        for block in re.split(r"\n\s*\n", text.strip()):
            rows = block.splitlines()
            for i, row in enumerate(rows):
                if "-->" in row:
                    cues.append((row.split("-->")[1].strip(), rows[i + 1:]))
                    break
    if not cues:
        return "unknown", "No readable caption cues."
    for end, lines in cues:
        if len(lines) > 3 or (track == srt and any(len(line) > 42 for line in lines)):
            return "warn", f"Possible caption overflow near {end}. Review line wrapping."
        h, m, s = end.replace(",", ".").split(":")
        if int(h) * 3600 + int(m) * 60 + float(s) > duration + 0.5:
            return "warn", "A caption continues beyond the end of the export."
    if missing_font:
        return "unknown", "Timing checked. A caption font was unavailable for measuring line width."
    return "pass", f"{len(cues)} cues checked for length and timing ({track.suffix[1:].upper()} estimate)."


def _inspect(path: Path) -> list[dict]:
    checks = []

    def add(label, state, detail):
        checks.append({"label": label, "state": state, "detail": detail})

    inputs = ["-protocol_whitelist", "file", "-format_whitelist", "mov,wav", "-i", str(path)]
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", *inputs],
                           capture_output=True, text=True, timeout=12)
    if probe.returncode:
        add("File", "fail", "Unreadable or damaged media container.")
        return checks
    meta = json.loads(probe.stdout)
    streams = {s["codec_type"]: s for s in meta.get("streams", [])}
    duration = float(meta.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        add("File", "fail", "Missing or invalid duration.")
        return checks
    video = path.suffix == ".mp4"
    if video and "video" not in streams:
        add("Video", "fail", "Missing video stream.")
    if "audio" not in streams:
        add("Audio", "fail", "Missing audio stream.")
    if checks:
        return checks
    args = ["-map", "0:a:0", "-af", "volumedetect"]
    if video:
        args += ["-map", "0:v:0", "-vf", "scale=320:-2,blackdetect=d=1.5,freezedetect=d=4"]
    scan = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror", "-threads", "2",
                           *inputs, *args, "-f", "null", "-"], capture_output=True, text=True, timeout=120)
    if scan.returncode:
        add("Decode", "fail", "Could not decode the full export. Check the source and render again.")
        return checks
    add("Decode", "pass", f"Decoded {duration:.1f} seconds.")
    peak = re.search(r"max_volume: ([-.\d]+) dB", scan.stderr)
    if peak:
        db = float(peak[1])
        issue = "Very quiet or silent" if db < -40 else "Possible clipping" if db >= -0.1 else ""
        add("Audio", "warn" if issue else "pass", f"{issue or 'Peak level'} ({db:g} dBFS).")
    else:
        add("Audio", "unknown", "Peak measurement unavailable.")
    if video:
        defects = re.findall(r"(black_start|freeze_start)[:= ]+([.\d]+)", scan.stderr)
        if defects:
            kind, start = defects[0]
            add("Picture", "warn", f"Review {'black' if kind == 'black_start' else 'still'} frames at {start}s.")
        else:
            add("Picture", "pass", "No extended black or frozen sections detected.")
        try:
            add("Captions", *caption_check(path, duration))
        except (ValueError, OSError, OverflowError):
            add("Captions", "unknown", "Could not read the caption layout.")
    return checks


def check_export(filename: str | Path) -> dict:
    path = Path(filename)
    if path.suffix not in (".mp4", ".wav") or path.is_symlink() or not path.is_file():
        raise HTTPException(400, "Choose a rendered MP4 or WAV.")
    if not _SCAN.acquire(blocking=False):
        raise HTTPException(409, "Another quality check is running. Try again shortly.")
    try:
        return {"checks": _inspect(path)}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise HTTPException(503, "Scan unavailable. Check FFmpeg and ffprobe or retry a shorter export.") from None
    finally:
        _SCAN.release()
