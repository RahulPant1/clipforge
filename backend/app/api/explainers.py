"""Whiteboard explainers: script drafts, background jobs, section edits, the video."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..create import explainer_ideas
from ..create.explainer_jobs import draft_script
from ..models import ExplainerEditRequest, ExplainerRequest, ExplainerScriptRequest
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    explainer_jobs = s.explainer_jobs
    gpu_work = s.gpu_work
    gemma_review = s.gemma_review

    @router.post("/api/explainers/script")
    def draft_explainer_script(body: ExplainerScriptRequest) -> dict:
        """Topic → a narration draft to edit before rendering (facts only)."""
        return gemma_review(lambda llm: draft_script(body.topic, llm))

    @router.post("/api/explainers", status_code=202)
    def start_explainer(body: ExplainerRequest) -> dict:
        try:
            return explainer_jobs.submit(body.text.strip(), body.voice, body.landscape, body.title.strip(),
                                         lambda fn: gpu_work(fn, wait=True))
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/api/explainers")
    def list_explainers() -> dict:
        return {"items": explainer_jobs.list()}

    @router.get("/api/explainers/ideas")
    def explainer_topic_ideas() -> dict:
        """Topic ideas Claude Code found in the user's newsletters (only the topic; the script is written here)."""
        return {"items": explainer_ideas.ideas()}

    @router.patch("/api/explainers/ideas/{ident}")
    def explainer_idea_status(ident: str, body: dict) -> dict:
        try:
            return explainer_ideas.set_status(ident, str(body.get("status", "")))
        except KeyError:
            raise HTTPException(404, "idea not found") from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @router.get("/api/explainers/{ident}")
    def get_explainer(ident: str) -> dict:
        try:
            return explainer_jobs.get(ident)
        except KeyError:
            raise HTTPException(404, "explainer not found") from None

    @router.post("/api/explainers/{ident}/edit", status_code=202)
    def edit_explainer(ident: str, body: ExplainerEditRequest) -> dict:
        """Re-make one section (its line and/or its drawing) in the background; poll GET."""
        try:
            change = body.model_dump(exclude_unset=True)
            run = (lambda fn: gpu_work(fn, wait=True)) if change.get("line") else (lambda fn: fn())  # drawing = CPU
            return explainer_jobs.edit(ident, change, run)
        except KeyError:
            raise HTTPException(404, "explainer not found") from None
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @router.get("/api/explainers/{ident}/poster")
    def explainer_poster(ident: str) -> FileResponse:
        try:
            return FileResponse(explainer_jobs.poster(ident), media_type="image/jpeg")
        except KeyError:
            raise HTTPException(404, "no video yet") from None

    @router.get("/api/explainers/{ident}/video")
    def explainer_video(ident: str) -> FileResponse:
        try:
            path = explainer_jobs.folder(ident) / "explainer.mp4"
        except KeyError:
            raise HTTPException(404, "explainer not found") from None
        if not path.is_file():
            raise HTTPException(404, "not rendered yet")
        return FileResponse(path, media_type="video/mp4", filename=f"explainer-{ident}.mp4")

    @router.post("/api/explainers/{ident}/video/quality")
    def check_explainer_video(ident: str) -> dict:
        from ..quality import check_export

        return check_export(explainer_video(ident).path)

    return router
