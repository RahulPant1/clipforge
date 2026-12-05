"""Where a video job's time goes: phases (download, transcribe, select, judge, render, posts, ...) timed by the
worker task that ran them → timings.json in the job folder (one entry per task kind, the last run of each) and
Job.timings for the UI.

    with timing.recording() as clock:      # Worker._run, one per task
        with timing.phase("transcribe"):   # anywhere below it, same thread
            ...
        timing.note("gemma_load", 12.3)    # included in whichever phase was running (Ollama's load_duration)
    timing.save(job_dir, "run", clock)

A phase inside another phase counts only once: the outer one gets its own time minus the inner ones (so phases add
up to at most the total; the rest is "other": waiting for the GPU lock, saving, small steps). Without a recording
(CLI, tests, the API thread) phase() and note() do nothing.
"""
import json
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path

from ..files import atomic_output

FILE = "timings.json"


class Clock:
    def __init__(self):
        self.started = time.monotonic()
        self.phases: dict[str, float] = {}  # name → seconds (own time, inner phases excluded), in first-seen order
        self.notes: dict[str, float] = {}  # name → seconds, already inside the phases (e.g. model loading)
        self._inner: list[float] = []  # per open phase: seconds spent in phases inside it

    def add(self, name: str, seconds: float) -> None:
        self.phases[name] = self.phases.get(name, 0.0) + seconds

    def summary(self, ok: bool = True) -> dict:
        total = time.monotonic() - self.started
        phases = {name: round(s, 1) for name, s in self.phases.items()}
        return {"total_s": round(total, 1), "phases": phases,
                "other_s": round(max(0.0, total - sum(self.phases.values())), 1),
                "included": {name: round(s, 1) for name, s in self.notes.items()},
                "ok": ok, "at": datetime.now(UTC).isoformat(timespec="seconds")}


_clock: ContextVar[Clock | None] = ContextVar("timing_clock", default=None)


def current() -> Clock | None:
    return _clock.get()


@contextmanager
def recording():
    clock = Clock()
    token = _clock.set(clock)
    try:
        yield clock
    finally:
        _clock.reset(token)


@contextmanager
def phase(name: str):
    clock = _clock.get()
    if clock is None:
        yield
        return
    clock._inner.append(0.0)
    started = time.monotonic()
    try:
        yield
    finally:
        elapsed = time.monotonic() - started
        inner = clock._inner.pop()
        clock.add(name, max(0.0, elapsed - inner))
        if clock._inner:
            clock._inner[-1] += elapsed


def note(name: str, seconds: float) -> None:
    clock = _clock.get()
    if clock is not None and seconds > 0:
        clock.notes[name] = clock.notes.get(name, 0.0) + seconds


def load(job_dir: Path) -> dict:
    try:
        data = json.loads((job_dir / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(job_dir: Path, kind: str, clock: Clock, ok: bool = True) -> dict:
    """Merge this task's timings into timings.json (keyed by task kind: the last run of each). Returns them all."""
    data = load(job_dir)
    data[kind] = clock.summary(ok)
    with atomic_output(job_dir / FILE) as tmp:
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data
