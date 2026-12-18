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

from . import cancel

log = logging.getLogger(__name__)

KINDS = {"story": "Story", "story_edit": "Story edit", "explainer": "Whiteboard explainer",
         "explainer_edit": "Explainer edit", "studio": "Studio draft", "storyboard": "Storyboard images",
         "character": "Character", "video": "Video job", "teen-taal": "Podcast Stories"}


class Queue:
    """A single background worker shared by every kind of background job (FIFO)."""

    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clipforge-queue")
        self._lock = threading.Lock()
        self._entries: list[dict] = []  # waiting + running, in order
        self._on_cancel: dict[int, object] = {}

    def submit(self, fn, *args, kind: str = "task", ident: str = "", label: str = "", on_cancel=None) -> Future:
        """on_cancel(): records the item as stopped when it is stopped before it starts (cancel()); an entry
        without one cannot be stopped. A running entry runs under cancel.scope(kind:ident)."""
        entry = {"kind": kind, "id": ident, "label": label, "state": "queued", "queued_at": time.time(),
                 "stoppable": on_cancel is not None}
        task = cancel.key(kind, ident)
        with self._lock:
            self._entries.append(entry)
            self._on_cancel[id(entry)] = on_cancel

        def run():
            with self._lock:
                if entry.get("skip"):
                    self._on_cancel.pop(id(entry), None)
                    return None
                entry.update(state="running", started_at=time.time())
            try:
                with cancel.scope(task):
                    return fn(*args)
            except Exception:  # each kind records its own failure; the queue must keep going
                log.exception("Background %s %s failed", kind, ident)
            except cancel.Cancelled:  # a kind that let it through: nothing more to record
                log.info("Background %s %s stopped", kind, ident)
            finally:
                with self._lock:
                    if entry in self._entries:
                        self._entries.remove(entry)
                    self._on_cancel.pop(id(entry), None)
                    cancel.clear(task)  # a stop that arrived as it finished must not hit the next run
        return self._pool.submit(run)

    def cancel(self, kind: str, ident: str) -> str:
        """Stop a queued or running entry: "removed" (it had not started; on_cancel recorded it), "stopping" (it
        stops at its next checkpoint). KeyError: nothing like that waits or runs; ValueError: it cannot be stopped."""
        with self._lock:
            entry = next((e for e in self._entries if e["kind"] == kind and e["id"] == ident), None)
            if entry is None:
                raise KeyError(ident)
            if not entry.get("stoppable"):
                raise ValueError("This kind of work cannot be stopped; it finishes on its own.")
            if entry["state"] == "queued":
                entry["skip"] = True
                self._entries.remove(entry)
                on_cancel = self._on_cancel.pop(id(entry), None)
            else:
                entry["state"] = "stopping"
                cancel.request(cancel.key(kind, ident))
                return "stopping"
        on_cancel()
        return "removed"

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
                      "stage": getattr(job.stage, "value", ""),
                      "state": "running" if status == "running" else "queued", "stoppable": True,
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
    running = [item for item in items if item["state"] in ("running", "stopping")]
    return {"items": items, "running": len(running), "waiting": len(items) - len(running)}


def _key(kind: str, ident: str, *parts) -> str:
    import hashlib

    return f"{kind}:{ident}:" + hashlib.sha1(repr(parts).encode()).hexdigest()[:10]


def attention(jobs, stories: list[dict], explainers: list[dict], dismissed: set[str] = frozenset()) -> list[dict]:
    """Finished work that needs a person, newest problems first: failed jobs, video jobs waiting in review, shorts
    that failed to render, stories whose checks still fail after their automatic retakes (story_fix.needs_you),
    failed edits. Each item: {key, kind, kind_label, id, label, text, open}. A dismissed key stays hidden until the
    problem changes (the key includes what is wrong)."""
    items = []
    for job in jobs:
        status = getattr(job.status, "value", job.status)
        label, target = job.title or job.source or job.id, {"screen": "job", "id": job.id}
        if status == "failed" and not job.stopped:
            items.append({"kind": "video", "id": job.id, "label": label, "open": target,
                          "text": f"Failed: {job.error or 'unknown error'}", "key": _key("video", job.id, job.error)})
        elif status == "review":
            from .clips import judge

            checked = judge.validate(job.clips, job.num_clips)  # the clip judge's verdicts, no model call
            verdict = (f" The clip judge: {len(checked['ready'])} complete, {len(checked['trim'])} complete after a"
                       f" one-click trim." if checked else "")
            stopped = f"{job.message}. " if job.autopilot and job.message else ""
            items.append({"kind": "video", "id": job.id, "label": label, "open": target,
                          "text": f"{stopped}{len(job.clips)} moments ready: approve the ones to make into "
                                  f"shorts.{verdict}",
                          "key": _key("video", job.id, "review", len(job.clips))})
        left = (job.autopilot or {}).get("needs_you") or []
        if status == "done" and left:
            more = f" (+{len(left) - 1} more)" if len(left) > 1 else ""
            items.append({"kind": "video", "id": job.id, "label": label, "open": target,
                          "text": f"Autopilot: {left[0]['text']}{more}",
                          "key": _key("video", job.id, "autopilot", [item["text"] for item in left])})
        broken = [clip.index for clip in job.clips if clip.render_error]
        if status == "done" and broken:
            items.append({"kind": "video", "id": job.id, "label": label, "open": target,
                          "text": f"{len(broken)} short{'s' if len(broken) > 1 else ''} did not render "
                                  f"completely (#{', #'.join(map(str, broken))})",
                          "key": _key("video", job.id, "render", broken)})
    for record in stories:
        ident, result = record.get("id", ""), record.get("result") or {}
        label, target = result.get("title") or (record.get("brief") or "")[:60], {"screen": "story", "id": ident}
        if record.get("status") == "failed" and not record.get("stopped"):
            items.append({"kind": "story", "id": ident, "label": label, "open": target,
                          "text": f"Failed: {record.get('error') or 'unknown error'}",
                          "key": _key("story", ident, record.get("error"))})
            continue
        if record.get("status") != "done":
            continue
        if record.get("edit_error") and not record.get("stopped"):
            items.append({"kind": "story", "id": ident, "label": label, "open": target,
                          "text": f"The last edit did not work: {record['edit_error']}",
                          "key": _key("story", ident, "edit", record["edit_error"])})
        needs = result.get("needs_you") or []
        if needs:
            first = needs[0]
            where = f"shot {first['shot']}: " if first.get("shot") else ""
            more = f" (+{len(needs) - 1} more)" if len(needs) > 1 else ""
            items.append({"kind": "story", "id": ident, "label": label, "open": target,
                          "text": f"{where}{first['text']}{more}",
                          "key": _key("story", ident, [(n.get("shot"), n.get("checks")) for n in needs])})
    for record in explainers:
        if (record.get("status") == "failed" or record.get("edit_error")) and not record.get("stopped"):
            ident = record.get("id", "")
            error = record.get("error") if record.get("status") == "failed" else record.get("edit_error")
            items.append({"kind": "explainer", "id": ident, "label": record.get("title") or "",
                          "open": {"screen": "explainer", "id": ident}, "text": f"Failed: {error or 'unknown error'}",
                          "key": _key("explainer", ident, error)})
    for item in items:
        item["kind_label"] = KINDS.get(item["kind"], item["kind"])
    return [item for item in items if item["key"] not in dismissed]
