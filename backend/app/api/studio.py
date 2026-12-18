"""Content Studio / Script → Short: scripts, themes, music, narration, storyboards, images, cuts."""

import json
import os
import re
import shutil
import time
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from ..clips import sfx
from ..config import settings
from ..create import animate, broll_plan, music, narration_review, script_short, storyboard, studio, themes, visuals
from ..models import (
    Job,
    RestoreScriptTake,
    SaveVisual,
    ScriptBrief,
    ScriptBrollPlanRequest,
    ScriptMusicGeneration,
    ScriptMusicPreview,
    ScriptMusicSuggestion,
    ScriptNarrationRequest,
    ScriptShortDraft,
    ScriptShortRequest,
    Segment,
    StudioLineEdit,
    StudioPublishRequest,
    ThemeAsset,
    ThemeMatchRequest,
    ThumbnailChoice,
    ThumbnailRequest,
    ToShortsRequest,
    VisualBatch,
)
from ..pipeline import comfy
from ..voice import chatterbox, kokoro
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    storyboard_jobs = s.storyboard_jobs
    studio_draft_jobs = s.studio_draft_jobs
    gpu_work = s.gpu_work
    gemma_review = s.gemma_review

    @router.get("/api/script-shorts")
    def list_script_shorts() -> dict:
        return {"items": script_short.recent(), "assets": script_short.assets(),
                "max_seconds": script_short.MAX_SECONDS, "image_generation": comfy.status(),
                "kokoro_voices": kokoro.voices() + chatterbox.voices(), "music_generation": music.available()}

    @router.get("/api/script-shorts/themes")
    def theme_library() -> dict:
        return {"items": themes.catalog()}

    @router.post("/api/script-shorts/themes")
    def save_theme_asset(body: ThemeAsset) -> dict:
        try:
            return themes.save(body)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @router.post("/api/script-shorts/themes/match")
    def match_theme(body: ThemeMatchRequest) -> dict:
        return gemma_review(lambda llm: themes.match(body, llm))

    @router.post("/api/script-shorts/write")
    def write_script(body: ScriptBrief) -> dict:
        return gemma_review(lambda llm: storyboard.draft(
            body.brief, llm, body.source_notes, landscape=body.aspect == "landscape",
        ))

    @router.post("/api/script-shorts/music/suggest")
    def suggest_script_music(body: ScriptMusicSuggestion) -> dict:
        return {"prompt": gemma_review(lambda llm: music.suggest(body.text, llm))}

    @router.post("/api/script-shorts/music", status_code=201)
    def generate_script_music(body: ScriptMusicGeneration) -> dict:
        return {"track": gpu_work(lambda: music.generate(body.prompt, body.duration))}

    @router.post("/api/script-shorts/music/preview")
    def preview_script_mix(body: ScriptMusicPreview) -> Response:
        try:
            mixed = script_short.preview_mix(body.preview_id, body.music, body.music_gain_db)
        except KeyError:
            raise HTTPException(404, "Narration preview expired. Regenerate it before previewing the mix.") from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        except RuntimeError as error:
            raise HTTPException(502, str(error)) from None
        return Response(mixed, media_type="audio/mp4", headers={"Cache-Control": "no-store"})

    @router.get("/api/sounds/music/{track}")
    def preview_music(track: str) -> FileResponse:
        path = sfx.music_path(track)
        if path is None:
            raise HTTPException(404, "Music track not found")
        return FileResponse(path)

    @router.post("/api/script-shorts/line")
    def edit_studio_line(body: StudioLineEdit) -> dict:
        lines = script_short.script_lines(body.text)
        replacement = body.replacement.strip()
        if body.line >= len(lines) or script_short.script_lines(replacement) != [replacement]:
            raise HTTPException(400, "Replace the scene opening with one narration line")
        lines[body.line] = replacement
        text = "\n".join(lines)
        if len(text) > 1200:
            raise HTTPException(400, "Keep the script under 1,200 characters")
        return {"text": text, "line": replacement}

    @router.post("/api/script-shorts/publish-copy")
    def suggest_studio_publish(body: StudioPublishRequest) -> dict:
        return gemma_review(lambda llm: studio.suggest_publish(body, llm))

    @router.post("/api/script-shorts/images")
    def generate_script_images(body: VisualBatch) -> dict:
        return {"images": gpu_work(lambda: visuals.generate(body.images))}

    @router.get("/api/script-shorts/drafts/{draft_id}/image-job")
    def storyboard_image_status(draft_id: str) -> dict:
        try:
            return {"job": storyboard_jobs.get(draft_id)}
        except KeyError:
            raise HTTPException(404, "Draft not found") from None

    @router.post("/api/script-shorts/drafts/{draft_id}/image-job", status_code=202)
    def queue_storyboard_images(draft_id: str, indexes: list[int]) -> dict:
        try:
            job = storyboard_jobs.submit(draft_id, indexes, lambda fn: gpu_work(fn, wait=True))
            return {"job": job}
        except KeyError:
            raise HTTPException(404, "Draft not found") from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/api/script-shorts/images/{ident}")
    def preview_script_image(ident: str) -> FileResponse:
        try:
            return FileResponse(visuals.image_path(ident), media_type="image/png")
        except KeyError:
            raise HTTPException(404, "Generated image not found") from None

    @router.post("/api/script-shorts/images/{ident}/reference")
    def describe_script_reference(ident: str) -> dict:
        return {"reference": gemma_review(lambda llm: themes.describe_reference(ident, llm))}

    @router.post("/api/script-shorts/images/{ident}/broll")
    def save_script_image(ident: str, body: SaveVisual) -> dict:
        if body.motion == "ai-motion":  # image-to-video on the GPU (animate.py)
            try:
                visuals.image_path(ident)
            except KeyError:
                raise HTTPException(404, "Generated image not found") from None
            result = gpu_work(lambda: animate.animate_many([(ident, body.prompt, body.seconds)],
                                                           engine=settings.motion_engine, aspect=body.aspect))[0]
            if "error" in result:
                raise HTTPException(502, result["error"])
            return {"id": result["asset"], "name": result["name"]}
        try:
            return visuals.save(ident, body.motion, body.aspect)
        except KeyError:
            raise HTTPException(404, "Generated image not found") from None
        except (OSError, RuntimeError) as error:
            raise HTTPException(502, str(error)) from None

    @router.post("/api/script-shorts/studio-jobs", status_code=202)
    def submit_studio_draft(body: ScriptBrief) -> dict:
        try:
            return studio_draft_jobs.submit(body, lambda fn: gemma_review(fn, wait=True))
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/api/script-shorts/studio-jobs/{ident}")
    def get_studio_draft_status(ident: str) -> dict:
        try:
            return studio_draft_jobs.get(ident)
        except KeyError:
            raise HTTPException(404, "Studio job not found") from None

    @router.get("/api/script-shorts/studio-jobs/{ident}/outputs")
    def list_studio_draft_outputs(ident: str) -> dict:
        try:
            return studio_draft_jobs.outputs(ident)
        except KeyError:
            raise HTTPException(404, "Studio job or draft not found") from None

    @router.get("/api/script-shorts/exports")
    def list_exports() -> dict:
        """Dashboard metadata only. Do not probe image models or load the B-roll library."""
        return {"items": [{k: row.get(k) for k in ("id", "title", "created", "draft_id")}
                          for row in script_short.recent()]}

    @router.get("/api/script-shorts/drafts")
    def list_script_drafts() -> dict:
        return {"items": script_short.drafts()}

    @router.post("/api/script-shorts/drafts")
    def save_script_draft(body: ScriptShortDraft) -> dict:
        return script_short.save_draft(body)

    @router.get("/api/script-shorts/narration/{ident}")
    def get_script_preview(ident: str) -> dict:
        try:
            return script_short.preview_view(ident)
        except KeyError:
            raise HTTPException(404, "Narration preview not found") from None

    @router.post("/api/script-shorts/narration/{ident}/lines/{line_id}/retake")
    def retake_script_line(ident: str, line_id: int, body: ScriptNarrationRequest) -> dict:
        return gpu_work(lambda: script_short.retake(ident, line_id, body))

    @router.get("/api/script-shorts/narration/{ident}/lines/{line_id}/audio")
    def script_line_audio(ident: str, line_id: int) -> Response:
        try:
            return Response(script_short.line_audio(ident, line_id), media_type="audio/wav")
        except KeyError:
            raise HTTPException(404, "This narration take is no longer available") from None

    @router.post("/api/script-shorts/narration/{ident}/lines/{line_id}/restore")
    def restore_script_line(ident: str, line_id: int, body: RestoreScriptTake) -> dict:
        return gpu_work(lambda: script_short.retake(ident, line_id, body, (body.take_preview_id, body.take_line)))

    @router.post("/api/script-shorts/narration")
    def preview_script_narration(body: ScriptNarrationRequest) -> dict:
        return gpu_work(lambda: script_short.preview(body))

    @router.get("/api/script-shorts/narration/{ident}/audio")
    def script_narration_audio(ident: str) -> FileResponse:
        try:
            return FileResponse(script_short.preview_file(ident), media_type="audio/wav")
        except KeyError:
            raise HTTPException(404, "Narration preview not found") from None

    @router.post("/api/script-shorts/broll-plan")
    def suggest_script_broll(body: ScriptBrollPlanRequest) -> dict:
        return {"scenes": gemma_review(lambda llm: broll_plan.plan(body.preview_id, body.assets, llm))}

    @router.post("/api/script-shorts/narration/{ident}/lines/{line_id}/suggest")
    def suggest_script_take(ident: str, line_id: int) -> dict:
        try:
            lines = script_short.preview_lines(ident)
        except KeyError:
            raise HTTPException(404, "Narration preview not found") from None
        if not 0 <= line_id < len(lines) or not lines[line_id].get("issues"):
            raise HTTPException(400, "Choose a flagged narration line")
        line = lines[line_id]
        return {"suggestion": gemma_review(
            lambda llm: narration_review.suggest(line["text"], line["spoken"], line["heard"], llm),
        )}

    @router.post("/api/script-shorts/preview-scene/{index}")
    def preview_script_scene(index: int, body: ScriptShortRequest) -> Response:
        video = gpu_work(lambda: script_short.preview_scene(body, index))
        return Response(video, media_type="video/mp4", headers={"Cache-Control": "no-store"})

    @router.post("/api/script-shorts/preview-cut")
    def preview_script_cut(body: ScriptShortRequest) -> Response:
        video, boundaries, token = gpu_work(lambda: script_short.preview_cut(body))
        headers = {"Cache-Control": "no-store", "X-Scene-Boundaries": ",".join(map(str, boundaries))}
        if token:
            headers["X-Cut-Token"] = token
        return Response(video, media_type="video/mp4", headers=headers)

    @router.post("/api/script-shorts/check-cut")
    def check_script_cut(body: ScriptShortRequest) -> dict:
        try:
            return script_short.check_cut(body)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/api/script-shorts", status_code=201)
    def create_script_short(body: ScriptShortRequest) -> dict:
        return gpu_work(lambda: script_short.create(body))

    def thumbs_root():
        return script_short.root().resolve() / "_thumbs"

    @router.post("/api/script-shorts/thumbnails")
    def thumbnail_choices(body: ThumbnailRequest) -> dict:
        """Thumbnails to compare side by side: the best frames × every title style, from the current full cut
        (play it first) or a finished export. CPU (face detection, the cutout), a few seconds."""
        if body.export:
            try:
                video = script_short.file(body.export, "short.mp4")
            except KeyError:
                raise HTTPException(404, "Export not found") from None
        else:
            video = script_short.cut_video(body.cut_token) if body.cut_token else None
            if video is None:
                raise HTTPException(409, "Play the full cut first: thumbnails are taken from it")
        ident = uuid.uuid4().hex[:12]
        root = thumbs_root()
        root.mkdir(parents=True, exist_ok=True)
        for old in sorted((d for d in root.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime)[:-8]:
            shutil.rmtree(old, ignore_errors=True)  # keep the last few comparisons
        try:
            options = studio.thumbnail_options(video, body.text.strip(), root / ident)
        except RuntimeError as error:
            raise HTTPException(422, str(error)) from None
        return {"id": ident, "options": [{**item, "url": f"/api/script-shorts/thumbnails/{ident}/{item['name']}"}
                                         for item in options]}

    @router.get("/api/script-shorts/thumbnails/{ident}/{name}")
    def thumbnail_file(ident: str, name: str) -> FileResponse:
        if not re.fullmatch(r"[0-9a-f]{12}", ident) or not re.fullmatch(r"\d-[a-z]+\.jpg", name):
            raise HTTPException(404, "Thumbnail not found")
        path = thumbs_root() / ident / name
        if not path.is_file():
            raise HTTPException(404, "Thumbnail not found")
        return FileResponse(path, headers={"Cache-Control": "no-store"})

    @router.post("/api/script-shorts/{ident}/thumbnail")
    def choose_export_thumbnail(ident: str, body: ThumbnailChoice) -> dict:
        """A finished export's YouTube thumbnail chosen again; the package zip is rebuilt with it."""
        try:
            video = script_short.file(ident, "short.mp4")
            script_short.file(ident, "youtube.txt")
        except KeyError:
            raise HTTPException(404, "This export has no YouTube package") from None
        folder = video.parent
        title = (folder / "youtube.txt").read_text(encoding="utf-8").split("\n", 1)[0]
        style = studio.write_thumbnail(video, body.cover_time, body.cover_text.strip() or title, body.cover_style,
                                       folder / "thumbnail.jpg")
        studio.rezip(folder)
        return {"style": style, "updated": time.time()}

    @router.post("/api/script-shorts/{ident}/to-shorts", response_model=Job, status_code=201)
    def export_to_shorts(ident: str, body: ToShortsRequest) -> Job:
        """A landscape export → a video job in the Shorts workflow: the script's own words as its transcript (no
        Whisper), its title, chapters and source credits in meta.json (posts list the sources, never credit your
        own video as someone else's clip). Selection, review and rendering then run as for any video."""
        try:
            found = script_short.shorts_source(ident)
        except KeyError:
            raise HTTPException(404, "Export not found") from None
        if found["aspect"] != "landscape" and (found["duration"] or 0) <= settings.max_clip_seconds:
            raise HTTPException(409, "This export already fits in one Short")
        job = s.store.create(f"{found['title']}.mp4", body.num_clips, body.mode, title=found["title"],
                             channel="ClipForge Studio")
        folder = s.store.dir(job.id)
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / "source.mp4"
        try:
            os.link(found["video"], source)  # same bytes, no copy
        except OSError:
            shutil.copyfile(found["video"], source)
        if found["segments"]:
            from ..clips import transcript_edit

            transcript_edit.save(folder, [Segment.model_validate(seg) for seg in found["segments"]])
        (folder / "meta.json").write_text(json.dumps(found["meta"], ensure_ascii=False, indent=1), encoding="utf-8")
        s.worker.submit(job.id, str(source))
        return job

    @router.get("/api/script-shorts/{ident}/files/{name}")
    def script_short_file(ident: str, name: str) -> FileResponse:
        try:
            return FileResponse(script_short.file(ident, name))
        except KeyError:
            raise HTTPException(404, "Script short file not found") from None

    @router.post("/api/script-shorts/{ident}/files/{name}/quality")
    def check_script_short_file(ident: str, name: str) -> dict:
        from ..quality import check_export

        return check_export(script_short_file(ident, name).path)

    return router
