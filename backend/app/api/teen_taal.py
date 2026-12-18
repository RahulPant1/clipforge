"""Teen Taal (teen_taal_library.py): the episode library, its stage tracker, the editorial files (read-only), search,
the agent prompts to copy into Claude Code / Codex, and the local stages run in the background queue (GPU stages
take the GPU lock with Gemma unloaded)."""
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from ..social import teen_taal_library as lib
from .deps import Services


class NewEpisode(BaseModel):
    url: str
    number: int


class PodcastImport(BaseModel):
    show: str = Field(max_length=80)
    name: str = Field(max_length=160)
    title: str = Field(max_length=250)
    url: str = Field(max_length=500)
    language: str
    drafts: list[str] = Field(max_length=2)
    audio_url: str = Field("", max_length=1000)
    feed: str = Field("", max_length=500)


class Outcomes(BaseModel):
    views: int | None = Field(None, ge=0)
    saves: int | None = Field(None, ge=0)
    shares: int | None = Field(None, ge=0)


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


def recover_interrupted() -> None:
    lib.recover_interrupted()


def activity_detail(key: str) -> dict:
    """Read just the latest stage log, without loading transcripts or checking every stage."""
    show, ident, stage = key.split(":")
    record = lib.run_state(lib.podcast_dir(show, ident)) or {}
    log = record.get("log") or []
    label = next((s[1] for s in lib.STAGES if s[0] == stage), stage)
    if stage == "prepare" and show != "teen-taal":
        label = "Download and transcribe"
    return {"label": f"{show} · {ident} · {label}", "message": log[-1] if log else "",
            "open": {"screen": "teen-taal", "show": show, "id": ident}}


def router(s: Services) -> APIRouter:
    router = APIRouter()

    def queue(ident: str, stage: str, show: str = "teen-taal") -> dict:
        state = _call(lib.queued, ident, stage, show)

        def work():
            if stage in lib.GPU:
                s.gpu_work(lambda: lib.run(ident, stage, show), wait=True)
            else:
                lib.run(ident, stage, show)

        s.background.submit(work, kind="teen-taal", ident=f"{show}:{ident}:{stage}", label=f"{show} {stage} · {ident}",
                            on_cancel=lambda: lib.stopped(ident, show))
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
    def prompt(ident: str, stage: str, items: str = "", show: str = "teen-taal") -> dict:
        return _call(lib.prompt, ident, stage, [i for i in items.split(",") if i] or None, show)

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

    @router.get("/api/podcast-stories/episodes")
    def podcast_episodes() -> dict:
        return {"episodes": lib.podcast_episodes()}

    @router.get("/api/podcast-stories/feed")
    def podcast_feed(url: str = Query(max_length=500)) -> dict:
        return _call(lib.feed_episodes, url)

    @router.post("/api/podcast-stories/episodes")
    def import_podcast(body: PodcastImport) -> dict:
        ident = _call(lib.import_podcast, body.show, body.name, body.title, body.url, body.language, body.drafts,
                      body.audio_url, body.feed)
        return {"id": ident, "show": body.show, "run": queue(ident, "prepare", body.show)}

    @router.post("/api/podcast-stories/episodes/{show}/{ident}/run")
    def podcast_run(show: str, ident: str, body: RunBody) -> dict:
        return queue(ident, body.stage, show)

    @router.put("/api/podcast-stories/episodes/{show}/{ident}/outcomes/{key}")
    def podcast_outcomes(show: str, ident: str, key: str, body: Outcomes) -> dict:
        return _call(lib.outcomes, show, ident, key, body.model_dump())

    @router.get("/api/podcast-stories/stories")
    def podcast_stories(q: str = "", show: str = "", kind: str = "", review: str = "", region: str = "",
                        offset: int = Query(0, ge=0)) -> dict:
        return _call(lib.podcast_stories, q, show, kind, review, region, offset)

    @router.get("/api/podcast-stories/episodes/{show}/{ident}")
    def podcast_detail(show: str, ident: str) -> dict:
        return _call(lib.detail, ident, show)

    @router.get("/api/podcast-stories/episodes/{show}/{ident}/file", response_class=PlainTextResponse)
    def podcast_file(show: str, ident: str, path: str) -> str:
        return _call(lib.read_file, ident, path, show)

    @router.get("/api/podcast-stories/episodes/{show}/{ident}/audio")
    def podcast_audio(show: str, ident: str, start: int, end: int) -> FileResponse:
        return FileResponse(_call(lib.clip_path, ident, start, end, show), media_type="audio/wav")

    @router.put("/api/podcast-stories/episodes/{show}/{ident}/listening")
    def podcast_listening(show: str, ident: str, body: ListeningBody) -> dict:
        return _call(lib.set_listening, ident, body.key, body.done, body.note, show)

    return router
