"""Re-voice an uploaded recording in a Voice Library voice (revoice.py)."""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..models import DubEdit, DubGenerate, SentencePickup, SentencePickups, VoiceConvert
from ..voice import convert, dub, revoice
from .deps import SAFE_NAME, Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    gpu_work = s.gpu_work
    review_dub_take = s.review_dub_take

    def revoice_view(rid: str) -> dict:
        try:
            m, sc = revoice.meta(rid), revoice.script(rid)
        except (KeyError, ValueError):
            raise HTTPException(404, "recording not found") from None
        return {**m, "script": sc.model_dump(mode="json"), "convert_problem": convert.available(),
                "stale": [ln.i for ln in sc.lines if dub.stale(sc, ln)] if sc.voice else [],
                "max_rate": dub.MAX_RATE, "take_issues": dub.take_issues(sc, dub.pronunciation_dictionary())}

    @router.get("/api/revoice")
    def list_revoice() -> dict:
        return {"items": revoice.all_items(), "max_seconds": revoice.MAX_SECONDS}

    @router.post("/api/revoice", status_code=201)
    def create_revoice(file: UploadFile = File(...), name: str = Form("", max_length=80),
                       recorded: bool = Form(False)) -> dict:
        """Your narration (audio or video, ≤ MAX_SECONDS): saved and transcribed into sentences you can edit."""
        data = file.file.read(revoice.MAX_UPLOAD + 1)
        if len(data) > revoice.MAX_UPLOAD:
            raise HTTPException(413, f"under {revoice.MAX_UPLOAD // 2**20} MB please")
        m = gpu_work(lambda: revoice.create(file.filename or "recording", data, name, recorded=recorded))
        return revoice_view(m["id"])

    @router.get("/api/revoice/{rid}")
    def get_revoice(rid: str) -> dict:
        return revoice_view(rid)

    @router.put("/api/revoice/{rid}")
    def put_revoice(rid: str, body: DubEdit) -> dict:
        revoice_view(rid)
        try:
            revoice.edit(rid, body.voice, body.version, body.texts)
        except (KeyError, ValueError):
            raise HTTPException(404, "voice not found") from None
        return revoice_view(rid)

    @router.post("/api/revoice/{rid}/generate")
    def generate_revoice(rid: str, body: DubGenerate | None = None) -> dict:
        """Every sentence in the chosen voice at your timing → revoiced.mp4 (video) / revoiced.wav (audio)."""
        sc = revoice_view(rid)["script"]
        if not sc["voice"]:
            raise HTTPException(400, "choose a voice first")
        gpu_work(lambda: revoice.generate(rid, body.lines if body else None))
        return revoice_view(rid)

    @router.post("/api/revoice/{rid}/convert")
    def convert_revoice(rid: str, body: VoiceConvert) -> dict:
        """Your recording in another voice keeping YOUR delivery (words, timing, intonation) → converted.mp4/.wav."""
        revoice_view(rid)
        problem = convert.available()
        if problem:
            raise HTTPException(409, problem)
        gpu_work(lambda: revoice.convert(rid, body.voice, body.version))  # unknown voice → 404, none usable → 400
        return revoice_view(rid)

    @router.post("/api/revoice/{rid}/lines/{line_id}/review-take")
    def suggest_revoice_take(rid: str, line_id: int) -> dict:
        revoice_view(rid)
        return review_dub_take(revoice.script(rid), line_id)

    @router.post("/api/revoice/{rid}/lines/{line_id}/pickup")
    def pickup_revoice(rid: str, line_id: int, body: SentencePickup) -> dict:
        revoice_view(rid)
        gpu_work(lambda: revoice.pickup(rid, line_id, expected_text=body.expected_text))
        return revoice_view(rid)

    @router.post("/api/revoice/{rid}/pickups")
    def pickup_revoice_batch(rid: str, body: SentencePickups) -> dict:
        revoice_view(rid)
        gpu_work(lambda: revoice.pickups(rid, body.expected_texts))
        return revoice_view(rid)

    @router.delete("/api/revoice/{rid}")
    def delete_revoice(rid: str) -> dict:
        revoice_view(rid)
        revoice.delete(rid)
        return {"ok": True}

    @router.get("/api/revoice/{rid}/files/{name}")
    def revoice_file(rid: str, name: str):
        if not SAFE_NAME.match(name):
            raise HTTPException(404, "not found")
        try:
            f = revoice.folder(rid) / name
        except KeyError:
            raise HTTPException(404, "not found") from None
        if not f.is_file() or name in ("meta.json", "words.json"):
            raise HTTPException(404, "not found")
        return FileResponse(f)

    @router.post("/api/revoice/{rid}/files/{name}/quality")
    def check_revoice_file(rid: str, name: str) -> dict:
        from ..quality import check_export

        return check_export(revoice_file(rid, name).path)

    return router
