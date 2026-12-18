"""Animated stories: cast, story jobs and edits, series, templates, the story writer and shot checks."""
import logging
import re

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from ..config import settings
from ..create import cast, expressions, series, shots, story, storyboard
from ..create.story_job import StoryOptions
from ..create.story_job import preset as story_preset
from ..models import (
    CastMember,
    SeriesRequest,
    Shot,
    StoryboardRequest,
    StoryEditRequest,
    StoryJobRequest,
    StoryRequest,
    StoryScheduleRequest,
)
from ..pipeline.llm import OllamaClient
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    llm_factory = s.llm_factory
    story_jobs = s.story_jobs
    gpu_work = s.gpu_work
    gemma_review = s.gemma_review

    @router.post("/api/script-shorts/storyboard")
    def plan_storyboard(body: StoryboardRequest) -> dict:
        return {"scenes": gemma_review(lambda llm: storyboard.plan(
            body.text, body.count, llm, landscape=body.aspect == "landscape",
        ))}

    @router.get("/api/cast")
    def list_cast() -> dict:
        return {"items": [member.model_dump() for member in cast.members()], "styles": cast.styles()}

    @router.put("/api/cast/{ident}")
    def save_cast_member(ident: str, body: CastMember) -> dict:
        if body.id != ident:
            raise HTTPException(400, "The character id does not match the address")
        return cast.save(body).model_dump()

    @router.post("/api/cast/build")
    def build_cast(ids: list[str]) -> dict:
        known = {member.id for member in cast.members()}
        if not ids or any(ident not in known for ident in ids):
            raise HTTPException(400, "Choose characters from the cast")
        try:
            built = gpu_work(lambda: cast.build(ids))
        except RuntimeError as error:
            raise HTTPException(502, str(error)) from None
        return {"items": [member.model_dump() for member in built]}

    @router.post("/api/stories", status_code=202)
    def start_story(body: StoryJobRequest) -> dict:
        """Brief + cast → a checked short in the background (story_job.py); poll GET /api/stories/{id}."""
        known = {member.id for member in cast.members()}
        if any(ident not in known for ident in body.cast) or len(set(body.cast)) != len(body.cast):
            raise HTTPException(400, "Choose different characters from the cast")
        try:
            template = series.template(body.template)
            show = series.get(body.series) if body.series else None
        except KeyError:
            raise HTTPException(400, "Unknown format or series") from None
        low, high = template["cast"]
        if not low <= len(body.cast) <= high:
            raise HTTPException(400, f"{template['name']} is written for {low}–{high} character(s)"
                                if low != high else f"{template['name']} is written for {low} character")
        if show and not set(show["cast"]) & set(body.cast):
            raise HTTPException(400, "An episode needs at least one of the series' characters")
        chosen = story_preset(body.quality) if body.quality else {
            "motion": body.motion, "talking": body.talking, "draft": body.draft}
        options = StoryOptions(music=body.music, expressive=body.expressive,
                               template=body.template, series=body.series, seconds=body.seconds, **chosen)
        try:
            return story_jobs.submit(body.brief.strip(), body.cast, options, lambda fn: gpu_work(fn, wait=True))
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/api/stories/estimate")
    def story_estimate(cast_size: int = Query(2, ge=1, le=4), seconds: int | None = Query(None, ge=10, le=45),
                       brief: str = Query("", max_length=1200), talking: str = "auto", motion: str = "ltx",
                       music: bool = True, expressive: bool = False, draft: bool = False,
                       quality: str | None = None) -> dict:
        """How long a story will take on this machine (story_job.estimate, from past stories' timings)."""
        from ..create import story as story_mod
        from ..create import story_job

        if quality:
            try:
                chosen = story_job.preset(quality)
            except KeyError:
                raise HTTPException(400, "quality is fast, balanced or best") from None
            talking, motion, draft = chosen["talking"], chosen["motion"], chosen["draft"]
        if talking not in ("auto", "s2v", "key", "mouth"):
            raise HTTPException(400, "talking is auto, s2v, key or mouth")
        return story_job.estimate(story_mod.target_seconds(brief, seconds), cast_size, talking, motion, music,
                                  expressive, draft=draft)

    @router.get("/api/story-templates")
    def story_templates() -> dict:
        from ..create import talking

        return {"items": series.templates(), "s2v": talking.setup()}  # s2v: None = voice-driven shots available

    @router.get("/api/series")
    def list_series() -> dict:
        return {"items": series.items()}

    @router.post("/api/series", status_code=201)
    def create_series(body: SeriesRequest) -> dict:
        known = {member.id for member in cast.members()}
        if any(ident not in known for ident in body.cast) or len(set(body.cast)) != len(body.cast):
            raise HTTPException(400, "Choose different characters from the cast")
        try:
            return series.create(body.name, body.logline, body.cast, body.template)
        except KeyError:
            raise HTTPException(400, "Unknown format") from None

    @router.get("/api/series/{ident}")
    def get_series(ident: str) -> dict:
        try:
            return series.get(ident)
        except KeyError:
            raise HTTPException(404, "Series not found") from None

    @router.get("/api/stories")
    def list_stories() -> dict:
        from ..create import foley, looks

        return {"items": story_jobs.list(), "sounds": foley.CHOOSABLE if foley.available() else [],
                "expressions": [] if expressions.available() else expressions.presets(),
                "looks": looks.CHOOSABLE}

    @router.get("/api/stories/{ident}")
    def get_story(ident: str) -> dict:
        try:
            return story_jobs.get(ident)
        except KeyError:
            raise HTTPException(404, "Story not found") from None

    @router.post("/api/stories/{ident}/edit", status_code=202)
    def edit_story(ident: str, body: StoryEditRequest) -> dict:
        """Re-make one part of a finished story (a line, a shot, a cut) in the background; poll GET."""
        try:
            return story_jobs.edit(ident, body.model_dump(exclude_none=True), lambda fn: gpu_work(fn, wait=True))
        except KeyError:
            raise HTTPException(404, "Story not found") from None
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.put("/api/stories/{ident}/schedule")
    def schedule_story_edit(ident: str, body: StoryScheduleRequest) -> dict:
        """Plan an edit (the final version) for later, e.g. tonight: the GPU stays free until then."""
        try:
            return story_jobs.schedule(ident, body.change.model_dump(exclude_none=True), body.at)
        except KeyError:
            raise HTTPException(404, "Story not found") from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.delete("/api/stories/{ident}/schedule")
    def unschedule_story_edit(ident: str) -> dict:
        try:
            return story_jobs.unschedule(ident)
        except KeyError:
            raise HTTPException(404, "Story not found") from None
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/api/stories/{ident}/edit/retry", status_code=202)
    def retry_story_edit(ident: str) -> dict:
        """The last edit again after it failed or a restart cut it off; shots it finished are not rendered again."""
        try:
            return story_jobs.retry_edit(ident, lambda fn: gpu_work(fn, wait=True))
        except KeyError:
            raise HTTPException(404, "Story not found") from None
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/api/stories/{ident}/files/{name}")
    def story_file(ident: str, name: str) -> FileResponse:
        if not re.fullmatch(r"[\w.\-]+", name):
            raise HTTPException(400, "bad file name")
        try:
            path = story_jobs.folder(ident) / name
        except KeyError:
            raise HTTPException(404, "Story not found") from None
        if not path.is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(path)

    @router.post("/api/stories/{ident}/files/{name}/quality")
    def check_story_file(ident: str, name: str) -> dict:
        from ..quality import check_export

        return check_export(story_file(ident, name).path)

    @router.post("/api/script-shorts/story")
    def write_story(body: StoryRequest) -> dict:
        known = {member.id for member in cast.members()}
        if any(ident not in known for ident in body.cast):
            raise HTTPException(400, "Choose characters from the cast")
        def run(llm):
            writer = OllamaClient(model=settings.story_model) if settings.story_model and \
                llm_factory is OllamaClient else llm
            try:
                return story.write(body.brief, body.cast, writer, seconds=body.seconds, translator=llm)
            except RuntimeError as error:
                if writer is llm or "not found" not in str(error).lower():
                    raise
                logging.info("Story model %s is not installed; writing with %s", settings.story_model, llm.model)
                return story.write(body.brief, body.cast, llm, seconds=body.seconds)
            finally:
                if writer is not llm:
                    try:
                        writer.unload()
                    except (OSError, RuntimeError):
                        pass

        return gemma_review(run)

    @router.post("/api/script-shorts/shots/check")
    def check_shot_plan(body: list[Shot | None]) -> dict:
        if len(body) > 6:
            raise HTTPException(400, "A short has up to six shots")
        problems = shots.check(body)
        prompts = []
        for shot in body:
            try:
                prompts.append(shots.prompt(shot) if shot else None)
            except KeyError:
                prompts.append(None)
        return {"problems": problems, "prompts": prompts}

    return router
