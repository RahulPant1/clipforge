"""One queue for background work, and one view of everything ClipForge is doing.

Stories, explainers, Studio drafts, storyboard images and Character Studio steps used to run on five thread pools of
their own. They all waited for the same GPU lock, so in effect they ran one at a time anyway, but no one could see
in which order or what was next. Queue is a single worker thread they all submit to (FIFO, across kinds), and it
remembers what is waiting and running. Each kind keeps its own records (job.json etc.) and endpoints; Queue only
decides the order.

activity() merges the queue with the video-job Worker (its own thread, JobStore): what runs, what waits and at
which position, its progress, and where to open it. GET /api/activity serves it to the Activity panel.
"""
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

log = logging.getLogger(__name__)

KINDS = {"story": "Story", "story_edit": "Story edit", "explainer": "Whiteboard explainer",
         "explainer_edit": "Explainer edit", "studio": "Studio draft", "storyboard": "Storyboard images",
         "character": "Character", "video": "Video job"}


class Queue:
    """A single background worker shared by every kind of background job (FIFO)."""

    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clipforge-queue")
        self._lock = threading.Lock()
        self._entries: list[dict] = []  # waiting + running, in order

    def submit(self, fn, *args, kind: str = "task", ident: str = "", label: str = "") -> Future:
        entry = {"kind": kind, "id": ident, "label": label, "state": "queued", "queued_at": time.time()}
        with self._lock:
            self._entries.append(entry)

        def run():
            with self._lock:
                entry.update(state="running", started_at=time.time())
            try:
                return fn(*args)
            except Exception:  # each kind records its own failure; the queue must keep going
                log.exception("Background %s %s failed", kind, ident)
            finally:
                with self._lock:
                    if entry in self._entries:
                        self._entries.remove(entry)
        return self._pool.submit(run)

    def entries(self) -> list[dict]:
        """What runs and waits, in order; position 0 = running, 1 = next."""
        with self._lock:
            return [{**entry, "position": index} for index, entry in enumerate(self._entries)]

    def waiting(self, kind: str | None = None) -> int:
        return sum(1 for entry in self.entries() if kind is None or entry["kind"] == kind)


def video_items(jobs) -> list[dict]:
    """Video jobs (the Worker's own queue) that are waiting or running."""
    items = []
    for job in jobs:
        status = getattr(job.status, "value", job.status)
        if status not in ("queued", "running"):
            continue
        items.append({"kind": "video", "id": job.id, "label": job.title or job.source or job.id,
                      "state": "running" if status == "running" else "queued",
                      "progress": job.progress, "message": job.message or getattr(job.stage, "value", ""),
                      "open": {"screen": "job", "id": job.id}})
    return items


def activity(queue: Queue, jobs, details: dict) -> dict:
    """Everything in flight. details[kind](ident) → {progress, message, label?, open?} for a queued entry (may
    raise KeyError: the record is gone)."""
    items = video_items(jobs)
    for entry in queue.entries():
        item = {**entry, "kind_label": KINDS.get(entry["kind"], entry["kind"]), "progress": None, "message": ""}
        describe = details.get(entry["kind"])
        if describe:
            try:
                item.update({key: value for key, value in describe(entry["id"]).items() if value is not None})
            except (KeyError, OSError, ValueError):
                pass
        items.append(item)
    for item in items:
        item.setdefault("kind_label", KINDS.get(item["kind"], item["kind"]))
    running = [item for item in items if item["state"] == "running"]
    return {"items": items, "running": len(running), "waiting": len(items) - len(running)}
