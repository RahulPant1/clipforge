"""Whiteboard explainers as an app job: data/explainers/<id>/ job.json + explainer.mp4 (one at a time; the GPU is only
needed for the narration voice and the planning model, the drawing runs on the CPU).

draft_script(topic): the writer model drafts a 45-75 s narration (facts only — the guardrail line), returned for the
user to edit BEFORE anything renders. ExplainerJobs.submit(text, voice, landscape) → whiteboard.make in the background;
progress in job.json; a restart marks unfinished jobs failed (like StoryJobs).
"""
import json
import logging
import re
import time
from pathlib import Path
from threading import Lock
from uuid import uuid4

from .. import cancel
from ..config import settings
from ..files import atomic_output

log = logging.getLogger(__name__)

SCRIPT_SCHEMA = {"type": "object", "required": ["title", "lines"], "properties": {
    "title": {"type": "string", "maxLength": 80},
    "lines": {"type": "array", "minItems": 4, "maxItems": 10, "items": {"type": "string", "maxLength": 200}}}}
MAX_WORDS = 190  # ~75 s at Kokoro's pace


def draft_script(topic: str, llm) -> dict:
    """{title, text}: one short sentence per beat, first a question/hook, last a one-line takeaway."""
    raw = llm.chat_json(
        "Write the narration for a 45-75 second whiteboard explainer video about: " + topic.strip()[:300] + "\n"
        "6-9 lines, ONE short spoken sentence each (8-22 words), plain words a 12-year-old follows. Line 1 asks the "
        "question or states the hook; each next line explains ONE idea that can be drawn as 1-3 simple icons; the last "
        "line is a one-sentence takeaway. Only well-established facts: never invent numbers, names, dates or quotes; "
        "if unsure, stay general. No markdown, no emoji, no stage directions.",
        SCRIPT_SCHEMA, temperature=0.5, think=settings.content_think)
    lines = [re.sub(r"\s+", " ", str(line)).strip().strip("*#- ") for line in raw.get("lines", [])]
    lines = [line if line.endswith((".", "!", "?")) else line + "." for line in lines if len(line.split()) >= 3]
    words, kept = 0, []
    for line in lines:
        words += len(line.split())
        if words > MAX_WORDS:
            break
        kept.append(line)
    if len(kept) < 3:
        raise RuntimeError("The writer model returned no usable script; try another topic wording")
    return {"title": str(raw.get("title") or topic).strip()[:80], "text": "\n".join(kept)}


def _write(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path) as staged:
        staged.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")


class ExplainerJobs:
    def __init__(self, make_fn=None, edit_fn=None, queue=None):
        from ..activity import Queue

        self._queue = queue or Queue()  # create_app passes the one shared queue (activity.py)
        self._lock = Lock()
        self._make = make_fn
        self._edit = edit_fn
        self._recover()

    @staticmethod
    def root() -> Path:
        return settings.data_dir / "explainers"

    def folder(self, ident: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{10}", ident):
            raise KeyError(ident)
        return self.root() / ident

    def poster(self, ident: str) -> Path:
        """A still of the finished explainer (1 s in: the first heading is written by then), made once on first ask
        and kept as poster.jpg beside the video. KeyError when there is no video yet."""
        import subprocess

        folder = self.folder(ident)
        path, video = folder / "poster.jpg", folder / "explainer.mp4"
        if path.is_file() and (not video.is_file() or path.stat().st_mtime >= video.stat().st_mtime):
            return path  # an edited explainer (newer video) gets a new still
        if not video.is_file():
            raise KeyError(ident)
        with atomic_output(path) as staged:
            done = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(video), "-frames:v",
                                   "1", "-vf", "scale=640:-2", "-f", "image2", str(staged)], capture_output=True)
            if done.returncode != 0 or not staged.is_file():
                raise KeyError(ident)
        return path

    def get(self, ident: str) -> dict:
        path = self.folder(ident) / "job.json"
        if not path.is_file():
            raise KeyError(ident)
        return json.loads(path.read_text(encoding="utf-8"))

    def list(self) -> list[dict]:
        records = []
        for path in self.root().glob("*/job.json") if self.root().is_dir() else []:
            try:
                records.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(records, key=lambda record: record.get("created", 0), reverse=True)

    def _recover(self) -> None:
        for record in self.list():
            if record.get("status") in ("queued", "running"):
                record.update(status="failed", error="ClipForge restarted while this explainer was being made.")
                _write(self.folder(record["id"]) / "job.json", record)
            elif record.get("status") == "editing":  # the previous video is untouched
                record.update(status="done", edit_error="ClipForge restarted during this edit; nothing changed.")
                _write(self.folder(record["id"]) / "job.json", record)

    def submit(self, text: str, voice: str, landscape: bool, title: str, run) -> dict:
        with self._lock:
            if sum(record.get("status") in ("queued", "running") for record in self.list()) >= 4:
                raise RuntimeError("Four explainers are already waiting; try again when one finishes.")
            ident = uuid4().hex[:10]
            record = {"id": ident, "status": "queued", "title": title or text.split("\n")[0][:60], "text": text,
                      "voice": voice, "landscape": landscape, "stage": "queued", "progress": 0.0,
                      "created": time.time(), "error": None, "result": None}
            _write(self.folder(ident) / "job.json", record)
        self._queue.submit(self._process, ident, run, kind="explainer", ident=ident, label=record["title"],
                           on_cancel=lambda: self._stopped(ident, edit=False))
        return record

    def _stopped(self, ident: str, edit: bool) -> None:
        """Stopped before it started: a new explainer → failed (stopped), an edit → the video as it was."""
        record = self.get(ident)
        if edit:
            record.update(status="done", stage="done", progress=1.0, edit_error=cancel.MESSAGE, stopped=True)
        else:
            record.update(status="failed", error=cancel.MESSAGE, stopped=True, finished=time.time())
        _write(self.folder(ident) / "job.json", record)

    def _process(self, ident: str, run) -> None:
        record = self.get(ident)
        path = self.folder(ident) / "job.json"

        def progress(stage, fraction):
            cancel.checkpoint()
            record.update(status="running", stage=stage, progress=round(fraction, 3))
            _write(path, record)

        try:
            make = self._make or _default_make
            result = run(lambda: make(record["text"], record["voice"], self.folder(ident) / "explainer.mp4",
                                      record["landscape"], progress))
            record.update(status="done", stage="done", progress=1.0, result=result)
        except cancel.Cancelled:
            log.info("Explainer %s stopped", ident)
            record.update(status="failed", error=cancel.MESSAGE, stopped=True)
        except Exception as error:  # HTTPException from gpu_work carries .detail
            log.exception("Explainer %s failed", ident)
            record.update(status="failed", error=str(getattr(error, "detail", None) or error)[:400])
        record["finished"] = time.time()
        _write(path, record)


    def edit(self, ident: str, change: dict, run) -> dict:
        """Change one section of a finished explainer in the background (status "editing"); a failure keeps the
        video as it was and sets edit_error."""
        with self._lock:
            record = self.get(ident)
            if record.get("status") != "done":
                raise RuntimeError("Only a finished explainer can be edited; wait until it is done.")
            if not (self.folder(ident) / "plan.json").is_file():
                raise ValueError("This explainer was made before editing existed. Make it again to edit it.")
            record.update(status="editing", stage="editing", progress=0.0, edit_error=None, stopped=False)
            _write(self.folder(ident) / "job.json", record)
        self._queue.submit(self._process_edit, ident, change, run, kind="explainer_edit", ident=ident,
                           label=record.get("title", ""), on_cancel=lambda: self._stopped(ident, edit=True))
        return record

    def _process_edit(self, ident: str, change: dict, run) -> None:
        record = self.get(ident)
        path = self.folder(ident) / "job.json"

        def progress(stage, fraction):
            cancel.checkpoint()
            record.update(stage=stage, progress=round(fraction, 3))
            _write(path, record)

        try:
            result = run(lambda: (self._edit or apply_edit)(self.folder(ident), change, progress))
            record.update(result={**(record.get("result") or {}), **result}, edits=record.get("edits", 0) + 1)
        except cancel.Cancelled:  # an edit lands only at its end: the video is as it was
            log.info("Explainer edit %s stopped", ident)
            record.update(edit_error=cancel.MESSAGE, stopped=True)
        except Exception as error:
            log.exception("Explainer edit %s failed", ident)
            record["edit_error"] = str(getattr(error, "detail", None) or error)[:400]
        record.update(status="done", stage="done", progress=1.0)
        _write(path, record)


def _result(plan: dict, output: Path) -> dict:
    return {"seconds": round(plan["duration"], 2), "beats": plan["beats"], "lines": plan["lines"],
            "spans": [[round(a, 2), round(b, 2)] for a, b in plan["spans"]], "file": output.name,
            "chapters": chapters(plan["beats"], plan["spans"])}


def _default_make(text: str, voice: str, output: Path, landscape: bool, progress) -> dict:
    """Make the explainer and keep what later edits need: plan.json (beats, lines, spans, voice, preview id),
    voice.wav (the narration) and segments/ (one drawn video per section)."""
    import shutil

    from ..pipeline.llm import OllamaClient
    from . import whiteboard

    llm = OllamaClient(model=settings.story_model or None)
    folder = output.parent
    result = whiteboard.make(text, voice, output, llm, landscape=landscape, progress=progress,
                             cache=folder / "segments")
    shutil.copyfile(result["wav"], folder / "voice.wav")
    plan = {"text": text, "voice": voice, "landscape": landscape, "preview_id": result["preview_id"],
            "beats": result["beats"], "lines": result["lines"], "spans": result["spans"],
            "duration": result["seconds"]}
    _write(folder / "plan.json", plan)
    return _result(plan, output)


VISUAL = ("heading", "keyword", "icons", "code", "diagram", "continues")


def apply_edit(folder: Path, change: dict, progress=None, *, narrate=None, renderer=None) -> dict:
    """One section: {section, line?, heading?, keyword?, icons?, code?, diagram? (None = remove)}. A new line is
    re-recorded (other takes reused) and must stay one sentence; visuals are validated like the planner's. Only
    sections whose drawing changed are drawn again (whiteboard segments); plan.json / voice.wav change last."""
    import shutil

    from . import explainer, whiteboard

    report = progress or (lambda stage, fraction: None)
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    beats, lines = [dict(beat) for beat in plan["beats"]], list(plan["lines"])
    index = change.get("section")
    if not isinstance(index, int) or not 0 <= index < len(beats):
        raise ValueError("Choose a section of this explainer")
    voice = folder / "voice.wav"
    new_voice = None
    line = re.sub(r"\s+", " ", str(change.get("line") or "")).strip()
    if line and line != lines[index]:
        report("narrating", 0.05)
        lines[index] = line if line.endswith((".", "!", "?")) else line + "."
        take = (narrate or explainer.narrate)("\n".join(lines), plan["voice"], previous=plan.get("preview_id"))
        if len(take["lines"]) != len(beats):
            raise ValueError("Keep the line to one sentence, so the sections stay as they are")
        new_voice = folder / "voice.new.wav"
        shutil.copyfile(take["wav"], new_voice)
        plan.update(preview_id=take["preview_id"], lines=take["lines"], spans=take["spans"],
                    duration=take["duration"], text="\n".join(take["lines"]))
    visual = {key: change[key] for key in VISUAL if key in change}
    if visual:
        merged = {**beats[index], **visual}
        if merged.get("diagram") is None:
            merged.pop("diagram", None)
        cleaned = explainer.clean_beat(merged, " ".join(plan["lines"]))
        if cleaned is None:
            raise ValueError("A section needs a heading")
        if visual.get("diagram") and "diagram" not in cleaned:
            raise ValueError("That diagram cannot be drawn: check its items (and no numbers the narration "
                             "never says)")
        beats[index] = cleaned
    if not visual and new_voice is None:
        raise ValueError("Nothing to change in this section")
    plan["beats"] = beats
    output = folder / "explainer.mp4"
    try:
        drawn = explainer.finish(beats, plan["spans"], new_voice or voice, output, landscape=plan["landscape"],
                                 renderer=renderer or whiteboard.render, progress=report, cache=folder / "segments")
        if new_voice is not None:
            new_voice.replace(voice)
    finally:
        if new_voice is not None:
            new_voice.unlink(missing_ok=True)
    _write(folder / "plan.json", plan)
    return {**_result(plan, output), "drawn": drawn.get("drawn", [])}


def chapters(beats: list[dict], spans: list[list[float]]) -> str:
    """YouTube chapter lines from the board headings (a beat that continues a board is an item label, not a
    chapter): first 0:00, each ≥ 10 s after the previous (else merged)."""
    rows, last = [], -10.0
    for beat, (start, _) in zip(beats, spans, strict=True):
        if beat.get("continues"):
            continue
        start = 0.0 if not rows else start
        if start - last >= 10 or not rows:
            rows.append(f"{int(start // 60)}:{int(start % 60):02d} {beat['heading']}")
            last = start
    return "\n".join(rows) if len(rows) >= 3 else ""
