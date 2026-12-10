"""Teen Taal (teen_taal_library.py): the episode library, its stage tracker, the editorial files (read-only), search,
the agent prompts to copy into Claude Code / Codex, and the local stages run in the background queue (GPU stages
take the GPU lock with Gemma unloaded)."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from ..social import teen_taal_library as lib
from .deps import Services


class NewEpisode(BaseModel):
    url: str
    number: int


class RunBody(BaseModel):
    stage: str


class ListeningBody(BaseModel):
    key: str
    done: bool
    note: str = ""


def _call(fn, *args):
    try:
        return fn(*args)
    except KeyError:
        raise HTTPException(404, "No such episode or file") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None


def router(s: Services) -> APIRouter:
    router = APIRouter()

    def queue(ident: str, stage: str) -> dict:
        state = _call(lib.queued, ident, stage)

        def work():
            if stage in lib.GPU:
                s.gpu_work(lambda: lib.run(ident, stage), wait=True)
            else:
                lib.run(ident, stage)

        s.background.submit(work, kind="teen-taal", ident=f"{ident}:{stage}", label=f"Teen Taal {stage} · {ident}",
                            on_cancel=lambda: lib.stopped(ident))
        return state

    @router.get("/api/teen-taal/hosts")
    def hosts() -> dict:
        from ..create import cast

        return {"hosts": lib.host_names(), "cast": lib.host_cast(),
                "characters": [{"id": m.id, "name": m.name} for m in cast.members() if m.design and m.images]}

    @router.put("/api/teen-taal/hosts")
    def set_hosts(body: dict) -> dict:
        try:
            return {"cast": lib.set_host_cast(body.get("cast") or {})}
        except KeyError:
            raise HTTPException(404, "No such character") from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @router.get("/api/teen-taal/episodes")
    def episodes() -> dict:
        return {"episodes": lib.episodes()}

    @router.post("/api/teen-taal/episodes")
    def create(body: NewEpisode) -> dict:
        ident = _call(lib.create, body.url, body.number)
        return {"id": ident, "run": queue(ident, "prepare")}

    @router.get("/api/teen-taal/episodes/{ident}")
    def detail(ident: str) -> dict:
        return _call(lib.detail, ident)

    @router.get("/api/teen-taal/episodes/{ident}/file", response_class=PlainTextResponse)
    def file(ident: str, path: str) -> str:
        return _call(lib.read_file, ident, path)

    @router.get("/api/teen-taal/episodes/{ident}/prompt/{stage}")
    def prompt(ident: str, stage: str, items: str = "") -> dict:
        return _call(lib.prompt, ident, stage, [i for i in items.split(",") if i] or None)

    @router.post("/api/teen-taal/episodes/{ident}/run")
    def run(ident: str, body: RunBody) -> dict:
        return queue(ident, body.stage)

    @router.put("/api/teen-taal/episodes/{ident}/listening")
    def listening(ident: str, body: ListeningBody) -> dict:
        return _call(lib.set_listening, ident, body.key, body.done, body.note)

    @router.get("/api/teen-taal/episodes/{ident}/audio")
    def audio(ident: str, start: int, end: int) -> FileResponse:
        path = _call(lib.clip_path, ident, start, end)
        return FileResponse(path, media_type="audio/wav")

    @router.get("/api/teen-taal/episodes/{ident}/thumbnail")
    def thumbnail(ident: str) -> FileResponse:
        return FileResponse(_call(lib.thumbnail, ident), media_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})

    @router.get("/api/teen-taal/search")
    def search(q: str) -> dict:
        return {"results": lib.search(q)}

    return router
