"""Posts per platform (edit, new angle, the content plan), reel covers and quote cards."""
import json
import shutil
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException

from ..jobs import GPU_LOCK
from ..models import (
    AngleRequest,
    Clip,
    CoverEdit,
    Job,
    JobStatus,
    Post,
    PostEdit,
    PostLanguageChoice,
    QuoteEdit,
    Segment,
)
from ..pipeline import content_plan, cover, post_language, quote, scenes, transcript_edit
from ..pipeline.content import ANGLES, context_for, generate_post, load_meta, write_posts_md
from ..pipeline.history import get_history
from ..pipeline.presets import get_preset
from .deps import Services, data_url


def router(s: Services) -> APIRouter:
    router = APIRouter()
    store = s.store
    llm_factory = s.llm_factory
    editable = s.editable
    clip_of = s.clip_of
    source_of = s.source_of

    @router.patch("/api/jobs/{job_id}/clips/{index}/content/{platform}", response_model=Post)
    def edit_post(job_id: str, index: int, platform: str, body: PostEdit) -> Post:
        editable(job_id)
        if body.status and body.status not in ("draft", "approved", "posted"):
            raise HTTPException(400, "status must be draft, approved or posted")
        url = None if body.url is None else body.url.strip()
        if url and not url.startswith(("http://", "https://")):
            raise HTTPException(400, "the post link must start with http(s)://")
        out: dict[str, Post] = {}

        def apply(c: Clip) -> None:
            post = c.content.get(platform)
            if not post:
                raise HTTPException(404, "post not found — generate it first")
            if body.parts is not None:
                post.parts = [p.strip() for p in body.parts if p.strip()]
                if platform == "x":
                    post.text = "\n\n---\n\n".join(post.parts)
            if body.text is not None:
                post.text = body.text
            if body.title is not None:
                post.title = body.title
            if body.text is not None or body.parts is not None or body.title is not None:
                post.edited = True
            if body.status:
                if body.status == "posted" and post.status != "posted":
                    post.posted_at = datetime.now(UTC)
                elif body.status != "posted":
                    post.posted_at = None
                post.status = body.status
            if url is not None:
                post.url = url
                if url and post.status != "posted":  # a live link means it's out there
                    post.status, post.posted_at = "posted", datetime.now(UTC)
            out["post"] = post

        try:
            job = store.update_clip(job_id, index, apply)
        except KeyError:
            raise HTTPException(404, "clip not found") from None
        write_posts_md(next(c for c in job.clips if c.index == index), store.dir(job_id))
        return out["post"]

    @router.get("/api/jobs/{job_id}/post-language")
    def get_post_language(job_id: str) -> dict:
        """The language new posts are written in: {choice, name, why, spoken} (post_language.py)."""
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        return post_language.for_job(store.dir(job_id))

    @router.put("/api/jobs/{job_id}/post-language")
    def set_post_language(job_id: str, body: PostLanguageChoice) -> dict:
        """Change it for NEW posts (🎲 New angle, Write it this way, posts not written yet); existing posts stay."""
        s.editable(job_id)
        store.update(job_id, post_language=body.language)
        return post_language.for_job(store.dir(job_id))

    @router.get("/api/jobs/{job_id}/plan")
    def job_plan(job_id: str) -> dict:
        """Content plan for the approved clips (content_plan.py): which go where, in which angle, what first."""
        job = store.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        d = store.dir(job_id)
        try:
            segs = [Segment(**x) for x in json.loads((d / "transcript.json").read_text())]
        except (OSError, ValueError):
            raise HTTPException(400, "no transcript yet") from None
        return content_plan.make([c for c in job.clips if c.approved], segs, scenes.load(d))

    @router.post("/api/jobs/{job_id}/clips/{index}/content/{platform}", response_model=Post)
    def regenerate_post(job_id: str, index: int, platform: str, body: AngleRequest | None = None) -> Post:
        """New creative angle for one platform of one clip: the one asked for (the content plan's), else the variety
        engine picks an unused angle."""
        job = store.get(job_id)
        if not job or job.status != JobStatus.done:
            raise HTTPException(404, "finished job not found")
        if platform not in ANGLES:
            raise HTTPException(400, f"platform must be one of {list(ANGLES)}")
        clip = next((c for c in job.clips if c.index == index), None)
        if not clip:
            raise HTTPException(404, "clip not found")
        if not GPU_LOCK.acquire(timeout=2):
            raise HTTPException(409, "GPU is busy with a job — try again when it finishes")
        d = store.dir(job_id)
        try:
            current = store.get(job_id)
            if current is None or current.status != JobStatus.done:
                raise HTTPException(409, "job is no longer ready — refresh and try again")
            _, clip = clip_of(job_id, index)
            try:
                segs = [Segment(**x) for x in json.loads((d / "transcript.json").read_text())]
                meta = load_meta(d)
                ctx = context_for(clip, segs, meta, post_language.for_job(d)["name"])
                old = clip.content.get(platform)
                post = generate_post(platform, ctx, llm_factory(), get_history(), d,
                                     exclude_angle=old.angle if old else None, angle=body.angle if body else None)
            except Exception as e:
                if store.get(job_id) is None:
                    raise KeyError(job_id) from e  # deleted while generating — not Gemma's fault
                raise HTTPException(502, f"Gemma failed: {e}") from e
            # Save onto the job as it is NOW (other edits may have landed during the ~15 s Gemma call), and
            # while still holding GPU_LOCK, so a produce queued meanwhile reads the job only after this write.
            job = store.update_clip(job_id, index, lambda c: c.content.__setitem__(platform, post))
        except KeyError:
            if store.get(job_id) is not None:
                raise HTTPException(404, "clip not found") from None
            shutil.rmtree(d, ignore_errors=True)  # carousel PNGs may have re-created the deleted job's folder
            raise HTTPException(404, "job was deleted while the new post was being written") from None
        finally:
            GPU_LOCK.release()

        write_posts_md(next(c for c in job.clips if c.index == index), d)
        return post

    @router.get("/api/jobs/{job_id}/clips/{index}/cover/frames")
    def cover_frames(job_id: str, index: int) -> list[dict]:
        """The best few cover frames (source time + small preview), best first."""
        _, clip = clip_of(job_id, index)
        video = source_of(job_id)
        return [{**c, "img": data_url(cover.preview(video, c["t"], c["x"]))} for c in cover.candidates(video, clip)]

    @router.post("/api/jobs/{job_id}/clips/{index}/cover", response_model=Job)
    def edit_cover(job_id: str, index: int, body: CoverEdit) -> Job:
        """(Re)make the cover image: new text and/or frame (`t`), or `auto` for the best frame again."""
        editable(job_id)
        _, clip = clip_of(job_id, index)
        video = source_of(job_id)
        work = clip.model_copy(deep=True)
        if body.text is not None:
            work.cover_text = " ".join(body.text.split())
        if body.style is not None:
            if body.style not in ("cutout", "frame"):
                raise HTTPException(400, "style must be cutout or frame")
            work.cover_style = body.style
        if body.auto:
            work.cover_t = None
        elif body.t is not None:
            if not work.start <= body.t <= work.end:
                raise HTTPException(400, "the cover frame must be inside the clip")
            work.cover_t = round(body.t, 2)
        try:
            cover.make_cover(video, work, store.dir(job_id), get_preset(work.options.caption_preset).font)
        except Exception as e:
            raise HTTPException(500, f"cover failed: {e}") from e

        def apply(c: Clip) -> None:
            c.cover, c.cover_text, c.cover_t = work.cover, work.cover_text, work.cover_t
            c.cover_style, c.cover_cutout = work.cover_style, work.cover_cutout
            c.cover_version = max(c.cover_version, work.cover_version)

        try:
            return store.update_clip(job_id, index, apply)
        except KeyError:
            raise HTTPException(404, "clip not found") from None

    @router.post("/api/jobs/{job_id}/clips/{index}/quote", response_model=Job)
    def edit_quote(job_id: str, index: int, body: QuoteEdit) -> Job:
        """(Re)make the quote cards: your own line (`text`, kept as you wrote it), or "" to pick a line from the
        clip again."""
        editable(job_id)
        _, clip = clip_of(job_id, index)
        d = store.dir(job_id)
        work = clip.model_copy(deep=True)
        if body.text is not None:
            work.quote = quote.tidy(body.text)
            work.quote_custom = bool(work.quote)
        try:
            quote.make_cards(source_of(job_id), work, d, transcript_edit.load(d), load_meta(d),
                             get_preset(work.options.caption_preset).font)
        except Exception as e:
            raise HTTPException(500, f"quote cards failed: {e}") from e

        def apply(c: Clip) -> None:
            c.quote, c.quote_custom, c.quote_cards = work.quote, work.quote_custom, work.quote_cards
            c.quote_version = max(c.quote_version, work.quote_version)

        try:
            return store.update_clip(job_id, index, apply)
        except KeyError:
            raise HTTPException(404, "clip not found") from None

    return router
