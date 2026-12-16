"""FastAPI app = the composition root. Run: uvicorn app.main:app --reload --port 8000 (from backend/).

create_app() builds the long-lived objects once (job store, worker, library, watched folder, the one background
queue and the job classes that use it), bundles them in api.deps.Services, and mounts one router per area
(app/api/<area>.py). Nothing is built at import: `app` is created on first access (uvicorn's `app.main:app` still
works), so importing this module — tests do, during collection — never touches backend/data.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import diagnostics, ui
from .activity import Queue
from .api import (
    activity,
    brand,
    characters,
    clips,
    content,
    daily_dose,
    discover,
    dub,
    explainers,
    jobs,
    medium_drafts,
    release_watch,
    revoice,
    showcase,
    stories,
    studio,
    system,
    teen_taal,
    transcript,
    voices,
)
from .api.deps import Services
from .clips.library import Library
from .clips.watch import Watcher
from .config import settings
from .create import character_studio
from .create.explainer_jobs import ExplainerJobs
from .create.story_job import StoryJobs
from .create.storyboard_jobs import StoryboardJobs
from .create.studio_jobs import StudioDraftJobs
from .jobs import JobStore, QueueConflict, Worker
from .models import JobStatus
from .pipeline.llm import OllamaClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Mount order = matching order: keep it (a later router never shadows an earlier one's paths today, and the route
# test compares every path's handler).
AREAS = (system, brand, voices, activity, studio, stories, explainers, characters, revoice, showcase, release_watch,
         teen_taal, daily_dose, medium_drafts,
         jobs, transcript, clips, content, dub, discover)


def create_app(pipeline=None, start_worker: bool = True, llm_factory=OllamaClient, steps=None) -> FastAPI:
    diagnostics.install_log()  # data/logs/clipforge.log: what "Report a problem" packs
    store = JobStore(settings.data_dir)
    worker = Worker(store, pipeline, steps, llm_factory=llm_factory)
    library = Library(store, fetch_meta=settings.library_fetch_meta)
    store.listeners.append(library.touch)
    background = Queue()
    services = Services(
        store=store, worker=worker, library=library, watcher=Watcher(store, worker.submit), llm_factory=llm_factory,
        background=background, storyboard_jobs=StoryboardJobs(queue=background),
        studio_draft_jobs=StudioDraftJobs(queue=background), story_jobs=StoryJobs(queue=background),
        character_tasks=character_studio.Tasks(queue=background), explainer_jobs=ExplainerJobs(queue=background))

    services.story_jobs.runner = lambda fn: services.gpu_work(fn, wait=True)  # planned edits ("tonight")

    for job in store.waiting():  # a batch queued before a restart carries on, in the same order
        src = services.source_for(job)
        if src:
            worker.submit(job.id, src)
        else:
            store.update(job.id, status=JobStatus.failed, error="Interrupted by server restart (upload incomplete)")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        teen_taal.recover_interrupted()
        if start_worker:
            worker.start()
            library.start()
            services.watcher.start()
            services.story_jobs.start_clock()
        yield
        services.watcher.stop()

    app = FastAPI(title="ClipForge", version="0.1.0", lifespan=lifespan)
    app.state.store, app.state.worker, app.state.library = store, worker, library
    app.state.watcher, app.state.services = services.watcher, services

    @app.exception_handler(QueueConflict)
    async def queue_conflict(_: Request, error: QueueConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(error)})

    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                       allow_methods=["*"], allow_headers=["*"])
    for area in AREAS:
        app.include_router(area.router(services))
    ui.mount(app, settings.ui_dir)  # after the areas: only "/" and "/assets", never an /api path
    return app


def __getattr__(name: str):
    """`app` is built on first access (uvicorn app.main:app), never at import."""
    if name == "app":
        built = globals()["app"] = create_app()
        return built
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
