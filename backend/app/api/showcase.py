"""Daily tool post (showcase.py): the catalog, today's pick, making a post (Gemma + LivePortrait faces in a GPU
turn), your edits, the slides and a zip to post from."""
import io
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from ..pipeline import showcase
from .deps import SAFE_NAME, Services


class SeriesBody(BaseModel):
    name: str | None = None
    host: str | None = None
    link: str | None = None
    local_line: str | None = None


class GenerateBody(BaseModel):
    id: str | None = None  # None = next up


class EntryPatch(BaseModel):
    status: str | None = None
    url: str | None = None
    link: str | None = None
    text: dict | None = None


def _summary(entry: dict) -> dict:
    return {key: value for key, value in entry.items() if key != "facts"}


def router(s: Services) -> APIRouter:
    router = APIRouter()

    def entry_of(ident: str) -> dict:
        try:
            return showcase.get(ident)
        except KeyError:
            raise HTTPException(404, "No such tool in the catalog") from None

    @router.get("/api/showcase")
    def get_catalog() -> dict:
        entries = showcase.catalog()
        up = showcase.next_up(entries)
        return {"series": showcase.series(), "entries": [_summary(e) for e in entries],
                "next_up": up["id"] if up else None, "hosts": showcase.host_choices()}

    @router.put("/api/showcase/series")
    def put_series(body: SeriesBody) -> dict:
        try:
            return showcase.save_series(body.model_dump(exclude_none=True))
        except KeyError:
            raise HTTPException(404, "No such character") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.post("/api/showcase/generate")
    def generate(body: GenerateBody) -> dict:
        ident = body.id
        if not ident:
            up = showcase.next_up()
            if up is None:
                raise HTTPException(409, "Every tool in the catalog has a post: set one back to queued")
            ident = up["id"]
        entry_of(ident)
        return _summary(s.gemma_review(lambda llm: showcase.generate(ident, llm)))

    @router.patch("/api/showcase/{ident}")
    def patch_entry(ident: str, body: EntryPatch) -> dict:
        entry_of(ident)
        try:
            return _summary(showcase.edit(ident, body.model_dump(exclude_unset=True)))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/api/showcase/{ident}/files/{name}")
    def file(ident: str, name: str):
        entry_of(ident)
        path = showcase.post_dir(ident) / name
        if not SAFE_NAME.match(name) or not path.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @router.get("/api/showcase/{ident}/zip")
    def pack(ident: str):
        entry = entry_of(ident)
        if not entry["files"]:
            raise HTTPException(404, "Make the post first")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name in entry["files"]:
                archive.write(showcase.post_dir(ident) / name, name)
            archive.writestr("caption.txt", entry["caption"] + "\n")
        return Response(buffer.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{ident}.zip"'})

    return router
