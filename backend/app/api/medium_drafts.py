"""Medium drafts (social/medium_drafts.py): list, read, edit and create the user's Medium stories and poems, the voice
guide, and a prompt for Claude Code / Codex to draft a new one."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..social import medium_drafts
from .deps import Services


class TextBody(BaseModel):
    text: str


class NewBody(BaseModel):
    title: str


class PromptBody(BaseModel):
    idea: str
    form: str = "poem"


def router(s: Services) -> APIRouter:
    router = APIRouter()

    def guarded(fn, *args):
        try:
            return fn(*args)
        except KeyError:
            raise HTTPException(404, "No such draft") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @router.get("/api/medium-drafts")
    def listing():
        return {"drafts": medium_drafts.drafts(), "folder": "docs/medium/drafts"}

    @router.post("/api/medium-drafts")
    def new(body: NewBody):
        return guarded(medium_drafts.create, body.title)

    @router.get("/api/medium-drafts/voice")
    def voice():
        return {"text": medium_drafts.voice(), "path": "docs/medium/voice.md"}

    @router.put("/api/medium-drafts/voice")
    def save_voice(body: TextBody):
        return {"text": guarded(medium_drafts.save_voice, body.text)}

    @router.post("/api/medium-drafts/prompt")
    def prompt(body: PromptBody):
        return {"text": guarded(medium_drafts.draft_prompt, body.idea, body.form)}

    @router.get("/api/medium-drafts/{name}")
    def read(name: str):
        return guarded(medium_drafts.read, name)

    @router.put("/api/medium-drafts/{name}")
    def save(name: str, body: TextBody):
        return guarded(medium_drafts.save, name, body.text)

    return router
