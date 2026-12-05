"""A job's transcript: words and caption fixes, Hinglish script, scenes, waveform, vocabulary."""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..config import settings
from ..models import Job, ReplaceWords, ScriptChoice, Vocabulary, WordEdit
from ..pipeline import hinglish, scenes, source_archive, transcript_edit, vocabulary, waveform
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    store = s.store
    editable = s.editable
    mark_stale = s.mark_stale

    @router.get("/api/jobs/{job_id}/transcript")
    def get_transcript(job_id: str) -> list[dict]:
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        p = store.dir(job_id) / "transcript.json"
        if not p.exists():
            return []
        return [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in json.loads(p.read_text())]

    @router.get("/api/jobs/{job_id}/scenes")
    def get_scenes(job_id: str) -> dict:
        """What is on screen, scene by scene (scenes.json), for the Transcript step; mode "none" = no index yet."""
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        index = scenes.load(store.dir(job_id))
        if not index:
            return {"mode": "none", "scenes": []}
        return {"mode": index.mode, "reason": index.reason, "model": index.model,
                "scenes": [{"k": k, "start": x.start, "end": x.end, "t": x.t, "kind": x.kind,
                            "description": x.description}
                           for k, x in enumerate(index.scenes) if x.description]}

    @router.get("/api/jobs/{job_id}/scenes/{k}.jpg")
    def scene_thumb(job_id: str, k: int):
        """Scene k's keyframe (small JPEG) for the Transcript step."""
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        d = store.dir(job_id)
        index = scenes.load(d)
        f = scenes.thumb(d, d / "source.mp4", index, k) if index and (d / "source.mp4").is_file() else None
        if not f:
            raise HTTPException(404, "no thumbnail")
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})

    @router.get("/api/jobs/{job_id}/script")
    def get_script(job_id: str) -> dict:
        """Hindi transcripts: "devanagari" (can switch to Hinglish), "hinglish" (can switch back) or "" (n/a)."""
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        return {"state": hinglish.state(store.dir(job_id)), "default": settings.hinglish_default}

    @router.post("/api/jobs/{job_id}/script", response_model=Job)
    def set_script(job_id: str, body: ScriptChoice) -> Job:
        """Hindi transcript in Latin letters (Hinglish) or back to Devanagari. Captions/.srt/posts follow; rendered
        shorts are marked stale. Going back drops fixes made in Hinglish (the Devanagari original is restored)."""
        editable(job_id)
        d = store.dir(job_id)
        spans = hinglish.romanize(d) if body.hinglish else hinglish.back_to_native(d)
        job = store.update(job_id, hinglish=body.hinglish)
        return mark_stale(job_id, spans) if spans else job

    @router.get("/api/jobs/{job_id}/words")
    def get_words(job_id: str, start: float = 0.0, end: float = 1e9) -> list[dict]:
        """Transcript words in [start, end] with their address (seg, i) — for the caption editor."""
        if not store.get(job_id):
            raise HTTPException(404, "job not found")
        return transcript_edit.words_in(transcript_edit.load(store.dir(job_id)), start, end)

    @router.patch("/api/jobs/{job_id}/words", response_model=Job)
    def edit_word(job_id: str, body: WordEdit) -> Job:
        """Fix one misheard word (captions, .srt and post writing all use it)."""
        editable(job_id)
        try:
            span = transcript_edit.set_word(store.dir(job_id), body.seg, body.i, body.word)
        except KeyError:
            raise HTTPException(404, "word not found — reload the transcript") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return mark_stale(job_id, [span])

    @router.post("/api/jobs/{job_id}/transcript/replace")
    def replace_words(job_id: str, body: ReplaceWords) -> dict:
        """Replace a word or phrase everywhere in the transcript (dry_run: just count). remember=True also
        adds the replacement to the vocabulary, so future transcripts spell it right."""
        if body.dry_run:
            if not store.get(job_id):
                raise HTTPException(404, "job not found")
        else:
            editable(job_id)
        try:
            spans = transcript_edit.replace_all(store.dir(job_id), body.find, body.replace, dry_run=body.dry_run)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        job = store.get(job_id)
        if spans and not body.dry_run:
            job = mark_stale(job_id, spans)
            if body.remember:
                vocabulary.add(body.replace)
        return {"matches": len(spans), "job": None if body.dry_run else job.model_dump(mode="json")}

    @router.get("/api/vocabulary", response_model=Vocabulary)
    def get_vocabulary() -> Vocabulary:
        """Names and terms Whisper should know (used for new transcripts)."""
        return Vocabulary(terms=vocabulary.load())

    @router.put("/api/vocabulary", response_model=Vocabulary)
    def put_vocabulary(body: Vocabulary) -> Vocabulary:
        return Vocabulary(terms=vocabulary.save(body.terms))

    @router.get("/api/jobs/{job_id}/waveform")
    def get_waveform(job_id: str) -> dict:
        """Loudness levels (0-100, `rate` per second) of the whole source for the Pick timeline; cached."""
        if not store.get(job_id):
            raise HTTPException(404, "no source video yet")
        if (store.dir(job_id) / "waveform.json").is_file() or (store.dir(job_id) / "source.mp4").is_file():
            return waveform.load(store.dir(job_id))  # cached levels survive an archived source
        if source_archive.record(store.dir(job_id)):
            raise HTTPException(409, source_archive.RESTORE_HINT)
        raise HTTPException(404, "no source video yet")

    return router
