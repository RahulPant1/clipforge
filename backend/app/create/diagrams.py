"""Concept diagrams for the whiteboard explainer, drawn by the same hand as headings and icons (whiteboard.py).

Templates (the planner picks one per beat, or none → icons):
  flow     2-4 steps: wobbly boxes joined by arrows (left→right; top→bottom on a narrow board)
  list     2-4 points: a drawn bullet + handwritten text each
  table    2-4 columns × 1-3 rows: grid, header row in a pastel fill
  compare  two titled columns (A vs B, before/after), 1-3 points each, a divider between
validate() repairs/limits what the model wrote and drops the diagram when it cannot be drawn, or when it shows a number
the narration never says (guardrail: no invented facts). elements() → whiteboard.Element list in drawing order; each
box/arrow/row is ONE element (outline and label traced in sequence: compound()), so the hand glides between at most
~7 pieces. Colour fills fade in after their outline (pastels, like the reference's coloured-in icons).
"""
import re
import zlib

import numpy as np
from PIL import Image, ImageDraw

KINDS = ("flow", "list", "table", "compare")
LABEL_CHARS = 36
PASTELS = [(255, 222, 140), (170, 215, 250), (190, 232, 178), (250, 192, 204)]
FILL_ALPHA = 210
SCHEMA = {"type": "object", "properties": {
    "type": {"type": "string", "enum": ["none", *KINDS]},
    "items": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 60}},
    "columns": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 40}},
    "rows": {"type": "array", "maxItems": 3, "items": {"type": "array", "maxItems": 4,
                                                        "items": {"type": "string", "maxLength": 40}}},
    "left": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 60}},
    "right": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 60}}}}
PROMPT = ("diagram = ONLY when the line describes steps in order (type flow), lists 2-4 parts (list), compares two "
          "things (compare: columns = the two names, left/right = their points) or gives values for a few named "
          "things (table: columns = headers, rows = cells); else type none and use icons. Diagram text = 1-4 words "
          "per label, taken from the narration; never a number the narration does not say. At most every other line "
          "gets a diagram.")


def _label(text) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip().strip("*#-•").strip()
    return text[:LABEL_CHARS].rstrip()


def _labels(values, most: int) -> list[str]:
    return [label for label in (_label(v) for v in (values or [])) if label][:most]


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", text))


def validate(raw, narration: str = "") -> dict | None:
    """A drawable diagram dict, or None. Numbers must occur in `narration` (the whole script)."""
    if not isinstance(raw, dict) or raw.get("type") not in KINDS:
        return None
    kind = raw["type"]
    if kind in ("flow", "list"):
        items = _labels(raw.get("items"), 4)
        found = {"type": kind, "items": items} if len(items) >= 2 else None
    elif kind == "table":
        columns = _labels(raw.get("columns"), 4)
        rows = []
        for row in (raw.get("rows") or [])[:3]:
            cells = [_label(cell) for cell in (row if isinstance(row, list) else [])][:len(columns)]
            cells += [""] * (len(columns) - len(cells))
            if any(cells):
                rows.append(cells)
        found = {"type": kind, "columns": columns, "rows": rows} if len(columns) >= 2 and rows else None
    else:
        columns = _labels(raw.get("columns"), 2)
        left, right = _labels(raw.get("left"), 3), _labels(raw.get("right"), 3)
        found = ({"type": kind, "columns": columns, "left": left, "right": right}
                 if len(columns) == 2 and (left or right) else None)
    if found is None:
        return None
    said = _numbers(narration)
    if any(not _numbers(text) <= said for text in _texts(found)):
        return None  # a number the narration never says
    return found


def _texts(diagram: dict) -> list[str]:
    texts = list(diagram.get("items", [])) + list(diagram.get("columns", []))
    texts += [cell for row in diagram.get("rows", []) for cell in row]
    return texts + list(diagram.get("left", [])) + list(diagram.get("right", []))


# --------------------------------------------------------------------------- drawing


def _rng(*key) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32(repr(key).encode()))


def _wobbly(points: list[tuple[float, float]], rng, amount: float, closed: bool = False) -> list[tuple[float, float]]:
    """A marker line through `points`: subdivided every ~14 px, nudged sideways by a smooth low wobble."""
    if closed:
        points = [*points, points[0]]
    out = []
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        length = max(1.0, float(np.hypot(x1 - x0, y1 - y0)))
        steps = max(2, int(length / 14))
        nx, ny = -(y1 - y0) / length, (x1 - x0) / length
        phase, waves = rng.uniform(0, 2 * np.pi), rng.uniform(0.6, 1.4)
        for k in range(steps):
            share = k / steps
            offset = amount * np.sin(phase + share * np.pi * waves) * np.sin(share * np.pi)
            out.append((x0 + (x1 - x0) * share + nx * offset, y0 + (y1 - y0) * share + ny * offset))
    out.append(points[-1])
    return out


def _canvas(width: int, height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    picture = Image.new("RGBA", (max(1, int(width)), max(1, int(height))), (0, 0, 0, 0))
    return picture, ImageDraw.Draw(picture)


def _line(draw, points, width: int) -> None:
    from .whiteboard import INK

    draw.line([(round(x), round(y)) for x, y in points], fill=(*INK, 255), width=width, joint="curve")


SCALES = (1.0, 0.9, 0.8, 0.7)


def _one(text: str, size: int, keyword: str) -> np.ndarray:
    from .whiteboard import text_ink

    return text_ink(text, size, keyword)


def _two(text: str, size: int, keyword: str, left_align: bool = False) -> np.ndarray | None:
    """`text` on two lines split near the middle, centred or left-aligned (None for one word)."""
    words = text.split()
    if len(words) < 2:
        return None
    best = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
    lines = [_one(" ".join(part), size, keyword) for part in (words[:best], words[best:])]
    width = max(line.shape[1] for line in lines)
    gap = -round(size * 0.12)
    out = np.zeros((sum(line.shape[0] for line in lines) + gap, width, 4), np.uint8)
    top = 0
    for line in lines:
        left = 0 if left_align else (width - line.shape[1]) // 2
        region = out[top:top + line.shape[0], left:left + line.shape[1]]
        np.maximum(region, line, out=region)
        top += line.shape[0] + gap
    return out


def _fits(text: str, max_width: int, size: int, keyword: str, wrap: bool,
          left_align: bool = False) -> np.ndarray | None:
    ink = _one(text, size, keyword)
    if ink.shape[1] <= max_width:
        return ink
    two = _two(text, size, keyword, left_align) if wrap else None
    return two if two is not None and two.shape[1] <= max_width else None


def group_size(texts: list[str], max_width: int, size: int, wrap: bool = True) -> int:
    """The largest size (of SCALES × size) at which EVERY label fits (one line, or two when wrap) — one look for
    all the boxes of a diagram instead of each label shrinking on its own."""
    for scale in SCALES:
        px = round(size * scale)
        if all(_fits(text, max_width, px, "", wrap) is not None for text in texts if text):
            return px
    return round(size * SCALES[-1])


def text_block(text: str, max_width: int, size: int, keyword: str = "", wrap: bool = True,
               left_align: bool = False) -> np.ndarray:
    """Handwritten label ≤ max_width at `size` (wrapped onto two lines when allowed), else scaled down to fit."""
    ink = _fits(text, max_width, size, keyword, wrap, left_align)
    if ink is not None:
        return ink
    ink = _two(text, size, keyword, left_align) if wrap else None
    ink = ink if ink is not None else _one(text, size, keyword)
    factor = max_width / ink.shape[1]  # last resort: scale the picture down
    return np.asarray(Image.fromarray(ink).resize((max_width, max(1, round(ink.shape[0] * factor))), Image.LANCZOS))


def _place(target: np.ndarray, ink: np.ndarray, cx: float, cy: float) -> None:
    """Put `ink` centred on (cx, cy) in the RGBA `target` (max per channel: ink over transparent)."""
    h, w = ink.shape[:2]
    x, y = round(cx - w / 2), round(cy - h / 2)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(target.shape[1], x + w), min(target.shape[0], y + h)
    if x1 > x0 and y1 > y0:
        part = ink[y0 - y:y1 - y, x0 - x:x1 - x]
        region = target[y0:y1, x0:x1]
        lift = part[..., 3:] > region[..., 3:]
        region[:] = np.where(lift, part, region)


def compound(parts: list[tuple[np.ndarray, str]], x: int, y: int, colour: np.ndarray | None = None):
    """One Element from same-size RGBA layers drawn one after another (each traced in its own order)."""
    from .whiteboard import Element, order_map, trace

    ink = np.zeros_like(parts[0][0])
    paths = []
    for layer, order in parts:
        mask = layer[..., 3] > 96
        paths.extend(trace(mask, order))
        lift = layer[..., 3:] > ink[..., 3:]
        ink = np.where(lift, layer, ink)
    path = np.concatenate(paths) if paths else np.zeros((0, 2), np.int32)
    return Element(x, y, ink, order_map(ink[..., 3] > 96, path), path, colour)


def _box(width: int, height: int, label: str, text_px: int, marker: int, fill, key) -> tuple:
    pad = marker * 3
    outline, draw = _canvas(width + 2 * pad, height + 2 * pad)
    rng = _rng("box", label, key)
    corners = [(pad, pad), (pad + width, pad), (pad + width, pad + height), (pad, pad + height)]
    _line(draw, _wobbly(corners, rng, marker * 0.9, closed=True), marker)
    text = np.zeros((outline.height, outline.width, 4), np.uint8)
    _place(text, text_block(label, width - 4 * marker, text_px), outline.width / 2, outline.height / 2)
    colour, paint = _canvas(outline.width, outline.height)
    paint.rounded_rectangle((pad + marker, pad + marker, pad + width - marker, pad + height - marker),
                            radius=marker * 3, fill=(*fill, FILL_ALPHA))
    return np.asarray(outline), text, np.asarray(colour)


def _arrow(length: int, vertical: bool, marker: int, key) -> np.ndarray:
    head = max(10, marker * 4)
    span = length - 2 * marker
    picture, draw = _canvas(*((head * 2 + marker * 2, length) if vertical else (length, head * 2 + marker * 2)))
    mid = (picture.width if vertical else picture.height) / 2
    rng = _rng("arrow", key)
    if vertical:
        start, end = (mid, marker), (mid, marker + span)
        wings = [(mid - head, end[1] - head), end, (mid + head, end[1] - head)]
    else:
        start, end = (marker, mid), (marker + span, mid)
        wings = [(end[0] - head, mid - head), end, (end[0] - head, mid + head)]
    _line(draw, _wobbly([start, end], rng, marker * 0.6), marker)
    _line(draw, wings, marker)
    return np.asarray(picture)


def elements(diagram: dict, area: tuple[int, int, int, int], scale: float, keyword: str = "") -> list:
    """Elements (drawing order) for `diagram` inside area = (x, y, width, height) of the board."""
    kind = diagram["type"]
    return {"flow": _flow, "list": _list, "table": _table, "compare": _compare}[kind](diagram, area, scale, keyword)


def _flow(diagram, area, scale, keyword):
    x, y, width, height = area
    items = diagram["items"]
    n = len(items)
    marker = max(2, round(4 * scale))
    vertical = width < height * 1.2
    arrow = round((100 if vertical else 110) * scale)
    if vertical:
        box_w = min(width, round(700 * scale))
        box_h = min(round(230 * scale), (height - arrow * (n - 1)) // n)
    else:
        box_w = min(round(380 * scale), (width - arrow * (n - 1)) // n)
        box_h = round(min(height * 0.55, 230 * scale))
    marker_pad = 4 * marker
    text_px = group_size(items, box_w - marker_pad, round((72 if vertical else 64) * scale))
    out = []
    total = (box_h if vertical else box_w) * n + arrow * (n - 1)
    cursor = (y + (height - total) // 2) if vertical else (x + (width - total) // 2)
    for index, label in enumerate(items):
        outline, text, colour = _box(box_w, box_h, label, text_px, marker, PASTELS[index % 4], index)
        pad = marker * 3
        bx = (x + (width - box_w) // 2 if vertical else cursor) - pad
        by = (cursor if vertical else y + (height - box_h) // 2) - pad
        out.append(compound([(outline, "x"), (text, "x")], bx, by, colour))
        cursor += box_h if vertical else box_w
        if index < n - 1:
            ink = _arrow(arrow, vertical, marker, index)
            ax = x + (width - ink.shape[1]) // 2 if vertical else cursor
            ay = cursor if vertical else y + (height - ink.shape[0]) // 2
            out.append(compound([(ink, "x")], ax, ay))
            cursor += arrow
    return out


def _bullet_row(label: str, width: int, text_px: int, marker: int, keyword: str, key) -> np.ndarray:
    text = text_block(label, width - text_px, text_px, keyword, left_align=True)
    row = np.zeros((max(text.shape[0], round(text_px * 1.3)), width, 4), np.uint8)
    dot, draw = _canvas(text_px, row.shape[0])
    r = text_px * 0.17
    first_line = _one(label.split()[0] if label.split() else " ", text_px, keyword).shape[0]
    cx, cy = text_px * 0.4, (row.shape[0] - text.shape[0]) // 2 + first_line * 0.55
    ring = [(cx + r * np.cos(a), cy + r * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 14)]
    _line(draw, _wobbly(ring, _rng("dot", key), 0.5), marker)
    row[:, :text_px] = np.asarray(dot)
    row[(row.shape[0] - text.shape[0]) // 2:(row.shape[0] - text.shape[0]) // 2 + text.shape[0],
        text_px:text_px + text.shape[1]] = text
    return row


def _list(diagram, area, scale, keyword):
    x, y, width, height = area
    items = diagram["items"]
    marker = max(2, round(4 * scale))
    row_w = min(width, round(1100 * scale))
    text_px = group_size(items, row_w - round(72 * scale), round(min(74 * scale, height / len(items) * 0.55)))
    rows = [_bullet_row(label, row_w, text_px, marker, keyword, k)
            for k, label in enumerate(items)]
    gap = round(text_px * 0.3)
    top = y + (height - sum(r.shape[0] for r in rows) - gap * (len(rows) - 1)) // 2
    used = max(int(np.nonzero(r[..., 3].max(axis=0))[0].max()) + 1 if r[..., 3].any() else 1 for r in rows)
    rows = [row[:, :used] for row in rows]  # crop to the written width
    left = x + (width - used) // 2
    out = []
    for row in rows:
        out.append(compound([(row, "x")], left, top))
        top += row.shape[0] + gap
    return out


def _table(diagram, area, scale, keyword):
    x, y, width, height = area
    columns, rows = diagram["columns"], diagram["rows"]
    marker = max(2, round(4 * scale))
    cols = len(columns)
    table_w = min(width, round(min(380 * cols, 1500) * scale))
    row_h = min(round(130 * scale), height // (len(rows) + 1))
    cell_w = table_w // cols
    table_h = row_h * (len(rows) + 1)
    left, top = x + (width - table_w) // 2, y + (height - table_h) // 2
    pad = marker * 3
    cells = [*columns, *(cell for row in rows for cell in row)]
    text_px = group_size(cells, cell_w - 3 * marker, round(min(62 * scale, row_h * 0.52)))
    rng = _rng("table", tuple(columns))
    grid, draw = _canvas(table_w + 2 * pad, row_h + 2 * pad)  # the header: frame + header cells
    _line(draw, _wobbly([(pad, pad), (pad + table_w, pad), (pad + table_w, pad + row_h), (pad, pad + row_h)], rng,
                        marker * 0.7, closed=True), marker)
    for k in range(1, cols):
        _line(draw, _wobbly([(pad + k * cell_w, pad), (pad + k * cell_w, pad + row_h)], rng, marker * 0.4), marker)
    header = np.zeros((grid.height, grid.width, 4), np.uint8)
    for k, name in enumerate(columns):
        _place(header, text_block(name, cell_w - 3 * marker, text_px, keyword), pad + (k + 0.5) * cell_w,
               pad + row_h / 2)
    colour, paint = _canvas(grid.width, grid.height)
    paint.rectangle((pad + marker, pad + marker, pad + table_w - marker, pad + row_h - marker),
                    fill=(*PASTELS[1], FILL_ALPHA))
    out = [compound([(np.asarray(grid), "x"), (header, "x")], left - pad, top - pad, np.asarray(colour))]
    for index, cells in enumerate(rows):
        lines, draw = _canvas(table_w + 2 * pad, row_h + 2 * pad)
        bottom = pad + row_h
        _line(draw, _wobbly([(pad, pad), (pad, bottom), (pad + table_w, bottom), (pad + table_w, pad)],
                            _rng("row", index, tuple(cells)), marker * 0.6), marker)
        for k in range(1, cols):
            _line(draw, _wobbly([(pad + k * cell_w, pad), (pad + k * cell_w, bottom)], rng, marker * 0.4), marker)
        text = np.zeros((lines.height, lines.width, 4), np.uint8)
        for k, cell in enumerate(cells):
            if cell:
                _place(text, text_block(cell, cell_w - 3 * marker, text_px),
                       pad + (k + 0.5) * cell_w, pad + row_h / 2)
        out.append(compound([(np.asarray(lines), "x"), (text, "x")], left - pad, top + row_h * (index + 1) - pad))
    return out


def _compare(diagram, area, scale, keyword):
    x, y, width, height = area
    marker = max(2, round(4 * scale))
    side_w = min(width // 2 - round(40 * scale), round(700 * scale))
    centre = x + width // 2
    title_px = group_size(diagram["columns"], side_w, round(min(74 * scale, height * 0.16)), wrap=False)
    text_px = group_size([*diagram["left"], *diagram["right"]], side_w - round(72 * scale), round(title_px * 0.85))
    out, bottom = [], y
    for index, (name, points) in enumerate(zip(diagram["columns"], (diagram["left"], diagram["right"]), strict=True)):
        cx = centre - side_w // 2 - round(40 * scale) if index == 0 else centre + side_w // 2 + round(40 * scale)
        title = text_block(name, side_w, title_px, keyword, wrap=False)
        block_h = title.shape[0] + marker * 4
        head, draw = _canvas(side_w, block_h)
        under = [(side_w * 0.15, block_h - marker * 2), (side_w * 0.85, block_h - marker * 2)]
        _line(draw, _wobbly(under, _rng("under", name), marker * 0.5), marker)
        text = np.zeros((block_h, side_w, 4), np.uint8)
        _place(text, title, side_w / 2, title.shape[0] / 2)
        colour, paint = _canvas(side_w, block_h)
        tw = title.shape[1]
        paint.rounded_rectangle(((side_w - tw) / 2, marker, (side_w + tw) / 2, block_h - marker * 3),
                                radius=marker * 4, fill=(*PASTELS[0 if index == 0 else 2], 150))
        out.append(compound([(text, "x"), (np.asarray(head), "x")], cx - side_w // 2, y, np.asarray(colour)))
        rows = [_bullet_row(point, side_w, text_px, marker, "", (index, k)) for k, point in enumerate(points)]
        if rows:
            gap = round(text_px * 0.35)
            layers, top = [], 0  # one layer per point, so they are written top to bottom
            for row in rows:
                layer = np.zeros((sum(r.shape[0] for r in rows) + gap * (len(rows) - 1), side_w, 4), np.uint8)
                layer[top:top + row.shape[0]] = row
                layers.append((layer, "x"))
                top += row.shape[0] + gap
            out.append(compound(layers, cx - side_w // 2, y + block_h + round(30 * scale)))
            bottom = max(bottom, y + block_h + round(30 * scale) + layers[0][0].shape[0])
        bottom = max(bottom, y + block_h)
    tall = min(height, bottom - y + round(30 * scale))
    divider, draw = _canvas(marker * 6, tall)
    _line(draw, _wobbly([(marker * 3, marker), (marker * 3, tall - marker)], _rng("divider"), marker * 0.6), marker)
    out.insert(1, compound([(np.asarray(divider), "x")], centre - marker * 3, y))
    return out
