"""Report a problem: one zip per job / story / explainer / recording / character with what is needed to see what
went wrong, and nothing heavy or private: the record's own JSON files (settings it ran with, progress, errors,
timings, checks), the log lines that name it (with their tracebacks) and the latest log, and the machine (GPU, RAM,
swap, disk, ffmpeg, the app's commit, every setting with secrets blanked). NO media: no video, audio, photos, stills
or transcripts (transcript files are left out; the record JSON can still hold text you typed or titles).

The log: create_app() calls install_log() → data/logs/clipforge.log (rotating, LOG_BYTES × LOG_KEEP), so the lines
of a story that failed before a restart are still there."""
import io
import json
import logging
import platform
import re
import shutil
import subprocess
import time
import zipfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import settings

LOG_BYTES = 2 * 2**20
LOG_KEEP = 3
MAX_FILE = 2 * 2**20  # a record file larger than this is listed, not packed
RECENT_LINES = 300
SKIP = {"transcript.json", "transcript.native.json", "waveform.json", "signals.json"}  # speech text / bulky numbers
SECRET = re.compile(r"(^|_)(token|secret|password|api_key|cookies)$")
FOLDERS = {"job": "jobs", "story": "stories", "explainer": "explainers", "revoice": "revoice"}
KINDS = ("job", "story", "explainer", "revoice", "character", "person", "system")
_STAMP = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")


def log_path() -> Path:
    return settings.data_dir / "logs" / "clipforge.log"


def install_log() -> None:
    """The app's log also goes to data/logs/clipforge.log (once per process, re-pointed when data_dir changes)."""
    path = log_path()
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "clipforge", False):
            if Path(handler.baseFilename) == path.resolve():
                return
            root.removeHandler(handler)
            handler.close()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=LOG_BYTES, backupCount=LOG_KEEP, encoding="utf-8")
    except OSError:
        return  # no log file: the app still runs
    handler.clipforge = True
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.setLevel(logging.INFO)
    root.addHandler(handler)
    if root.level > logging.INFO:
        root.setLevel(logging.INFO)


def _log_lines() -> list[str]:
    path = log_path()
    lines: list[str] = []
    for name in [f"{path.name}.{k}" for k in range(LOG_KEEP, 0, -1)] + [path.name]:  # oldest first
        try:
            lines += (path.parent / name).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
    return lines


def mentions(lines: list[str], ident: str) -> list[str]:
    """Log entries naming `ident`, each with its continuation lines (a traceback has no timestamp)."""
    out, keep = [], False
    for line in lines:
        if _STAMP.match(line):
            keep = ident in line
        if keep:
            out.append(line)
    return out


def _run(command: list[str]) -> str | None:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() or None


def _meminfo() -> dict:
    found = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                found[key] = round(int(value.split()[0]) / 2**20, 2)  # GiB
    except (OSError, ValueError):
        pass
    return found


def _settings() -> dict:
    out = {}
    for name, value in settings.model_dump().items():
        if SECRET.search(name):
            out[name] = "(set)" if value else None
        else:
            out[name] = str(value) if isinstance(value, Path) else value
    return out


def _features() -> dict:
    """What can run on this machine (each check is cheap; a failing check is reported, never raised)."""
    from .pipeline import expressions, talking
    from .voice import chatterbox, convert, speakers

    checks = {"chatterbox": chatterbox.available, "voice_conversion": lambda: convert.available() or True,
              "speaker_voices": speakers.available, "expressions": lambda: expressions.available() or True,
              "s2v": lambda: talking.setup() or True}  # True = can run, text = what is missing
    out = {}
    for name, check in checks.items():
        try:
            out[name] = check()
        except Exception as error:
            out[name] = f"check failed: {error}"[:200]
    return out


def machine() -> dict:
    disk = shutil.disk_usage(settings.data_dir) if settings.data_dir.exists() else None
    commit = _run(["git", "-C", str(Path(__file__).resolve().parents[2]), "rev-parse", "--short", "HEAD"])
    return {
        "made": time.strftime("%Y-%m-%d %H:%M:%S"), "clipforge_commit": commit, "python": platform.python_version(),
        "platform": platform.platform(),
        "ffmpeg": (_run(["ffmpeg", "-hide_banner", "-version"]) or "").split("\n")[0] or None,
        "gpu": _run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.used",
                     "--format=csv,noheader"]),
        "memory_gib": _meminfo(), "disk_free_gib": round(disk.free / 2**30, 1) if disk else None,
        "features": _features(), "settings": _settings(),
    }


def _records(kind: str, ident: str) -> list[tuple[str, Path | bytes]]:
    """(name in the zip, file or bytes) of the record's own JSON; KeyError when there is no such record."""
    data = settings.data_dir
    if kind in ("job", "story", "explainer", "revoice"):
        folder = data / FOLDERS[kind] / ident
        if not folder.is_dir():
            raise KeyError(ident)
        return [(path.name, path) for path in sorted(folder.glob("*.json")) if path.name not in SKIP]
    if kind == "person":
        person = data / "people" / ident / "person.json"
        if not person.is_file():
            raise KeyError(ident)
        return [("person.json", person)] + _tasks(ident)
    if kind == "character":
        from .pipeline import cast

        try:
            member = cast.get(ident).model_dump(mode="json")
        except KeyError:
            if (data / "people" / ident / "person.json").is_file():  # a Character Studio task on a person
                return _records("person", ident)
            raise KeyError(ident) from None
        found: list[tuple[str, Path | bytes]] = [("cast_member.json", json.dumps(member, indent=1).encode())]
        studio = data / "characters" / f"{ident}.json"
        if studio.is_file():
            found.append(("character.json", studio))
        return found + _tasks(ident)
    return []


def _tasks(target: str) -> list[tuple[str, Path | bytes]]:
    """Character Studio tasks (describe, takes, expressions, test clip…) run for this person or character."""
    found = []
    for path in sorted((settings.data_dir / "characters" / "tasks").glob("*.json")):
        try:
            if json.loads(path.read_text(encoding="utf-8")).get("target") == target:
                found.append((f"tasks/{path.name}", path))
        except (OSError, ValueError):
            continue
    return found


def bundle(kind: str, ident: str) -> bytes:
    """The zip for one record (kind "system": the machine and the latest log only). KeyError: no such record."""
    if kind not in KINDS:
        raise KeyError(kind)
    files = [] if kind == "system" else _records(kind, ident)
    lines = _log_lines()
    buffer = io.BytesIO()
    skipped = []
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, item in files:
            try:
                if isinstance(item, Path) and item.stat().st_size > MAX_FILE:
                    skipped.append(name)
                    continue
                archive.writestr(f"record/{name}", item if isinstance(item, bytes) else item.read_bytes())
            except OSError:
                skipped.append(name)
        if kind != "system":
            archive.writestr("log/this.log", "\n".join(mentions(lines, ident)) + "\n")
        archive.writestr("log/recent.log", "\n".join(lines[-RECENT_LINES:]) + "\n")
        archive.writestr("machine.json", json.dumps(machine(), indent=2, default=str))
        archive.writestr("README.txt", (
            f"ClipForge problem report: {kind} {ident}\n"
            "record/  the record's own JSON (settings, progress, errors, timings, checks)\n"
            "log/     log lines naming it (this.log) and the latest log (recent.log)\n"
            "machine.json  GPU, memory, disk, versions, settings (secrets blanked)\n"
            "No video, audio, photos, stills or transcripts are included.\n"
            + (f"Left out (too large or unreadable): {', '.join(skipped)}\n" if skipped else "")))
    return buffer.getvalue()
