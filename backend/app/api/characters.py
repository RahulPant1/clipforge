"""Character Studio: design characters, people from photos (consent), test clips, expressions."""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..create import broll, cast, cast_theme, character_studio, characters, expressions, poses, visuals
from ..models import (
    CastMake,
    CastTheme,
    CharacterChoice,
    CharacterDescription,
    CharacterEdit,
    CharacterExpressions,
    CharacterOutfit,
    CharacterPoses,
    CharacterTakePick,
    CharacterTestClip,
)
from ..voice import chatterbox, kokoro
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    llm_factory = s.llm_factory
    character_tasks = s.character_tasks
    gpu_work = s.gpu_work

    def character_task(kind: str, target: str, fn) -> dict:
        try:
            return character_tasks.submit(kind, target, fn, lambda work: gpu_work(work, wait=True))
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None

    def person_or_404(pid: str) -> dict:
        try:
            return characters.get(pid)
        except KeyError:
            raise HTTPException(404, "person not found") from None

    def design_or_404(ident: str):
        try:
            return cast.get(ident)
        except KeyError:
            raise HTTPException(404, "character not found") from None

    @router.get("/api/characters")
    def list_characters() -> dict:
        """The cast with each character's studio sheet, the people (photo characters) and the recent studio tasks."""
        items = [{**member.model_dump(), "studio": character_studio.sheet(member.id)} for member in cast.members()]
        return {"items": items, "people": characters.people(), "tasks": character_tasks.list()[:30],
                "styles": cast.styles(), "max_photos": characters.MAX_PHOTOS,
                "voices": kokoro.voices() + chatterbox.voices(),
                "expressions": expressions.presets(), "expressions_problem": expressions.available(),
                "takes": character_studio.pending_takes(),
                "poses": poses.choices(), "poses_problem": visuals.pose_setup()}

    @router.post("/api/characters/{ident}/poses", status_code=202)
    def character_poses(ident: str, body: CharacterPoses) -> dict:
        """A pose library: SDXL follows a drawn skeleton, the character's look held by the adapters (~15 s a pose)."""
        design_or_404(ident)
        return character_task("poses", ident, lambda: poses.make(ident, body.names))

    @router.get("/api/characters/{ident}/poses/{name}")
    def character_pose_file(ident: str, name: str) -> FileResponse:
        try:
            file = poses.path(ident, name)
        except KeyError:
            raise HTTPException(404, "pose not found") from None
        if not file.is_file():
            raise HTTPException(404, "pose not made yet")
        return FileResponse(file, media_type="image/png", headers={"Cache-Control": "no-cache"})

    @router.post("/api/characters/takes", status_code=202)
    def character_takes(body: CharacterDescription) -> dict:
        """Three designs from one description to pick from (~3x a single design)."""
        if not body.name.strip():
            raise HTTPException(400, "Name the character")
        return character_task("takes", character_studio.takes_key(body.name), lambda: character_studio.make_takes(
            body.name, body.description, body.voice, body.height, style=body.style))

    @router.post("/api/characters/cast-ideas", status_code=202)
    def cast_ideas(body: CastTheme) -> dict:
        """The story model suggests body.count characters for a theme (result on the task), ~20 s."""
        def run() -> list[dict]:
            llm = llm_factory()
            try:
                return cast_theme.suggest(body.theme, body.count, llm, hindi=body.hindi)
            finally:
                llm.unload()
        return character_task("cast_ideas", "cast-ideas", run)

    @router.post("/api/characters/cast", status_code=202)
    def make_cast(body: CastMake) -> dict:
        """Takes for every character of the (edited) list, one after another; each waits for its pick."""
        if body.style not in cast.styles():
            raise HTTPException(400, f"style: one of {', '.join(cast.styles())}")
        people = [person.model_dump() for person in body.people]
        return character_task("cast", "cast", lambda: cast_theme.make(people, body.style))

    @router.post("/api/characters/takes/{key}/choose", status_code=202)
    def choose_character_take(key: str, body: CharacterTakePick) -> dict:
        if key not in {record["key"] for record in character_studio.pending_takes()}:
            raise HTTPException(404, "takes not found")
        return character_task("choose_take", key, lambda: character_studio.choose_take(key, body.take).model_dump())

    @router.delete("/api/characters/takes/{key}")
    def drop_character_takes(key: str) -> dict:
        character_studio.drop_takes(key)
        return {"dropped": key}

    @router.post("/api/characters/{ident}/outfit", status_code=202)
    def character_outfit(ident: str, body: CharacterOutfit) -> dict:
        """Three takes in a new outfit (same face); picking one replaces the character's sheet, same id."""
        design_or_404(ident)
        return character_task("takes", f"{ident}-outfit"[:40],
                              lambda: character_studio.outfit_takes(ident, body.outfit))

    @router.patch("/api/characters/{ident}")
    def edit_character(ident: str, body: CharacterEdit) -> dict:
        design_or_404(ident)
        return character_studio.edit(ident, body.name, body.voice, body.height).model_dump()

    @router.get("/api/characters/tasks/{tid}")
    def character_task_status(tid: str) -> dict:
        try:
            return character_tasks.get(tid)
        except KeyError:
            raise HTTPException(404, "task not found") from None

    @router.post("/api/characters", status_code=202)
    def create_character(body: CharacterDescription) -> dict:
        """From a description: a FLUX design sheet → matte → portrait → 2x sheet, like the starter designs."""
        if not body.name.strip():
            raise HTTPException(400, "Name the character")
        return character_task("from_description", body.name.strip().lower(), lambda: characters.from_description(
            body.name, body.description, body.voice, body.height, style=body.style).model_dump())

    @router.delete("/api/characters/{ident}")
    def delete_character(ident: str) -> dict:
        design_or_404(ident)
        try:
            cast.remove(ident)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        character_studio.forget(ident)
        for person in characters.people():
            if person.get("character") == ident:
                person["character"] = None
                characters._write(person)
        return {"deleted": ident}

    @router.post("/api/characters/{ident}/test-clip", status_code=202)
    def character_test_clip(ident: str, body: CharacterTestClip | None = None) -> dict:
        """A 3-5 s talking clip (Wan S2V, ~5 min) to judge the character before using it in a story."""
        design_or_404(ident)
        line = body.line if body else ""
        return character_task("test_clip", ident, lambda: character_studio.test_clip(ident, line))

    @router.get("/api/characters/{ident}/test-clip")
    def character_test_clip_file(ident: str) -> FileResponse:
        name = character_studio.sheet(ident).get("test_clip")
        path = character_studio.test_file(ident)  # with the voice; older clips: the silent S2V file
        if not path.is_file():
            path = broll.library_root() / name if name else None
        if not path or not path.is_file():
            raise HTTPException(404, "No test clip yet")
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-cache"})

    @router.post("/api/characters/{ident}/expressions", status_code=202)
    def character_expressions(ident: str, body: CharacterExpressions) -> dict:
        """Expressions of the design portrait (LivePortrait warps its own pixels, ~10 s): [] names = all of them."""
        design_or_404(ident)
        problem = expressions.available()
        if problem:
            raise HTTPException(400, problem)
        unknown = [name for name in body.names if name not in expressions.PRESETS]
        if unknown:
            raise HTTPException(400, f"Unknown expression: {', '.join(unknown)}")
        return character_task("expressions", ident, lambda: expressions.make(ident, body.names, body.strength))

    @router.get("/api/characters/{ident}/expressions/{name}")
    def character_expression_file(ident: str, name: str) -> FileResponse:
        try:
            path = expressions.path(ident, name)
        except KeyError:
            raise HTTPException(404, "unknown expression") from None
        if not path.is_file():
            raise HTTPException(404, "Not made yet")
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})

    @router.post("/api/people", status_code=201)
    def create_person(files: list[UploadFile] = File(...), name: str = Form(..., max_length=40),
                      consent: bool = Form(False)) -> dict:
        """Photos of a real person who agreed to become an animated character (consent is required)."""
        if len(files) > characters.MAX_PHOTOS:
            raise HTTPException(400, f"Add at most {characters.MAX_PHOTOS} photos")
        photos = []
        for upload in files:
            data = upload.file.read(25 * 2**20 + 1)
            if len(data) > 25 * 2**20:
                raise HTTPException(413, "Each photo must be under 25 MB")
            photos.append((upload.filename or "photo.jpg", data))
        try:
            return characters.create_person(name, photos, consent)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        except OSError:
            raise HTTPException(400, "One of the files is not an image") from None

    @router.get("/api/people/{pid}")
    def get_person(pid: str) -> dict:
        return person_or_404(pid)

    @router.delete("/api/people/{pid}")
    def delete_person(pid: str) -> dict:
        """Deletes the person's photos, takes and the character made from them."""
        person = person_or_404(pid)
        if person.get("character"):
            character_studio.forget(person["character"])
        characters.delete_person(pid)
        return {"deleted": pid}

    @router.get("/api/people/{pid}/photos/{name}")
    def person_photo(pid: str, name: str) -> FileResponse:
        person = person_or_404(pid)
        if name not in {photo["file"] for photo in person["photos"]}:
            raise HTTPException(404, "photo not found")
        return FileResponse(characters._folder(pid) / "photos" / name, media_type="image/jpeg")

    @router.post("/api/people/{pid}/describe", status_code=202)
    def describe_person(pid: str) -> dict:
        """Vision Gemma writes the stable traits; the user edits them before the takes are made."""
        person = person_or_404(pid)

        def run() -> dict:
            characters.describe(person, llm_factory())
            return characters.get(pid)
        return character_task("describe", pid, run)

    @router.put("/api/people/{pid}/description")
    def edit_person_description(pid: str, body: CharacterDescription) -> dict:
        person = person_or_404(pid)
        person["description"] = body.description.strip()
        return characters._write(person)

    @router.post("/api/people/{pid}/variants", status_code=202)
    def person_variants(pid: str) -> dict:
        """Three takes on the likeness dial (closer to the photo ↔ cuter), ~1 min."""
        person_or_404(pid)
        return character_task("variants", pid, lambda: characters.variants(pid))

    @router.post("/api/people/{pid}/choose", status_code=202)
    def choose_person_variant(pid: str, body: CharacterChoice) -> dict:
        person_or_404(pid)
        return character_task("choose", pid, lambda: characters.choose(
            pid, body.variant, body.name or None, body.voice, body.height).model_dump())

    return router
