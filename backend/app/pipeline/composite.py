"""Animated characters that stay pixel-identical across shots: design once, composite, then animate.

The WhatsApp 3D sample keeps its pea pod and snail exactly on model because each is one design that moves. Our
animated cast drifted (Bolt became a different robot per shot) and neither the face adapter (no human face) nor the
outfit adapter held a cartoon design. So a `design` cast member is drawn ONCE:
  design_prompt()   full body on a flat grey sheet (FLUX when installed: sharper, follows prompts; else SDXL)
  matte()           colour-key cut-out against that known sheet (rembg's human model fails on pandas and robots)
  head_crop()       the head region of the same sheet, upscaled, then lightly redetailed → the close-up source,
                    so portrait and full body cannot disagree
and every shot is BUILT from those pixels:
  compose()         a generated location with nobody in it + the cut-out placed by shot kind (feet on a baseline,
                    facing the planned side, contact shadow) → a gentle SDXL pass (HARMONIZE denoise) blends light
                    and edges without redrawing the character → animate.py moves it (Wan / LTX start from it).
"""
import logging
from io import BytesIO

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from ..models import CastMember, Shot, VisualPrompt
from . import cast, visuals

log = logging.getLogger(__name__)

SHEET = (200, 200, 200)  # the flat background colour the design is generated on
KEY_DISTANCE = 32  # Lab distance from the sheet colour that counts as character
HARMONIZE = 0.3  # img2img strength of the blending pass: light and edges, not a redraw
LAYOUT = {  # kind → (character height as a share of the frame, feet baseline as a share of the height, source)
    "establishing": (0.38, 0.86, "body"), "wide": (0.52, 0.9, "body"), "two_shot": (0.55, 0.92, "body"),
    "insert": (0.45, 0.9, "body"), "over_shoulder": (0.95, 1.18, "head"), "close_up": (0.9, 1.12, "head"),
    "reaction": (0.9, 1.12, "head"),
}


def design_prompt(member: CastMember) -> VisualPrompt:
    style = cast.style_prompt(member)
    model = "flux" if visuals.flux_setup() is None else "sdxl"
    return VisualPrompt(prompt=f"{style}, full body character design, standing in a relaxed natural pose, "
                               f"three-quarter view, the whole figure visible from head to feet, centered, "
                               f"{member.description}, isolated on a flat plain light grey background, no floor, "
                               f"no shadow, no text", seed=member.seed, model=model)


def matte(picture: Image.Image) -> Image.Image:
    """RGBA cut-out of the character from its flat-grey design sheet (colour key + largest shape, feathered)."""
    import cv2

    rgb = np.asarray(picture.convert("RGB"))
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    border = np.concatenate([lab[:8].reshape(-1, 3), lab[-8:].reshape(-1, 3), lab[:, :8].reshape(-1, 3),
                             lab[:, -8:].reshape(-1, 3)])
    sheet = np.median(border, axis=0)
    mask = (np.linalg.norm(lab - sheet, axis=2) > KEY_DISTANCE).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if count > 1:
        biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        mask = (labels == biggest).astype(np.uint8)
    filled = mask.copy()
    flood = np.zeros((mask.shape[0] + 2, mask.shape[1] + 2), np.uint8)
    cv2.floodFill(filled, flood, (0, 0), 1)
    mask = mask | (1 - filled)  # holes inside the character (between an arm and the body stay open via flood)
    alpha = cv2.GaussianBlur(mask.astype(np.float32) * 255, (0, 0), 1.2).astype(np.uint8)
    rgba = picture.convert("RGBA")
    rgba.putalpha(Image.fromarray(alpha))
    box = rgba.getbbox()
    return rgba.crop(box) if box else rgba


def head_crop(cutout: Image.Image, size: int = 1024) -> Image.Image:
    """The head and shoulders of the full-body cut-out, square, upscaled to `size` on the sheet colour."""
    alpha = np.asarray(cutout.getchannel("A")) > 128
    rows = np.where(alpha.any(axis=1))[0]
    if rows.size < 4:  # nothing cut out (a blank sheet): the sheet itself, so a build never crashes
        board = Image.new("RGB", cutout.size, SHEET)
        board.paste(cutout, (0, 0), cutout)
        return board.resize((size, size), Image.LANCZOS)
    top, bottom = rows[0], rows[-1]
    height = bottom - top
    band = alpha[top:top + int(height * 0.3)]
    columns = np.where(band.any(axis=0))[0]
    centre = (columns[0] + columns[-1]) / 2 if columns.size else cutout.width / 2
    side = int(height * 0.48)
    left = int(max(0, min(cutout.width - side, centre - side / 2)))
    crop = cutout.crop((left, max(0, top - int(height * 0.04)), left + side, top + side - int(height * 0.04)))
    board = Image.new("RGB", crop.size, SHEET)
    board.paste(crop, (0, 0), crop)
    return board.resize((size, size), Image.LANCZOS)


def _save_png(picture: Image.Image) -> str:
    import uuid

    from ..files import atomic_output

    ident = uuid.uuid4().hex
    with atomic_output(visuals._root() / f"{ident}.png") as staged:
        picture.save(staged, format="PNG")
    return ident


def build_designs(members: list[CastMember]) -> list[CastMember]:
    """Design sheet (one generation) → portrait made FROM it (head crop + light SDXL pass) → images [sheet,
    portrait]. One session per model."""
    sheets = visuals.generate([design_prompt(member) for member in members])
    failed = [item["error"] for item in sheets if "error" in item]
    if failed:
        raise RuntimeError(f"Design failed: {failed[0]}")
    crops = []
    for sheet in sheets:
        with Image.open(visuals.image_path(sheet["id"])) as picture:
            crops.append(_save_png(head_crop(matte(picture))))
    refined = visuals.generate([VisualPrompt(
        prompt=f"{cast.style_prompt(member)}, close-up character portrait, head and shoulders, {member.description}, "
               f"plain light grey background", reference_image=crop, denoise=0.3, seed=member.seed + 1)
        for member, crop in zip(members, crops, strict=True)])
    built = []
    for member, sheet, portrait, crop in zip(members, sheets, refined, crops, strict=True):
        visuals.discard(crop)
        if "error" in portrait:
            raise RuntimeError(f"{member.name}: {portrait['error']}")
        built.append(cast.save(member.model_copy(update={"images": [sheet["id"], portrait["id"]]})))
    return built


def _layer(member: CastMember, source: str, height_px: int, flip: bool) -> Image.Image:
    with Image.open(visuals.image_path(member.images[0 if source == "body" else 1])) as picture:
        piece = matte(picture)
    scale = height_px / piece.height
    piece = piece.resize((max(1, round(piece.width * scale)), height_px), Image.LANCZOS)
    return ImageOps.mirror(piece) if flip else piece


def _shadow(size: tuple[int, int], centre_x: int, baseline: int, width: int) -> Image.Image:
    from PIL import ImageDraw

    shadow = Image.new("L", size, 0)
    ImageDraw.Draw(shadow).ellipse((centre_x - width // 2, baseline - width // 10, centre_x + width // 2,
                                    baseline + width // 10), fill=120)
    return shadow.filter(ImageFilter.GaussianBlur(width // 12 + 1))


def compose(background: Image.Image, shot: Shot) -> Image.Image:
    """Place the shot's design characters into an empty location by shot kind; facing follows the planned look
    (design sheets face image-right in three-quarter view; screen_left mirrors them)."""
    frame = background.convert("RGB").copy()
    width, height = frame.size
    share, baseline, source = LAYOUT.get(shot.kind, LAYOUT["wide"])
    members = [cast.get(ident) for ident in shot.cast]
    slots = [0.5] if len(members) == 1 else [0.3 + 0.4 * i / (len(members) - 1) for i in range(len(members))]
    for index, (member, x) in enumerate(zip(members, slots, strict=True)):
        facing_left = shot.look == "screen_left" if len(members) == 1 else index == 1
        piece = _layer(member, source, round(height * share), flip=facing_left)
        left = round(x * width - piece.width / 2)
        top = round(height * baseline) - piece.height
        if source == "body":
            shade = _shadow(frame.size, round(x * width), round(height * baseline), piece.width)
            frame.paste(Image.new("RGB", frame.size, (20, 16, 12)), (0, 0), shade)
        frame.paste(piece, (left, top), piece)
    return frame


def shot_images(plan: list[Shot], prompts: list[str], *, aspect: str = "portrait", seed: int = 0) -> list[dict]:
    """Empty locations → composites → one gentle blending pass each. → [{"id"}] like visuals.generate."""
    backgrounds = visuals.generate([VisualPrompt(
        prompt=f"{cast.style_prompt(cast.get(shot.cast[0]))}, {shot.location or 'a cozy room'}, empty scene with "
               f"nobody in it, no characters, no people, no animals, environment only, wide establishing view",
        aspect=aspect, seed=seed + index) for index, shot in enumerate(plan)])
    failed = [item["error"] for item in backgrounds if "error" in item]
    if failed:
        raise RuntimeError(f"Location failed: {failed[0]}")
    composites = []
    for shot, background in zip(plan, backgrounds, strict=True):
        with Image.open(visuals.image_path(background["id"])) as picture:
            composites.append(_save_png(compose(picture, shot)))
        visuals.discard(background["id"])
    blended = visuals.generate([VisualPrompt(prompt=prompts[i], aspect=aspect, reference_image=composites[i],
                                             denoise=HARMONIZE, seed=seed + 100 + i, model="sdxl")
                                for i in range(len(plan))])
    for ident in composites:
        visuals.discard(ident)
    return blended


def is_design_shot(shot: Shot) -> bool:
    members = [cast.get(ident) for ident in shot.cast]
    return bool(members) and all(member.design and len(member.images) >= 2 for member in members)


def png_bytes(picture: Image.Image) -> bytes:
    buffer = BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()
