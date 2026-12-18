"""Start from an idea (format recommendation) and the Activity screen (queue + "needs you")."""
import json
import re
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Query

from .. import parts
from ..activity import activity, attention
from ..config import settings
from ..create import cast
from ..create.idea import recommend as recommend_format
from ..files import atomic_output
from ..jobs import GPU_LOCK
from . import teen_taal
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    store = s.store
    background = s.background
    storyboard_jobs = s.storyboard_jobs
    story_jobs = s.story_jobs
    character_tasks = s.character_tasks
    explainer_jobs = s.explainer_jobs

    def _story_detail(ident: str) -> dict:
        record = story_jobs.get(ident)
        return {"label": (record.get("result") or {}).get("title") or None, "progress": record.get("progress"),
                "message": record.get("message"), "open": {"screen": "story", "id": ident}}

    def _explainer_detail(ident: str) -> dict:
        record = explainer_jobs.get(ident)
        return {"progress": record.get("progress"), "message": record.get("stage"),
                "open": {"screen": "explainer", "id": ident}}

    def _character_detail(ident: str) -> dict:
        record = character_tasks.get(ident)
        return {"progress": record.get("progress"), "message": record.get("message"),
                "open": {"screen": "characters", "id": record.get("target")}}

    def _storyboard_detail(ident: str) -> dict:
        record = storyboard_jobs.get(ident)
        scenes = record.get("scenes") or []
        done = sum(1 for scene in scenes if scene.get("status") in ("done", "ready", "failed"))
        return {"progress": done / len(scenes) if scenes else None, "message": f"{done} of {len(scenes)} images",
                "open": {"screen": "draft", "id": ident}}

    def _studio_detail(ident: str) -> dict:
        return {"message": "Writing the script and storyboard", "open": {"screen": "draft", "id": ident}}

    details = {"teen-taal": teen_taal.activity_detail, "story": _story_detail, "story_edit": _story_detail,
               "explainer": _explainer_detail,
               "explainer_edit": _explainer_detail, "character": _character_detail,
               "storyboard": _storyboard_detail, "studio": _studio_detail}

    @router.get("/api/create/recommend")
    def create_recommend(brief: str = Query("", max_length=1200)) -> dict:
        """One brief → story | explainer | studio, with why and the cast members it names (create.py)."""
        return recommend_format(brief, [{"id": member.id, "name": member.name} for member in cast.members()])

    def dismissed_path() -> Path:
        return settings.data_dir / "attention_dismissed.json"

    def dismissed() -> list[str]:
        try:
            return json.loads(dismissed_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    @router.get("/api/activity")
    def get_activity() -> dict:
        """Everything queued or running: video jobs (Worker) and the shared background queue, with positions;
        plus `attention` = finished work that needs you (failed, waiting for review, checks still failing)."""
        jobs = store.list()
        needs = attention(jobs, story_jobs.list(), explainer_jobs.list(), set(dismissed()))
        # running / queued work stays listed even for a part that is off: it still holds the GPU and can be stopped
        snapshot = activity(background, jobs, details)
        for item in snapshot["items"]:
            item["waiting_for_gpu"] = GPU_LOCK.waiting(item["kind"], item["id"])
        return {**snapshot, "gpu_busy": GPU_LOCK.locked(),
                "scheduled": story_jobs.scheduled() if parts.is_on("create") else [],
                "attention": [{**item, "part": parts.KIND_PART.get(item["kind"])}
                              for item in needs if parts.kind_on(item["kind"])]}

    @router.post("/api/activity/stop")
    def stop_work(body: dict = Body(...)) -> dict:
        """Stop one queued or running item {kind, id}: "removed" = it had not started (put back where it was),
        "stopping" = it stops at its next safe point (seconds during image/video generation; a long encode or
        voice step finishes its current piece first). Story edits keep their finished shots for "Try again"."""
        kind, ident = body.get("kind"), body.get("id")
        if not isinstance(kind, str) or not isinstance(ident, str) or not re.fullmatch(r"[\w-]{1,64}", ident):
            raise HTTPException(400, "Unknown item")
        try:
            state = s.worker.stop(ident) if kind == "video" else background.cancel(kind, ident)
        except KeyError:
            raise HTTPException(409, "That is no longer waiting or running.") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        return {"state": state}

    @router.post("/api/activity/dismiss")
    def dismiss_attention(body: dict = Body(...)) -> dict:
        """Hide one "needs you" item until what is wrong changes (its key names the problem)."""
        key = body.get("key")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z_]+:[\w-]+:[0-9a-f]{10}", key):
            raise HTTPException(400, "Unknown item")
        keys = [k for k in dismissed() if k != key][-499:] + [key]
        dismissed_path().parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(dismissed_path()) as staged:
            staged.write_text(json.dumps(keys), encoding="utf-8")
        return {"dismissed": len(keys)}

    return router
