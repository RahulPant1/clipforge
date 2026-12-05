"""Voice Library (Qwen3-TTS cloning): voices, recordings, builds, samples, pronunciations."""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..config import settings
from ..models import (
    CompareRequest,
    DubLine,
    DubScript,
    PronunciationDictionary,
    RecordingEdit,
    SpeakRequest,
    VoiceBuild,
    VoiceCreate,
    VoiceUpdate,
)
from ..pipeline import dub, tts
from .deps import SAFE_NAME, Services, voice_or_404


def router(s: Services) -> APIRouter:
    router = APIRouter()
    gpu_work = s.gpu_work

    tts_state: dict = {}

    @router.get("/api/tts/status")
    def tts_status(refresh: bool = False) -> dict:
        """Is the TTS env installed and can it use the GPU? (checked once, then cached; ?refresh=true re-checks)"""
        if refresh or "v" not in tts_state:
            tts_state["v"] = tts.status()
        return tts_state["v"]

    @router.get("/api/voices")
    def list_voices() -> dict:
        return {"voices": tts.all_voices(), "styles": list(tts.STYLES), "max_recordings": tts.MAX_RECORDINGS,
                "outlier_gap": tts.OUTLIER_GAP, "model": settings.tts_model, "languages": list(tts.LANGUAGES),
                "sample_text": settings.tts_sample_text}

    @router.post("/api/voices", status_code=201)
    def create_voice(body: VoiceCreate) -> dict:
        try:
            return tts.create(body.name, body.description, body.consent)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.patch("/api/voices/{vid}")
    def update_voice(vid: str, body: VoiceUpdate) -> dict:
        """Rename / describe / set the default language (no rebuild needed)."""
        voice_or_404(vid)
        try:
            return tts.update_profile(vid, body.model_dump(exclude_none=True))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.delete("/api/voices/{vid}")
    def delete_voice(vid: str) -> dict:
        voice_or_404(vid)
        tts.delete(vid)
        return {"ok": True}

    @router.post("/api/voices/{vid}/recordings")
    def add_voice_recordings(vid: str, files: list[UploadFile] = File(...), style: str = Form("")) -> dict:
        """Your recordings (any audio/video, several at once): cleaned, split if long, transcribed by Whisper."""
        voice_or_404(vid)
        data = [(f.filename or "audio", f.file.read(tts.MAX_UPLOAD + 1)) for f in files[:20]]
        if any(len(b) > tts.MAX_UPLOAD for _, b in data):
            raise HTTPException(413, f"each file must be under {tts.MAX_UPLOAD // 2**20} MB")
        return gpu_work(lambda: tts.add_recordings(vid, data, style))

    @router.patch("/api/voices/{vid}/recordings/{file}")
    def edit_voice_recording(vid: str, file: str, body: RecordingEdit) -> dict:
        voice_or_404(vid)
        try:
            return tts.edit_recording(vid, file, body.model_dump(exclude_none=True))
        except KeyError:
            raise HTTPException(404, "recording not found") from None

    @router.delete("/api/voices/{vid}/recordings/{file}")
    def delete_voice_recording(vid: str, file: str) -> dict:
        voice_or_404(vid)
        return tts.remove_recording(vid, file)

    @router.post("/api/voices/{vid}/build")
    def build_voice(vid: str, body: VoiceBuild | None = None) -> dict:
        """Your voice from every used recording (averaged speaker embedding + the best clip's delivery)."""
        voice_or_404(vid)
        return gpu_work(lambda: tts.build(vid, (body.style if body else "") or "",
                                          (body.sample_text if body else "") or None))

    @router.post("/api/voices/{vid}/speak")
    def speak_voice(vid: str, body: SpeakRequest) -> dict:
        """Any text in your voice → a wav in the voice's samples (first call downloads the model, ~4 GB)."""
        voice_or_404(vid)
        script = DubScript(clip=0, voice=vid, version=body.version)
        spoken = dub.spoken_text(script, DubLine(i=0, start=0, end=0, original=body.text, text=body.text))
        out = gpu_work(lambda: tts.speak(vid, [spoken], body.language or None, version=body.version))
        return {**out[0], "voice": tts.load(vid)}

    @router.get("/api/pronunciations")
    def get_pronunciations() -> PronunciationDictionary:
        return dub.pronunciation_dictionary()

    @router.put("/api/pronunciations")
    def put_pronunciations(body: PronunciationDictionary) -> PronunciationDictionary:
        saved_scopes = {alias.voice for alias in dub.pronunciation_dictionary().aliases}
        for vid in {alias.voice for alias in body.aliases if alias.voice} - saved_scopes:
            voice_or_404(vid)
        dub.save_pronunciation_dictionary(body)
        return body

    @router.post("/api/voices/{vid}/pace")
    def calibrate_voice(vid: str, version: int | None = None) -> dict:
        voice_or_404(vid)
        return gpu_work(lambda: dub.calibrate_pace(vid, version))

    @router.post("/api/voices/{vid}/compare")
    def compare_voice(vid: str, body: CompareRequest) -> dict:
        """The same sentence in two versions of the voice (one model load) — hear what a rebuild changed."""
        voice_or_404(vid)
        return {"items": gpu_work(lambda: tts.compare(vid, body.text, body.versions, body.language or None))}

    @router.get("/api/voices/{vid}/audio/{kind}/{name}")
    def voice_audio(vid: str, kind: str, name: str):
        if kind not in ("recordings", "samples") or not SAFE_NAME.match(name):
            raise HTTPException(404, "not found")
        voice_or_404(vid)
        f = tts.voice_dir(vid) / kind / name
        if not f.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(f, media_type="audio/wav")

    return router
