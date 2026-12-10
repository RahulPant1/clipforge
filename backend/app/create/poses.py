"""Pose library for design characters (Character Studio → Poses; posters such as Release Watch use them).

A design character is ONE drawing (composite.py). A pose = SDXL following an OpenPose skeleton drawn here by code
(POSES: 18 COCO keypoints in shares of the frame, the standard OpenPose colours), the portrait on the face adapter and
the design sheet on the whole-look adapter (visuals.py), the character's own style + description in the prompt, on
the flat grey sheet → composite.matte → an RGBA cut-out in data/characters/poses/<id>/<name>.png. Studio sheet
"poses" = {name: {made, seed, image}}. Small details (goggles, logos) can drift between poses: Redo makes a new take.
Needs the OpenPose ControlNet (visuals.pose_setup()).
"""
import time
from pathlib import Path

from PIL import Image, ImageDraw

from ..config import settings
from ..files import atomic_output
from ..models import VisualPrompt
from . import cast, composite, visuals

# keypoints (x, y as shares of the frame; the character faces us, so its RIGHT side is on the image's left):
# 0 nose 1 neck 2 r-shoulder 3 r-elbow 4 r-wrist 5 l-shoulder 6 l-elbow 7 l-wrist 8 r-hip 9 r-knee 10 r-ankle
# 11 l-hip 12 l-knee 13 l-ankle 14 r-eye 15 l-eye 16 r-ear 17 l-ear
STAND = {0: (.5, .16), 1: (.5, .25), 2: (.41, .26), 3: (.38, .40), 4: (.37, .53), 5: (.59, .26), 6: (.62, .40),
         7: (.63, .53), 8: (.45, .55), 9: (.45, .72), 10: (.45, .90), 11: (.55, .55), 12: (.55, .72), 13: (.55, .90),
         14: (.48, .145), 15: (.52, .145), 16: (.46, .155), 17: (.54, .155)}
POSES = {  # name: (label, words for the prompt, keypoints changed from STAND)
    "pointing": ("Pointing", "pointing to the side with one arm stretched out", {3: (.30, .24), 4: (.18, .20)}),
    "thumbs_up": ("Thumbs up", "giving a thumbs up with one hand", {3: (.36, .38), 4: (.40, .28)}),
    "arms_crossed": ("Arms crossed", "arms crossed over the chest, sceptical",
                     {3: (.40, .40), 4: (.56, .36), 6: (.60, .40), 7: (.44, .36)}),
    "shrug": ("Shrug", "shrugging with both palms up", {2: (.41, .24), 5: (.59, .24), 3: (.32, .34), 4: (.27, .26),
                                                         6: (.68, .34), 7: (.73, .26)}),
    "thinking": ("Thinking", "thinking with a hand on the chin",
                 {3: (.40, .40), 4: (.47, .21), 6: (.60, .40), 7: (.46, .40)}),
    "holding_card": ("Holding a card", "holding a blank card in front of the chest with both hands",
                     {3: (.38, .40), 4: (.44, .35), 6: (.62, .40), 7: (.56, .35)}),
    "waving": ("Waving", "waving hello with one raised hand", {3: (.32, .22), 4: (.30, .08)}),
    "facepalm": ("Facepalm", "facepalm, one hand over the face", {3: (.40, .36), 4: (.50, .15)}),
    "celebrating": ("Celebrating", "celebrating with both arms raised high",
                    {3: (.33, .16), 4: (.27, .05), 6: (.67, .16), 7: (.73, .05)}),
    # a seated "at a laptop" pose drew him standing, no laptop (2026-12-10): a skeleton can't force a prop or a seat
    "relaxed": ("Hands in pockets", "relaxed and casual, both hands in the trouser pockets",
                {4: (.42, .52), 7: (.58, .52)}),
}
LIMBS = [(1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10), (1, 11), (11, 12), (12, 13), (1, 0),
         (0, 14), (14, 16), (0, 15), (15, 17)]
COLOURS = [(255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0), (0, 255, 0),
           (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255), (0, 0, 255), (85, 0, 255),
           (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85)]
STRENGTH = 0.9  # how strictly SDXL follows the skeleton
CANVAS_DENOISE = 0.9  # img2img from a flat sheet-grey canvas: from an empty latent Lightning drew scenery


def keypoints(name: str) -> dict[int, tuple[float, float]]:
    return {**STAND, **POSES[name][2]}


def skeleton(name: str, size: tuple[int, int] = (visuals.WIDTH, visuals.HEIGHT)) -> Image.Image:
    """The OpenPose drawing ControlNet reads: coloured limbs and joints on black."""
    width, height = size
    points = {k: (x * width, y * height) for k, (x, y) in keypoints(name).items()}
    picture = Image.new("RGB", size, (0, 0, 0))
    draw = ImageDraw.Draw(picture)
    stick = max(4, width // 120)
    for k, (a, b) in enumerate(LIMBS):
        colour = tuple(int(c * 0.6) for c in COLOURS[k % len(COLOURS)])
        draw.line([points[a], points[b]], fill=colour, width=stick * 2)
    for k, (x, y) in points.items():
        draw.ellipse([x - stick, y - stick, x + stick, y + stick], fill=COLOURS[k])
    return picture


def folder(ident: str) -> Path:
    cast.get(ident)  # KeyError for an unknown character
    return settings.data_dir / "characters" / "poses" / ident


def path(ident: str, name: str) -> Path:
    if name not in POSES:
        raise KeyError(name)
    return folder(ident) / f"{name}.png"


def cutout(ident: str, name: str) -> Image.Image | None:
    """The pose's RGBA cut-out, None when it was never made."""
    try:
        file = path(ident, name)
    except KeyError:
        return None
    return Image.open(file).convert("RGBA") if file.is_file() else None


def made(ident: str) -> list[str]:
    try:
        return [name for name in POSES if path(ident, name).is_file()]
    except KeyError:
        return []


def prompt(member, name: str) -> str:
    return (f"{cast.style_prompt(member)}, full body character design, {POSES[name][1]}, the whole figure visible "
            f"from head to feet, centered, {member.description}, isolated on a flat plain light grey background, "
            f"no floor, no shadow, no text")


def make(ident: str, names: list[str], seed: int | None = None) -> dict:
    """Draw the poses (one ComfyUI session), cut each out, save them. Returns {name: {made, seed, image}}."""
    from .character_studio import _save_sheet, sheet

    member = cast.get(ident)
    if not member.design or len(member.images) < 2:
        raise ValueError(f"{member.name} has no design yet: build the character first")
    names = [name for name in names if name in POSES] or list(POSES)
    problem = visuals.pose_setup()
    if problem:
        raise ValueError(problem)
    base = seed if seed is not None else int(time.time()) % 100000
    skeletons = []
    for name in names:
        skeletons.append(composite._save_png(skeleton(name)))
    canvas = composite._save_png(Image.new("RGB", (visuals.WIDTH, visuals.HEIGHT), composite.SHEET))
    prompts = [VisualPrompt(prompt=prompt(member, name), pose_image=bone, pose_strength=STRENGTH,
                            identity_image=member.images[1], outfit_image=member.images[0], seed=base + k,
                            reference_image=canvas, denoise=CANVAS_DENOISE, model="sdxl", upscale=False)
               for k, (name, bone) in enumerate(zip(names, skeletons, strict=True))]
    try:
        made_now = visuals.generate(prompts)
    finally:
        for bone in [*skeletons, canvas]:
            visuals.discard(bone)
    record = sheet(ident)
    saved = {name: value for name, value in (record.get("poses") or {}).items() if name in POSES}
    target = folder(ident)
    target.mkdir(parents=True, exist_ok=True)
    failed = []
    for name, item, request in zip(names, made_now, prompts, strict=True):
        if "error" in item:
            failed.append(f"{POSES[name][0]}: {item['error']}")
            continue
        with Image.open(visuals.image_path(item["id"])) as picture:
            cut = composite.matte(picture.convert("RGB"))
        with atomic_output(target / f"{name}.png") as staged:
            cut.save(staged, format="PNG")
        old = saved.get(name, {}).get("image")
        if old and old != item["id"]:
            visuals.discard(old)
        saved[name] = {"made": round(time.time()), "seed": request.seed, "image": item["id"]}
    _save_sheet({**sheet(ident), "poses": saved})
    if failed and len(failed) == len(names):
        raise RuntimeError("Poses failed: " + "; ".join(failed))
    return saved


def forget(ident: str) -> None:
    target = settings.data_dir / "characters" / "poses" / ident
    for file in target.glob("*.png") if target.is_dir() else []:
        file.unlink(missing_ok=True)


def choices() -> list[dict]:
    return [{"name": name, "label": label} for name, (label, _, _) in POSES.items()]
