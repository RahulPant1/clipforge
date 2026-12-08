"""What the API routers share: the long-lived objects create_app() builds (the composition root) and the helpers
several areas use (GPU turns, job/clip lookups, the "editable" guard).

Each router module (app/api/<area>.py) exposes `router(s: Services) -> APIRouter`; its routes are closures over
`s`, so a test app (create_app(pipeline=..., llm_factory=...)) gets its own store, worker and queue, and nothing is
created at import time.
"""
import base64
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from ..activity import Queue
from ..clips import inserts, source_archive
from ..clips.library import Library
from ..clips.watch import Watcher
from ..create import narration_review
from ..jobs import GPU_LOCK, JobStore, Worker
from ..models import Clip, DubScript, Job, JobStatus, Segment
from ..voice import dub, tts

SAFE_NAME = re.compile(r"^[\w.\-]+$")  # file names served from job/story folders (path traversal guard)


def data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode() if jpeg else ""


def voice_or_404(vid: str) -> dict:
    try:
        return tts.load(vid)
    except (KeyError, ValueError):
        raise HTTPException(404, "voice not found") from None


@dataclass
class Services:
    store: JobStore
    worker: Worker
    library: Library
    watcher: Watcher
    llm_factory: Callable
    background: Queue  # ONE ordered queue for every kind of background job (activity.py)
    storyboard_jobs: Any
    studio_draft_jobs: Any
    story_jobs: Any
    character_tasks: Any
    explainer_jobs: Any

    # ------------------------------------------------------------------ jobs and clips

    def source_for(self, job: Job) -> str | None:
        """What the worker downloads/reads for a new job: its link, or the uploaded copy in its folder."""
        if job.source.startswith(("http://", "https://")):
            return job.source
        upload = self.store.dir(job.id) / "source.mp4"
        return str(upload) if upload.is_file() else None

    def editable(self, job_id: str) -> Job:
        job = self.store.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        if job.status not in (JobStatus.review, JobStatus.done):
            raise HTTPException(409, "job is busy — wait until it finishes")
        return job

    def mark_stale(self, job_id: str, spans: list[tuple[float, float]]) -> Job:
        """Rendered shorts whose range covers a changed word have outdated captions burned in. Suggested stat cards
        on a changed word are dropped (the number may be different now); approved ones are yours and stay."""
        store = self.store
        job = store.get(job_id)
        for c in job.clips:
            if inserts.forget_changed(c.model_copy(deep=True), spans):  # only write when one goes
                job = store.update_clip(job_id, c.index, lambda x: inserts.forget_changed(x, spans))
            if c.file and not c.stale and any(s < c.end and e > c.start for s, e in spans):
                job = store.update_clip(job_id, c.index, lambda x: setattr(x, "stale", True))
        return job

    def clip_of(self, job_id: str, index: int) -> tuple[Job, Clip]:
        job = self.store.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        clip = next((c for c in job.clips if c.index == index), None)
        if not clip:
            raise HTTPException(404, "clip not found")
        return job, clip

    def source_of(self, job_id: str) -> Path:
        video = self.store.dir(job_id) / "source.mp4"
        if not video.is_file():
            if source_archive.record(self.store.dir(job_id)):
                raise HTTPException(409, source_archive.RESTORE_HINT)
            raise HTTPException(409, "the source video isn't there yet")
        return video

    def segs_of(self, job_id: str) -> list[Segment]:
        f = self.store.dir(job_id) / "transcript.json"
        if not f.is_file():
            raise HTTPException(400, "no transcript yet")
        return [Segment(**x) for x in json.loads(f.read_text())]

    # ------------------------------------------------------------------ the GPU (one job at a time)

    def gpu_work(self, fn, *, wait=False):
        """Run fn() holding GPU_LOCK with Gemma unloaded (8 GB: Whisper / TTS need the room). 409 while busy."""
        if not GPU_LOCK.acquire(timeout=-1 if wait else 2):
            raise HTTPException(409, "GPU is busy with a job — try again when it finishes")
        try:
            try:
                self.llm_factory().unload()
            except Exception:
                pass  # Ollama not running: nothing to unload
            return fn()
        except KeyError:
            raise HTTPException(404, "not found") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except RuntimeError as e:
            raise HTTPException(502, str(e)) from None
        finally:
            GPU_LOCK.release()

    def gemma_review(self, fn, *, wait=False):
        """fn(model) in a GPU turn, Gemma unloaded afterwards."""
        def review():
            model = self.llm_factory()
            try:
                return fn(model)
            finally:
                try:
                    model.unload()
                except (OSError, RuntimeError):
                    logging.debug("Could not unload Gemma after review", exc_info=True)
        return self.gpu_work(review, wait=wait)

    def review_dub_take(self, script: DubScript, line_id: int) -> dict:
        dictionary = dub.pronunciation_dictionary()
        if line_id not in dub.take_issues(script, dictionary):
            raise HTTPException(400, "Generate a take with a narration issue before requesting a suggestion")
        line = next(item for item in script.lines if item.i == line_id)
        return {"suggestion": self.gemma_review(
            lambda llm: narration_review.suggest(line.text, line.spoken or line.text, line.heard_text or "", llm),
        )}

    def with_gemma(self, work):
        """Smart search runs Gemma, which needs the GPU: wait our turn briefly, 409 while a job holds it."""
        if not GPU_LOCK.acquire(timeout=2):
            raise HTTPException(409, "Gemma is busy with a job — use plain search, or try again when it finishes")
        try:
            return work(self.llm_factory())
        except HTTPException:
            raise
        except ValueError as e:
            raise HTTPException(502, f"Gemma: {e}") from e
        except Exception as e:
            raise HTTPException(502, f"Gemma failed: {str(e)[:200]}") from e
        finally:
            GPU_LOCK.release()
