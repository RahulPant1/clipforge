"""Character Studio extras + background tasks (roadmap "Characters from photos" item 12).

A character's studio sheet = data/characters/<cast id>.json: test_clip (a generated MP4 in the B-roll library), its line
and the close-up still it started from. Every GPU step runs as a Task — one at a time, records in
data/characters/tasks/<id>.json, a restart marks unfinished tasks failed (like StoryJobs) — so the UI can poll.

Expressions: expressions.py (LivePortrait warps the portrait's own pixels). Tried before and dropped: SDXL Lightning
img2img of the portrait (near-identical faces), a masked face repaint with SDXL / FLUX schnell (only "happy"; the model
redraws the face). A turnaround was dropped too: the sheet at img2img 0.6 / 0.75 never turned (lost the goggles).
test_clip()    a close-up of the character on a plain studio set (composite.shot_images) + one line in their voice →
               talking.speak_many (Wan S2V) → a 3-5 s talking clip to judge the character before using it in a story
"""
import json
import logging
import re
import subprocess
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from .. import cancel
from ..config import settings
from ..files import atomic_output
from ..models import Shot
from . import broll, cast, composite, visuals

log = logging.getLogger(__name__)

TEST_LINE = "Hi! I'm {name}. It's so nice to finally meet you!"
TEST_SET = "a simple bright photo studio with a soft pastel backdrop"
STUDIO_TASKS = ("describe", "variants", "choose", "from_description", "test_clip", "expressions")


def _root() -> Path:
    return settings.data_dir / "characters"


def _sheet_path(ident: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]{0,39}", ident):
        raise KeyError(ident)
    return _root() / f"{ident}.json"


def sheet(ident: str) -> dict:
    path = _sheet_path(ident)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"id": ident}


def _save_sheet(record: dict) -> dict:
    path = _sheet_path(record["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path) as staged:
        staged.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    return record


def forget(ident: str) -> None:
    """A removed character's studio stills, expressions and sheet go too."""
    from . import expressions

    record = sheet(ident)
    expressions.forget(ident)
    if record.get("test_still"):
        visuals.discard(record["test_still"])
    test_file(ident).unlink(missing_ok=True)
    _sheet_path(ident).unlink(missing_ok=True)


def _design(ident: str):
    member = cast.get(ident)
    if not member.design or len(member.images) < 2:
        raise ValueError(f"{member.name} has no design yet: build the character first")
    return member


def speak_line(voice: str, text: str, out: Path) -> None:
    """One line in a cast voice (Kokoro preset, Chatterbox preset or a saved Voice Library voice) → out (wav)."""
    from ..voice import chatterbox, kokoro, tts

    work = out.parent
    if kokoro.is_preset(voice):
        kokoro.speak(voice, [text], work, [out.name])
    elif chatterbox.is_preset(voice):
        chatterbox.speak(voice, [text], work, [out.name])
    else:
        tts.speak(voice, [text], out_dir=work, names=[out.name])


def _seconds(wav: Path) -> float:
    found = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                           capture_output=True, text=True, timeout=30)
    return float(found.stdout.strip() or 0)


def test_clip(ident: str, line: str = "") -> dict:
    """A short talking clip of the character: a close-up on a plain set, one line in their voice, Wan S2V."""
    from . import talking

    member = _design(ident)
    problem = talking.setup()
    if problem:
        raise ValueError(f"Talking clips need Wan S2V: {problem}")
    text = (line.strip() or TEST_LINE.format(name=member.name))[:160]
    shot = Shot(kind="close_up", cast=[ident], speaker=ident, look="camera", location=TEST_SET,
                action="talking to the camera", render="lip_sync")
    still = composite.shot_images([shot], [TEST_SET], seed=member.seed or 0)[0]["id"]
    record = sheet(ident)
    with TemporaryDirectory() as folder:
        wav = Path(folder) / "line.wav"
        speak_line(member.voice, text, wav)
        seconds = min(5.0, max(1.5, _seconds(wav)))
        result = talking.speak_many([(still, f"{member.name} talking to the camera, friendly", wav, seconds)],
                                    seed=member.seed or 0)[0]
        if "error" in result:
            raise RuntimeError(f"Talking clip failed: {result['error']}")
        with_voice(broll.library_root() / result["name"], wav, ident)
    if record.get("test_still"):
        visuals.discard(record["test_still"])
    record.update(test_clip=result["name"], test_asset=result["asset"], test_line=text, test_still=still)
    return _save_sheet(record)


def test_file(ident: str) -> Path:
    return _sheet_path(ident).with_name(f"{ident}.test-clip.mp4")


def with_voice(clip: Path, wav: Path, ident: str) -> Path:
    """The S2V clip (video only) with the spoken line muxed in → data/characters/<id>.test-clip.mp4 — the clip
    is judged by eye AND ear (a silent clip was what the first app run produced)."""
    target = test_file(ident)
    target.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(target) as staged:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(clip), "-i", str(wav), "-map", "0:v:0",
                        "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags",
                        "+faststart", "-f", "mp4", str(staged)], check=True, capture_output=True, timeout=120)
    return target


# --------------------------------------------------------------------------- background tasks


class Tasks:
    """Character Studio GPU work, one at a time. run(fn) wraps the GPU lock (main.gpu_work)."""

    def __init__(self, queue=None):
        from ..activity import Queue

        self._queue = queue or Queue()  # create_app passes the one shared queue (activity.py)
        self._lock = Lock()
        self._recover()

    @staticmethod
    def folder() -> Path:
        return _root() / "tasks"

    def _path(self, ident: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{10}", ident):
            raise KeyError(ident)
        return self.folder() / f"{ident}.json"

    def _save(self, record: dict) -> None:
        path = self._path(record["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(path) as staged:
            staged.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")

    def get(self, ident: str) -> dict:
        path = self._path(ident)
        if not path.is_file():
            raise KeyError(ident)
        return json.loads(path.read_text(encoding="utf-8"))

    def list(self, target: str | None = None) -> list[dict]:
        found = []
        for path in self.folder().glob("*.json") if self.folder().is_dir() else []:
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if target is None or record.get("target") == target:
                found.append(record)
        return sorted(found, key=lambda record: record.get("created", 0), reverse=True)

    def _recover(self) -> None:
        for record in self.list():
            if record.get("status") in ("queued", "running"):
                record.update(status="failed", error="ClipForge restarted during this step; start it again.")
                self._save(record)

    def submit(self, kind: str, target: str, fn, run) -> dict:
        """fn() does the work and returns a JSON-able result; run(fn) holds the GPU."""
        if kind not in STUDIO_TASKS:
            raise ValueError(kind)
        with self._lock:
            busy = [record for record in self.list() if record.get("status") in ("queued", "running")]
            if any(record.get("target") == target for record in busy):
                raise RuntimeError("This character is already being worked on; wait for that step to finish.")
            if len(busy) >= 4:
                raise RuntimeError("Four character steps are already waiting; try again when one finishes.")
            record = {"id": uuid.uuid4().hex[:10], "kind": kind, "target": target, "status": "queued",
                      "created": time.time(), "error": None, "result": None}
            self._save(record)
        self._queue.submit(self._process, record, fn, run, kind="character", ident=record["id"],
                           label=f"{kind.replace('_', ' ')}: {target}", on_cancel=lambda: self._stopped(record))
        return record

    def _stopped(self, record: dict) -> None:
        record.update(status="failed", error=cancel.MESSAGE, stopped=True, finished=time.time())
        self._save(record)

    def _process(self, record: dict, fn, run) -> None:
        record.update(status="running", started=time.time())
        self._save(record)
        try:
            result = run(fn)
            record.update(status="done", result=result)
        except cancel.Cancelled:
            log.info("Character task %s (%s) stopped", record["id"], record["kind"])
            record.update(status="failed", error=cancel.MESSAGE, stopped=True)
        except Exception as error:  # HTTPException from gpu_work carries .detail
            log.exception("Character task %s (%s) failed", record["id"], record["kind"])
            record.update(status="failed", error=str(getattr(error, "detail", None) or error)[:400])
        record["finished"] = time.time()
        self._save(record)
