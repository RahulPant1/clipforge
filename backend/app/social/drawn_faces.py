"""Faces DRAWN by code for hosts whose face is a screen or a sticker panel (Release Watch / daily post hosts): the
retro computer robot shows a glowing pixel face on its screen, the walking graphics card wears cartoon sticker eyes.
Every mood is drawn the same way every time: no LivePortrait, no GPU, no drift.

data/showcase/hosts.json {character id: {"face": {"kind": "screen" | "sticker", "box": [x0, y0, x1, y1]}}}, box =
fractions of the host's picture (showcase.host_image's neutral one) where the face goes. Screens are
repainted inside the box first (whatever the generator drew there is covered); stickers draw on the panel as it is.
"""
import math

from PIL import Image, ImageDraw, ImageFilter

NAVY, CREAM, MINT, CORAL = (27, 42, 74), (248, 239, 226), (62, 193, 164), (255, 119, 89)
GLOW = (190, 255, 228)  # the screen face's phosphor colour
INK = (20, 28, 48)

# per mood: eyes (open | wide | happy | closed | half | narrow | wink), look (x, y pupil shift), brows (None |
# (left tilt, right tilt, lift)), mouth (smile | grin | o | flat | frown | wavy | smirk | open), extra glyph
MOODS: dict[str, dict] = {
    "neutral": {"eyes": "open", "mouth": "smile"},
    "happy": {"eyes": "happy", "mouth": "grin"},
    "laugh": {"eyes": "happy", "mouth": "open", "brows": (0.15, -0.15, 0.10)},
    "surprised": {"eyes": "wide", "mouth": "o", "brows": (0, 0, 0.22), "extra": "!"},
    "wink": {"eyes": "wink", "mouth": "smirk", "brows": (0, -0.2, 0.06)},
    "suspicious": {"eyes": "narrow", "look": (0.35, 0), "mouth": "flat", "brows": (-0.25, 0.25, 0.0)},
    "unimpressed": {"eyes": "half", "mouth": "flat", "brows": (0, 0, -0.02)},
    "confused": {"eyes": "open", "look": (-0.2, -0.2), "mouth": "wavy", "brows": (0.3, -0.05, 0.12), "extra": "?"},
    "sleepy": {"eyes": "closed", "mouth": "o_small", "extra": "z"},
    "sad": {"eyes": "open", "look": (0, 0.3), "mouth": "frown", "brows": (-0.25, 0.25, 0.04)},
    "angry": {"eyes": "narrow", "mouth": "frown", "brows": (0.35, -0.35, -0.04)},
    "look_left": {"eyes": "open", "look": (-0.45, 0), "mouth": "smile"},
    "look_right": {"eyes": "open", "look": (0.45, 0), "mouth": "smile"},
}


def spec(ident: str) -> dict | None:
    from .showcase import host_config

    found = host_config(ident).get("face")
    if isinstance(found, dict) and found.get("kind") in ("screen", "sticker") and len(found.get("box", [])) == 4:
        return found
    return None


def _features(draw: ImageDraw.ImageDraw, w: int, h: int, mood: dict, ink, width: float, eye_fill=None,
              pupil=None) -> None:
    """The face in a w x h canvas. eye_fill/pupil = sticker eyes (white with a pupil), else line-art eyes in ink."""
    line = max(1, round(width))
    screen = eye_fill is None  # screen faces: solid glowing eyes that move as a whole when they look
    eye_w, eye_h = w * (0.16 if screen else 0.2), h * (0.3 if screen else 0.34)
    look_x, look_y = mood.get("look", (0, 0))
    eye_y = h * 0.46
    centres = ((w * 0.3, eye_y), (w * 0.7, eye_y))
    kind = mood["eyes"]
    for side, (cx, cy) in enumerate(centres):
        shape = kind
        if kind == "wink":
            shape = "open" if side == 0 else "closed"
        rx, ry = eye_w / 2, eye_h / 2
        if shape == "wide":
            rx, ry = rx * 1.15, ry * 1.2
        if screen:
            cx, cy = cx + look_x * w * 0.1, cy + look_y * h * 0.07
        box = [cx - rx, cy - ry, cx + rx, cy + ry]
        if shape in ("open", "wide", "half", "narrow"):
            if screen:
                draw.ellipse(box, fill=ink)
            else:
                draw.ellipse(box, fill=eye_fill, outline=ink, width=line)
                pr = rx * (0.42 if shape != "wide" else 0.3)
                px, py = cx + look_x * (rx - pr), cy + look_y * (ry - pr) + (ry * 0.2 if shape in ("half", "narrow")
                                                                             else 0)
                draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=pupil or ink)
                draw.ellipse([px - pr * 0.65, py - pr * 0.75, px - pr * 0.2, py - pr * 0.3], fill=(255, 255, 255))
            if shape in ("half", "narrow"):  # an eyelid over the top of the eye, its edge a straight line
                share = 0.5 if shape == "half" else 0.4  # how far down the lid comes (of the eye's height)
                lid = cy - ry + 2 * ry * share
                a_deg = math.degrees(math.asin(max(-1.0, min(1.0, (lid - cy) / ry))))
                lid_fill = mood.get("_bg") if screen else mood.get("_lid")
                draw.chord(box, 180 - a_deg, 360 + a_deg, fill=lid_fill)
                if not screen:
                    draw.arc(box, 180 - a_deg, 360 + a_deg, fill=ink, width=line)
                    half = rx * math.cos(math.radians(a_deg))
                    draw.line([(cx - half, lid), (cx + half, lid)], fill=ink, width=line + 1)
        elif shape == "happy":  # ∩
            draw.arc([cx - rx, cy - ry * 0.6, cx + rx, cy + ry * 1.1], 190, 350, fill=ink, width=line + 1)
        elif shape == "closed":  # a gentle downward line
            draw.arc([cx - rx, cy - ry * 0.9, cx + rx, cy + ry * 0.5], 20, 160, fill=ink, width=line + 1)
    brows = mood.get("brows")
    if brows:
        left_tilt, right_tilt, lift = brows
        for side, (cx, cy) in enumerate(centres):
            tilt = left_tilt if side == 0 else right_tilt
            y = cy - eye_h * 0.85 - lift * h * 0.5
            half = eye_w * 0.6
            draw.line([(cx - half, y + tilt * eye_h * (1 if side == 0 else -1)),
                       (cx + half, y - tilt * eye_h * (1 if side == 0 else -1))], fill=ink, width=line + 1)
    mx, my, mw = w * 0.5, h * 0.78, w * 0.26
    shape = mood["mouth"]
    if shape == "smile":
        draw.arc([mx - mw / 2, my - h * 0.12, mx + mw / 2, my + h * 0.06], 20, 160, fill=ink, width=line + 1)
    elif shape == "grin":
        draw.chord([mx - mw / 2, my - h * 0.1, mx + mw / 2, my + h * 0.12], 0, 180, fill=ink)
    elif shape == "open":
        draw.chord([mx - mw * 0.6, my - h * 0.12, mx + mw * 0.6, my + h * 0.16], 0, 180, fill=ink)
        draw.chord([mx - mw * 0.3, my + h * 0.02, mx + mw * 0.3, my + h * 0.15], 180, 360,
                   fill=mood.get("_tongue", CORAL))
    elif shape == "o":
        draw.ellipse([mx - mw * 0.16, my - h * 0.08, mx + mw * 0.16, my + h * 0.1], fill=ink)
    elif shape == "o_small":
        draw.ellipse([mx - mw * 0.08, my - h * 0.03, mx + mw * 0.08, my + h * 0.06], fill=ink)
    elif shape == "flat":
        draw.line([(mx - mw * 0.35, my), (mx + mw * 0.35, my)], fill=ink, width=line + 1)
    elif shape == "smirk":
        draw.line([(mx - mw * 0.35, my + h * 0.02), (mx + mw * 0.2, my + h * 0.02)], fill=ink, width=line + 1)
        draw.arc([mx + mw * 0.05, my - h * 0.1, mx + mw * 0.45, my + h * 0.03], 0, 90, fill=ink, width=line + 1)
    elif shape == "frown":
        draw.arc([mx - mw / 2, my - h * 0.01, mx + mw / 2, my + h * 0.16], 200, 340, fill=ink, width=line + 1)
    elif shape == "wavy":
        points = [(mx - mw / 2 + mw * k / 12, my + math.sin(k / 12 * 2 * math.pi * 1.5) * h * 0.035)
                  for k in range(13)]
        draw.line(points, fill=ink, width=line + 1, joint="curve")


def _extra(draw: ImageDraw.ImageDraw, w: int, h: int, glyph: str, ink, width: float) -> None:
    line = max(1, round(width))
    if glyph == "z":
        for k, size in enumerate((0.1, 0.13)):
            x, y, s = w * (0.78 + k * 0.07), h * (0.22 - k * 0.1), w * size
            draw.line([(x, y), (x + s, y), (x, y + s), (x + s, y + s)], fill=ink, width=line)
    elif glyph == "?":
        x, y, s = w * 0.88, h * 0.1, w * 0.08
        draw.arc([x - s, y, x + s, y + s * 1.6], 180, 90, fill=ink, width=line)
        draw.line([(x + s * 0.0, y + s * 1.6), (x, y + s * 2.2)], fill=ink, width=line)
        draw.rectangle([x - line / 2, y + s * 2.6, x + line / 2, y + s * 2.6 + line], fill=ink)
    elif glyph == "!":
        x, y = w * 0.9, h * 0.08
        draw.line([(x, y), (x, y + h * 0.18)], fill=ink, width=line + 1)
        draw.rectangle([x - line / 2, y + h * 0.24, x + line / 2, y + h * 0.24 + line], fill=ink)


def _screen(upper: Image.Image, box: tuple[int, int, int, int], mood: dict) -> Image.Image:
    """Repaint the screen (dark navy, a soft vignette, scanlines) and light up a pixel face in phosphor green."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    radius = round(min(w, h) * 0.14)
    out = upper.copy()
    glass = Image.new("RGBA", (w, h), (*NAVY, 255))
    shade = ImageDraw.Draw(glass)
    for k in range(0, h, max(3, h // 60)):  # scanlines
        shade.line([(0, k), (w, k)], fill=(34, 52, 88, 255), width=1)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    grid_w = 40  # the pixel face is drawn on a 40-wide grid and blown up: a retro screen
    grid_h = max(16, round(grid_w * h / w))
    face = Image.new("L", (grid_w, grid_h), 0)
    draw = ImageDraw.Draw(face)
    _features(draw, grid_w, grid_h, {**mood, "_bg": 0, "_tongue": 110}, 255, 1.6)
    if mood.get("extra"):
        _extra(draw, grid_w, grid_h, mood["extra"], 255, 1.6)
    big = face.resize((w, h), Image.NEAREST)
    glow = big.filter(ImageFilter.GaussianBlur(max(2, w // 60)))
    lit = Image.new("RGBA", (w, h), (*GLOW, 255))
    glass.paste(Image.new("RGBA", (w, h), (*MINT, 255)), (0, 0), glow.point(lambda v: v * 0.7))
    glass.paste(lit, (0, 0), big)
    out.paste(glass, (x0, y0), mask)
    return out


def _sticker(upper: Image.Image, box: tuple[int, int, int, int], mood: dict) -> Image.Image:
    """Cartoon sticker eyes and mouth drawn on the panel (4x then smoothed down)."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    panel = upper.convert("RGB").crop(box).resize((1, 1), Image.BOX).getpixel((0, 0))
    scale = 4
    layer = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    lid = (*[round(c * 0.82) for c in panel], 255)
    _features(draw, w * scale, h * scale, {**mood, "_lid": lid, "_tongue": (*CORAL, 255)}, (*INK, 255),
              w * scale / 45, eye_fill=(255, 255, 255, 255), pupil=(*INK, 255))
    if mood.get("extra"):
        _extra(draw, w * scale, h * scale, mood["extra"], (*INK, 255), w * scale / 45)
    layer = layer.resize((w, h), Image.LANCZOS)
    out = upper.copy()
    out.alpha_composite(layer, (x0, y0))
    return out


def draw(upper: Image.Image, face: dict, mood: str) -> Image.Image:
    """The host's upper body with the drawn face for mood (an unknown mood = neutral)."""
    upper = upper.convert("RGBA")
    fx0, fy0, fx1, fy1 = face["box"]
    box = (round(fx0 * upper.width), round(fy0 * upper.height), round(fx1 * upper.width), round(fy1 * upper.height))
    recipe = MOODS.get(mood, MOODS["neutral"])
    return _screen(upper, box, recipe) if face["kind"] == "screen" else _sticker(upper, box, recipe)
