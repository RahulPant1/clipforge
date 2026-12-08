"""Cast bible: recurring characters with fixed descriptions, voices and locally generated reference images.

Starter cast = app/cast_starter.json (original characters, 6 human + 6 animated). Your own characters and your
edits to starter ones live in data/cast.json (an edit to a starter character is saved there as your copy, keyed
by the same id). Reference images go through visuals.generate (local ComfyUI, the configured SDXL checkpoint):
a head-and-shoulders portrait and a full-body view on a plain background, from a fixed seed, so a rebuild gives
the same person. shot_prompt() puts the style and each featured character's description into a shot prompt;
reference() hands the portrait to visuals as the img2img reference for that shot.

    python -m app.create.cast --build            # references for every cast member that has none
    python -m app.create.cast --build asha bolt  # (re)build these
    python -m app.create.cast --sheet cast.jpg   # labelled contact sheet of the portraits
"""
import argparse
import json
from pathlib import Path
from threading import Lock

from ..config import settings
from ..files import atomic_output
from ..models import CastMember, VisualPrompt
from . import visuals

STARTER = Path(__file__).resolve().parent / "cast_starter.json"
VIEWS = (
    ("portrait", "character reference portrait, head and shoulders, three-quarter view, looking at the camera, "
                 "neutral expression"),
    ("full body", "character reference, full body standing pose, front view, arms relaxed at the sides"),
)
BACKDROP = "plain light grey studio background, even soft lighting, sharp focus, single character only"
_lock = Lock()


def _starter() -> dict:
    return json.loads(STARTER.read_text(encoding="utf-8"))


def styles() -> dict[str, str]:
    return _starter()["styles"]


def _path() -> Path:
    return settings.data_dir / "cast.json"


def _saved() -> dict[str, dict]:
    path = _path()
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _existing(images: list[str]) -> list[str]:
    kept = []
    for ident in images:
        try:
            visuals.image_path(ident)
        except KeyError:
            continue
        kept.append(ident)
    return kept


def members() -> list[CastMember]:
    """Starter cast (with your edits applied) followed by your own characters."""
    saved = _saved()
    result = []
    for record in _starter()["cast"]:
        merged = {**record, "starter": True, **saved.get(record["id"], {})}
        result.append(CastMember.model_validate(merged))
    starter_ids = {member.id for member in result}
    result.extend(CastMember.model_validate(record) for ident, record in saved.items() if ident not in starter_ids)
    for member in result:
        member.images = _existing(member.images)
    return result


def get(ident: str) -> CastMember:
    for member in members():
        if member.id == ident:
            return member
    raise KeyError(ident)


def save(member: CastMember) -> CastMember:
    starter_ids = {record["id"] for record in _starter()["cast"]}
    member = member.model_copy(update={"starter": member.id in starter_ids,
                                       "images": _existing(member.images)})
    with _lock:
        saved = _saved()
        saved[member.id] = member.model_dump(exclude={"starter"})
        _path().parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(_path()) as staged:
            staged.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
    return member


def remove(ident: str) -> None:
    """Delete one of YOUR characters (its saved record and images). The starter cast cannot be removed."""
    if any(record["id"] == ident for record in _starter()["cast"]):
        raise ValueError("Starter characters cannot be removed")
    with _lock:
        saved = _saved()
        record = saved.pop(ident, None)
        if record is None:
            raise KeyError(ident)
        with atomic_output(_path()) as staged:
            staged.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
    for image in record.get("images") or []:
        visuals.discard(image)


def style_prompt(member: CastMember) -> str:
    return styles().get(member.style, member.style)


def reference_prompts(member: CastMember) -> list[VisualPrompt]:
    style = style_prompt(member)
    return [VisualPrompt(prompt=f"{style}, {view}, {member.description}, {BACKDROP}", seed=member.seed + 1000 * index)
            for index, (_, view) in enumerate(VIEWS)]


def build(ids: list[str] | None = None, *, rebuild: bool = False, progress=None) -> list[CastMember]:
    """Generate reference images for these cast members (default: every one without images)."""
    chosen = [member for member in members() if (ids is None or member.id in ids)
              and (rebuild or ids is not None or not member.images)]
    designs = [member for member in chosen if member.design]
    chosen = [member for member in chosen if not member.design]
    designed = []
    if designs:  # animated design characters: one sheet + a portrait made from it (composite.py)
        from . import composite

        designed = composite.build_designs(designs)
        for member in designed:
            if progress:
                progress(member)
    prompts = [prompt for member in chosen for prompt in reference_prompts(member)]
    if not prompts:
        return designed
    per = len(VIEWS)
    built = []

    def finished(index, result):  # one ComfyUI session for the whole cast; save each member as it completes
        if result is None or "error" in result or (index + 1) % per:
            return
        member = chosen[index // per]
        images = [item["id"] for item in results_so_far[index + 1 - per:index + 1]]
        built.append(save(member.model_copy(update={"images": images})))
        if progress:
            progress(built[-1])

    results_so_far: list[dict] = []

    def track(index, result):
        if result is not None:
            results_so_far.append(result)
        finished(index, result)

    results = visuals.generate(prompts, progress=track)
    failed = [item["error"] for item in results if "error" in item]
    if failed:
        raise RuntimeError(f"Built {len(built)} of {len(chosen)} cast members; then: {failed[0]}")
    return designed + built


def shot_prompt(ids: list[str], action: str) -> str:
    """Style first (from the first featured character), then the action, then each character's fixed
    description, so every shot of a character repeats the same traits word for word."""
    featured = [get(ident) for ident in ids]
    if not featured:
        return action
    people = "; ".join(f"{member.name}: {member.description}" for member in featured)
    return f"{style_prompt(featured[0])}, {action.strip().rstrip('.')}. Featuring {people}"


def reference(ids: list[str]) -> str | None:
    """The first featured character's portrait, as an img2img reference image id."""
    for ident in ids:
        images = get(ident).images
        if images:
            return images[0]
    return None


def outfit_reference(member: CastMember) -> str | None:
    """Image id of the member cut out (rembg, cutout.py) onto neutral grey: the outfit adapter conveys clothes from
    it without the portrait's background (with the full portrait, run 9's kitchen singles turned into outdoor
    bokeh). Cached per portrait in data/cast_outfits.json; None without a portrait or a usable cut-out."""
    import uuid

    import cv2
    from PIL import Image

    from ..pipeline import cutout
    from . import face_id

    if not member.images:
        return None
    portrait = member.images[0]
    index_path = settings.data_dir / "cast_outfits.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else {}
    cached = index.get(member.id)
    if cached and cached.get("portrait") == portrait:
        try:
            visuals.image_path(cached["image"])
            return cached["image"]
        except KeyError:
            pass
    frame = cv2.imread(str(visuals.image_path(portrait)))
    boxes = face_id.boxes(frame)
    face = max(boxes, key=lambda b: b[2] * b[3]) if boxes else None
    face_x = (face[0] + face[2] / 2) / frame.shape[1] if face else 0.5
    person = cutout.cutout(frame, face_x)
    if person is None:
        return None
    height, width = frame.shape[:2]
    board = Image.new("RGB", (width, height), (128, 128, 128))
    scale = min(width / person.width, height / person.height)
    person = person.resize((round(person.width * scale), round(person.height * scale)), Image.LANCZOS)
    board.paste(person, ((width - person.width) // 2, height - person.height), person)
    ident = uuid.uuid4().hex
    with atomic_output(visuals._root() / f"{ident}.png") as staged:
        board.save(staged, format="PNG")
    index[member.id] = {"portrait": portrait, "image": ident}
    with _lock, atomic_output(index_path) as staged:
        staged.write_text(json.dumps(index, indent=1), encoding="utf-8")
    return ident


def describe(member: CastMember, llm) -> str:
    """Rewrite a member's description from their canonical portrait (vision model), so text and reference image
    agree: the outfit adapter and the prompt pulled in different directions when Asha's portrait showed a beige
    coat and her text said a mustard kurta (outfit ΔE 35-48 between shots)."""
    if not member.images:
        raise ValueError(f"{member.name} has no portrait yet; build the cast first")
    result = llm.chat_json(
        "Describe this character for an image generator so every later picture shows the SAME person and outfit. "
        "One line, under 300 characters, comma-separated: apparent age and build, face and skin, hair (colour, "
        "length, style), then EXACTLY the visible clothes with colours (every layer), then accessories. Describe "
        "only what is visible. Keep this fixed trait if it fits the picture: " + member.description,
        {"type": "object", "required": ["description"],
         "properties": {"description": {"type": "string", "minLength": 20, "maxLength": 350}}},
        temperature=0.2, think=False, images=[visuals.image_path(member.images[0]).read_bytes()])
    text = result.get("description", "").strip() if isinstance(result, dict) else ""
    if len(text) < 20:
        raise RuntimeError(f"No usable description for {member.name}")
    return text[:350]


def contact_sheet(output: Path, ids: list[str] | None = None) -> Path:
    from PIL import Image, ImageDraw

    chosen = [member for member in members() if member.images and (ids is None or member.id in ids)]
    if not chosen:
        raise ValueError("No cast member has reference images yet; run --build first")
    tile_w, tile_h = 256, 341
    columns = min(6, len(chosen))
    rows = -(-len(chosen) // columns)
    sheet = Image.new("RGB", (tile_w * columns, (tile_h + 28) * rows), "white")
    draw = ImageDraw.Draw(sheet)
    for index, member in enumerate(chosen):
        x, y = index % columns * tile_w, index // columns * (tile_h + 28)
        with Image.open(visuals.image_path(member.images[0])) as image:
            sheet.paste(image.convert("RGB").resize((tile_w, tile_h)), (x, y))
        draw.text((x + 8, y + tile_h + 6), f"{member.name} ({member.kind})", fill="black")
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=90)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--build", nargs="*", metavar="ID", help="generate references (no ids: missing ones)")
    parser.add_argument("--sheet", type=Path, help="write a labelled contact sheet of the portraits")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--describe", nargs="*", metavar="ID", help="rewrite descriptions from the portraits (vision)")
    args = parser.parse_args(argv)
    if args.build is not None:
        build(args.build or None, progress=lambda m: print(f"built {m.id}: {m.images}", flush=True))
    if args.describe is not None:
        from ..pipeline.llm import OllamaClient

        llm = OllamaClient()
        try:
            for member in members():
                if (args.describe and member.id not in args.describe) or member.kind != "human":
                    continue
                before, after = member.description, describe(member, llm)
                save(member.model_copy(update={"description": after}))
                print(f"{member.id}:\n  was: {before}\n  now: {after}", flush=True)
        finally:
            llm.unload()
    if args.sheet:
        print(contact_sheet(args.sheet))
    if args.list or (args.build is None and not args.sheet and args.describe is None):
        for member in members():
            print(f"{member.id:8} {member.kind:9} images={len(member.images)} voice={member.voice}  {member.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
