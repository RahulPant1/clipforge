"""Health, sound and caption-preset lists, the library (history folders, lookup, spreadsheet)."""

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse, Response

from .. import diagnostics, parts
from ..clips import emoji, sfx
from ..clips.ingest_cache import source_cache_usage
from ..clips.library import XLSX, windows_path
from ..clips.presets import POSITIONS, all_presets
from ..clips.render import FEED, extra_aspects
from ..config import settings
from ..models import RenderOptions
from ..pipeline.llm import OllamaClient
from .deps import SAFE_NAME, Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    library = s.library

    @router.get("/api/health")
    def health() -> dict:
        try:
            llm = OllamaClient().health()
        except Exception as e:
            llm = {"ok": False, "error": str(e)}
        return {"api": "ok", "ollama": llm, "whisper": settings.whisper_model,
                "encoder": settings.encoder}  # "auto" stays "auto" here: the probe runs at the first render

    @router.get("/api/system/gpu")
    def gpu_stats() -> dict:
        from ..readiness import gpu

        return {"gpu": gpu()}

    @router.get("/api/system/check")
    def ready_check() -> dict:
        """Ready to run? (readiness.py): GPU, memory, disk, FFmpeg, Ollama + models, voices, ComfyUI / motion /
        talking shots — each ok | warn | fail | off with what to do."""
        from ..jobs import GPU_LOCK
        from ..readiness import checks, summary

        items = [item for item in checks(busy=GPU_LOCK.locked()) if parts.area_on(item["area"])]
        return {"checks": items, **summary(items)}

    @router.get("/api/parts")
    def get_parts() -> dict:
        """The four parts and which are on (parts.py): the UI shows only those."""
        return {"parts": parts.listing()}

    @router.put("/api/parts")
    def put_parts(body: dict = Body(...)) -> dict:
        """{part: true|false, ...}: switch parts on or off (nothing is deleted)."""
        if not all(isinstance(v, bool) for v in body.values()):
            raise HTTPException(400, "Each part takes true or false")
        try:
            return {"parts": parts.save(body)}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/api/diagnostics/{kind}/{ident}")
    def problem_report(kind: str, ident: str) -> Response:
        """"Report a problem": a zip of the record's JSON, its log lines and the machine — no media (diagnostics.py).
        kind = job | story | explainer | revoice | character | person | system (ident "-")."""
        if kind not in diagnostics.KINDS or not SAFE_NAME.match(ident) or ident in (".", ".."):
            raise HTTPException(404, "Nothing to report on")
        try:
            data = diagnostics.bundle(kind, ident)
        except KeyError:
            raise HTTPException(404, "Nothing to report on") from None
        name = f"clipforge-report-{kind}-{ident}.zip" if kind != "system" else "clipforge-report.zip"
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @router.get("/api/sounds")
    def sounds() -> dict:
        """Sound design choices for the Shorts step: music tracks in data/sounds/music and the defaults."""
        sfx.music_dir().mkdir(parents=True, exist_ok=True)  # so there's a folder to drop tracks into
        return {"music": sfx.music_tracks(), "folder": windows_path(sfx.music_dir().resolve()),
                "sfx_default": settings.sfx_default,
                "music_default": settings.music_default if sfx.music_path(settings.music_default) else ""}

    @router.get("/api/caption-presets")
    def caption_presets() -> dict:
        """Caption looks for the Shorts step (built-in + data/caption_presets.json) and the global defaults
        (also the feed versions new shorts get: EXTRA_ASPECTS)."""
        return {"default": settings.caption_preset, "position": settings.caption_position,
                "style": settings.caption_style, "positions": list(POSITIONS),
                "aspects": extra_aspects(RenderOptions()), "feed_aspects": FEED,
                "emoji": settings.caption_emoji, "emoji_ready": emoji.ready(),
                "presets": [p.public() for p in all_presets().values()]}

    @router.get("/api/library")
    def library_info() -> dict:
        """Where the history lives (folders + spreadsheet) — shown in the UI so you can open it."""
        root = library.root.resolve()
        return {"dir": str(root), "xlsx": str(root / XLSX), "windows_dir": windows_path(root),
                "source_cache": source_cache_usage()}

    @router.get("/api/library/lookup")
    def library_lookup(url: str) -> dict:
        """Has this video been done before? Earlier jobs for the same video (any link form), newest first."""
        return {"matches": library.lookup(url)}

    @router.get("/api/library/history.xlsx")
    def library_xlsx() -> FileResponse:
        library.flush()  # anything saved in the last couple of seconds
        path = library.root / XLSX
        if not path.exists():
            raise HTTPException(404, "no history yet")
        return FileResponse(path, filename=XLSX,
                            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    return router
