"""Video jobs: create (link / batch / upload), queue, retry and download recovery, events (SSE), learning mode, source
archive, files and the export pack.
"""
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import BinaryIO

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from ..clips import batch, capture, downloader_runtime, learn, source_archive
from ..clips.export import build_pack
from ..clips.library import video_key
from ..config import settings
from ..events import job_events
from ..files import atomic_output
from ..models import (
    BatchCreate,
    BatchLinks,
    Job,
    JobCreate,
    JobMode,
    JobStatus,
    PostLanguage,
    Purpose,
    Retry,
    Stage,
    WhisperChoice,
)
from .deps import SAFE_NAME, Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    store = s.store
    worker = s.worker
    library = s.library
    editable = s.editable

    @router.post("/api/jobs", response_model=Job, status_code=201)
    def create_job(body: JobCreate) -> Job:
        if not body.url.startswith(("http://", "https://")):
            raise HTTPException(400, "url must start with http(s)://")
        hinglish = settings.hinglish_default if body.hinglish is None else body.hinglish
        job = store.create(body.url, body.num_clips, body.mode, body.topic, hinglish=hinglish, title=body.title,
                           channel=body.channel, purpose=body.purpose, whisper_model=body.whisper_model,
                           post_language=body.post_language)
        worker.submit(job.id, body.url)
        return job

    @router.post("/api/batch/expand")
    def batch_expand(body: BatchLinks) -> dict:
        """Pasted links → the videos they stand for (playlists/channels listed, no download) + "done before"."""
        out = batch.expand(body.text)
        for v in out["videos"]:
            v["done"] = len(library.lookup(v["url"]))
        return out

    @router.post("/api/jobs/batch", status_code=201)
    def create_batch(body: BatchCreate) -> dict:
        """One job per link, same settings, queued in order — the single worker runs them one after another."""
        urls, seen = [], set()
        for u in (x.strip() for x in body.urls):
            if not u.startswith(("http://", "https://")):
                raise HTTPException(400, f"not a link: {u[:80]}")
            if video_key(u) not in seen:
                seen.add(video_key(u))
                urls.append(u)
        hinglish = settings.hinglish_default if body.hinglish is None else body.hinglish
        jobs = []
        for u in urls:
            known = body.info.get(u)
            job = store.create(u, body.num_clips, body.mode, body.topic, hinglish=hinglish,
                               title=known.title if known else "", channel=known.channel if known else "",
                               whisper_model=body.whisper_model, post_language=body.post_language)
            worker.submit(job.id, u)
            jobs.append(job)
        return {"jobs": jobs}

    @router.post("/api/jobs/upload", response_model=Job, status_code=201)
    def upload_job(file: UploadFile = File(...), num_clips: int = Form(5), mode: JobMode = Form(JobMode.review),
                   topic: str = Form("", max_length=200), hinglish: bool | None = Form(None),
                   purpose: Purpose = Form("create"), whisper_model: WhisperChoice | None = Form(None),
                   recorded: bool = Form(False), post_language: PostLanguage = Form("auto")) -> Job:
        filename = file.filename or "upload.mp4"

        def create_upload(source: BinaryIO) -> Job:
            job = store.create(filename, num_clips, mode, topic, title=Path(filename).stem,
                               hinglish=settings.hinglish_default if hinglish is None else hinglish, purpose=purpose,
                               whisper_model=whisper_model, post_language=post_language)
            d = store.dir(job.id)
            d.mkdir(parents=True, exist_ok=True)
            dest = d / "source.mp4"
            with dest.open("wb") as out:
                shutil.copyfileobj(source, out)
            worker.submit(job.id, str(dest))
            return job

        if not recorded:
            return create_upload(file.file)
        with TemporaryDirectory(prefix="clipforge-capture-") as folder:
            directory = Path(folder)
            source = directory / ("capture.mp4" if Path(filename).suffix.lower() == ".mp4" else "capture.webm")
            normalized = directory / "normalized.mp4"
            with source.open("wb") as out:
                shutil.copyfileobj(file.file, out)
            try:
                capture.normalize(source, normalized)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
            with normalized.open("rb") as result:
                return create_upload(result)

    @router.get("/api/jobs/{job_id}/learn")
    def get_learn(job_id: str) -> dict:
        """Study notes (learning mode); {"notes": null} until they're made."""
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        n = learn.load(store.dir(job_id))
        return {"notes": n.model_dump(mode="json") if n else None, "markdown": "notes.md" if n else None}

    @router.post("/api/jobs/{job_id}/learn", response_model=Job)
    def make_learn(job_id: str) -> Job:
        """Study notes for a job whose video is already here (shorts job or a learn job again): queued."""
        job = editable(job_id)
        if not (store.dir(job_id) / "source.mp4").is_file() and not source_archive.record(store.dir(job_id)):
            raise HTTPException(400, "no video in this job yet")
        return worker.submit_learn(job)  # an archived source is fetched again by ingest()

    recovery_lock = Lock()

    def failed_download(job_id: str) -> Job:
        job = store.get(job_id)
        if job is None:
            raise HTTPException(404, "job not found")
        if (job.status != JobStatus.failed or not downloader_runtime.is_youtube(job.source)
                or (job.stage != Stage.downloading and not job.download_failure) or job.clips):
            raise HTTPException(409, "This job is not waiting for YouTube download recovery")
        return job

    @router.get("/api/downloader")
    def downloader_status() -> dict:
        return downloader_runtime.status()

    @router.post("/api/downloader/rollback")
    def rollback_downloader() -> dict:
        try:
            return downloader_runtime.rollback()
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @router.post("/api/jobs/{job_id}/downloader-update", response_model=Job)
    def update_downloader_and_retry(job_id: str) -> Job:
        job = failed_download(job_id)
        if job.download_failure not in (None, "downloader"):
            raise HTTPException(409, "This download error does not indicate an outdated downloader")
        try:
            downloader_runtime.update(job.source)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return retry_job(job_id)

    @router.post("/api/jobs/{job_id}/recover-source", response_model=Job)
    def recover_download_from_file(job_id: str, file: UploadFile = File(...)) -> Job:
        with recovery_lock:
            job = failed_download(job_id)
            directory = store.dir(job_id)
            destination = directory / "source.mp4"
            filename = Path(file.filename or "upload.mp4").name
            with atomic_output(destination) as staged:
                with staged.open("wb") as out:
                    shutil.copyfileobj(file.file, out)
                try:
                    result = subprocess.run([
                        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
                        "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(staged),
                    ], capture_output=True, text=True, timeout=20)
                except (OSError, subprocess.TimeoutExpired) as error:
                    raise HTTPException(422, "Could not inspect the local video") from error
                if result.returncode or not result.stdout.strip():
                    raise HTTPException(422, "Choose a readable video file")
            job, _ = store.queue_job(job_id, (JobStatus.failed,), expected=job, source=filename,
                                     stage=Stage.queued, progress=0.0, message="Queued: local source")
            worker.submit(job.id, str(destination))
            return job

    @router.post("/api/jobs/{job_id}/retry", response_model=Job)
    def retry_job(job_id: str, body: Retry | None = None) -> Job:
        """Run a failed job again in its own folder: a finished download / transcript is reused, not redone.

        Optional body {"topic": "..."} changes the topic first ("" = none), e.g. after "No moments about X found".
        """
        from ..clips.highlights import clean_topic

        with recovery_lock:
            job = store.get(job_id)
            if not job:
                raise HTTPException(404, "job not found")
            if job.status != JobStatus.failed:
                raise HTTPException(409, "only failed jobs can be retried")
            if job.source.startswith(("http://", "https://")):
                source = job.source  # download() returns early if source.mp4 is already there
            else:
                upload = store.dir(job_id) / "source.mp4"
                if not upload.is_file():
                    raise HTTPException(409, "the uploaded video is gone — upload it again as a new job")
                source = str(upload)
            changes = {} if body is None or body.topic is None else {"topic": clean_topic(body.topic)}
            job, _ = store.queue_job(job_id, (JobStatus.failed,), expected=job, stage=Stage.queued, progress=0.0,
                                     message="Queued: retry", **changes)
            worker.submit(job_id, source)
            return job

    @router.get("/api/jobs", response_model=list[Job])
    def list_jobs() -> list[Job]:
        return store.list()

    def stream(request: Request, job_id: str | None = None) -> StreamingResponse:
        return StreamingResponse(job_events(store, request.is_disconnected, job_id), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.get("/api/events")
    def all_events(request: Request) -> StreamingResponse:
        """Live job updates (SSE): a snapshot of every job, then each change as it happens."""
        return stream(request)

    @router.get("/api/jobs/{job_id}/events")
    def events(job_id: str, request: Request) -> StreamingResponse:
        """Live updates for one job (SSE) — e.g. `curl -N localhost:8000/api/jobs/<id>/events`."""
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        return stream(request, job_id)

    @router.get("/api/jobs/{job_id}", response_model=Job)
    def get_job(job_id: str) -> Job:
        job = store.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        return job

    @router.delete("/api/jobs/{job_id}", status_code=204)
    def delete_job(job_id: str) -> None:
        job = store.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        waiting = job.status == JobStatus.queued and not job.clips  # never started: cancel it (worker skips it)
        if job.status in (JobStatus.queued, JobStatus.running) and not waiting:
            raise HTTPException(409, "job is busy — wait until it finishes before deleting it")
        store.delete(job_id)

    @router.post("/api/maintenance/archive-sources")
    def archive_sources(apply: bool = False) -> dict:
        """Drop the source video of finished YouTube jobs (source_archive.py); dry run unless ?apply=true.
        Goes through the server's own store so its in-memory jobs carry source_archived."""
        items, freed = [], 0
        for job in store.list():
            job_dir = store.dir(job.id)
            reason = source_archive.eligible(job, job_dir)
            size = (job_dir / "source.mp4").stat().st_size if (job_dir / "source.mp4").is_file() else 0
            if not reason and apply:
                freed += source_archive.archive(job, job_dir)
                store.update(job.id, source_archived=True)
            elif not reason:
                freed += size
            items.append({"id": job.id, "source": job.source, "bytes": size, "archived": not reason and apply,
                          "kept_because": reason})
        return {"applied": apply, "freed_bytes": freed, "jobs": items}

    @router.post("/api/jobs/{job_id}/source/restore", response_model=Job)
    def restore_source(job_id: str) -> Job:
        """Queue a re-download of a source video removed to save space (source_archive.py)."""
        job = editable(job_id)
        if not source_archive.record(store.dir(job_id)):
            raise HTTPException(409, "this job's source video is already here")
        return worker.submit_restore(job)

    @router.get("/api/jobs/{job_id}/export.zip")
    def export_pack(job_id: str) -> FileResponse:
        job = store.get(job_id)
        if not job or job.status != JobStatus.done:
            raise HTTPException(404, "finished job not found")
        path = build_pack(job, store.dir(job_id))
        return FileResponse(path, media_type="application/zip", filename=path.name)

    @router.get("/api/jobs/{job_id}/files/{name}")
    def get_file(job_id: str, name: str) -> FileResponse:
        if not SAFE_NAME.match(name) or not store.get(job_id):
            raise HTTPException(404, "not found")
        path = store.dir(job_id) / name
        if not path.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(path)

    @router.post("/api/jobs/{job_id}/files/{name}/quality")
    def check_get_file(job_id: str, name: str) -> dict:
        from ..quality import check_export

        return check_export(get_file(job_id, name).path)

    return router
