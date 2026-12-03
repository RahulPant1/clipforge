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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from uuid import uuid4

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
    def __init__(self, make_fn=None):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="explainer")
        self._lock = Lock()
        self._make = make_fn
        self._recover()

    @staticmethod
    def root() -> Path:
        return settings.data_dir / "explainers"

    def folder(self, ident: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{10}", ident):
            raise KeyError(ident)
        return self.root() / ident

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

    def submit(self, text: str, voice: str, landscape: bool, title: str, run) -> dict:
        with self._lock:
            if sum(record.get("status") in ("queued", "running") for record in self.list()) >= 4:
                raise RuntimeError("Four explainers are already waiting; try again when one finishes.")
            ident = uuid4().hex[:10]
            record = {"id": ident, "status": "queued", "title": title or text.split("\n")[0][:60], "text": text,
                      "voice": voice, "landscape": landscape, "stage": "queued", "progress": 0.0,
                      "created": time.time(), "error": None, "result": None}
            _write(self.folder(ident) / "job.json", record)
        self._pool.submit(self._process, ident, run)
        return record

    def _process(self, ident: str, run) -> None:
        record = self.get(ident)
        path = self.folder(ident) / "job.json"

        def progress(stage, fraction):
            record.update(status="running", stage=stage, progress=round(fraction, 3))
            _write(path, record)

        try:
            make = self._make or _default_make
            result = run(lambda: make(record["text"], record["voice"], self.folder(ident) / "explainer.mp4",
                                      record["landscape"], progress))
            record.update(status="done", stage="done", progress=1.0, result=result)
        except Exception as error:  # HTTPException from gpu_work carries .detail
            log.exception("Explainer %s failed", ident)
            record.update(status="failed", error=str(getattr(error, "detail", None) or error)[:400])
        record["finished"] = time.time()
        _write(path, record)


def _default_make(text: str, voice: str, output: Path, landscape: bool, progress) -> dict:
    from . import whiteboard
    from .llm import OllamaClient

    llm = OllamaClient(model=settings.story_model or None)
    result = whiteboard.make(text, voice, output, llm, landscape=landscape, progress=progress)
    return {"seconds": result["seconds"], "beats": result["beats"], "lines": result["lines"],
            "spans": result["spans"], "file": output.name, "chapters": chapters(result["beats"], result["spans"])}


def chapters(beats: list[dict], spans: list[list[float]]) -> str:
    """YouTube chapter lines from the beat headings: first 0:00, each ≥ 10 s after the previous (else merged)."""
    rows, last = [], -10.0
    for beat, (start, _) in zip(beats, spans, strict=True):
        start = 0.0 if not rows else start
        if start - last >= 10 or not rows:
            rows.append(f"{int(start // 60)}:{int(start % 60):02d} {beat['heading']}")
            last = start
    return "\n".join(rows) if len(rows) >= 3 else ""
