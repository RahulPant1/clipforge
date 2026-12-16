"""Release Watch (release_watch.py): researched items from the inbox with their problems, drawing the pages (GPU
for the host's LivePortrait face), your edits, the pages and a zip to post from."""
import io
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from ..create import poses
from ..social import medium_article, newsletter_week, poster_design, release_watch, showcase
from .deps import SAFE_NAME, Services


class SeriesBody(BaseModel):
    name: str | None = None
    host: str | None = None
    tagline: str | None = None
    signature: str | None = None
    gpu_test: str | None = None
    sidekicks: list[str] | None = None


class CandidatePatch(BaseModel):
    status: str


class MediumBody(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    take: str | None = None
    run: str | None = None
    doubts: str | None = None
    try_first: str | None = None
    url: str | None = None


class ItemPatch(BaseModel):
    status: str | None = None
    url: str | None = None
    quote: str | None = None
    why: str | None = None
    hype: str | None = None
    hook: str | None = None
    body: str | None = None
    reaction: str | None = None
    prop: str | None = None
    pose: str | None = None
    poster_host: str | None = None
    headline: str | None = None


def router(s: Services) -> APIRouter:
    router = APIRouter()

    def entry_of(ident: str) -> dict:
        try:
            return release_watch.get(ident)
        except KeyError:
            raise HTTPException(404, "No such item in the Release Watch inbox") from None

    @router.get("/api/release-watch")
    def list_items() -> dict:
        return {"series": release_watch.series(), "items": release_watch.items(), "hosts": showcase.host_choices(),
                "reactions": list(release_watch.REACTIONS), "poses": [p["name"] for p in poses.choices()],
                "props": {name: char for name, (char, _) in release_watch.PROPS.items()},
                "inbox": str(release_watch.inbox()), "history": release_watch.history(),
                "candidates": release_watch.candidates(), "cadence": release_watch.cadence()}

    @router.patch("/api/release-watch/candidates/{cid}")
    def patch_candidate(cid: str, body: CandidatePatch) -> dict:
        try:
            return release_watch.set_candidate(cid, body.status)
        except KeyError:
            raise HTTPException(404, "No such candidate in the backlog") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.put("/api/release-watch/series")
    def put_series(body: SeriesBody) -> dict:
        try:
            return release_watch.save_series(body.model_dump(exclude_none=True))
        except KeyError:
            raise HTTPException(404, "No such character") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    # --- Newsletter Week: the weekly one-pager (newsletter_week.py, docs/newsletter-week.md) ---
    def week_of(ident: str) -> dict:
        try:
            return newsletter_week.get(ident)
        except KeyError:
            raise HTTPException(404, "weekly file not found") from None

    @router.get("/api/release-watch/weekly")
    def weekly() -> dict:
        return {"items": newsletter_week.items(), "folder": str(newsletter_week.folder())}

    @router.post("/api/release-watch/weekly/{ident}/render")
    def render_week(ident: str) -> dict:
        week_of(ident)
        try:
            return s.gpu_work(lambda: newsletter_week.render(ident))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.patch("/api/release-watch/weekly/{ident}")
    def week_status(ident: str, body: dict) -> dict:
        week_of(ident)
        try:
            return newsletter_week.set_status(ident, str(body.get("status", "")))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/api/release-watch/weekly/{ident}/files/{name}")
    def week_file(ident: str, name: str):
        week_of(ident)
        path = newsletter_week.out_dir(ident) / name
        if not SAFE_NAME.match(name) or not path.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @router.get("/api/release-watch/{ident}/design")
    def design(ident: str) -> dict:
        entry = entry_of(ident)
        if not entry["ok"]:
            raise HTTPException(400, "Fix the draft before choosing a design.")
        choices, palette = poster_design.recommendations(release_watch, entry["item"])
        return {"choices": choices, "palette": palette, "palettes": poster_design.PALETTES,
                "design": entry.get("design")}

    @router.post("/api/release-watch/{ident}/design/preview")
    def design_preview(ident: str, layout: str = "auto", palette: str = "auto") -> dict:
        entry_of(ident)
        try:
            return {"pages": poster_design.preview(release_watch, ident, {"layout": layout, "palette": palette})}
        except (ValueError, KeyError, OSError) as error:
            raise HTTPException(400, str(error)) from None

    @router.put("/api/release-watch/{ident}/design")
    def save_design(ident: str, layout: str = "auto", palette: str = "auto") -> dict:
        entry = entry_of(ident)
        if not entry["ok"]:
            raise HTTPException(400, "Fix the draft before choosing a design.")
        try:
            return poster_design.save(release_watch, entry, {"layout": layout, "palette": palette})
        except (ValueError, KeyError, OSError) as error:
            raise HTTPException(400, str(error)) from None

    @router.post("/api/release-watch/{ident}/render")
    def render(ident: str) -> dict:
        entry = entry_of(ident)
        design_changed = (entry["status"] == "rendered" and
                          entry.get("design") != entry.get("rendered_design"))
        def work() -> dict:
            try:
                return release_watch.render(ident, make_faces=not design_changed)
            except ValueError as error:
                raise HTTPException(400, str(error)) from None
        return s.gpu_work(work)

    @router.patch("/api/release-watch/{ident}")
    def patch_item(ident: str, body: ItemPatch) -> dict:
        entry = entry_of(ident)
        patch = body.model_dump(exclude_unset=True)
        try:
            edited = release_watch.edit(ident, patch)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        # a new face or pose: LivePortrait, so redraw under the GPU lock
        new_look = (patch.get("reaction") or patch.get("pose") is not None
                    or patch.get("poster_host") is not None)
        if new_look and entry["files"]:
            return s.gpu_work(lambda: release_watch.render(ident))
        return edited

    @router.get("/api/release-watch/{ident}/medium")
    def medium(ident: str) -> dict:
        entry_of(ident)
        try:
            return medium_article.get(ident)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.put("/api/release-watch/{ident}/medium")
    def put_medium(ident: str, body: MediumBody) -> dict:
        entry_of(ident)
        patch = body.model_dump(exclude_unset=True)
        if "try_first" in patch:
            patch["try"] = patch.pop("try_first")
        try:
            return medium_article.save(ident, patch)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/api/release-watch/{ident}/medium.md")
    def medium_markdown(ident: str):
        entry_of(ident)
        try:
            article = medium_article.get(ident)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return Response(article["markdown"], media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{ident}-medium.md"'})

    @router.get("/api/release-watch/{ident}/files/{name}")
    def file(ident: str, name: str):
        entry_of(ident)
        path = release_watch.post_dir(ident) / name
        if not SAFE_NAME.match(name) or not path.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @router.get("/api/release-watch/{ident}/zip")
    def pack(ident: str):
        entry = entry_of(ident)
        if not entry["files"]:
            raise HTTPException(404, "Draw the pages first")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name in entry["files"]:
                archive.write(release_watch.post_dir(ident) / name, name)
            archive.writestr("caption.txt", entry["caption"] + "\n")
        return Response(buffer.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{ident}.zip"'})

    return router
