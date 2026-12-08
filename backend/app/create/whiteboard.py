"""Hand-drawn whiteboard explainer (roadmap "Hand-drawn whiteboard explainer"): a real-looking hand draws every
heading, icon and line of code stroke by stroke, outlines first, then the colour comes in.

Hand      one photoreal right hand holding a black marker, generated ONCE locally (FLUX, HAND_PROMPT — no licence
          question), cut out from its white board (flood fill from the edges; the grey drop shadow kept as a soft
          semi-transparent shadow), the arm extruded past the image edge so its cut end never shows, and the marker
          TIP located (the dark marker's far end along its own axis). data/whiteboard/hand.png + hand.json.
Strokes   any ink mask → skeleton (skimage) → ordered pen paths (connected pieces left→right for text, larger first
          for icons; each walked from its top-left end) → every ink pixel gets the index of its nearest path point
          (distance transform), so a thick glyph or outline is revealed AS the marker passes along its centre line.
Elements  heading / takeaway: handwriting (Patrick Hand, OFL, data/fonts/patrickhand) with the keyword in red;
          icons: Noto Color Emoji (OFL, already used) → a black marker outline traced from the emoji's own edges, then
          its colours fade in under the outline; code: monospace, written the same way, keywords red.
Timeline  per beat (one narration line): the hand enters from the bottom right, writes the heading, draws each icon
          (outline → colour), writes the code, then leaves; pen speed adapts so everything is drawn before the line
          ends; the board fades to the next beat. Planning (explainer.plan) and narration (explainer.make) are shared
          with the plain explainer.
"""
import hashlib
import json
import logging
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..config import settings
from ..pipeline import emoji
from . import explainer

log = logging.getLogger(__name__)

FPS = explainer.FPS
BOARD = (250, 250, 247)
INK = (24, 24, 28)
KEYWORD = (196, 40, 60)
HAND_PROMPT = ("realistic photograph of a person's right hand holding a black whiteboard marker pen like a pencil, "
               "writing, seen from above, the hand and wrist come in from the bottom right corner, the marker points "
               "to the upper left and its tip touches the board, a clean white whiteboard surface filling the frame, "
               "soft even studio light, natural skin, short clean nails, sharp focus, no text, no drawing")
HAND_SEED = 901  # take 2 of 4 (seeds 900-903) matched the reference best: wrist from the bottom right, tip clear
HAND_HEIGHT = 0.62  # the hand image's height as a share of the board height (1080p: ~670 px, as in the reference)
ARM_EXTRA = 1.2  # extrude the arm by this × the hand image height past its cut edge
SPEED = 900.0  # path points (≈ px of centre line at 1080p) per second at normal pace
MIN_DRAW, MAX_DRAW = 0.35, 2.6  # seconds per element before fitting to the line
GLIDE, COLOUR_SECONDS, ENTER, EXIT, HOLD = 0.18, 0.35, 0.3, 0.35, 0.25
# Between items the hand LEAVES the board (the reference, measured at 8 fps: exits bottom-right in ~0.25 s while the
# colour fills in, the finished item shows alone for ~0.5 s, the hand comes back for the next item; ~2 s away at a
# section change). As many trips as the line has room for: drawing keeps ≥ DRAW_SHARE of the line (or its normal pace,
# when that is less); the other items are joined by a glide. One-sentence lines are short (1.5-5 s for 3-6 items), so
# the pen already runs faster than normal there — a pace-based rule never let the hand leave.
TRIP_OUT, AWAY, TRIP_IN, DRAW_SHARE = 0.25, 0.35, 0.25, 0.5
MARKER = 4  # outline thickness at 1080p
HEADING_PX, ICON_PX, CODE_PX = 104, 300, 54
# One board per idea (the reference keeps a board 10-15 s for 3-5 items; ours cleared it every line): a beat with
# continues=True adds its item to the board before — the first beat writes the heading, each beat of the board gets
# a slot (side by side on 16:9, stacked on 9:16) with its icons and its heading as a small handwritten label.
# Diagrams and code keep a board of their own; the last beat (the takeaway) always starts one.
BOARD_MAX, LABEL_PX, SLOT_ICONS, SLOT_FILL = 3, 62, 2, 0.72  # SLOT_FILL: share of a slot's width its icons use


# --------------------------------------------------------------------------- hand


def _dir() -> Path:
    return settings.data_dir / "whiteboard"


def cut_hand(image: Image.Image) -> tuple[Image.Image, tuple[float, float]]:
    """(RGBA hand with a soft shadow, marker tip (x, y)) from a hand photo on a white board."""
    import cv2

    rgb = np.asarray(image.convert("RGB"))
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    board = (hsv[..., 2] > 215) & (hsv[..., 1] < 40)
    _, labels = cv2.connectedComponents(board.astype(np.uint8), 8)
    edges = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))) - {0}
    found = (~np.isin(labels, list(edges))).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(found, 8)
    if count < 2:
        raise ValueError("No hand found on the board")
    mask = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    alpha = cv2.GaussianBlur(mask, (0, 0), 1.0).astype(np.float32)
    colour = rgb.astype(np.float32)
    shadow = (hsv[..., 1] < 28) & (hsv[..., 2] > 120) & (mask > 0)  # grey, unsaturated: the drop shadow, not skin
    strength = np.clip((235 - hsv[..., 2].astype(np.float32)) / 90, 0, 1) * 150
    alpha = np.where(shadow, np.minimum(alpha, strength), alpha)
    colour[shadow] = (40, 40, 44)
    dark = (hsv[..., 2] < 70) & (mask > 0) & ~shadow
    ys, xs = np.nonzero(dark)
    if xs.size < 50:
        raise ValueError("No marker found in the hand image")
    points = np.stack([xs, ys], 1).astype(float)
    centre = points.mean(0)
    axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]
    if axis[0] > 0:  # the tip is the end away from the hand (the hand comes in from the right)
        axis = -axis
    tip = points[np.argmax((points - centre) @ axis)]
    rgba = np.dstack([colour, alpha]).clip(0, 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA"), (float(tip[0]), float(tip[1]))


def extend_arm(hand: Image.Image, extra: int) -> Image.Image:
    """Extrude the arm past the image's bottom edge along its own direction, so the cut end stays off-screen."""
    rgba = np.asarray(hand).copy()
    height, width = rgba.shape[:2]
    rows = [height - 1 - k for k in (0, 40)]
    centres = []
    for row in rows:
        xs = np.nonzero(rgba[row, :, 3] > 200)[0]
        if xs.size == 0:
            return hand
        centres.append(xs.mean())
    slope = (centres[0] - centres[1]) / 40  # x change per row going down
    out = np.zeros((height + extra, width + max(0, round(slope * extra)) + 2, 4), np.uint8)
    out[:height, :width] = rgba
    last = rgba[-1]
    for k in range(1, extra + 1):
        shift = round(slope * k)
        row = out[height - 1 + k]
        lo, hi = max(0, shift), min(row.shape[0], width + shift)
        row[lo:hi] = last[lo - shift:hi - shift]
    return Image.fromarray(out, "RGBA")


def build_hand(image_id: str | None = None) -> dict:
    """Generate (FLUX, HAND_SEED) or reuse a hand image, cut it out, extend the arm, find the tip → hand.png/json."""
    from ..models import VisualPrompt
    from . import visuals

    if image_id is None:
        made = visuals.generate([VisualPrompt(prompt=HAND_PROMPT, aspect="landscape", seed=HAND_SEED, model="flux",
                                              upscale=False)])[0]
        if "error" in made:
            raise RuntimeError(f"Hand image failed: {made['error']}")
        image_id = made["id"]
    with Image.open(visuals.image_path(image_id)) as picture:
        hand, tip = cut_hand(picture)
    hand = extend_arm(hand, round(hand.height * ARM_EXTRA))
    folder = _dir()
    folder.mkdir(parents=True, exist_ok=True)
    hand.save(folder / "hand.png")
    record = {"tip": [round(tip[0], 1), round(tip[1], 1)], "source_height": round(hand.height / (1 + ARM_EXTRA)),
              "prompt": HAND_PROMPT, "seed": HAND_SEED, "image": image_id,
              "licence": "generated locally with FLUX.1-schnell (Apache-2.0)"}
    (folder / "hand.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return record


_hand_cache: dict = {}


def hand(board_height: int) -> tuple[Image.Image, tuple[float, float]] | None:
    """The hand scaled for a board of `board_height` px and its tip there; None when no hand was built."""
    key = board_height
    if key in _hand_cache:
        return _hand_cache[key]
    path, meta = _dir() / "hand.png", _dir() / "hand.json"
    if not path.is_file() or not meta.is_file():
        _hand_cache[key] = None
        return None
    record = json.loads(meta.read_text(encoding="utf-8"))
    with Image.open(path) as picture:
        full = picture.convert("RGBA")
    scale = board_height * HAND_HEIGHT / record["source_height"]
    scaled = full.resize((max(1, round(full.width * scale)), max(1, round(full.height * scale))), Image.LANCZOS)
    _hand_cache[key] = (scaled, (record["tip"][0] * scale, record["tip"][1] * scale))
    return _hand_cache[key]


# --------------------------------------------------------------------------- strokes


def trace(mask: np.ndarray, order: str = "x") -> list[np.ndarray]:
    """Ordered pen paths [(N, 2) int (x, y)] along the centre line of `mask`: pieces left→right ("x") or larger first
    ("size"); each walked depth-first from its top-left end, preferring to keep going the same way."""
    import cv2
    from skimage.morphology import skeletonize

    skeleton = skeletonize(mask > 0).astype(np.uint8)
    count, labels = cv2.connectedComponents(skeleton, 8)
    pieces = []
    for label in range(1, count):
        ys, xs = np.nonzero(labels == label)
        pieces.append((xs, ys))
    if order == "x":
        pieces.sort(key=lambda piece: (piece[0].min(), piece[1].min()))
    else:
        pieces.sort(key=lambda piece: (-piece[0].size, piece[1].min(), piece[0].min()))
    steps = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
    paths = []
    for xs, ys in pieces:
        points = set(zip(xs.tolist(), ys.tolist(), strict=True))
        ends = [p for p in points if sum((p[0] + dx, p[1] + dy) in points for dx, dy in steps) == 1]
        start = min(ends or points, key=lambda p: (p[0] + p[1], p[1]))
        seen, path, stack = set(), [], [(start, (0, 0))]
        while stack:
            point, heading = stack.pop()
            if point in seen:
                continue
            seen.add(point)
            path.append(point)
            nexts = [((point[0] + dx, point[1] + dy), (dx, dy)) for dx, dy in steps
                     if (point[0] + dx, point[1] + dy) in points and (point[0] + dx, point[1] + dy) not in seen]
            nexts.sort(key=lambda item: item[1][0] * heading[0] + item[1][1] * heading[1])  # straightest popped first
            stack.extend(nexts)
        paths.append(np.array(path, np.int32))
    return paths


def order_map(mask: np.ndarray, path: np.ndarray) -> np.ndarray:
    """Per pixel: the index in `path` whose point is nearest (ink pixels only; −1 elsewhere)."""
    from scipy import ndimage

    index = np.full(mask.shape, -1, np.int32)
    if not len(path):
        return index
    seeds = np.ones(mask.shape, bool)
    seeds[path[:, 1], path[:, 0]] = False
    lookup = np.full(mask.shape, -1, np.int32)
    lookup[path[::-1, 1], path[::-1, 0]] = np.arange(len(path) - 1, -1, -1)  # first visit wins
    _, (iy, ix) = ndimage.distance_transform_edt(seeds, return_indices=True)
    nearest = lookup[iy, ix]
    index[mask > 0] = nearest[mask > 0]
    return index


@dataclass
class Element:
    """Something the hand draws: `ink` (RGBA, revealed along `path`), optional `colour` (RGBA, fades in after)."""
    x: int
    y: int
    ink: np.ndarray
    order: np.ndarray
    path: np.ndarray
    colour: np.ndarray | None = None
    start: float = 0.0
    seconds: float = 1.0
    leaves: bool = False  # the hand goes off the board after this element (and comes back for the next)

    @property
    def end(self) -> float:
        return self.start + self.seconds

    def tip(self, t: float) -> tuple[float, float] | None:
        if not len(self.path) or not self.start <= t < self.end:
            return None
        k = min(len(self.path) - 1, int((t - self.start) / self.seconds * len(self.path)))
        return float(self.x + self.path[k][0]), float(self.y + self.path[k][1])


def _element(ink_rgba: np.ndarray, x: int, y: int, order: str, colour: np.ndarray | None = None) -> Element:
    mask = ink_rgba[..., 3] > 96
    paths = trace(mask, order)
    path = np.concatenate(paths) if paths else np.zeros((0, 2), np.int32)
    return Element(x, y, ink_rgba, order_map(mask, path), path, colour)


def _font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont:
    from ..pipeline.fonts import pil_font

    if mono:
        font = pil_font("DejaVu Sans Mono", size)
        if font:
            return font
    path = settings.data_dir / "fonts" / "patrickhand" / "PatrickHand-Regular.ttf"
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return pil_font(settings.caption_font, size) or ImageFont.load_default(size)  # scalable (Pillow ≥ 10.1)


def text_ink(text: str, size: int, keyword: str = "", mono: bool = False, words=None) -> np.ndarray:
    """RGBA of handwritten (or monospace) text, INK with `keyword` (or regex `words` for code) in red."""
    import re

    font = _font(size, mono)
    pad = size // 4
    box = font.getbbox(text or " ")
    width, height = box[2] - box[0] + 2 * pad, box[3] - min(0, box[1]) + 2 * pad
    picture = Image.new("RGBA", (max(1, width), max(1, height)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    x = pad - box[0]
    for token in re.split(r"(\s+)", text):
        red = (keyword and token.strip(".,!?:;").lower() == keyword.lower()) or (words and words.fullmatch(token))
        draw.text((x, pad - min(0, box[1])), token, font=font, fill=KEYWORD if red else INK)
        x += draw.textlength(token, font=font)
    return np.asarray(picture)


def icon_layers(cluster: str, px: int, marker: int) -> tuple[np.ndarray, np.ndarray] | None:
    """(outline RGBA, colour RGBA) of an emoji: a marker outline traced from its own silhouette and colour edges."""
    import cv2

    path = emoji.png(cluster, min(px, 220))
    if not path:
        return None
    with Image.open(path) as picture:
        colour = np.asarray(picture.convert("RGBA").resize((px, px), Image.LANCZOS))
    alpha = colour[..., 3]
    solid = (alpha > 128).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (marker, marker))
    silhouette = cv2.morphologyEx(solid, cv2.MORPH_GRADIENT, kernel)
    flat = cv2.cvtColor(np.where(solid[..., None] > 0, colour[..., :3], 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
    inner = cv2.Canny(cv2.GaussianBlur(flat, (5, 5), 1.2), 60, 140)
    inner = cv2.dilate(inner, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(2, marker - 1),) * 2))
    inner[cv2.erode(solid, kernel, iterations=2) == 0] = 0
    outline = ((silhouette > 0) | (inner > 0)).astype(np.uint8) * 255
    ink = np.zeros((px, px, 4), np.uint8)
    ink[..., :3] = INK
    ink[..., 3] = outline
    return ink, colour


# --------------------------------------------------------------------------- beats


def layout(beat: dict, size: tuple[int, int], last: bool = False) -> list[Element]:
    """The beat's elements placed on the board, in drawing order (heading, icons left→right, code)."""
    width, height = size
    scale = min(size) / 1080
    elements = []
    heading = text_ink(beat["heading"], round(HEADING_PX * scale * (1.1 if last else 1)), beat.get("keyword", ""))
    hx = (width - heading.shape[1]) // 2
    elements.append(_element(heading, hx, round(height * 0.1), "x"))
    code = beat.get("code", "")
    if beat.get("diagram") and not code:  # a concept diagram instead of icons
        from . import diagrams

        area = (round(width * 0.06), round(height * (0.3 if width > height else 0.27)), round(width * 0.88),
                round(height * (0.6 if width > height else 0.55)))
        return elements + diagrams.elements(beat["diagram"], area, scale, beat.get("keyword", ""))
    px = round((ICON_PX if not code else 230) * scale)
    gap = round(110 * scale)
    icons = [layers for layers in (icon_layers(c, px, max(2, round(MARKER * scale))) for c in beat["icons"]) if layers]
    row = len(icons) * px + max(0, len(icons) - 1) * gap
    top = round(height * (0.36 if not code else 0.3))
    for index, (ink, colour) in enumerate(icons):
        x = (width - row) // 2 + index * (px + gap)
        elements.append(_element(ink, x, top, "size", colour))
    if code:
        y = top + (px + round(60 * scale) if icons else 0)
        for line in code.splitlines():
            ink = text_ink(line, round(CODE_PX * scale), mono=True, words=explainer.CODE_WORDS)
            elements.append(_element(ink, (width - ink.shape[1]) // 2, y, "x"))
            y += round(CODE_PX * scale * 1.45)
    return elements


def boards(beats: list[dict]) -> list[list[int]]:
    """Beat indices per board: a beat joins the board before when it `continues` it, neither has code or a diagram,
    the board has room (BOARD_MAX) and it is not the last beat."""
    groups: list[list[int]] = []
    for index, beat in enumerate(beats):
        own = bool(beat.get("code") or beat.get("diagram"))
        joins = (groups and beat.get("continues") and not own and index != len(beats) - 1
                 and len(groups[-1]) < BOARD_MAX
                 and not any(beats[k].get("code") or beats[k].get("diagram") for k in groups[-1]))
        if joins:
            groups[-1].append(index)
        else:
            groups.append([index])
    return groups


def _fit_text(text: str, size: int, width: int, keyword: str = "") -> np.ndarray:
    """Handwritten text no wider than `width` (smaller font first, down to half size)."""
    ink = text_ink(text, size, keyword)
    while ink.shape[1] > width and size > 24:
        size = round(size * 0.9)
        ink = text_ink(text, size, keyword)
    return ink


def layout_board(group: list[dict], size: tuple[int, int], last: bool = False) -> list[list[Element]]:
    """Elements per beat of one board, in drawing order. One beat = layout() exactly (older explainers unchanged)."""
    if len(group) == 1:
        return [layout(group[0], size, last)]
    width, height = size
    scale = min(size) / 1080
    first = group[0]
    heading = text_ink(first["heading"], round(HEADING_PX * scale), first.get("keyword", ""))
    out: list[list[Element]] = [[_element(heading, (width - heading.shape[1]) // 2, round(height * 0.1), "x")]]
    out += [[] for _ in group[1:]]
    landscape = width > height
    marker = max(2, round(MARKER * scale))
    count = len(group)
    if landscape:
        left, top, area_w, area_h = round(width * 0.05), round(height * 0.33), round(width * 0.9), round(height * 0.6)
        slots = [(left + k * area_w // count, top, area_w // count, area_h) for k in range(count)]
    else:
        left, top, area_w, area_h = round(width * 0.06), round(height * 0.24), round(width * 0.88), round(height * 0.66)
        slots = [(left, top + k * area_h // count, area_w, area_h // count) for k in range(count)]
    label_px = round(LABEL_PX * scale)
    gap = round(40 * scale)
    pieces = []
    for k, (beat, (_, _, sw, sh)) in enumerate(zip(group, slots, strict=True)):
        label = _fit_text(beat["heading"], label_px, round(sw * 0.92), beat.get("keyword", "")) if k else None
        label_h = label.shape[0] if label is not None else 0
        count = max(1, min(SLOT_ICONS, len(beat["icons"]) or 1))
        inner = sw * SLOT_FILL - gap * (count - 1)  # margins: items read as separate groups (6 icons ran together)
        px = round(min(ICON_PX * scale * 0.8, (sh - label_h - gap) * 0.9, inner / count))
        icons = [layers for layers in (icon_layers(c, max(32, px), marker) for c in beat["icons"][:SLOT_ICONS])
                 if layers]
        block = (px if icons else 0) + (gap + label_h if label is not None and icons else label_h)
        pieces.append((label, icons, px, block))
    tallest = max(block for *_, block in pieces)
    for k, ((sx, sy, sw, sh), (label, icons, px, block)) in enumerate(zip(slots, pieces, strict=True)):
        row = len(icons) * px + max(0, len(icons) - 1) * gap
        # 16:9: one row, icons top-aligned across slots and the row centred; 9:16: each slot centred on its own
        y = sy + max(0, (sh - (tallest if landscape else block)) // 2)
        for i, (ink, colour) in enumerate(icons):
            out[k].append(_element(ink, sx + (sw - row) // 2 + i * (px + gap), y, "size", colour))
        if label is not None:
            ly = y + (px + gap if icons else 0)
            out[k].append(_element(label, sx + (sw - label.shape[1]) // 2, ly, "x"))
    return out


def schedule(elements: list[Element], span: float) -> None:
    """Start/length per element: pen speed from the path length, squeezed so the whole beat is drawn before the line
    ends (ENTER at the start; between elements the hand leaves and comes back — TRIP_OUT + AWAY + TRIP_IN — as often
    as drawing keeps ≥ DRAW_SHARE of the line, else GLIDEs; EXIT + HOLD at the end)."""
    wanted = [min(MAX_DRAW, max(MIN_DRAW, len(e.path) / SPEED)) for e in elements]
    gaps = max(0, len(elements) - 1)
    fixed = ENTER + EXIT + HOLD
    extra = TRIP_OUT + AWAY + TRIP_IN - GLIDE  # what one trip off the board costs over a glide
    room = span - fixed - GLIDE * gaps - min(sum(wanted), DRAW_SHARE * span)
    trips = min(gaps, max(0, int(room / extra))) if gaps else 0
    # as many trips as the line has room for: after the first element (the heading: the reference always leaves
    # after writing it), then after the biggest items
    order = [0] + sorted(range(1, gaps), key=lambda k: -wanted[k])
    leaving = set(order[:trips])
    budget = max(0.3, span - fixed - GLIDE * gaps - extra * trips)
    factor = min(1.0, budget / max(1e-6, sum(wanted)))
    t = ENTER
    for index, (element, seconds) in enumerate(zip(elements, wanted, strict=True)):
        element.start, element.seconds = t, max(0.12, seconds * factor)
        element.leaves = index in leaving
        t = element.end + (GLIDE + extra if element.leaves else GLIDE)


def _ease(share: float) -> float:
    share = min(1.0, max(0.0, share))
    return share * share * (3 - 2 * share)


class Board:
    """Frames of one beat: revealed ink + colour + the hand."""

    def __init__(self, size: tuple[int, int]):
        self.size = size
        self.hand = hand(size[1])
        self.rest = (size[0] * 1.08, size[1] * 1.12)  # off-screen bottom right, where the hand enters and leaves

    def tip_at(self, elements: list[Element], t: float, span: float) -> tuple[float, float]:
        if not elements:
            return self.rest
        for index, element in enumerate(elements):
            tip = element.tip(t)
            if tip:
                return tip
            if t < element.start and index and elements[index - 1].leaves:  # off the board between items
                prev = elements[index - 1]
                end = (prev.x + prev.path[-1][0], prev.y + prev.path[-1][1]) if len(prev.path) else self.rest
                first = (element.x + element.path[0][0], element.y + element.path[0][1]) if len(element.path) \
                    else self.rest
                if t < prev.end + TRIP_OUT:
                    share = _ease((t - prev.end) / TRIP_OUT)
                    return end[0] + (self.rest[0] - end[0]) * share, end[1] + (self.rest[1] - end[1]) * share
                if t < element.start - TRIP_IN:
                    return self.rest
                share = _ease((t - (element.start - TRIP_IN)) / TRIP_IN)
                return (self.rest[0] + (first[0] - self.rest[0]) * share,
                        self.rest[1] + (first[1] - self.rest[1]) * share)
            if t < element.start:  # entering, or gliding from the previous element's end
                before = (self.rest if index == 0 else
                          tuple(float(v) for v in (elements[index - 1].x + elements[index - 1].path[-1][0],
                                                   elements[index - 1].y + elements[index - 1].path[-1][1]))
                          if len(elements[index - 1].path) else self.rest)
                begin = 0.0 if index == 0 else elements[index - 1].end
                first = (element.x + element.path[0][0], element.y + element.path[0][1]) if len(element.path) \
                    else self.rest
                share = _ease((t - begin) / max(1e-6, element.start - begin))
                return before[0] + (first[0] - before[0]) * share, before[1] + (first[1] - before[1]) * share
        last = elements[-1]
        end = (last.x + last.path[-1][0], last.y + last.path[-1][1]) if len(last.path) else self.rest
        share = _ease((t - last.end) / EXIT)
        return end[0] + (self.rest[0] - end[0]) * share, end[1] + (self.rest[1] - end[1]) * share

    def frame(self, elements: list[Element], t: float, span: float, base: list[Element] = ()) -> Image.Image:
        """`base` = earlier items of the same board, shown finished; the hand follows `elements` only."""
        width, height = self.size
        canvas = np.empty((height, width, 3), np.float32)
        canvas[:] = BOARD
        everything = [(element, 1e9) for element in base] + [(element, t) for element in elements]
        for element, clock in everything:  # base items at 1e9 = finished
            if clock < element.start:
                continue
            h, w = element.ink.shape[:2]
            x0, y0 = max(0, element.x), max(0, element.y)
            x1, y1 = min(width, element.x + w), min(height, element.y + h)
            if x1 <= x0 or y1 <= y0:
                continue
            sx, sy = x0 - element.x, y0 - element.y
            region = canvas[y0:y1, x0:x1]
            if element.colour is not None and clock > element.end:
                fade = min(1.0, (clock - element.end) / COLOUR_SECONDS)
                colour = element.colour[sy:sy + y1 - y0, sx:sx + x1 - x0].astype(np.float32)
                a = colour[..., 3:] / 255 * fade
                region[:] = region * (1 - a) + colour[..., :3] * a
            done = 1.0 if clock >= element.end else (clock - element.start) / element.seconds
            k = int(done * len(element.path))
            order = element.order[sy:sy + y1 - y0, sx:sx + x1 - x0]
            ink = element.ink[sy:sy + y1 - y0, sx:sx + x1 - x0].astype(np.float32)
            a = (ink[..., 3:] / 255) * ((order >= 0) & (order <= k))[..., None]
            region[:] = region * (1 - a) + ink[..., :3] * a
        picture = Image.fromarray(canvas.clip(0, 255).astype(np.uint8))
        tip = self.tip_at(elements, t, span)
        if self.hand is not None:
            image, (tx, ty) = self.hand
            picture = picture.convert("RGBA")
            _paste(picture, image, tip[0] - tx, tip[1] - ty)
            picture = picture.convert("RGB")
        elif tip != self.rest:
            explainer._pen(ImageDraw.Draw(picture), tip, min(self.size) / 1080)
        return picture


def _paste(canvas: Image.Image, layer: Image.Image, x: float, y: float) -> None:
    """alpha_composite that allows negative offsets (the hand reaching past the top/left edge)."""
    left, top = round(x), round(y)
    crop = layer.crop((max(0, -left), max(0, -top), layer.width, layer.height))
    canvas.alpha_composite(crop, (max(0, left), max(0, top)))


RENDER_VERSION = 3  # bump when the drawing changes: cached section segments are drawn again


def _encoder(output: Path, size: tuple[int, int]) -> subprocess.Popen:
    return subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                             f"{size[0]}x{size[1]}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset",
                             "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(output)],
                            stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def _finish(encoder: subprocess.Popen) -> None:
    encoder.stdin.close()
    if encoder.wait(timeout=600):
        raise RuntimeError(encoder.stderr.read().decode(errors="replace")[-300:])


def sections(beats: list[dict], spans: list[tuple[float, float]], size: tuple[int, int]) -> list[dict]:
    """Per beat: its frame range in the whole video and a key of everything its frames depend on (the beat, the one
    before it — the fade starts from its finished board —, frame count, size, hand, version). A section is timed
    from its own first frame (≤ 1 frame off the narration), so a section that only MOVES in time is reused."""
    total = math.ceil(spans[-1][1] * FPS)
    firsts = [0] + [math.ceil(start * FPS) for start, _ in spans[1:]]
    hand_file = _dir() / "hand.json"
    hand_key = hand_file.stat().st_mtime if hand_file.is_file() else None
    groups = boards(beats)
    board_of = {index: g for g, group in enumerate(groups) for index in group}
    out = []
    for index, beat in enumerate(beats):
        first, last = firsts[index], firsts[index + 1] if index + 1 < len(beats) else total
        parts = [RENDER_VERSION, list(size), beat, beats[index - 1] if index else None,
                 index == len(beats) - 1, last - first, hand_key]
        group = groups[board_of[index]]
        before = groups[board_of[index] - 1] if board_of[index] else []
        if len(group) > 1 or len(before) > 1:  # the whole board (and the one it fades from) shapes this section
            parts.append([[beats[k] for k in group], group.index(index), [beats[k] for k in before]])
        key = json.dumps(parts, sort_keys=True, ensure_ascii=False)
        out.append({"first": first, "frames": max(0, last - first),
                    "key": hashlib.sha1(key.encode()).hexdigest()[:16]})
    return out


def render(beats: list[dict], spans: list[tuple[float, float]], output: Path, *, size=(1920, 1080),
           progress=None, cache: Path | None = None) -> dict:
    """Every beat over its narration span, a short fade between beats. With `cache` (a folder), each section is its
    own segment (seg_<key>.mp4) reused when nothing it depends on changed, joined by stream copy; unused segments are
    deleted. → {"drawn": [beat indices drawn this time], "reused": [...], "drawing": [[start, end] of each pen
    stroke run, video seconds] (for marker_track)}."""
    board = Board(size)
    parts = sections(beats, spans, size)
    plans: list[list[Element]] = [[] for _ in beats]
    bases: list[list[Element]] = [[] for _ in beats]  # earlier items of the same board, drawn finished
    opens = set()  # first beat of each board: the only ones that fade in from the board before
    for group in boards(beats):
        opens.add(group[0])
        laid = layout_board([beats[k] for k in group], size, last=group[-1] == len(beats) - 1)
        for position, (index, elements) in enumerate(zip(group, laid, strict=True)):
            schedule(elements, parts[index]["frames"] / FPS)
            plans[index] = elements
            bases[index] = [e for k in group[:position] for e in plans[k]]
    drawing = [[round(part["first"] / FPS + e.start, 3), round(part["first"] / FPS + e.end, 3)]
               for part, elements in zip(parts, plans, strict=True) for e in elements]  # pen on the board
    fade = explainer.FADE
    todo = [k for k, part in enumerate(parts) if cache is None or not (cache / f"seg_{part['key']}.mp4").is_file()]
    work = sum(parts[k]["frames"] for k in todo) or 1
    done = 0

    def draw(beat: int, encoder) -> None:
        nonlocal done
        part = parts[beat]
        for frame_index in range(part["frames"]):
            into = frame_index / FPS
            frame = board.frame(plans[beat], into, part["frames"] / FPS, bases[beat])
            if beat and beat in opens and into < fade:  # the previous board, finished, fades into this one
                frame = Image.blend(board.frame(plans[beat - 1], 1e9, 1e9, bases[beat - 1]), frame, into / fade)
            encoder.stdin.write(frame.tobytes())
            done += 1
            if progress and done % (FPS * 2) == 0:
                progress(done / work)

    if cache is None:
        encoder = _encoder(output, size)
        try:
            for beat in range(len(beats)):
                draw(beat, encoder)
        finally:
            _finish(encoder)
        return {"drawn": list(range(len(beats))), "reused": [], "drawing": drawing}
    cache.mkdir(parents=True, exist_ok=True)
    for beat in todo:
        if not parts[beat]["frames"]:
            continue
        target = cache / f"seg_{parts[beat]['key']}.mp4"
        staged = target.with_suffix(".part.mp4")
        encoder = _encoder(staged, size)
        try:
            draw(beat, encoder)
        finally:
            _finish(encoder)
        staged.replace(target)
    used = [cache / f"seg_{part['key']}.mp4" for part in parts if part["frames"]]
    listing = cache / "segments.txt"
    listing.write_text("".join(f"file '{path.name}'\n" for path in used), encoding="utf-8")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c", "copy", str(output)], check=True, capture_output=True, timeout=300)
    keep = {path.name for path in used}
    for stale in cache.glob("seg_*.mp4"):
        if stale.name not in keep:
            stale.unlink(missing_ok=True)
    return {"drawn": todo, "reused": [k for k in range(len(beats)) if k not in todo], "drawing": drawing}


MARKER_PEAK_DB = -30.0  # the scratch sits far under the narration (levelled to -14 LUFS)


def marker_track(drawing: list[list[float]], seconds: float, path: Path, seed: int = 0) -> Path:
    """A marker-on-whiteboard scratch while the pen draws (mono 48 kHz WAV, made with numpy: no sample file):
    band-passed noise (1.8-7 kHz), pulsing at a stroke rhythm of 4-8 Hz, 25 ms fades, peak MARKER_PEAK_DB."""
    import wave

    from scipy.signal import butter, lfilter

    rate = 48000
    out = np.zeros(max(1, round(seconds * rate)), np.float32)
    rng = np.random.default_rng(seed)
    b, a = butter(2, [1800, 7000], btype="band", fs=rate)
    for start, end in drawing:
        first, last = max(0, round(start * rate)), min(len(out), round(end * rate))
        if last - first < rate // 20:
            continue
        t = np.arange(last - first) / rate
        noise = lfilter(b, a, rng.standard_normal(last - first)).astype(np.float32)
        pulse = 0.45 + 0.55 * np.abs(np.sin(np.pi * rng.uniform(4, 8) * t + rng.uniform(0, np.pi))) ** 0.7
        fade = np.minimum(1.0, np.minimum(t, t[-1] - t) / 0.025)
        stroke = noise * pulse * fade
        out[first:last] += stroke / (np.abs(stroke).max() or 1.0)
    out *= 10 ** (MARKER_PEAK_DB / 20)
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(rate)
        target.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def make(text: str, voice: str, output: Path, llm, *, landscape: bool = True, progress=None,
         cache: Path | None = None) -> dict:
    """Narration → plan → hand-drawn board → MP4 (explainer.make with this renderer; `cache` keeps section segments
    for later edits)."""
    return explainer.make(text, voice, output, llm, landscape=landscape, renderer=render, progress=progress,
                          cache=cache)


def main(argv=None) -> int:
    """python -m app.create.whiteboard --build-hand [--image ID]
       python -m app.create.whiteboard script.txt --voice kokoro:af_heart --out data/explainers/x.mp4"""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--build-hand", action="store_true")
    parser.add_argument("--image", help="reuse a generated still instead of generating the hand")
    parser.add_argument("script", type=Path, nargs="?", help="narration text file")
    parser.add_argument("--voice", default="kokoro:af_heart")
    parser.add_argument("--portrait", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.build_hand:
        print(json.dumps(build_hand(args.image), indent=1))
    if args.script and args.out:
        from ..pipeline.llm import OllamaClient

        llm = OllamaClient(model=settings.story_model or None)
        result = make(args.script.read_text(encoding="utf-8"), args.voice, args.out, llm, landscape=not args.portrait)
        print(json.dumps({key: result[key] for key in ("output", "seconds", "beats")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
