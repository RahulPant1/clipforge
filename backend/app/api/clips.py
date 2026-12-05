"""Pick clips and render: edit/add clips, produce, re-render, hooks, stat cards, the clip judge, where clips fit,
people and crop."""
import json
import logging

from fastapi import APIRouter, HTTPException

from ..config import settings
from ..jobs import GPU_LOCK
from ..models import Clip, ClipAdd, ClipEdit, FitRequest, Insert, Job, ProduceRequest, RenderOptions, Segment
from ..pipeline import fit, inserts, judge, scenes
from ..pipeline.content import clip_text, load_meta
from ..pipeline.hooks import write_variants
from ..pipeline.jumpcut import clean_removed
from ..pipeline.reframe import people, source_size, tracked_path
from ..pipeline.render import ASPECTS
from .deps import Services, data_url


def router(s: Services) -> APIRouter:
    router = APIRouter()
    store = s.store
    worker = s.worker
    llm_factory = s.llm_factory
    editable = s.editable
    clip_of = s.clip_of
    source_of = s.source_of

    @router.patch("/api/jobs/{job_id}/clips/{index}", response_model=Job)
    def edit_clip(job_id: str, index: int, body: ClipEdit) -> Job:
        editable(job_id)
        changes = body.model_dump(exclude_none=True)

        def apply(c: Clip) -> None:
            def burned_in(c: Clip) -> tuple:  # everything the rendered mp4 depends on
                return (c.start, c.end, c.options.model_dump(), c.hook, c.keywords, c.removed,
                        [i.model_dump() for i in c.inserts if i.approved])

            before = burned_in(c)
            if "removed" in changes:
                changes["removed"] = clean_removed(changes["removed"])
            for k, v in changes.items():
                if k == "options":
                    v = type(c.options)(**v)
                elif k == "inserts":
                    v = [Insert(**x) for x in v]
                setattr(c, k, v)
            if c.end - c.start < 3 or c.end - c.start > 180:
                raise HTTPException(400, "clip must be between 3 and 180 seconds")
            if c.file and burned_in(c) != before:
                c.stale = True

        try:
            return store.update_clip(job_id, index, apply)
        except KeyError:
            raise HTTPException(404, "clip not found") from None

    @router.post("/api/jobs/{job_id}/clips", response_model=Job, status_code=201)
    def add_clip(job_id: str, body: ClipAdd) -> Job:
        job = editable(job_id)
        if not 3 <= body.end - body.start <= 180:
            raise HTTPException(400, "clip must be between 3 and 180 seconds")
        idx = max((c.index for c in job.clips), default=0) + 1
        clip = Clip(index=idx, start=body.start, end=body.end, title=body.title, hook=body.hook, score=5,
                    custom=True, approved=True)
        if (store.dir(job_id) / "signals.json").exists():  # no-speech job: same defaults as its picked clips
            clip.options = RenderOptions(jumpcut=False, caption_style="none")
        clips = sorted([*job.clips, clip], key=lambda c: c.start)
        return store.update(job_id, clips=clips)

    @router.post("/api/jobs/{job_id}/produce", response_model=Job)
    def produce_job(job_id: str, body: ProduceRequest | None = None) -> Job:
        """Write posts + render every approved clip that's missing or changed. Approved clips the judge marked
        needs_context / reject must be confirmed ({"confirm": true}) — the check before rendering."""
        job = editable(job_id)
        if not any(c.approved for c in job.clips):
            raise HTTPException(400, "approve at least one clip first")
        flagged = [c for c in job.clips if c.approved and judge.current(c) and c.review.verdict in judge.FLAGGED]
        if flagged and not (body and body.confirm):
            names = ", ".join(f"#{c.index} ({c.review.verdict.replace('_', ' ')})" for c in flagged)
            raise HTTPException(409, f"confirm creating clips the judge flagged: {names}")
        return worker.submit_produce(job, original_audio=bool(body and body.original_audio))

    @router.post("/api/jobs/{job_id}/clips/{index}/render", response_model=Job)
    def rerender_clip(job_id: str, index: int) -> Job:
        job = editable(job_id)
        if not any(c.index == index for c in job.clips):
            raise HTTPException(404, "clip not found")
        return worker.submit_render(job, index)

    @router.post("/api/jobs/{job_id}/clips/{index}/hooks", response_model=Job)
    def hook_variants(job_id: str, index: int) -> Job:
        """Gemma writes several title + hook pairs in different styles (question, bold claim, number…) to pick from."""
        editable(job_id)
        if not GPU_LOCK.acquire(timeout=2):
            raise HTTPException(409, "GPU is busy with a job — try again when it finishes")
        d = store.dir(job_id)
        try:
            editable(job_id)
            _, clip = clip_of(job_id, index)
            try:
                segs = [Segment(**x) for x in json.loads((d / "transcript.json").read_text())]
                variants = write_variants(clip, clip_text(segs, clip), llm_factory(), load_meta(d).get("title", ""))
            except Exception as e:
                if store.get(job_id) is None:
                    raise HTTPException(404, "job was deleted meanwhile") from e
                raise HTTPException(502, f"Gemma failed: {e}") from e
            try:  # onto the job as it is now (see regenerate_post), still holding GPU_LOCK
                return store.update_clip(job_id, index, lambda c: setattr(c, "variants", variants))
            except KeyError:
                raise HTTPException(404, "clip not found") from None
        finally:
            GPU_LOCK.release()

    @router.post("/api/jobs/{job_id}/clips/{index}/inserts/suggest", response_model=Job)
    def suggest_inserts(job_id: str, index: int) -> Job:
        """Gemma picks which spoken numbers get a stat card (and labels them). Suggestions replace the old ones;
        approved and hand-made cards stay. Never approves: you look at them first."""
        editable(job_id)
        if not GPU_LOCK.acquire(timeout=2):
            raise HTTPException(409, "GPU is busy with a job — try again when it finishes")
        d = store.dir(job_id)
        try:
            editable(job_id)
            _, clip = clip_of(job_id, index)
            try:
                segs = [Segment(**x) for x in json.loads((d / "transcript.json").read_text())]
                new = inserts.suggest(clip, segs, llm_factory())
            except Exception as e:
                if store.get(job_id) is None:
                    raise HTTPException(404, "job was deleted meanwhile") from e
                raise HTTPException(502, f"stat cards failed: {e}") from e

            def apply(c: Clip) -> None:  # onto the job as it is now, still holding GPU_LOCK
                c.inserts = inserts.merge(c, new)
                c.inserts_checked = True

            try:
                return store.update_clip(job_id, index, apply)
            except KeyError:
                raise HTTPException(404, "clip not found") from None
        finally:
            GPU_LOCK.release()

    @router.get("/api/jobs/{job_id}/validation")
    def job_validation(job_id: str) -> dict:
        """Before rendering: how many complete shorts this job can give, how long the rest need, a recommendation."""
        job = store.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        return {"validation": judge.validate(job.clips, job.num_clips)}

    @router.get("/api/jobs/{job_id}/fit")
    def job_fit(job_id: str) -> dict:
        """Where each clip fits (fit.py): YouTube Shorts / Reels / X / LinkedIn, 1-10 with reasons. Rules on the clip
        as it is now, plus the model's fit and why when it was asked (POST) for this span."""
        job = store.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        d = store.dir(job_id)
        try:
            segs = [Segment(**x) for x in json.loads((d / "transcript.json").read_text())]
        except (OSError, ValueError):
            return {"clips": {}, "post_fit_min": settings.post_fit_min}
        index = scenes.load(d)
        return {"clips": {str(c.index): fit.score(c, segs, index) for c in job.clips},
                "post_fit_min": settings.post_fit_min}

    @router.post("/api/jobs/{job_id}/fit")
    def explain_fit(job_id: str, body: FitRequest | None = None) -> dict:
        """Ask the language model where clips fit and why (one GPU turn, ~3-8 s per clip warm): the clips given, else
        the approved ones, else all. Saved on each clip as it is now; a failing clip is skipped."""
        editable(job_id)
        job = store.get(job_id)
        wanted = (body.clips if body and body.clips else None) or [c.index for c in job.clips if c.approved] \
            or [c.index for c in job.clips]
        d = store.dir(job_id)
        try:
            segs = [Segment(**x) for x in json.loads((d / "transcript.json").read_text())]
        except (OSError, ValueError):
            raise HTTPException(400, "no transcript yet") from None
        index = scenes.load(d)

        def work(model) -> list[int]:
            done = []
            for number in wanted[:20]:
                editable(job_id)
                _, clip = clip_of(job_id, number)
                try:
                    result = fit.explain(clip, segs, model, index, think=settings.content_think)
                except Exception:  # one clip failing must not lose the others
                    logging.getLogger(__name__).exception("Fit for job %s clip %s failed", job_id, number)
                    continue
                try:  # onto the job as it is now (GPU_LOCK held by gemma_review)
                    store.update_clip(job_id, number, lambda c, r=result: setattr(c, "fit", r))
                    done.append(number)
                except KeyError:
                    continue
            return done

        done = s.gemma_review(work)
        job = store.get(job_id)
        return {"explained": done, "clips": {str(c.index): fit.score(c, segs, index) for c in job.clips},
                "post_fit_min": settings.post_fit_min}

    @router.post("/api/jobs/{job_id}/clips/{index}/review", response_model=Job)
    def review_clip(job_id: str, index: int) -> Job:
        """Clip judge on the clip as it is now (after your trims): verdict, what's missing, a suggested fix."""
        editable(job_id)
        if not GPU_LOCK.acquire(timeout=2):
            raise HTTPException(409, "GPU is busy with a job — try again when it finishes")
        d = store.dir(job_id)
        try:
            editable(job_id)
            _, clip = clip_of(job_id, index)
            try:
                segs = [Segment(**x) for x in json.loads((d / "transcript.json").read_text())]
                scene_index = scenes.load(d)  # what's on screen counts too, for videos that have a scene index
                shown = scene_index.for_prompt() if scene_index and scene_index.mode == "described" else None
                result = judge.review(segs, clip, llm_factory(), shown or None)
            except Exception as e:
                if store.get(job_id) is None:
                    raise HTTPException(404, "job was deleted meanwhile") from e
                raise HTTPException(502, f"clip check failed: {e}") from e
            try:  # onto the job as it is now, still holding GPU_LOCK
                return store.update_clip(job_id, index, lambda c: setattr(c, "review", result))
            except KeyError:
                raise HTTPException(404, "clip not found") from None
        finally:
            GPU_LOCK.release()

    @router.get("/api/jobs/{job_id}/clips/{index}/people")
    def clip_people(job_id: str, index: int) -> list[dict]:
        """Faces seen in the clip, left to right, with a thumbnail — choose who the crop follows (options.follow)."""
        _, clip = clip_of(job_id, index)
        found = people(source_of(job_id), clip.start, clip.end)
        return [{**{k: v for k, v in p.items() if k != "jpeg"}, "img": data_url(p["jpeg"])} for p in found]

    @router.get("/api/jobs/{job_id}/clips/{index}/crop")
    def clip_crop(job_id: str, index: int) -> dict:
        """For the crop editor: source size, crop width per format (fraction of the source width), where the last
        render's tracker put the crop (SOURCE t, centre x) and your hand-set keys."""
        _, clip = clip_of(job_id, index)
        src_w, src_h = source_size(source_of(job_id))
        if not src_w:
            raise HTTPException(400, "can't read the source video")
        crop = {a: min(1.0, round(int(src_h * w / h) // 2 * 2 / src_w, 4)) for a, ((w, h), _) in ASPECTS.items()}
        tracked = tracked_path(store.dir(job_id), f"short_{index}", src_w, int(crop["9:16"] * src_w), clip.start) \
            if clip.reframe in ("face", "speaker", "manual") else []
        return {"src_w": src_w, "src_h": src_h, "crop": crop, "mode": clip.reframe, "tracked": tracked,
                "keys": [k.model_dump() for k in clip.options.crop_keys or []]}

    return router
