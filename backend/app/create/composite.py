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
                    facing the planned side, contact shadow) → match_light() tints it toward the set's light
                    and edges without redrawing the character → animate.py moves it (Wan / LTX start from it).
"""
import logging
from io import BytesIO

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from ..models import CastMember, Shot, VisualPrompt
from . import cast, looks, visuals

log = logging.getLogger(__name__)

SHEET = (200, 200, 200)  # the flat background colour the design is generated on
KEY_DISTANCE = 32  # Lab distance from the sheet colour that surely counts as character
KEY_FLOOR = 10  # ...and the least that may (pale characters on the light sheet)
GAP_REACHES = 0.85  # ...and only if it reaches this far down the figure
OPEN_BELOW = 0.6  # sheet-coloured holes below this share of the figure's height are gaps (between the legs)
FOOT_BAND = 0.08  # bottom share of the figure searched for the sheet's contact shadow
SHADOW_CHROMA = 6  # Lab a*b* distance from the sheet: grey, not a coloured shoe
SHADOW_DEPTH = 70  # how much darker than the sheet a shadow may be (Rook's dark metal feet are ~150 darker)
HARMONIZE = 0.0  # optional SDXL img2img over the composite. Compared on Rhyme Time's workshop: 0.3 changed Zara's eye
# colour, ears and face shape, 0.15 her eyes and cheeks and Tiko's expression; match_light() keeps the design exactly
EMPTY_MAX = 0.004  # people share above which a background location is regenerated
EMPTY_ATTEMPTS = 3
LAYOUT = {  # kind → (character height as a share of the frame, feet baseline as a share of the height, source)
    "establishing": (0.38, 0.86, "body"), "wide": (0.52, 0.9, "body"), "two_shot": (0.55, 0.92, "body"),
    "insert": (0.45, 0.9, "body"), "over_shoulder": (0.95, 0.88, "head"), "close_up": (0.9, 0.84, "head"),
    "reaction": (0.9, 0.84, "head"),  # head kinds: the baseline is the bottom of the head square
}
HEAD_MAX_WIDTH = 0.95  # a close-up's head square is at most this × the frame width (9:16: 1.6× cut faces off)
HEAD_FIT = 0.9  # a close-up of a face-unknown head: its width at most this × what a 9:16 cut shows (stills are 3:4)
SET_STYLE = ("high-end 3D animated feature film background art, environment design, {place}, {inside}, detailed set "
             "dressing, rich global illumination, warm cinematic lighting, wide shot at eye level, empty and quiet")
CLOSE_ZOOM = 1.5  # close kinds see a 1/1.5 slice of the shared set...
DEPTH_BLUR = 0.006  # ...blurred by this share of the width (a long lens): the character stays the sharp subject
HEAD_ROOM = (0.02, 0.14)  # head square top, share of the frame height: 0.22 put a 9:16 chin on the captions (0.72-0.78)


# PROPS: objects the story is about (the cake, the bowl of eggs), drawn ONCE per story as a cut-out and placed into
# every still that shows them, like the characters: the same cake in every shot, never redrawn. Measured on the
# Bolt/Miso kitchen (data/story-tests/props-trial): on the light-grey sheet a white bowl keyed out with holes (the
# cat's bell showed through), on chroma green it keys clean; FLUX still draws a green floor shadow → green-dominant
# pixels dropped. Green objects (a frog, a leaf) get a blue screen instead.
PROP_STYLE = ("high-end 3D animated feature film prop design, {prop}, a single object, centered, the whole object "
              "visible, isolated on a solid flat bright chroma {screen} background, no floor, no shadow, no text, "
              "no people")
GREEN_WORDS = ("green", "leaf", "leaves", "plant", "frog", "lime", "grass", "mint", "cactus", "pickle", "lettuce")
SCREEN_MARGIN = 12  # a pixel whose screen channel beats the other two by this much is screen (shadow, spill)
PROP_BODY = 0.33  # body shots: a prop's height × the tallest character's, standing at their feet
PROP_HEAD = 0.24  # close shots: a prop's height × the frame, in the foreground at the bottom
PROP_WIDTH = (0.30, 0.40)  # ...and at most this share of what the 9:16 cut shows (body, head shots)
PROP_BOTTOM = 1.03  # close shots: the prop's bottom edge (× height) — just cut by the frame, under the captions
HELD_BODY = 0.30  # a held prop: its height × the holder's, ...
HELD_WIDTH = 0.62  # ...at most this × their width (a cake wider than the cat holding it reads as floating)
HELD_LOW = 0.80  # ...its bottom at this share down their body (hands/paws in front of the belly)
HELD_FORWARD = 0.16  # ...shifted this × their width toward where they face
HELD_HEAD = 0.30  # close shots: a held prop rises into frame under the chin, this × the frame height


def prop_key(text: str) -> str:
    """One cut-out per object: "A lopsided cake." and "a lopsided cake" are the same prop."""
    import re

    words = re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split()
    return " ".join(word for word in words if word not in ("a", "an", "the"))


def prop_screen(text: str) -> str:
    return "blue" if any(word in text.lower() for word in GREEN_WORDS) else "green"


def prop_prompt(text: str, seed: int) -> VisualPrompt:
    model = "flux" if visuals.flux_setup() is None else "sdxl"
    return VisualPrompt(prompt=PROP_STYLE.format(prop=text.strip().rstrip("."), screen=prop_screen(text)),
                        seed=seed, model=model)


def prop_matte(picture: Image.Image, screen: str = "green") -> Image.Image:
    """matte() (it learns the background from the edges) minus what is still screen-coloured: the floor shadow the
    generator draws anyway and the spill on the edges; then the biggest shape only, despilled."""
    import cv2

    cut = matte(picture)
    rgba = np.asarray(cut).astype(np.int16)
    channel = 1 if screen == "green" else 2
    others = np.maximum(rgba[..., 0], rgba[..., 2 if channel == 1 else 1])
    screenish = rgba[..., channel] > others + SCREEN_MARGIN
    mask = ((rgba[..., 3] > 127) & ~screenish).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if count > 1:
        mask = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    rgba[..., channel] = np.minimum(rgba[..., channel], others + SCREEN_MARGIN // 2)  # despill the rim
    alpha = cv2.GaussianBlur(mask.astype(np.float32) * 255, (0, 0), 1.0)
    rgba[..., 3] = np.minimum(rgba[..., 3], alpha.astype(np.int16))
    out = Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), "RGBA")
    box = out.getchannel("A").getbbox()
    return out.crop(box) if box else out


def _place_props(frame: Image.Image, background: Image.Image, shot: Shot, props: list[Image.Image],
                 tallest_px: int, baseline: float, head: bool,
                 holders: dict[str, tuple[tuple[int, int, int, int], int]] | None = None,
                 texts: list[str] | None = None) -> None:
    """Props in front of the characters: body shots stand them at the characters' feet (between two characters, else
    on the side the character looks); close shots put them in the foreground at the bottom on the look side.
    A HELD prop (shot.held, looks.held) goes to its holder instead: in front of the body at hand height, a little
    toward the side they face; in a close shot it rises into frame under their chin."""
    width, height = frame.size
    visible = visible_width(width, height)
    side = {"screen_right": 1, "screen_left": -1}.get(shot.look or "", 1)
    holder_of = {prop: ident for ident, prop in shot.held.items()}
    texts = texts if texts is not None else list(shot.props)  # the phrase of each piece (which one is held)
    for number, piece in enumerate(props):
        text = texts[number] if number < len(texts) else ""
        where = (holders or {}).get(holder_of.get(text, ""))
        if where is not None:
            (x0, y0, x1, y1), facing = where
            body_w, body_h = x1 - x0, y1 - y0
            if head:
                tall, most = round(HELD_HEAD * height), PROP_WIDTH[1] * visible
                bottom, x = round(PROP_BOTTOM * height), ((x0 + x1) / 2 + facing * 0.12 * body_w) / width
            else:
                tall, most = round(HELD_BODY * body_h), HELD_WIDTH * body_w
                x = ((x0 + x1) / 2 + facing * HELD_FORWARD * body_w) / width
                bottom = round(y0 + HELD_LOW * body_h)
            scale = min(tall / piece.height, most / piece.width)
            piece = piece.resize((max(1, round(piece.width * scale)), max(1, round(piece.height * scale))),
                                 Image.LANCZOS)
            left, top = round(x * width - piece.width / 2), bottom - piece.height
            piece = match_light(piece, background.convert("RGB").crop((left, top, left + piece.width,
                                                                       top + piece.height)))
            frame.paste(piece, (left, top), piece)
            continue
        if head:
            tall, most = round(PROP_HEAD * height), PROP_WIDTH[1] * visible
            bottom, x = round(PROP_BOTTOM * height), 0.5 + side * (0.2 + 0.12 * number) * visible / width
        else:
            tall, most = round(PROP_BODY * tallest_px), PROP_WIDTH[0] * visible
            bottom = round(baseline * height) + round(0.01 * height)
            spread = 0.0 if len(shot.cast) > 1 else side * 0.24
            x = 0.5 + (spread + (number - (len(props) - 1) / 2) * 0.16) * visible / width
        scale = min(tall / piece.height, most / piece.width)
        piece = piece.resize((max(1, round(piece.width * scale)), max(1, round(piece.height * scale))), Image.LANCZOS)
        left, top = round(x * width - piece.width / 2), bottom - piece.height
        if not head:
            shade = _shadow(frame.size, round(x * width), bottom, piece.width)
            frame.paste(Image.new("RGB", frame.size, (20, 16, 12)), (0, 0), shade)
        piece = match_light(piece, background.convert("RGB").crop((left, top, left + piece.width,
                                                                   top + piece.height)))
        frame.paste(piece, (left, top), piece)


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
    # the sheet per row, blended between the left and right edges: generated "flat" sheets still grow a lighter
    # floor band under the feet, and a single border colour kept that band as part of the character
    left = cv2.GaussianBlur(np.median(lab[:, :8], axis=1)[:, None, :], (1, 0), 3)[:, 0]
    right = cv2.GaussianBlur(np.median(lab[:, -8:], axis=1)[:, None, :], (1, 0), 3)[:, 0]
    share = np.linspace(0, 1, lab.shape[1], dtype=np.float32)[None, :, None]
    sheet = left[:, None, :] * (1 - share) + right[:, None, :] * share
    distance = np.linalg.norm(lab - sheet, axis=2)
    # threshold from the sheet's own noise (3x its 99th percentile at the edges, KEY_FLOOR..KEY_DISTANCE): a fixed
    # 32 lost pale Momo (pink 19-28 away from the sheet) entirely; the sheet itself stays within ~3-6
    edges = np.concatenate([distance[:8].ravel(), distance[:, :8].ravel(), distance[:, -8:].ravel()])
    cut = min(KEY_DISTANCE, max(KEY_FLOOR, 3 * float(np.percentile(edges, 99))))
    mask = (distance > cut).astype(np.uint8)
    rows = np.where(mask.any(axis=1))[0]
    if rows.size:  # the contact shadow the generator draws anyway: grey, a little darker than the sheet, at the feet
        band = slice(rows[-1] - int((rows[-1] - rows[0]) * FOOT_BAND), rows[-1] + 1)
        chroma = np.linalg.norm(lab[band, :, 1:] - sheet[band, :, 1:], axis=2)
        lighter = lab[band, :, 0] - sheet[band, :, 0]
        shadow = (chroma < SHADOW_CHROMA) & (lighter > -SHADOW_DEPTH) & (lighter < SHADOW_DEPTH / 2)
        mask[band][shadow] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if count > 1:
        biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        mask = (labels == biggest).astype(np.uint8)
    filled = mask.copy()
    flood = np.zeros((mask.shape[0] + 2, mask.shape[1] + 2), np.uint8)
    cv2.floodFill(filled, flood, (0, 0), 1)
    holes = (1 - filled).astype(np.uint8)
    count, labels = cv2.connectedComponents(holes)
    figure = np.where(mask.any(axis=1))[0]
    legs = figure[0] + (figure[-1] - figure[0]) * OPEN_BELOW if figure.size else 0
    for hole in range(1, count):
        # filled: pupils, highlights, and pale fur/face markings near the sheet colour (Tiko, Rook's eyes);
        # left open: the sheet seen between the legs (sheet-coloured AND low on the figure)
        inside = labels == hole
        ys = np.where(inside)[0]
        # a gap between the legs also reaches down toward the feet; Grandma Ines' pale apron (sheet-like at 2x)
        # ended above them and was cut out as a "gap"
        feet = figure[0] + (figure[-1] - figure[0]) * GAP_REACHES if figure.size else 0
        if np.median(distance[inside]) > cut or ys.mean() < legs or ys.max() < feet:
            mask[inside] = 1
    alpha = cv2.GaussianBlur(mask.astype(np.float32) * 255, (0, 0), 1.2).astype(np.uint8)
    rgba = picture.convert("RGBA")
    rgba.putalpha(Image.fromarray(alpha))
    box = rgba.getbbox()
    return rgba.crop(box) if box else rgba


def _head_box(cutout: Image.Image) -> tuple[int, int, int] | None:
    """(left, top, side) of the square head-and-shoulders region in the full-body cut-out; None when blank."""
    alpha = np.asarray(cutout.getchannel("A")) > 128
    rows = np.where(alpha.any(axis=1))[0]
    if rows.size < 4:
        return None
    top, bottom = rows[0], rows[-1]
    height = bottom - top
    band = alpha[top:top + int(height * 0.3)]
    weights = band.sum(axis=0).astype(float)
    # the head's mass, not its extremes: Captain Basil's spyglass pulled an extremes-midpoint crop off his face
    centre = float((weights * np.arange(weights.size)).sum() / weights.sum()) if weights.sum() else cutout.width / 2
    side = int(height * 0.48)
    # centred on the head even past the cut-out's edge (padded): clamping put slim figures' heads off-centre
    left = int(centre - side / 2)
    return left, int(top - height * 0.04), side


def head_crop(cutout: Image.Image, size: int = 1024) -> Image.Image:
    """The head and shoulders of the full-body cut-out, square, upscaled to `size` on the sheet colour."""
    box = _head_box(cutout)
    board = Image.new("RGB", cutout.size if box is None else (box[2], box[2]), SHEET)
    if box is None:  # nothing cut out (a blank sheet): the sheet itself, so a build never crashes
        board.paste(cutout, (0, 0), cutout)
    else:
        left, top, side = box
        crop = cutout.crop((left, top, left + side, top + side))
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
    portrait] (+ the 2x sheet). One session per model."""
    sheets = visuals.generate([design_prompt(member) for member in members])
    failed = [item["error"] for item in sheets if "error" in item]
    if failed:
        raise RuntimeError(f"Design failed: {failed[0]}")
    return finish_designs([(member, sheet["id"]) for member, sheet in zip(members, sheets, strict=True)])


def finish_designs(pairs: list[tuple[CastMember, str]]) -> list[CastMember]:
    """A finished design sheet per member (generated, or made from photos by characters.py) → 2x sheet (when the
    upscaler is installed; close-ups crop it) → portrait = the head square CUT from that sheet (no redraw) → images
    [sheet, portrait(, 2x)] → mouth mark when YuNet finds the face. The portrait used to be an img2img 0.3 redraw
    of the head crop: it roughened and aged photo-made characters and drifted from the sheet the shots use."""
    hires = visuals.upscale_existing([sheet for _, sheet in pairs]) if visuals.upscale_setup() is None else []
    built = []
    for index, (member, sheet) in enumerate(pairs):
        big = hires[index] if index < len(hires) else None
        portrait = portrait_from(big or sheet)
        mouth = member.mouth or find_mouth(portrait)
        images = [sheet, portrait, *([big] if big else [])]
        built.append(cast.save(member.model_copy(update={"images": images, "mouth": mouth})))
    return built


def portrait_from(sheet: str) -> str:
    """The head-and-shoulders square of a design sheet's cut-out on the sheet grey, 1024 px — the exact pixels the
    close-ups use (same head-square geometry, so mouth marks still fit)."""
    with Image.open(visuals.image_path(sheet)) as picture:
        return _save_png(head_crop(matte(picture)))


def recrop_portraits(ids: list[str] | None = None) -> list[dict]:
    """Existing design characters: replace the redrawn portrait (images[1]) with the crop of their sheet (2x when
    present). The old portrait file is kept (not deleted): put its id back in data/cast.json to undo."""
    changed = []
    for member in cast.members():
        if not member.design or len(member.images) < 2 or (ids and member.id not in ids):
            continue
        portrait = portrait_from(sheet_id(member))
        cast.save(member.model_copy(update={"images": [member.images[0], portrait, *member.images[2:]]}))
        changed.append({"id": member.id, "old": member.images[1], "new": portrait})
    return changed


def find_mouth(portrait: str) -> list[float] | None:
    """[x, y, width] of the mouth on a portrait (fractions) from YuNet's mouth corners — human-like cartoon faces
    (Zara, Ines) are found; animals and robots (Tiko, Rook) are not and need marking by hand."""
    import cv2

    from . import face_id

    models = face_id._models()
    if models is None:
        return None
    with Image.open(visuals.image_path(portrait)) as picture:
        frame = cv2.cvtColor(np.asarray(picture.convert("RGB")), cv2.COLOR_RGB2BGR)
    height, width = frame.shape[:2]
    detector = models[0]
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame)
    if faces is None or not len(faces):
        return None
    face = max(faces, key=lambda item: item[2] * item[3])
    if face[14] < 0.6:
        return None
    (lx, ly), (rx, ry) = face[10:12], face[12:14]
    return [round(float((lx + rx) / 2 / width), 3), round(float((ly + ry) / 2 / height), 3),
            round(float(abs(rx - lx) / width), 3)]


def sheet_id(member: CastMember) -> str:
    """The design sheet a shot is built from: the 2x copy (images[2]) when it exists, else the original sheet."""
    if len(member.images) >= 3 and visuals.image_path(member.images[2]).is_file():
        return member.images[2]
    return member.images[0]


_mattes: dict[str, Image.Image] = {}


def _matte_of(ident: str) -> Image.Image:
    """matte() of a stored sheet, cached: every shot of a story cuts out the same few sheets."""
    if ident not in _mattes:
        with Image.open(visuals.image_path(ident)) as picture:
            _mattes[ident] = matte(picture)
        while len(_mattes) > 12:
            _mattes.pop(next(iter(_mattes)))
    return _mattes[ident].copy()


def build_hires(members: list[CastMember]) -> list[CastMember]:
    """Add the 2x sheet (images[2]) to design characters that lack it: one upscaler session, no redraw."""
    todo = [m for m in members if m.design and len(m.images) >= 2 and sheet_id(m) == m.images[0]]
    if not todo:
        return []
    made = visuals.upscale_existing([m.images[0] for m in todo])
    return [cast.save(m.model_copy(update={"images": [*m.images[:2], ident]})) for m, ident in zip(todo, made,
                                                                                               strict=True)]


def _layer(member: CastMember, source: str, height_px: int, flip: bool
           ) -> tuple[Image.Image, tuple[int, ...], tuple[float, float, float] | None]:
    """(RGBA piece, anchor box in it, head square (x, y, side) in it — where a mouth marked on the portrait lands).
    Body: the whole cut-out of the sheet. Head: the SAME cut-out scaled so its head square is `height_px` — a close-up
    is a crop of the pixels the wide shots use. (It used to overlay a redrawn portrait, which made close-ups a
    different, less cute character than the wides; the 2x sheet supplies the detail instead.)"""
    piece = _matte_of(sheet_id(member))
    head = _head_box(piece)
    if source == "head" and head is not None:
        left, top, side = head
        scale = height_px / side
        anchor_box = (left, top, left + side, top + side)
    else:
        scale = height_px / piece.height
        anchor_box = (0, 0, piece.width, piece.height)
    piece = piece.resize((max(1, round(piece.width * scale)), max(1, round(piece.height * scale))), Image.LANCZOS)
    anchor = tuple(round(v * scale) for v in anchor_box)
    square = (head[0] * scale, head[1] * scale, head[2] * scale) if head else None
    if flip:
        piece = ImageOps.mirror(piece)
        anchor = (piece.width - anchor[2], anchor[1], piece.width - anchor[0], anchor[3])
    return piece, anchor, square


def _shadow(size: tuple[int, int], centre_x: int, baseline: int, width: int) -> Image.Image:
    from PIL import ImageDraw

    shadow = Image.new("L", size, 0)
    ImageDraw.Draw(shadow).ellipse((centre_x - width // 2, baseline - width // 10, centre_x + width // 2,
                                    baseline + width // 10), fill=120)
    return shadow.filter(ImageFilter.GaussianBlur(width // 12 + 1))


LIGHT_SHIFT = (0.15, 0.10)  # share of the gap to the set's mean Lab: lightness, colour — a tint, not a recolour
WRAP = 0.35  # how much blurred set light bleeds onto the character's edge (light wrap)


def match_light(piece: Image.Image, behind: Image.Image) -> Image.Image:
    """Blend a cut-out into the set WITHOUT redrawing it: nudge its lightness and colour toward the set's (behind = the
    set where it goes) and wrap a little blurred set light around its edges. The SDXL harmonize pass at 0.3 redrew
    the character instead (rougher skin and fur, Zara's face widened) — the cute design was lost there."""
    import cv2

    rgba = np.asarray(piece.convert("RGBA"))
    alpha = rgba[..., 3].astype(np.float32) / 255
    if alpha.max() == 0:
        return piece
    rgb = rgba[..., :3]
    set_rgb = np.asarray(behind.convert("RGB").resize(piece.size))
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    set_lab = cv2.cvtColor(set_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    solid = alpha > 0.5
    shift = (set_lab.reshape(-1, 3).mean(axis=0) - lab[solid].mean(axis=0)) * np.array(
        [LIGHT_SHIFT[0], LIGHT_SHIFT[1], LIGHT_SHIFT[1]], np.float32)
    lab = np.clip(lab + shift, 0, 255)
    out = cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)
    reach = max(3, round(min(piece.size) * 0.02))
    inner = cv2.erode((alpha > 0.5).astype(np.uint8), np.ones((reach, reach), np.uint8)).astype(np.float32)
    rim = cv2.GaussianBlur(np.clip(alpha - inner, 0, 1), (0, 0), reach / 2)[..., None] * WRAP
    glow = cv2.GaussianBlur(set_rgb.astype(np.float32), (0, 0), reach)
    out = out * (1 - rim) + glow * rim
    return Image.fromarray(np.dstack([np.clip(out, 0, 255).astype(np.uint8), rgba[..., 3]]), "RGBA")


def compose(background: Image.Image, shot: Shot, mouths: dict | None = None, blend: bool = True,
            boxes: dict | None = None, props: list[Image.Image] | None = None,
            prop_texts: list[str] | None = None, faces: dict | None = None) -> Image.Image:
    """Place the shot's design characters into an empty location by shot kind; facing follows the planned look
    (design sheets face image-right in three-quarter view; screen_left mirrors them). `mouths` (a dict) is filled
    with ident → [x, y, width] as fractions of the frame for characters whose portrait has a mouth mark; `faces`
    with ident → [x0, y0, x1, y1] fractions where the face is (looks.face_box): the caption layout keeps clear of it
    even when the face detector misses a cartoon face."""
    frame = background.convert("RGB").copy()
    width, height = frame.size
    share, baseline, source = LAYOUT.get(shot.kind, LAYOUT["wide"])
    members = [cast.get(ident) for ident in shot.cast]
    slots = [0.5] if len(members) == 1 else [0.28 + 0.44 * i / (len(members) - 1) for i in range(len(members))]
    tallest = max(member.height for member in members)
    if source == "head":
        share = min(share, HEAD_MAX_WIDTH * width / height)
    flips = [shot.look == "screen_left" if len(members) == 1 else index == 1 for index in range(len(members))]
    layers = [_layer(member, source, round(height * share * (member.height / tallest if len(members) > 1 else 1)),
                     flip=flip) for member, flip in zip(members, flips, strict=True)]
    if source == "head":
        layers = [_fit_head(*layer, visible_width(width, height)) if not member.mouth else layer
                  for member, layer in zip(members, layers, strict=True)]
    crowded = sum(anchor[2] - anchor[0] for _, anchor, _ in layers) / (width * 0.94)
    if len(layers) > 1 and crowded > 1:  # side by side without covering each other (Tiko's tail hid Zara's arm)
        layers = [(piece.resize((max(1, round(piece.width / crowded)), max(1, round(piece.height / crowded))),
                                Image.LANCZOS), tuple(round(v / crowded) for v in anchor),
                   tuple(v / crowded for v in square) if square else None) for piece, anchor, square in layers]
    holders: dict[str, tuple[tuple[int, int, int, int], int]] = {}
    for member, flip, x, (piece, anchor, square) in zip(members, flips, slots, layers, strict=True):
        if member.id in shot.states:  # flour on the face, soaked: drawn on the design's own pixels (looks.py)
            mirrored = (piece.width - square[0] - square[2], square[1], square[2]) if square and flip else square
            mouth = [1 - member.mouth[0], *member.mouth[1:]] if member.mouth and flip else member.mouth
            piece = looks.paint(piece, shot.states[member.id], mirrored, seed=member.id, mouth=mouth)
        left = round(x * width - (anchor[0] + anchor[2]) / 2)  # the anchor (body, or head square) sits on the slot
        top = round(height * baseline) - anchor[3]
        if source == "head":  # a fixed baseline put 9:16 heads low and pushed landscape heads off the top
            square_top = min(max(top + anchor[1], round(HEAD_ROOM[0] * height)), round(HEAD_ROOM[1] * height))
            top = square_top - anchor[1]
        if source == "body":
            shade = _shadow(frame.size, round(x * width), round(height * baseline), piece.width)
            frame.paste(Image.new("RGB", frame.size, (20, 16, 12)), (0, 0), shade)
        if blend:
            box = (left, top, left + piece.width, top + piece.height)
            piece = match_light(piece, background.convert("RGB").crop(box))
        frame.paste(piece, (left, top), piece)
        inside = piece.getchannel("A").getbbox()
        if inside:  # where they stand, and which way they face (sheets face image-right; flipped = left)
            holders[member.id] = ((left + inside[0], top + inside[1], left + inside[2], top + inside[3]),
                                  -1 if flip else 1)
        if boxes is not None:  # where the character shows, for the identity check (identity.drift)
            inside = piece.getchannel("A").getbbox()
            if inside:
                x0, y0 = max(0, left + inside[0]), max(0, top + inside[1])
                x1, y1 = min(width, left + inside[2]), min(height, top + inside[3])
                if x1 > x0 and y1 > y0:
                    boxes[member.id] = [round(x0 / width, 4), round(y0 / height, 4), round(x1 / width, 4),
                                        round(y1 / height, 4)]
        if faces is not None and square:
            mirrored = (piece.width - square[0] - square[2], square[1], square[2]) if flip else square
            mouth = [1 - member.mouth[0], *member.mouth[1:]] if member.mouth and flip else member.mouth
            fx0, fy0, fx1, fy1 = looks.face_box(mirrored, mouth)
            faces[member.id] = [round(min(1, max(0, (left + fx0) / width)), 4),
                                round(min(1, max(0, (top + fy0) / height)), 4),
                                round(min(1, max(0, (left + fx1) / width)), 4),
                                round(min(1, max(0, (top + fy1) / height)), 4)]
        if mouths is not None and square and member.mouth:
            mx, my, mw = member.mouth
            sx, sy, side = square
            if flip:  # the square sits mirrored in the flipped piece, and the mouth inside it too
                sx, mx = piece.width - sx - side, 1 - mx
            mouths[member.id] = [round((left + sx + mx * side) / width, 4), round((top + sy + my * side) / height, 4),
                                 round(mw * side / width, 4)]
    if props:
        tallest_px = max(piece.height if source == "body" else round(height * share) for piece, _, _ in layers)
        _place_props(frame, background, shot, props, tallest_px, baseline, source == "head", holders,
                     prop_texts if prop_texts is not None else list(shot.props))
    return frame


def visible_width(width: int, height: int) -> float:
    """How much of a still's width the cut shows: a portrait still (3:4) is cut to 9:16, a landscape one is whole."""
    return min(width, height * 9 / 16) if height > width else width


def _fit_head(piece: Image.Image, anchor: tuple, square: tuple | None, visible: float):
    """A close-up of a character whose face position is unknown (no mouth mark): scale the layer down until the whole
    head (the upper 70 % of the head square, above the shoulders) fits HEAD_FIT of the visible width, centred on the
    slot. Bolt's round head is wider than its square and his screen face sits left of the head's mass (ear disc,
    antenna), so his close-ups showed one eye ("The Cake That Wasn't", 2026-12-04). Characters with a mouth mark keep
    the framing their close-ups were checked with: ears and hair past the frame edge are fine there."""
    top = max(0, anchor[1])
    alpha = np.asarray(piece.getchannel("A"))[top:max(top, anchor[1] + int((anchor[3] - anchor[1]) * 0.7))] > 128
    columns = np.where(alpha.any(axis=0))[0]
    if columns.size == 0:
        return piece, anchor, square
    head = columns[-1] - columns[0] + 1
    k = min(1.0, HEAD_FIT * visible / head)
    if k < 1:
        piece = piece.resize((max(1, round(piece.width * k)), max(1, round(piece.height * k))), Image.LANCZOS)
    centre, half = (columns[0] + columns[-1]) / 2 * k, (anchor[2] - anchor[0]) * k / 2
    anchor = (round(centre - half), round(anchor[1] * k), round(centre + half), round(anchor[3] * k))
    return piece, anchor, tuple(v * k for v in square) if square else None


def people_share(picture: Image.Image) -> float:
    """Share of the picture rembg's human model calls a person (stylised characters count too)."""
    from ..pipeline import cutout

    small = picture.convert("RGB")
    small.thumbnail((512, 512))
    return float((cutout._mask(np.asarray(small)) > 128).mean())


def _empty_location(index: int, result: dict) -> dict:
    """Best-of judge for a background: nobody in it. "Empty scene, no people" is ignored often enough (a stranger
    walked behind Zara and Tiko in the first showcase), and anyone left there ends up behind the cast."""
    try:
        with Image.open(visuals.image_path(result["id"])) as picture:
            share = people_share(picture)
    except Exception as error:  # no rembg / bad model file: accept the take rather than fail the story
        log.warning("empty-location check skipped: %s", error)
        return {"passed": True, "score": 1.0}
    return {"passed": share < EMPTY_MAX, "score": round(1 - share, 4), "checks": {"people_share": round(share, 4)}}


def place(location: str | None, names: list[str]) -> str:
    """The location as a set description: "Zara’s workshop" drew a street in half the shots (a name reads as a
    shop sign), so cast names and their possessives go."""
    import re

    text = location or ""
    for name in names:
        text = re.sub(rf"\b{re.escape(name)}(?:['’]s)?\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text).strip(" ,.-")
    return text or "a cozy room"


def set_prompt(where: str) -> str:
    """An environment-art prompt. Measured: Lightning runs at CFG 1, so "no people, no characters" in the prompt ADDED
    people (4 of 6 takes), and the cast's "character design" style drew a figure into every set; environment words
    alone gave 6 of 6 empty, on-brief sets (SDXL and FLUX)."""
    from .ambient_bed import kind_for

    inside = "interior" if kind_for(where) == "room" else "exterior"
    return SET_STYLE.format(place=where, inside=inside)


def set_view(background: Image.Image, shot: Shot) -> Image.Image:
    """The shared set as this shot sees it: whole for wide kinds; for close kinds a tighter slice (CLOSE_ZOOM) shifted
    toward the side the character looks into, softly blurred like a long lens (DEPTH_BLUR × width)."""
    if LAYOUT.get(shot.kind, LAYOUT["wide"])[2] != "head":
        return background.convert("RGB")
    width, height = background.size
    crop_w, crop_h = round(width / CLOSE_ZOOM), round(height / CLOSE_ZOOM)
    side = {"screen_left": 0.0, "screen_right": 1.0}.get(shot.look or "", 0.5)
    left = round((width - crop_w) * side)
    view = background.convert("RGB").crop((left, (height - crop_h) // 2, left + crop_w, (height + crop_h) // 2))
    return view.resize((width, height), Image.LANCZOS).filter(ImageFilter.GaussianBlur(width * DEPTH_BLUR))


def shot_images(plan: list[Shot], prompts: list[str], *, aspect: str = "portrait", seed: int = 0,
                sets: dict[str, str] | None = None, props: dict[str, str] | None = None) -> list[dict]:
    """ONE empty set per location (every shot there shares it, like a real set: per-shot backgrounds jumped between
    a street and a workshop inside one scene) → composites → one gentle blending pass each. → [{"id"}].
    props: prop_key → image id, kept by a story like sets (missing props are drawn in the same session)."""
    names = sorted({cast.get(ident).name for shot in plan for ident in shot.cast}, key=len, reverse=True)
    places = [place(shot.location, names) for shot in plan]
    unique = list(dict.fromkeys(item.lower() for item in places))
    first = {key: next(i for i, item in enumerate(places) if item.lower() == key) for key in unique}
    keep = sets is not None  # a story keeps its sets, so one re-made shot lands on the same set as the rest
    known = {key: ident for key, ident in (sets or {}).items() if visuals.image_path(ident).is_file()}
    missing = [key for key in unique if key not in known]
    model = "flux" if visuals.flux_setup() is None else "sdxl"  # one set per location: FLUX's ~30 s is affordable
    prompts_ = [VisualPrompt(prompt=set_prompt(places[first[key]]), aspect=aspect, seed=seed + unique.index(key),
                             model=model) for key in missing]
    wanted = {prop_key(text): text for shot in plan for text in shot.props if prop_key(text)}
    have = {key: ident for key, ident in (props or {}).items() if visuals.image_path(ident).is_file()}
    to_draw = [key for key in wanted if key not in have]
    drawn = []
    if prompts_ or to_draw:  # sets and props in ONE session (one FLUX load); only sets need the "nobody in it" judge
        everything = prompts_ + [prop_prompt(wanted[key], seed + 500 + k) for k, key in enumerate(to_draw)]
        made = visuals.generate(everything, attempts=EMPTY_ATTEMPTS,
                                judge=lambda i, item: _empty_location(i, item) if i < len(prompts_)
                                else {"passed": True, "score": 1.0})
        backgrounds, drawn = made[:len(prompts_)], made[len(prompts_):]
    else:
        backgrounds = []
    failed = [item["error"] for item in backgrounds if "error" in item]
    if failed:
        raise RuntimeError(f"Location failed: {failed[0]}")
    for key, item in zip(to_draw, drawn, strict=True):  # a prop that failed is left out, never the story
        if "error" in item:
            log.warning("Prop %r failed: %s", wanted[key], item["error"])
        else:
            have[key] = item["id"]
    if props is not None:
        props.update(have)
    cutouts = {}
    for key, ident in have.items():
        with Image.open(visuals.image_path(ident)) as picture:
            cutouts[key] = prop_matte(picture, prop_screen(wanted.get(key, key)))
    by_place = {**known, **{key: item["id"] for key, item in zip(missing, backgrounds, strict=True)}}
    if keep:
        sets.update(by_place)
    composites, marks, placed, seen = [], [], [], []
    for shot, where in zip(plan, places, strict=True):
        found, where_is, face_at = {}, {}, {}
        with Image.open(visuals.image_path(by_place[where.lower()])) as picture:
            texts = [text for text in shot.props if prop_key(text) in cutouts]
            composites.append(_save_png(compose(set_view(picture, shot), shot, found, boxes=where_is,
                                                props=[cutouts[prop_key(text)] for text in texts], prop_texts=texts,
                                                faces=face_at)))
        marks.append(found)
        placed.append(where_is)
        seen.append(face_at)
    if not keep:
        for ident in by_place.values():
            visuals.discard(ident)
    if props is None:
        for ident in have.values():
            visuals.discard(ident)
    if HARMONIZE <= 0:  # the light-matched composites ARE the stills: the design's own pixels
        return [{"id": ident, "mouths": found, "boxes": where_is, "faces": face_at}
                for ident, found, where_is, face_at in zip(composites, marks, placed, seen, strict=True)]
    blended = visuals.generate([VisualPrompt(prompt=prompts[i], aspect=aspect, reference_image=composites[i],
                                             denoise=HARMONIZE, seed=seed + 100 + i, model="sdxl")
                                for i in range(len(plan))])
    for ident in composites:
        visuals.discard(ident)
    return [{**item, "mouths": found, "boxes": where_is, "faces": face_at}  # the blend keeps the geometry
            for item, found, where_is, face_at in zip(blended, marks, placed, seen, strict=True)]


def is_design_shot(shot: Shot) -> bool:
    members = [cast.get(ident) for ident in shot.cast]
    return bool(members) and all(member.design and len(member.images) >= 2 for member in members)


def png_bytes(picture: Image.Image) -> bytes:
    buffer = BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()


def main(argv=None) -> int:
    """python -m app.create.composite --recrop-portraits [id ...]"""
    import argparse
    import json

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--recrop-portraits", nargs="*", metavar="ID", help="design characters (all when empty)")
    args = parser.parse_args(argv)
    if args.recrop_portraits is not None:
        print(json.dumps(recrop_portraits(args.recrop_portraits or None), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
