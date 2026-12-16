"""Daily Dose (daily_dose.py): India news and fun facts with a desi cast. Researched items from the inbox with their
problems and the fact review, drawing the pages (GPU for the cast's LivePortrait faces), status, pages and a zip."""
import io
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from ..social import daily_dose, poster_design, showcase
from .deps import SAFE_NAME, Services


class SeriesBody(BaseModel):
    name: str | None = None
    tagline: str | None = None
    signature: str | None = None
    cast: list[str] | None = None
    anchor: str | None = None
    focus: list[str] | None = None


class RecastBody(BaseModel):
    old: str
    new: str


class LineBody(BaseModel):
    panel: int
    index: int
    line: str
    who: str | None = None
    frame: int | None = None


class DropBody(BaseModel):
    who: str


class PromptBody(BaseModel):
    text: str


class RefineBody(BaseModel):
    findings: dict | None = None


class StatusBody(BaseModel):
    status: str | None = None
    url: str | None = None


def router(s: Services) -> APIRouter:
    router = APIRouter()

    def entry_of(ident: str) -> dict:
        try:
            return daily_dose.get(ident)
        except KeyError:
            raise HTTPException(404, "No such item in the inbox") from None

    @router.get("/api/daily-dose")
    def list_items() -> dict:
        return {"series": daily_dose.series(), "items": daily_dose.items(), "characters": showcase.host_choices(),
                "formats": daily_dose.FORMAT_NAMES, "lanes": daily_dose.LANES, "cadence": daily_dose.cadence(),
                "history": daily_dose.history(), "inbox": str(daily_dose.inbox())}

    @router.put("/api/daily-dose/series")
    def put_series(body: SeriesBody) -> dict:
        try:
            return daily_dose.save_series(body.model_dump(exclude_none=True))
        except KeyError:
            raise HTTPException(404, "No such character") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/api/daily-dose/prompts/{name}")
    def get_prompt(name: str) -> dict:
        if not SAFE_NAME.match(name) or name not in daily_dose.PROMPT_NAMES:
            raise HTTPException(404, "No such prompt")
        return {"name": name, "path": f"docs/daily-dose/prompts/{name}", "text": daily_dose.prompt_text(name)}

    @router.put("/api/daily-dose/prompts/{name}")
    def put_prompt(name: str, body: PromptBody) -> dict:
        if not SAFE_NAME.match(name) or name not in daily_dose.PROMPT_NAMES:
            raise HTTPException(404, "No such prompt")
        try:
            return {"name": name, "text": daily_dose.save_prompt(name, body.text)}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/api/daily-dose/{ident}/review")
    def review(ident: str) -> dict:
        entry = entry_of(ident)
        return {"rows": daily_dose.review(entry["item"]) if entry["item"] else []}

    @router.get("/api/daily-dose/{ident}/design")
    def design(ident: str) -> dict:
        entry = entry_of(ident)
        if not entry["ok"]:
            raise HTTPException(400, "Fix the draft before choosing a design.")
        choices, palette = poster_design.recommendations(daily_dose, entry["item"])
        return {"choices": choices, "palette": palette, "palettes": poster_design.PALETTES,
                "design": entry.get("design")}

    @router.post("/api/daily-dose/{ident}/design/preview")
    def design_preview(ident: str, layout: str = "auto", palette: str = "auto") -> dict:
        entry_of(ident)
        try:
            return {"pages": poster_design.preview(daily_dose, ident, {"layout": layout, "palette": palette})}
        except (ValueError, KeyError, OSError) as error:
            raise HTTPException(400, str(error)) from None

    @router.put("/api/daily-dose/{ident}/design")
    def save_design(ident: str, layout: str = "auto", palette: str = "auto") -> dict:
        entry = entry_of(ident)
        if not entry["ok"]:
            raise HTTPException(400, "Fix the draft before choosing a design.")
        try:
            return poster_design.save(daily_dose, entry, {"layout": layout, "palette": palette})
        except (ValueError, KeyError, OSError) as error:
            raise HTTPException(400, str(error)) from None

    @router.post("/api/daily-dose/{ident}/render")
    def render(ident: str) -> dict:
        entry = entry_of(ident)
        design_changed = (entry["status"] == "rendered" and
                          entry.get("design") != entry.get("rendered_design"))

        def work() -> dict:
            try:
                return daily_dose.render(ident, make_faces=not design_changed)
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
        return s.gpu_work(work)  # serialize page exports; initial generation can use LivePortrait

    @router.post("/api/daily-dose/{ident}/editorial-review")
    def editorial_review(ident: str) -> dict:
        entry = entry_of(ident)
        if not entry["ok"] or not entry["item"]:
            raise HTTPException(400, "Fix the fact-check issues before running the editorial review")
        try:
            return s.gemma_review(lambda llm: daily_dose.editorial_review(entry["item"], llm))
        except OSError:
            raise HTTPException(502, "Could not reach the local Ollama model. Check that Ollama is running.") from None

    @router.patch("/api/daily-dose/{ident}")
    def patch_item(ident: str, body: StatusBody) -> dict:
        entry_of(ident)
        try:
            return daily_dose.set_status(ident, body.status, body.url)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.post("/api/daily-dose/{ident}/recast")
    def recast(ident: str, body: RecastBody) -> dict:
        entry_of(ident)
        try:
            return daily_dose.recast(ident, body.old, body.new)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    def _edit(fn, *args, **kw) -> dict:
        try:
            return fn(*args, **kw)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.post("/api/daily-dose/{ident}/line")
    def edit_line(ident: str, body: LineBody) -> dict:
        entry_of(ident)
        return _edit(daily_dose.edit_line, ident, body.panel, body.index, body.line, body.who, body.frame)

    @router.post("/api/daily-dose/{ident}/drop")
    def drop(ident: str, body: DropBody) -> dict:
        entry_of(ident)
        return _edit(daily_dose.drop_character, ident, body.who)

    @router.post("/api/daily-dose/{ident}/refine-prompt")
    def refine_prompt(ident: str, body: RefineBody) -> dict:
        entry_of(ident)
        return {"text": daily_dose.refine_prompt(ident, body.findings)}

    @router.get("/api/daily-dose/{ident}/files/{name}")
    def file(ident: str, name: str):
        entry_of(ident)
        path = daily_dose.post_dir(ident) / name
        if not SAFE_NAME.match(name) or not path.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @router.get("/api/daily-dose/{ident}/zip")
    def pack(ident: str):
        entry = entry_of(ident)
        if not entry["files"]:
            raise HTTPException(404, "Draw the pages first")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name in entry["files"]:
                archive.write(daily_dose.post_dir(ident) / name, name)
            archive.writestr("caption.txt", entry["caption"] + "\n")
        return Response(buffer.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{ident}.zip"'})

    return router
