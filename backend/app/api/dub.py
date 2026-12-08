"""Replace voice per short (dub.py), batch narration, export previews and local B-roll placements."""
import logging
import subprocess
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import BinaryIO

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from ..create import broll
from ..jobs import GPU_LOCK
from ..models import (
    BrollPlacement,
    Clip,
    DubBatchDraft,
    DubEdit,
    DubGenerate,
    DubScript,
    ExportPreviewRange,
    Job,
    NarrationBatch,
    NarrationItem,
    NarrationOptions,
    NarrationQueue,
)
from ..pipeline import scenes
from ..pipeline.content import clip_text
from ..pipeline.reframe import visible_speaker_turns
from ..pipeline.render import render_clip
from ..voice import dub, speakers, tts
from ..voice.ambience import available as ambience_available
from .deps import Services, voice_or_404

log = logging.getLogger(__name__)


def router(s: Services) -> APIRouter:
    router = APIRouter()
    store = s.store
    worker = s.worker
    llm_factory = s.llm_factory
    gpu_work = s.gpu_work
    review_dub_take = s.review_dub_take
    editable = s.editable
    clip_of = s.clip_of
    source_of = s.source_of
    segs_of = s.segs_of

    dub_lock = Lock()

    @router.get("/api/narration/options")
    def narration_options() -> dict:
        return {"ambience_available": ambience_available()}

    @router.post("/api/jobs/{job_id}/dub/batch", response_model=Job, status_code=202)
    def queue_narration(job_id: str, body: NarrationQueue) -> Job:
        job = editable(job_id)
        if body.ambience and not ambience_available():
            raise HTTPException(400, "Install Demucs to keep source ambience")
        clips = {clip.index: clip for clip in job.clips}
        if not body.duration_overrides.keys() <= set(body.clips):
            raise HTTPException(400, "Duration overrides must refer to selected shorts")
        items = {}
        for index in dict.fromkeys(body.clips):
            if index not in clips:
                raise HTTPException(404, f"Short {index} was not found")
            duration = body.duration_for(index)
            if (duration.pacing == "smart" and duration.smart_max_seconds is not None
                    and clips[index].duration > duration.smart_max_seconds + 1e-6):
                raise HTTPException(400, f"Short {index} exceeds the Smart duration limit. Trim it or raise the limit.")
            try:
                dub.activation_script(store.dir(job_id), clips[index])
            except ValueError as e:
                raise HTTPException(400, f"Short {index}: {e}") from None
            items[index] = NarrationItem()
        batch = NarrationBatch(items=items, restore=job.status, **body.model_dump(exclude={"clips"}))
        return worker.submit_narration(job, batch)

    @router.post("/api/jobs/{job_id}/dub/batch/retry", response_model=Job, status_code=202)
    def retry_narration(job_id: str) -> Job:
        job = editable(job_id)
        batch = job.narration
        if batch is None or not any(item.status == "failed" for item in batch.items.values()):
            raise HTTPException(400, "No failed narrations to retry")
        items = {index: NarrationItem() if item.status == "failed" else item for index, item in batch.items.items()}
        return worker.submit_narration(job, batch.model_copy(update={"items": items, "restore": job.status}))

    @router.post("/api/jobs/{job_id}/clips/{index}/export-preview")
    def export_preview(job_id: str, index: int, body: ExportPreviewRange | None = None) -> dict:
        editable(job_id)
        if not GPU_LOCK.acquire(timeout=2):
            raise HTTPException(409, "The renderer is busy. Try again when the current job finishes.")
        try:
            editable(job_id)
            _, clip = clip_of(job_id, index)
            interval = body or ExportPreviewRange()
            copy = clip.model_copy(deep=True)
            automatic = interval.timing == "automatic"
            if automatic:  # the same short without your scene anchors, beside the current one
                copy.options = copy.options.model_copy(update={"dub_anchors": []})
            file = render_clip(source_of(job_id), copy, segs_of(job_id), store.dir(job_id), preview=True,
                               preview_range=(interval.start, interval.length),
                               preview_name=".auto" if automatic else "")
            return {"file": file}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except RuntimeError as e:
            raise HTTPException(502, str(e)) from None
        finally:
            GPU_LOCK.release()

    @router.get("/api/jobs/{job_id}/clips/{index}/dub/timing")
    def dub_timing(job_id: str, index: int) -> dict:
        """Scene-aware pacing with and without the manual anchors: where each scene cut lands in the short."""
        _, clip = clip_of(job_id, index)
        if not clip.options.dub or clip.options.dub_pacing != "scene":
            raise HTTPException(409, "Timing versions are for scene-aware pacing of a replaced voice")
        return dub.compare_timing(store.dir(job_id), clip)

    def attach_broll(job_id: str, index: int, stream: BinaryIO) -> Job:
        editable(job_id)
        if not GPU_LOCK.acquire(timeout=2):
            raise HTTPException(409, "The renderer is busy. Try again when the current job finishes.")
        try:
            editable(job_id)
            _, clip = clip_of(job_id, index)
            asset = uuid.uuid4().hex[:12]
            directory = store.dir(job_id)
            duration = clip.duration if clip.options.dub else clip.duration - clip.cut_seconds
            if clip.options.dub and clip.options.dub_pacing != "source":
                duration = dub.output_duration(directory, clip)
            broll.next_slot(clip.options.cutaways(), duration)  # reject before copying a potentially large file
            footage = broll.save(directory, index, stream, asset)
            try:
                def attach(current: Clip) -> None:
                    placements = current.options.cutaways()
                    start, end = broll.next_slot(placements, duration)
                    placement = BrollPlacement(start=start, end=end, asset=asset,
                                               revision=footage.stat().st_mtime_ns // 1_000_000)
                    current.options = current.options.model_copy(update={"broll": None,
                                                                         "brolls": [*placements, placement]})
                    current.stale = bool(current.file)

                return store.update_clip(job_id, clip.index, attach)
            except Exception:
                footage.unlink(missing_ok=True)
                raise
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        finally:
            GPU_LOCK.release()

    @router.post("/api/jobs/{job_id}/clips/{index}/broll", response_model=Job)
    def upload_broll(job_id: str, index: int, file: UploadFile = File(...)) -> Job:
        return attach_broll(job_id, index, file.file)

    @router.get("/api/jobs/{job_id}/clips/{index}/broll/suggestions")
    def suggest_broll(job_id: str, index: int) -> dict:
        _, clip = clip_of(job_id, index)
        directory = store.dir(job_id)
        segs = segs_of(job_id) if (directory / "transcript.json").is_file() else []
        script = dub.load(directory, index) if clip.options.dub else None
        speech = " ".join(line.text for line in script.lines if clip.start <= line.start < clip.end) if script else ""
        scene_index = scenes.load(directory)
        picture = " ".join(scene.description for scene in scene_index.scenes
                           if scene.start < clip.end and scene.end > clip.start) if scene_index else ""
        primary = " ".join([clip.title, clip.hook, *clip.keywords])
        return {"directory": str(broll.library_root()),
                "items": broll.suggest(primary, f"{speech or clip_text(segs, clip)} {picture}")}

    def broll_asset(asset_id: str) -> Path:
        asset = broll.library_assets().get(asset_id)
        if asset is None:
            raise HTTPException(404, "Local B-roll file not found")
        return asset[0]

    @router.get("/api/broll/assets/{asset_id}")
    def preview_broll_asset(asset_id: str) -> FileResponse:
        return FileResponse(broll_asset(asset_id), media_type="video/mp4")

    @router.post("/api/jobs/{job_id}/clips/{index}/broll/use/{asset_id}", response_model=Job)
    def use_broll_asset(job_id: str, index: int, asset_id: str) -> Job:
        editable(job_id)
        try:
            with broll_asset(asset_id).open("rb") as stream:
                return attach_broll(job_id, index, stream)
        except FileNotFoundError:
            raise HTTPException(404, "Local B-roll file not found") from None

    @router.post("/api/jobs/{job_id}/dub/drafts")
    def draft_dubs(job_id: str, body: DubBatchDraft) -> dict:
        job = editable(job_id)
        voice = voice_or_404(body.voice)
        try:
            prompt = tts.prompt_for(voice, body.version)
        except KeyError:
            raise HTTPException(400, "Choose a voice with an available build") from None
        prompt_name = prompt.relative_to(tts.voice_dir(body.voice)).as_posix()
        version = next(build["version"] for build in voice["builds"] if build.get("prompt") == prompt_name)
        eligible = {clip.index: clip for clip in job.clips if clip.approved and not clip.visual}
        if not set(body.clips) <= eligible.keys():
            raise HTTPException(400, "Select approved clips with dialogue")
        d = store.dir(job_id)
        segs = segs_of(job_id)
        previous = {index: dub.load(d, index) for index in dict.fromkeys(body.clips)}
        drafts = []
        for index, saved in previous.items():
            clip = eligible[index]
            script = saved.model_copy(deep=True) if saved else dub.draft(segs, clip)
            if not any(clip.start <= line.start < clip.end and line.text.strip() for line in script.lines):
                raise HTTPException(400, f"Short {index} has no narration lines in its current range")
            drafts.append((clip, dub.edit(script, body.voice, version)))

        if body.mode in ("rewrite", "compact"):
            def rewrite():
                llm = llm_factory()
                try:
                    for clip, script in drafts:
                        dub.narration_rewrite(script, clip, llm, compact=body.mode == "compact")
                finally:
                    llm.unload()

            gpu_work(rewrite)
        with dub_lock:
            if editable(job_id) is not job or any(dub.load(d, index) != saved for index, saved in previous.items()):
                raise HTTPException(409, "The clips or scripts changed while preparing drafts. Try again.")
            for _, script in drafts:
                dub.save(d, script)
        return {"clips": [clip.index for clip, _ in drafts]}

    @router.get("/api/jobs/{job_id}/clips/{index}/dub")
    def get_dub(job_id: str, index: int) -> dict:
        """The clip's Replace-voice script — saved, or a draft of its sentences as said now."""
        _, clip = clip_of(job_id, index)
        script = dub.load(store.dir(job_id), index)
        saved = script is not None
        segs = segs_of(job_id)
        script = script or dub.draft(segs, clip)
        dictionary = dub.pronunciation_dictionary()
        spoken = {line.i: dub.spoken_text(script, line, dictionary) for line in script.lines}
        paces = {(vid, version): dub.voice_pace(DubScript(clip=index, voice=vid, version=version))
                 for vid, version in {dub.line_voice(script, line) for line in script.lines}}
        return {"saved": saved, "script": script.model_dump(mode="json"),
                "spoken_texts": spoken, "line_paces": {ln.i: paces[dub.line_voice(script, ln)]
                                                      for ln in script.lines},
                "stale": [ln.i for ln in script.lines if clip.start <= ln.start < clip.end
                          and dub.stale(script, ln, dictionary)] if script.voice else [],
                "max_rate": dub.MAX_RATE, "warnings": dub.script_warnings(segs, clip, script),
                "voice_pace": dub.voice_pace(script), "take_issues": dub.take_issues(script, dictionary)}

    @router.put("/api/jobs/{job_id}/clips/{index}/dub")
    def put_dub(job_id: str, index: int, body: DubEdit) -> dict:
        """Choose the voice/version and edit the lines (nothing is generated yet)."""
        editable(job_id)
        _, clip = clip_of(job_id, index)
        d = store.dir(job_id)
        if body.voice:
            try:
                tts.load(body.voice)
            except (KeyError, ValueError):
                raise HTTPException(404, "voice not found") from None
        for vid in set(body.line_voices.values()) | set(body.speaker_voices.values()):
            if vid:
                voice_or_404(vid)
        if (any(len(key) > 40 for key in body.speaker_voices)
                or any(len(value.strip()) > 40 for value in body.speakers.values())):
            raise HTTPException(400, "Speaker names must be at most 40 characters")
        with dub_lock:
            editable(job_id)
            script = None if body.reset else dub.load(d, index)
            script = script or dub.draft(segs_of(job_id), clip)
            current = {line.i: line.text for line in script.lines}
            speakers = {line.i: line.speaker for line in script.lines}
            if any(speakers.get(i) != speaker for i, speaker in body.expected_speakers.items()):
                raise HTTPException(409, "Speaker labels changed. Request new suggestions.")
            if any(current.get(i) != text for i, text in body.expected_texts.items()):
                raise HTTPException(409, "The line changed after this suggestion. Request a new suggestion.")
            for line in script.lines:
                if line.i in body.speakers:
                    line.speaker = body.speakers[line.i].strip()
                if line.i in body.line_voices:
                    line.voice_override = body.line_voices[line.i]
            for speaker, vid in body.speaker_voices.items():
                if vid:
                    script.speaker_voices[speaker] = vid
                else:
                    script.speaker_voices.pop(speaker, None)
            if len(script.speaker_voices) > 30:
                raise HTTPException(400, "Use up to 30 speaker assignments")
            dub.save(d, dub.edit(script, body.voice, body.version, body.texts))
        return get_dub(job_id, index)

    @router.get("/api/jobs/{job_id}/clips/{index}/dub/lines/{line_id}/source-audio")
    def dub_source_line(job_id: str, index: int, line_id: int) -> Response:
        _, clip = clip_of(job_id, index)
        script = dub.load(store.dir(job_id), index) or dub.draft(segs_of(job_id), clip)
        line = next((ln for ln in script.lines if ln.i == line_id and clip.start <= ln.start < clip.end), None)
        if line is None or line.end <= line.start:
            raise HTTPException(404, "Source line not found")
        try:
            audio = dub.source_line_audio(source_of(job_id), line.start, min(clip.end, line.end))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    @router.post("/api/jobs/{job_id}/clips/{index}/dub/speaker-suggestions")
    def suggest_dub_speakers(job_id: str, index: int) -> dict:
        editable(job_id)
        _, clip = clip_of(job_id, index)
        script = dub.load(store.dir(job_id), index) or dub.draft(segs_of(job_id), clip)
        source = source_of(job_id)
        try:
            turns = visible_speaker_turns(source, clip.start, clip.end)
        except (OSError, ImportError, RuntimeError, ValueError) as error:
            if not speakers.available():
                raise HTTPException(422, "Could not analyze visible speakers for this clip") from error
            turns = []  # off-camera / no faces: the voice alone
        face = dub.suggest_speakers(script, clip.start, clip.end, turns)
        found, sources = face, {i: "face" for i in face}
        if speakers.available():  # who speaks, by voice: off-camera dialogue, cuts between people
            lines = [(ln.i, ln.start, min(ln.end, clip.end)) for ln in script.lines
                     if not ln.speaker and ln.text.strip() and clip.start <= ln.start < clip.end]
            try:
                found, sources = speakers.suggest(source, lines, face)
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                log.warning("Voice-based speaker suggestions failed: %s", error)
        return {"speakers": found, "sources": sources,
                "expected_texts": {ln.i: ln.text for ln in script.lines if ln.i in found}}

    @router.post("/api/jobs/{job_id}/clips/{index}/dub/lines/{line_id}/review-take")
    def suggest_dub_take(job_id: str, index: int, line_id: int) -> dict:
        _, clip = clip_of(job_id, index)
        script = dub.load(store.dir(job_id), index)
        if not script or not any(ln.i == line_id and clip.start <= ln.start < clip.end for ln in script.lines):
            raise HTTPException(404, "Narration line not found")
        return review_dub_take(script, line_id)

    @router.post("/api/jobs/{job_id}/clips/{index}/dub/lines/{line_id}/suggest")
    def suggest_dub_line(job_id: str, index: int, line_id: int, shorten: bool = False) -> dict:
        def propose():
            editable(job_id)
            _, clip = clip_of(job_id, index)
            segs = segs_of(job_id)
            script = dub.load(store.dir(job_id), index) or dub.draft(segs, clip)
            if not shorten and line_id not in dub.script_warnings(segs, clip, script):
                raise ValueError("This line no longer needs a suggested fix")
            line = next((line for line in script.lines if line.i == line_id and line.text.strip()
                         and clip.start <= line.start < clip.end), None)
            if line is None:
                raise ValueError("This narration line is no longer in the short")
            llm = llm_factory()
            try:
                text = dub.suggest_shorter(line, llm) if shorten else dub.suggest_repair(segs, script, line, llm)
                return {"original": line.text, "text": text}
            finally:
                llm.unload()

        return gpu_work(propose)

    @router.post("/api/jobs/{job_id}/clips/{index}/dub/generate")
    def generate_dub(job_id: str, index: int, body: DubGenerate | None = None) -> dict:
        """Speak the lines that need it (or just `lines`) in the chosen voice and lay out the dub track.
        A short rendered with it is marked to re-render."""
        d = store.dir(job_id)

        def generate():
            editable(job_id)
            _, clip = clip_of(job_id, index)
            activate = bool(body and body.activate)
            script = dub.activation_script(d, clip) if activate else dub.load(d, index)
            if script is None:
                raise ValueError("choose a voice first")
            if activate and body.lines is not None:
                raise ValueError("Generate all narration lines before using this voice in the short")
            script = dub.save(d, dub.generate(d, script, clip, body.lines if body else None))

            def use_voice(c: Clip) -> None:
                if activate:
                    c.options = c.options.model_copy(update={"dub": True})
                if c.file and c.options.dub:
                    c.stale = True

            if activate or clip.options.dub:
                store.update_clip(job_id, index, use_voice)

        def locked_generate():
            with dub_lock:
                generate()

        gpu_work(locked_generate)
        return get_dub(job_id, index)

    @router.post("/api/jobs/{job_id}/clips/{index}/dub/preview")
    def preview_dub(job_id: str, index: int, body: NarrationOptions | None = None) -> dict:
        editable(job_id)
        clip_of(job_id, index)
        d = store.dir(job_id)
        with TemporaryDirectory(prefix=".dub-preview-", dir=d) as folder:
            staged = Path(folder)

            def generate():
                editable(job_id)
                _, clip = clip_of(job_id, index)
                if body is not None:
                    clip = clip.model_copy(update={"options": clip.options.model_copy(
                        update={"dub_pacing": body.pacing, "dub_smart_max_seconds": body.smart_max_seconds})})
                script = dub.load(d, index)
                if not script or not script.voice:
                    raise ValueError("Choose a voice before previewing")
                line = next((ln for ln in script.lines
                             if clip.start <= ln.start < clip.end and ln.text.strip()), None)
                if line is None:
                    raise ValueError("There are no narration lines in the current clip range")
                sample = script.model_copy(deep=True)
                for other in sample.lines:
                    other.file, other.seconds = None, None
                sample = dub.generate(staged, sample, clip, [line.i], learn_pace=False)
                return clip, sample

            clip, sample = gpu_work(generate)
            try:
                file = dub.preview(d, staged, clip, sample)
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
            except RuntimeError as e:
                raise HTTPException(502, str(e)) from None
        return {"file": file.name}

    @router.delete("/api/jobs/{job_id}/clips/{index}/dub")
    def delete_dub(job_id: str, index: int) -> Job:
        """Back to the original voice: the script and its audio go; a short using it is marked to re-render."""
        editable(job_id)
        _, clip = clip_of(job_id, index)
        d = store.dir(job_id)

        def off(c: Clip) -> None:
            if c.options.dub:
                c.options = c.options.model_copy(update={"dub": None})
                c.stale = bool(c.file)
        with dub_lock:
            editable(job_id)
            for f in d.glob(f"dub_{index}_*.wav"):
                f.unlink(missing_ok=True)
            for f in (d / f"dub_{index}.wav", d / f"dub_{index}.preview.mp4", dub.path(d, index)):
                f.unlink(missing_ok=True)
            return store.update_clip(job_id, index, off)

    return router
