"""Character Studio: make animated design characters from a description or from photos of a person (with consent).

From a description: a new CastMember(design=True, animated3d) → composite.build_designs (the same path as Tiko/Zara).
From photos (roadmap "Characters from photos"):
  person record     data/people/<id>/person.json + photos/ — consent_at is REQUIRED (like tts.create for voices);
                    deleting a person deletes their photos, variants and the character made from them
  check_photo()     one person (YuNet faces), face size, sharpness, head turn → kind face | body | upper, warnings
  white_balance()   grey-world correction toward neutral (the user's restaurant photo had a warm cast that would
                    otherwise become the character's permanent skin/shirt colour)
  sheet_source()    the best photo cut out (rembg human seg, the person WITH the face; others dropped) on the flat grey
                    design sheet (composite.SHEET), feet at the bottom margin — the outfit reference
  variants()        pass 1: design_draft() = the description as an animated design on the grey sheet (FLUX, like the
                    starter designs); pass 2: SDXL img2img of that draft at the DIAL strengths with IP-Adapter
                    plus-face on the face photo + the outfit adapter on the body cut-out (sheet_source). Measured on
                    a generated stand-in: photo img2img + face adapter in ONE pass stayed a photograph at 0.5-0.7
  choose()          the picked take becomes the design sheet → composite.finish_designs (portrait from its head crop,
                    2x sheet, mouth mark by YuNet when found) → a design character every feature can use
A held object (a glass, a phone) is not masked: describe() asks the vision model what they hold (person["holding"])
and the studio warns, since the outfit adapter sees the body cut-out with it.
"""
import json
import logging
import re
import shutil
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from ..config import settings
from ..files import atomic_output
from ..models import CastMember, VisualPrompt
from . import cast, composite, visuals

log = logging.getLogger(__name__)

DIAL = (0.3, 0.4, 0.5)  # pass-2 strength over the cartoon draft (0.65 was a photograph again on the stand-in trial)
LABELS = ("most cartoon", "balanced", "most like the photo")
MIN_FACE = 0.08  # face height share of the photo (as the roadmap's photo checks)
MAX_TURN = 0.3
MIN_SHARP = 60.0  # variance of the Laplacian on the face crop: lower = blurred
MAX_PHOTOS = 5
SHEET_SIZE = (768, 1024)
STYLE = "animated3d"


def _root() -> Path:
    return settings.data_dir / "people"


def _folder(ident: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{12}", ident):
        raise KeyError(ident)
    return _root() / ident


def _write(person: dict) -> dict:
    folder = _folder(person["id"])
    folder.mkdir(parents=True, exist_ok=True)
    with atomic_output(folder / "person.json") as staged:
        staged.write_text(json.dumps(person, indent=1, ensure_ascii=False), encoding="utf-8")
    return person


def get(ident: str) -> dict:
    path = _folder(ident) / "person.json"
    if not path.is_file():
        raise KeyError(ident)
    return json.loads(path.read_text(encoding="utf-8"))


def people() -> list[dict]:
    found = []
    for path in sorted(_root().glob("*/person.json")) if _root().is_dir() else []:
        try:
            found.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(found, key=lambda person: person.get("created", 0), reverse=True)


# --------------------------------------------------------------------------- photos


def white_balance(image: Image.Image, strength: float = 0.7) -> Image.Image:
    """Grey-world colour correction, partway (`strength`), so a warm or cool cast does not become the design."""
    rgb = np.asarray(image.convert("RGB"), np.float32)
    means = rgb.reshape(-1, 3).mean(axis=0)
    gain = (means.mean() / np.maximum(means, 1.0)) ** strength
    return Image.fromarray(np.clip(rgb * gain, 0, 255).astype(np.uint8))


def _faces(image: Image.Image):
    import cv2

    from . import face_id

    models = face_id._models()
    if models is None:
        return None
    frame = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    height, width = frame.shape[:2]
    detector = models[0]
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame)
    return [] if faces is None else [face for face in faces if face[14] >= 0.6]


def check_photo(image: Image.Image) -> dict:
    """What this photo can give the character, and what is wrong with it. kind: face (head and shoulders), upper
    (waist up) or body (full body); usable False when it cannot be the face source."""
    import cv2

    width, height = image.size
    faces = _faces(image)
    warnings = []
    if faces is None:
        return {"usable": False, "kind": None, "warnings": ["Face detection is not available"]}
    if not faces:
        return {"usable": False, "kind": None, "warnings": ["No face found: use a photo with the face clearly visible"]}
    if len(faces) > 1:
        sizes = sorted((float(face[3]) for face in faces), reverse=True)
        if sizes[1] > 0.6 * sizes[0]:
            warnings.append("More than one person: use a photo of this person alone")
    face = max(faces, key=lambda item: item[2] * item[3])
    share = float(face[3]) / height
    eyes = (face[4] + face[6]) / 2
    spread = max(1.0, abs(float(face[6] - face[4])))
    turn = float((face[8] - eyes) / spread)
    x, y, w, h = (int(v) for v in face[:4])
    crop = np.asarray(image.convert("L"))[max(0, y):y + h, max(0, x):x + w]
    sharp = float(cv2.Laplacian(crop, cv2.CV_64F).var()) if crop.size else 0.0
    if share < MIN_FACE:
        warnings.append("The face is small: a closer photo gives a better likeness")
    if abs(turn) > MAX_TURN:
        warnings.append("The head is turned: add a photo looking at the camera")
    if sharp < MIN_SHARP:
        warnings.append("The face looks blurred")
    kind = "face" if share >= 0.22 else "upper" if share >= 0.11 else "body"
    usable = share >= MIN_FACE * 0.75 and sharp >= MIN_SHARP * 0.5
    return {"usable": usable, "kind": kind, "face_share": round(share, 3), "turn": round(turn, 3),
            "sharpness": round(sharp, 1), "face_box": [x, y, w, h], "warnings": warnings}


def create_person(name: str, photos: list[tuple[str, bytes]], consent: bool) -> dict:
    """A person record with their photos. consent = they agreed to an animated character made from their likeness."""
    if not consent:
        raise ValueError("Confirm that this person agreed to an animated character made from their photos")
    if not name.strip() or not 1 <= len(photos) <= MAX_PHOTOS:
        raise ValueError(f"Name the person and add 1-{MAX_PHOTOS} photos")
    from io import BytesIO

    ident = uuid.uuid4().hex[:12]
    folder = _folder(ident) / "photos"
    folder.mkdir(parents=True, exist_ok=True)
    stored = []
    for index, (_, data) in enumerate(photos):
        with Image.open(BytesIO(data)) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGB")
        image.thumbnail((1600, 1600))
        file = f"photo_{index + 1}.jpg"
        image.save(folder / file, quality=92)
        stored.append({"file": file, **check_photo(image)})
    if not any(photo["usable"] for photo in stored):
        shutil.rmtree(_folder(ident), ignore_errors=True)
        raise ValueError("None of these photos shows a clear face; add a sharp, front-facing photo")
    return _write({"id": ident, "name": name.strip()[:40], "consent_at": time.time(), "created": time.time(),
                   "photos": stored, "description": "", "variants": [], "character": None})


def delete_person(ident: str) -> None:
    """Remove the person, their photos, their variant stills and the character made from them."""
    person = get(ident)
    for variant in person.get("variants", []):
        visuals.discard(variant["id"])
    if person.get("draft"):
        visuals.discard(person["draft"])
    if person.get("character"):
        cast.remove(person["character"])
    shutil.rmtree(_folder(ident), ignore_errors=True)


def _photo(person: dict, entry: dict) -> Image.Image:
    with Image.open(_folder(person["id"]) / "photos" / entry["file"]) as image:
        return white_balance(image)


def face_photo(person: dict) -> dict:
    usable = [p for p in person["photos"] if p["usable"]]
    return max(usable, key=lambda p: (abs(p.get("turn", 0)) <= MAX_TURN, p.get("face_share", 0), p.get("sharpness", 0)))


def body_photo(person: dict) -> dict | None:
    """The photo showing the most of the body (full body before waist-up); None when there are only head shots."""
    candidates = [p for p in person["photos"] if p["usable"] and p["kind"] in ("body", "upper")]
    return min(candidates, key=lambda p: p.get("face_share", 1)) if candidates else None


def describe(person: dict, llm) -> str:
    """Stable traits from the photos (vision model), shown for editing before the character is built."""
    from io import BytesIO

    entries = [face_photo(person)]
    body = body_photo(person)
    if body is not None and body["file"] != entries[0]["file"]:
        entries.append(body)
    images = []
    for entry in entries:
        data = BytesIO()
        _photo(person, entry).save(data, format="JPEG", quality=88)
        images.append(data.getvalue())
    result = llm.chat_json(
        "Describe this person so an artist can draw them as a cute 3D animated character that is clearly the same "
        "person. ONE line under 300 characters of short descriptive phrases separated by commas, each phrase naming "
        "what it describes, in this order: age and gender (\"man in his late 50s\"), build (\"stocky build\"), "
        "skin tone (\"light tan skin\"), hair (\"short curly grey hair\"), glasses / facial hair / jewellery "
        "only if present, then each visible garment with its colour (\"green denim jacket over a white t-shirt\"). "
        "Never write a bare value or \"none\". Only what is visible; no name, no guesses about who they are; "
        "ignore anything they hold and other people. The examples only show the format: describe THIS person. "
        "holding = what they hold in their hands or arms (\"a wine glass\", \"a phone\"), \"\" if their hands "
        "are empty or not visible.",
        {"type": "object", "required": ["description", "holding"],
         "properties": {"description": {"type": "string", "minLength": 20, "maxLength": 350},
                        "holding": {"type": "string", "maxLength": 60}}},
        temperature=0.2, think=False, images=images)
    text = result.get("description", "").strip() if isinstance(result, dict) else ""
    if len(text) < 20:
        raise RuntimeError("No usable description from these photos")
    holding = str(result.get("holding") or "").strip(" .\"'")[:60]
    person["description"] = text[:350]
    person["holding"] = "" if holding.lower() in ("", "none", "nothing", "n/a", "no") else holding
    _write(person)
    return person["description"]


def sheet_source(person: dict) -> str | None:
    """The person cut out of their best body photo onto the flat grey design sheet (feet at the bottom margin), saved as
    a still — the img2img source for the variants. None when only head shots exist (the body is then generated)."""
    import cv2

    from ..clips import cutout

    entry = body_photo(person)
    if entry is None:
        return None
    image = _photo(person, entry)
    x, y, w, h = entry["face_box"]
    mask = cutout._mask(np.asarray(image))
    person_mask = cutout.pick_person(mask, (x + w / 2) / image.width)
    if person_mask is None:
        return None
    ys, xs = np.nonzero(person_mask > 127)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    figure = image.crop(box)
    alpha = Image.fromarray(cv2.GaussianBlur(person_mask, (0, 0), 1.2)).crop(box)
    width, height = SHEET_SIZE
    scale = min(height * 0.9 / figure.height, width * 0.8 / figure.width)
    figure = figure.resize((max(1, round(figure.width * scale)), max(1, round(figure.height * scale))), Image.LANCZOS)
    alpha = alpha.resize(figure.size, Image.LANCZOS)
    sheet = Image.new("RGB", SHEET_SIZE, composite.SHEET)
    sheet.paste(figure, ((width - figure.width) // 2, round(height * 0.95) - figure.height), alpha)
    return composite._save_png(sheet)


def _face_crop(person: dict) -> str:
    entry = face_photo(person)
    image = _photo(person, entry)
    x, y, w, h = entry["face_box"]
    pad = 0.6
    box = (max(0, int(x - w * pad)), max(0, int(y - h * pad)), min(image.width, int(x + w * (1 + pad))),
           min(image.height, int(y + h * (1 + pad))))
    return composite._save_png(image.crop(box))


def design_draft(person: dict, seed: int) -> VisualPrompt:
    """Pass 1: the person as an animated design on the flat grey sheet, from the description alone (FLUX when installed,
    like the starter designs). Photo img2img + face adapter in ONE pass stayed a photograph at every strength."""
    member = CastMember(id="draft", name="draft", kind="animated", style=STYLE, description=person["description"],
                        design=True, seed=seed)
    return composite.design_prompt(member)


def variant_prompts(person: dict, draft: str, face: str, outfit: str | None, seed: int) -> list[VisualPrompt]:
    """Pass 2: the draft pulled toward the person — face adapter on the face photo, outfit adapter on the body cut-out —
    at the DIAL strengths (higher = more of the person, lower = more of the cartoon draft)."""
    style = cast.styles()[STYLE]
    text = (f"{style}, full body character design, the whole figure visible from head to feet, centered, "
            f"{person['description']}, isolated on a flat plain light grey background, no floor, no shadow, no text")
    return [VisualPrompt(prompt=text, reference_image=draft, denoise=strength, identity_image=face,
                         outfit_image=outfit, seed=seed + i, model="sdxl", upscale=False)
            for i, strength in enumerate(DIAL)]


def variants(ident: str, seed: int | None = None) -> dict:
    """Three takes on the likeness dial (more cartoon ↔ more like the photo) for the user to pick from."""
    person = get(ident)
    if not person.get("description"):
        raise ValueError("Describe the person first (edit the description if needed)")
    for old in person.get("variants", []) + ([person["draft"]] if person.get("draft") else []):
        visuals.discard(old["id"] if isinstance(old, dict) else old)
    seed = seed if seed is not None else int(time.time()) % 100000
    drafted = visuals.generate([design_draft(person, seed)])[0]
    if "error" in drafted:
        raise RuntimeError(f"Character design failed: {drafted['error']}")
    outfit, face = sheet_source(person), _face_crop(person)
    made = visuals.generate(variant_prompts(person, drafted["id"], face, outfit, seed))
    for temporary in (outfit, face):
        if temporary:
            visuals.discard(temporary)
    failed = [item["error"] for item in made if "error" in item]
    if failed:
        visuals.discard(drafted["id"])
        raise RuntimeError(f"Character variants failed: {failed[0]}")
    person["variants"] = [{"id": item["id"], "label": label, "seed": seed, "likeness": _likeness_of(person, item["id"])}
                          for item, label in zip(made, LABELS, strict=True)]
    person.update(draft=drafted["id"], from_body_photo=outfit is not None)
    return _write(person)


def _likeness_of(person: dict, image_id: str) -> dict | None:
    """likeness() of a take against the person's face photo; None when it cannot be measured (never fails takes)."""
    try:
        entry = face_photo(person)
        with Image.open(visuals.image_path(image_id)) as take:
            return likeness(_photo(person, entry), tuple(entry["face_box"]), take.convert("RGB"))
    except Exception as error:  # a measurement, not a step
        log.warning("Likeness of take %s not measured: %s", image_id, error)
        return None


def clean_sheet(image_id: str) -> str:
    """The take repainted onto a perfectly flat design sheet: rembg's human model cuts the character out (these are
    people), so the colour-key matte downstream never keeps the take's floor shadow or haze (on the stand-in trial
    they widened the cut-out and threw the portrait's head crop off-centre). Falls back to the take itself."""
    import cv2

    from ..clips import cutout

    with Image.open(visuals.image_path(image_id)) as picture:
        image = picture.convert("RGB")
    try:
        person = cutout.pick_person(cutout._mask(np.asarray(image)), None)
    except Exception:  # no rembg: the colour-key matte still works on most takes
        log.exception("Cutting out the chosen take failed; using it as it is")
        person = None
    if person is None:
        return image_id
    alpha = Image.fromarray(cv2.GaussianBlur(person, (0, 0), 1.0))
    sheet = Image.new("RGB", image.size, composite.SHEET)
    sheet.paste(image, (0, 0), alpha)
    return composite._save_png(sheet)


def _slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "character"
    taken = {member.id for member in cast.members()}
    ident, n = base, 2
    while ident in taken:
        ident, n = f"{base}-{n}"[:40], n + 1
    return ident


def choose(ident: str, variant: int, name: str | None = None, voice: str = "kokoro:af_heart",
           height: float = 1.0) -> CastMember:
    """The picked take becomes the person's design character (portrait, 2x sheet, mouth mark)."""
    person = get(ident)
    if not 0 <= variant < len(person.get("variants", [])):
        raise ValueError("Pick one of the three takes")
    chosen = person["variants"][variant]
    member = CastMember(id=_slug(name or person["name"]), name=(name or person["name"])[:40], kind="animated",
                        style=STYLE, description=person["description"], voice=voice, seed=chosen["seed"],
                        design=True, height=height)
    sheet = clean_sheet(chosen["id"])
    built = composite.finish_designs([(member, sheet)])[0]
    if sheet != chosen["id"]:
        visuals.discard(chosen["id"])
    for other in person["variants"]:
        if other["id"] != chosen["id"]:
            visuals.discard(other["id"])
    if person.get("draft"):
        visuals.discard(person["draft"])
    person.update(character=built.id, variants=[], draft=None)  # the character owns the result now
    _write(person)
    return built


def from_description(name: str, description: str, voice: str = "kokoro:af_heart", height: float = 1.0,
                     seed: int | None = None, style: str = STYLE) -> CastMember:
    """A new design character from words, like the starter designs."""
    if not name.strip() or len(description.strip()) < 10:
        raise ValueError("Name the character and describe them")
    if style not in cast.styles():
        raise ValueError(f"style: one of {', '.join(cast.styles())}")
    member = CastMember(id=_slug(name), name=name.strip()[:40], kind="animated", style=style,
                        description=description.strip()[:350], voice=voice, design=True, height=height,
                        seed=seed if seed is not None else int(time.time()) % 100000)
    return composite.build_designs([member])[0]


# --- likeness: how much of the person a take keeps -------------------------------------------------------------------
REGIONS = {  # (x0, y0, x1, y1) as shares of the face box: where each colour is read
    "skin": (0.3, 0.45, 0.7, 0.7),  # cheeks and nose, under the eyes
    "hair": (0.25, -0.22, 0.75, -0.04),  # just above the forehead
    "top": (0.2, 1.35, 0.8, 1.9),  # the garment under the chin
}


def _face_of(picture: Image.Image) -> tuple[int, int, int, int] | None:
    """(x, y, w, h) of the largest face YuNet finds, None when none (or no model)."""
    faces = _faces(picture)
    if not faces:
        return None
    face = max(faces, key=lambda item: item[2] * item[3])
    return tuple(int(v) for v in face[:4])


def take_face(take: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]] | None:
    """The take on grey (its sheet cut out) and its face box: YuNet's, else the face part of the head square (big
    cartoon eyes are not always a face to YuNet)."""
    cut = composite.matte(take)
    board = Image.new("RGB", cut.size, composite.SHEET)
    board.paste(cut, (0, 0), cut)
    found = _face_of(board)
    if found:
        return board, found
    head = composite._head_box(cut)
    if head is None:
        return None
    left, top, side = head
    return board, (int(left + 0.2 * side), int(top + 0.2 * side), int(0.6 * side), int(0.62 * side))


def _colour(picture: Image.Image, face: tuple[int, int, int, int], region: str) -> np.ndarray | None:
    import cv2

    x, y, w, h = face
    rx0, ry0, rx1, ry1 = REGIONS[region]
    box = (int(x + rx0 * w), int(y + ry0 * h), int(x + rx1 * w), int(y + ry1 * h))
    box = (max(0, box[0]), max(0, box[1]), min(picture.width, box[2]), min(picture.height, box[3]))
    if box[2] - box[0] < 3 or box[3] - box[1] < 3:
        return None
    lab = cv2.cvtColor(np.asarray(picture.convert("RGB").crop(box)), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(float)
    grey = np.array([composite.SHEET[0], composite.SHEET[1], composite.SHEET[2]], np.uint8).reshape(1, 1, 3)
    sheet = cv2.cvtColor(grey, cv2.COLOR_RGB2LAB).reshape(3).astype(float)
    lab = lab[np.linalg.norm(lab - sheet, axis=1) > 6]  # not the sheet showing through
    if len(lab) < 10:
        return None
    return np.median(lab, axis=0) * np.array([100 / 255, 1, 1]) - np.array([0, 128, 128])  # → L 0-100, a, b


def _face_square(picture: Image.Image, face: tuple[int, int, int, int], pad: float = 0.35) -> Image.Image:
    x, y, w, h = face
    side = int(max(w, h) * (1 + 2 * pad))
    cx, cy = x + w / 2, y + h / 2
    return picture.convert("RGB").crop((int(cx - side / 2), int(cy - side / 2), int(cx + side / 2),
                                        int(cy + side / 2)))


def likeness(photo: Image.Image, photo_face: tuple[int, int, int, int], take: Image.Image) -> dict:
    """How much of the person a take keeps: "look" (DINOv2 similarity of the two face crops), "face" (SFace, None
    when a face is not found in both — cartoon faces often are not), and colour distances (ΔE, Lab) of skin, hair and
    top. Measures, not a verdict: see characters.py in app/create/CLAUDE.md for what the stand-in trial showed."""
    from . import face_id, identity

    found = take_face(take)
    if found is None:
        return {"look": None, "face": None, "colours": {}}
    board, face = found
    a, b = _face_square(photo, photo_face), _face_square(board, face)
    out = {"look": round(identity.similarity(a, b), 3), "face": None, "colours": {}}
    if face_id.available():
        import cv2

        first = face_id.features(cv2.cvtColor(np.asarray(a), cv2.COLOR_RGB2BGR))
        second = face_id.features(cv2.cvtColor(np.asarray(b), cv2.COLOR_RGB2BGR))
        if first and second:
            out["face"] = round(face_id.similarity(first[0], second[0]), 3)
    for region in REGIONS:
        p, t = _colour(photo, photo_face, region), _colour(board, face, region)
        if p is not None and t is not None:
            out["colours"][region] = round(float(np.linalg.norm(p - t)), 1)
    return out
