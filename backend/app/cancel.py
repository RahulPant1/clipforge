"""Stop running work: a flag per task, checked at safe points.

A task runs inside scope(key) (activity.Queue for stories / explainers / Character Studio steps, the video Worker
for jobs). Stopping it sets its flag; the next checkpoint() inside that task, on that thread, raises Cancelled.
Checkpoints sit in every progress callback and in the ComfyUI wait loop (comfy.Comfy._follow, which also tells
ComfyUI to /interrupt), so a stop lands within seconds during image / video generation and at the next progress
report elsewhere (a long ffmpeg encode or a TTS worker finishes its current piece first).

Cancelled is a BaseException on purpose (like asyncio.CancelledError): the pipelines have many "one bad shot must
not fail the story" fallbacks (`except Exception`), and a stop must go through them, not turn into an LTX retry.
Whoever runs a task catches it explicitly and records the task as stopped."""
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

MESSAGE = "Stopped by you."


class Cancelled(BaseException):  # noqa: N818  (reads like asyncio.CancelledError)
    def __init__(self, message: str = MESSAGE):
        super().__init__(message)


_lock = threading.Lock()
_flags: set[str] = set()
_current: ContextVar[str | None] = ContextVar("clipforge_task", default=None)


def key(kind: str, ident: str) -> str:
    return f"{kind}:{ident}"


def request(task: str) -> None:
    """Ask the task to stop (it stops at its next checkpoint; a task that has not started stops at its first)."""
    with _lock:
        _flags.add(task)


def clear(task: str) -> None:
    with _lock:
        _flags.discard(task)


def requested(task: str | None = None) -> bool:
    task = task or _current.get()
    with _lock:
        return task is not None and task in _flags


def checkpoint() -> None:
    """Raise Cancelled when the task running on this thread was asked to stop; else nothing (also outside a task)."""
    if requested():
        raise Cancelled()


def current() -> str | None:
    return _current.get()


@contextmanager
def scope(task: str) -> Iterator[None]:
    """Run a task under `task`; its flag is cleared when it ends (a later run of the same record starts clean)."""
    token = _current.set(task)
    try:
        yield
    finally:
        _current.reset(token)
        clear(task)
