"""Brand kit (logo, end card, colour), brand voice (your posts as examples) and audiences per platform."""

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..clips import audience, voice
from ..clips.content import ANGLES, NAMES
from ..config import settings
from ..models import Audiences, BrandKit, BrandVoice
from ..pipeline import brand
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    store = s.store

    def kit_info(kit) -> dict:
        return {**kit.model_dump(), "default_accent": settings.carousel_accent, "default_handle": settings.brand_handle,
                "accent_now": brand.accent(kit), "handle_now": brand.handle(kit)}

    @router.get("/api/brand-kit")
    def get_brand_kit() -> dict:
        return kit_info(brand.load())

    @router.put("/api/brand-kit")
    def put_brand_kit(body: BrandKit) -> dict:
        return kit_info(brand.save(body))

    @router.post("/api/brand-kit/logo")
    def upload_logo(file: UploadFile = File(...)) -> dict:
        data = file.file.read(10_000_001)
        if len(data) > 10_000_000:
            raise HTTPException(413, "logo over 10 MB — export a smaller PNG")
        try:
            return kit_info(brand.save_logo(data))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @router.delete("/api/brand-kit/logo")
    def delete_logo() -> dict:
        return kit_info(brand.remove_logo())

    @router.get("/api/brand-kit/logo.png")
    def get_logo() -> FileResponse:
        if not brand.logo_path().is_file():
            raise HTTPException(404, "no logo")
        return FileResponse(brand.logo_path(), media_type="image/png", headers={"Cache-Control": "no-cache"})

    @router.get("/api/brand-kit/end-card.png")
    def end_card_preview() -> FileResponse:
        """The end card's overlay as it would be drawn now (the UI shows it over a dark frame)."""
        out = settings.data_dir / "brand" / "end-card-preview.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        kit = brand.load()
        brand.end_card_png(kit.model_copy(update={"enabled": True}), out)
        return FileResponse(out, media_type="image/png", headers={"Cache-Control": "no-cache"})

    def voice_info(v: BrandVoice) -> dict:
        return {"voice": v.model_dump(), "platforms": [{"key": k, "name": NAMES[k]} for k in ANGLES],
                "max_examples": voice.MAX_EXAMPLES, "max_chars": voice.MAX_CHARS,
                "default_notes": settings.content_voice}

    def audiences_info(found: Audiences) -> dict:
        return {"platforms": [{"key": key, "name": NAMES[key], **audience.profile(key, found).model_dump()}
                              for key in ANGLES]}

    @router.get("/api/audiences")
    def get_audiences() -> dict:
        """Who you reach on each platform (audience.py): fit scores and post prompts use it."""
        return audiences_info(audience.load())

    @router.put("/api/audiences")
    def put_audiences(body: Audiences) -> dict:
        if not any(item.active for item in body.platforms.values()) and len(body.platforms) == len(ANGLES):
            raise HTTPException(400, "Keep at least one platform you post on.")
        return audiences_info(audience.save(body, list(ANGLES)))

    @router.get("/api/brand-voice")
    def get_brand_voice() -> dict:
        """Your posts used as few-shot examples so Content Studio writes in your voice."""
        return voice_info(voice.load())

    @router.put("/api/brand-voice")
    def put_brand_voice(body: BrandVoice) -> dict:
        return voice_info(voice.save(voice.clean(body, list(ANGLES))))

    @router.get("/api/brand-voice/suggestions")
    def brand_voice_suggestions() -> dict[str, list[str]]:
        """Posts you edited by hand or marked posted (newest job first) — good voice examples, not yet added."""
        have = voice.load().examples
        out: dict[str, list[str]] = {k: [] for k in ANGLES}
        for job in store.list():
            for c in job.clips:
                for k, post in c.content.items():
                    if k not in out or not (post.edited or post.status == "posted"):
                        continue
                    text = f"{post.title}\n\n{post.text}" if post.title else post.text
                    text = text.strip()[:voice.MAX_CHARS].strip()
                    if text and text not in out[k] and text not in have.get(k, []) and len(out[k]) < 8:
                        out[k].append(text)
        return out

    return router
