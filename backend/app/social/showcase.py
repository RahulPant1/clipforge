"""Daily tool post: a design character introduces one ClipForge tool in an Instagram carousel (6 slides, 1080x1350)
plus a ready-to-paste caption.

Catalog = app/social/showcase_starter.json (features first, each tied to its docs/guide.md section) + model entries from
app/model_registry.json that the app runs and that allow commercial use (yes | conditional): a retired or licence-
blocked model never gets a post. Facts: the model may only use the guide section / registry entry; install commands
come from the starter's tiers (each one word for word in docs/setup.md, checked by test_showcase) and are never written
by a model. Links: a model's own project page from its registry licence source; features use the series link (set in
the app; none = no link line). State per entry (text, status queued → generated → published, url) lives in
data/showcase/catalog.json, slides and caption.txt in data/showcase/posts/<id>/.

Host = the design character's own 2x sheet cut-out (the colour-key matte stories use), upper body, with a LivePortrait
expression per category (expressions.warp: the design's own pixels warped, never redrawn); without LivePortrait, or a
face YuNet cannot find (Tiko), the neutral design. Cached in data/showcase/hosts/.
"""
import json
import logging
import re
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..clips import audience, carousel, voice
from ..clips.carousel import PAD, H, W, clean, wrap
from ..clips.content import IG_MAX_HASHTAGS, NAMES, norm_tags, plain
from ..clips.history import ContentHistory
from ..config import settings
from ..create import cast, composite, expressions, face_id
from ..files import atomic_output
from ..pipeline import brand
from . import drawn_faces

log = logging.getLogger(__name__)

APP = Path(__file__).resolve().parents[1]
GUIDE = APP.parents[1] / "docs" / "guide.md"
STARTER = Path(__file__).resolve().parent / "showcase_starter.json"
REGISTRY = APP / "model_registry.json"
COMMERCIAL = {"yes", "conditional"}
STATUSES = ("queued", "generated", "published")
SLIDES = 6
LIMITS = {"hook": 90, "what": 180, "value": 180, "use_case": 60, "caption_hook": 125, "caption_body": 500}
FACTS_MAX = 3500
UPPER = 0.55        # share of the full-body cut-out shown as the host (head to waist)
HOST_MAX = 900      # px height the host is warped and cached at
REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
LINK = re.compile(r"(?:https?://)?((?:huggingface\.co|github\.com)/[\w.-]+/[\w.-]+)")

SCHEMA = {"type": "object", "properties": {
    "hook": {"type": "string"}, "what": {"type": "string"}, "value": {"type": "string"},
    "use_cases": {"type": "array", "items": {"type": "string"}},
    "caption_hook": {"type": "string"}, "caption_body": {"type": "string"},
    "hashtags": {"type": "array", "items": {"type": "string"}}},
    "required": ["hook", "what", "value", "use_cases", "caption_hook", "caption_body", "hashtags"]}

PROMPT = """You write today's Instagram carousel for a daily series: {host}, a cartoon character, introduces ONE tool
of ClipForge, a local app that makes shorts, posts, stories and explainers on one laptop.
Tool: {name} ({kind}, category {category})
Facts you may use. They are the ONLY source: anything not in them is not true for this post.
\"\"\"{facts}\"\"\"
{audience_block}{voice_block}{avoid_block}
Write:
- hook: what {host} says in a speech bubble on slide 1, max 90 characters, playful, makes a creator swipe.
- what: what the tool does, 1-2 plain sentences, max 180 characters.
- value: why it helps a creator, 1-2 sentences, max 180 characters.
- use_cases: exactly 3 moments or places to use it, each max 60 characters.
- caption_hook: the caption's first line, under 125 characters.
- caption_body: 2-4 short lines separated by line breaks.
- hashtags: 3-5 specific hashtags, no spaces.
Hard rules:
- Never invent features, numbers, prices, platforms, people or claims that are not in the facts.
- No speed or hype claims the facts do not make: no "instantly", "in seconds", "magic", "viral", "dozens".
- Plain text only: no markdown (**bold**, # headings), no LaTeX.
- No install steps and no links: they are added separately."""

_lock = threading.Lock()


# ------------------------------------------------------------------ catalog

def folder() -> Path:
    return settings.data_dir / "showcase"


def _starter() -> dict:
    return json.loads(STARTER.read_text(encoding="utf-8"))


def _registry() -> dict[str, dict]:
    return {entry["id"]: entry for entry in json.loads(REGISTRY.read_text(encoding="utf-8"))["models"]}


def _state() -> dict:
    path = folder() / "catalog.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    return {"series": data.get("series") or {}, "entries": data.get("entries") or {}}


def _save_state(state: dict) -> None:
    path = folder() / "catalog.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path) as staged:
        staged.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def guide_section(heading: str, guide: Path | None = None) -> str:
    """The guide text under `heading` (the heading line as written) up to the next heading of the same or a higher
    level; "" when the heading is gone (the entry then has no facts and is left out)."""
    lines = (guide or GUIDE).read_text(encoding="utf-8").splitlines()
    level = len(heading) - len(heading.lstrip("#"))
    try:
        start = lines.index(heading)
    except ValueError:
        return ""
    body = []
    for line in lines[start + 1:]:
        depth = len(line) - len(line.lstrip("#"))
        if line.startswith("#") and depth <= level:
            break
        body.append(line)
    return "\n".join(body).strip()[:FACTS_MAX]


def project_link(entry: dict) -> str:
    """A model's own project page, from where its licence was read (registry licence_source); "" when none."""
    found = LINK.search(entry.get("licence_source") or "")
    return f"https://{found.group(1).rstrip('.,)')}" if found else ""


def _readable(text: str) -> str:
    """Registry wording without code pointers: "(lips.py, workers/talk_worker.py)" means nothing on a slide."""
    text = re.sub(r"\s*\([^()]*(?:\.py|/)[^()]*\)", "", str(text or ""))
    return re.sub(r"\s+", " ", text).strip(" .;")


def _model_facts(name: str, entry: dict) -> str:
    parts = [f"{name}.", f"What it does in ClipForge: {_readable(entry.get('role'))}.",
             f"Licence: {_readable(entry.get('licence'))}.", f"Commercial use: {entry.get('commercial', '')}."]
    if entry.get("conditions"):
        parts.append(f"Licence conditions: {_readable(entry['conditions'])}.")
    if entry.get("vram_peak_mib"):
        parts.append(f"GPU memory measured: {entry['vram_peak_mib']} MiB.")
    return " ".join(parts)


def series() -> dict:
    return {**_starter()["series"], **_state()["series"]}


def save_series(patch: dict) -> dict:
    allowed = {"name", "host", "link", "local_line"}
    with _lock:
        state = _state()
        for key, value in patch.items():
            if key in allowed and value is not None:
                state["series"][key] = re.sub(r"\s+", " ", str(value)).strip()[:200]
        if state["series"].get("host"):
            host_member(state["series"]["host"])  # KeyError / ValueError for a non-design character
        _save_state(state)
    return series()


def catalog() -> list[dict]:
    """Every entry: features (starter order) then models; with its stored state."""
    starter, registry, stored = _starter(), _registry(), _state()["entries"]
    tiers, link = starter["tiers"], series().get("link", "")
    entries = []
    for feature in starter["features"]:
        facts = guide_section(feature["guide"])
        if not facts:
            log.warning("showcase: guide section %r is gone, %s left out", feature["guide"], feature["id"])
            continue
        entries.append({**feature, "kind": "feature", "facts": facts, "link": link,
                        "install": tiers[feature["tier"]], "licence": ""})
    for model in starter["models"]:
        entry = registry.get(model["id"])
        if not entry or not entry.get("in_app") or entry.get("commercial") not in COMMERCIAL:
            continue  # retired, or a licence that blocks monetized use: never advertised
        entries.append({**model, "kind": "model", "facts": _model_facts(model["name"], entry),
                        "link": project_link(entry), "install": tiers[model["tier"]],
                        "where": entry.get("where", ""), "licence": entry.get("licence", ""),
                        "commercial": entry.get("commercial")})
    for entry in entries:
        saved = stored.get(entry["id"], {})
        entry.update({"status": "queued", "text": None, "files": [], "caption": "", "url": "", "version": 0,
                      "generated_at": None, "published_at": None, "host": None, "mood": None})
        entry.update({key: value for key, value in saved.items() if key not in ("facts", "install", "kind")})
        if saved.get("link_override"):
            entry["link"] = saved["link_override"]
    return entries


def get(ident: str) -> dict:
    for entry in catalog():
        if entry["id"] == ident:
            return entry
    raise KeyError(ident)


def _store(ident: str, **fields) -> dict:
    with _lock:
        state = _state()
        state["entries"].setdefault(ident, {}).update(fields)
        _save_state(state)
    return get(ident)


def next_up(entries: list[dict] | None = None) -> dict | None:
    """The entry to make today: not yet made, features before models, the category featured least recently
    first (catalog order breaks ties). None when everything has been made."""
    entries = catalog() if entries is None else entries
    waiting = [e for e in entries if e["status"] == "queued"]
    if not waiting:
        return None
    features = [e for e in waiting if e["kind"] == "feature"]
    pool = features or waiting
    last: dict[str, float] = {}
    for entry in entries:
        seen = max(entry.get("generated_at") or 0, entry.get("published_at") or 0)
        last[entry["category"]] = max(last.get(entry["category"], 0), seen)
    order = {e["id"]: i for i, e in enumerate(entries)}
    return min(pool, key=lambda e: (last.get(e["category"], 0), order[e["id"]]))


# ------------------------------------------------------------------ writing

def _fit(text: str, limit: int) -> str:
    text = re.sub(r"[ \t]+", " ", plain(str(text or ""))).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    sentence = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if sentence > limit // 2:
        return cut[:sentence + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:-") + "…" if " " in cut else cut


def history() -> ContentHistory:
    return ContentHistory(folder() / "history.json")


def write(entry: dict, llm, host_name: str, recent: list[str] | None = None) -> dict:
    """One model call → the post's words, validated and cut to their limits. Raises ValueError when the model
    leaves out what the slides need."""
    avoid = ""
    if recent:
        avoid = "Recent posts opened like this, so start differently: " + " | ".join(recent) + "\n"
    prompt = PROMPT.format(host=host_name, name=entry["name"], kind="app feature" if entry["kind"] == "feature"
                           else "model the app runs", category=entry["category"], facts=entry["facts"],
                           audience_block=audience.block("instagram"),
                           voice_block=voice.voice_block("instagram", voice.load(), NAMES), avoid_block=avoid)
    raw = llm.chat_json(prompt, SCHEMA, temperature=settings.content_temperature, think=settings.content_think)
    text = {key: _fit(raw.get(key), LIMITS[key]) for key in ("hook", "what", "value", "caption_hook")}
    text["caption_body"] = "\n".join(_fit(line, 200) for line in str(raw.get("caption_body") or "").splitlines()
                                     if line.strip())[:LIMITS["caption_body"]]
    cases = raw.get("use_cases") if isinstance(raw.get("use_cases"), list) else []
    text["use_cases"] = [case for case in (_fit(c, LIMITS["use_case"]) for c in cases) if case][:3]
    text["hashtags"] = norm_tags(raw.get("hashtags"), IG_MAX_HASHTAGS)
    missing = [key for key in ("hook", "what", "value") if not text[key]]
    if missing or not text["use_cases"]:
        raise ValueError(f"The model left out {', '.join(missing) or 'the use cases'}")
    return text


def caption(entry: dict, text: dict, info: dict | None = None) -> str:
    """The caption to paste: hook, body, where/how to try it (facts, not model text), link when set, ≤ 5 tags."""
    info = info or series()
    try_line = f"Find it in ClipForge: {entry['where']}." if entry["kind"] == "feature" else \
        f"{entry['name']} runs inside ClipForge. Licence: {entry['licence']}."
    link = entry.get("link") or ""
    lines = [text.get("caption_hook", ""), text.get("caption_body", ""), try_line,
             info.get("local_line", ""), f"More: {link}" if link else "Follow for tomorrow's tool."]
    body = "\n\n".join(line for line in lines if line)
    inline = {tag.lower() for tag in re.findall(r"#\w+", body)}
    tags = [tag for tag in text.get("hashtags", []) if tag.lower() not in inline]
    tags = tags[:max(IG_MAX_HASHTAGS - len(inline), 0)]
    return body + ("\n.\n.\n.\n" + " ".join(tags) if tags else "")


# ------------------------------------------------------------------ host

def host_member(ident: str):
    member = cast.get(ident)
    if not member.design or len(member.images) < 1:
        raise ValueError(f"{member.name} is not a design character: pick one made in the Character Studio")
    return member


def host_choices() -> list[dict]:
    return [{"id": m.id, "name": m.name, "image": m.images[1] if len(m.images) > 1 else m.images[0]}
            for m in cast.members() if m.design and m.images]


def host_config(ident: str) -> dict:
    """data/showcase/hosts.json per host: "body" = share of the figure shown from the top (UPPER by default; 1.0 =
    the whole mascot, legs and tail), "face" = a drawn face (drawn_faces.py). Change "body" → delete the host's
    cached pictures in data/showcase/hosts/."""
    try:
        found = json.loads((folder() / "hosts.json").read_text(encoding="utf-8")).get(ident)
    except (OSError, json.JSONDecodeError, AttributeError):
        found = None
    return found if isinstance(found, dict) else {}


def _upper_body(member, geometry: bool = False):
    """The host picture: the top `body` share of the design's cut-out. geometry=True → (picture, cut-out, (x, y,
    scale)) with picture pixel = (cut-out pixel - (x, y)) × scale."""
    cut = composite._matte_of(composite.sheet_id(member))
    box = cut.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    if box is None:
        raise ValueError(f"{member.name}'s sheet has no cut-out")
    share = float(host_config(member.id).get("body") or UPPER)
    upper = cut.crop((box[0], box[1], box[2], box[1] + int((box[3] - box[1]) * min(max(share, 0.3), 1.0))))
    inner = upper.getbbox() or (0, 0, upper.width, upper.height)
    upper = upper.crop(inner)
    scale = 1.0
    if upper.height > HOST_MAX:
        scale = HOST_MAX / upper.height
        upper = upper.resize((round(upper.width * scale), HOST_MAX), Image.LANCZOS)
    return (upper, cut, (box[0] + inner[0], box[1] + inner[1], scale)) if geometry else upper


def _marked_face(member, size: tuple[int, int]) -> tuple[int, int, int] | None:
    """Face crop (x0, y0, side) on the host picture from the MOUTH MARK (animals YuNet can't find: Rocco, Tiko):
    the mark is in portrait fractions, the portrait = the cut-out's head square → mapped onto the picture."""
    if not member.mouth:
        return None
    upper, cut, (ox, oy, scale) = _upper_body(member, geometry=True)
    head = composite._head_box(cut)
    if head is None or upper.size != size:
        return None
    left, top, side = ((head[0] - ox) * scale, (head[1] - oy) * scale, head[2] * scale)
    portrait = Image.new("RGB", (max(1, round(side)), max(1, round(side))), composite.SHEET)
    x0, y0, face = expressions.face_box(portrait, member)  # a blank square: the mark alone places the face
    return round(left + x0), round(top + y0), face


# host-only faces (Release Watch reactions) on top of expressions.PRESETS, same LivePortrait controls
HOST_FACES = {
    "suspicious": {"controls": {"eyebrow": -14, "gaze_x": 16, "smile": 0.15}, "pose": (0, 8, 0)},
    "unimpressed": {"controls": {"eyebrow": -8, "gaze_y": -8, "smile": -0.3}, "pose": (3, 0, 0)},
    "confused": {"controls": {"eyebrow": 12, "pursing": 6, "gaze_x": -12}, "pose": (0, -4, 9)},
    "sleepy": {"controls": {"eyes": 13, "eyebrow": -6, "smile": 0.25}, "pose": (6, 0, 8)},
}


def _face(mood: str) -> dict | None:
    if mood in expressions.PRESETS:
        return expressions.edit_for(mood)
    face = HOST_FACES.get(mood)
    return {"controls": dict(face["controls"]), "pose": list(face["pose"])} if face else None


def _posed_upper(member, pose: str) -> Image.Image | None:
    """The top `body` share of a pose cut-out (poses.py), None when that pose was never made. A pose with raised
    arms keeps them: the crop starts at the top of the whole figure."""
    from ..create import poses

    cut = poses.cutout(member.id, pose)
    if cut is None:
        return None
    box = cut.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    if box is None:
        return None
    share = float(host_config(member.id).get("body") or UPPER)
    share = min(max(share + 0.1, 0.3), 1.0)  # a little more: hands below the chest
    upper = cut.crop((box[0], box[1], box[2], box[1] + int((box[3] - box[1]) * share)))
    upper = upper.crop(upper.getbbox() or (0, 0, upper.width, upper.height))
    if upper.height > HOST_MAX:
        upper = upper.resize((max(1, round(upper.width * HOST_MAX / upper.height)), HOST_MAX), Image.LANCZOS)
    return upper


def host_image(ident: str, mood: str, make: bool = True, pose: str | None = None) -> tuple[Image.Image, str]:
    """(RGBA upper body, the mood it shows). make=False never runs LivePortrait (a cached face or neutral).
    pose = a made pose (poses.py) instead of the design's standing drawing; unmade → the design as before."""
    hosts = folder() / "hosts"
    face = drawn_faces.spec(ident)
    member = host_member(ident)
    posed = _posed_upper(member, pose) if pose else None
    if posed is not None:  # the pose file's time in the key: a redone pose never reuses an older cached face
        from ..create import poses

        key = f"{ident}_{pose}_{int(poses.path(ident, pose).stat().st_mtime)}"
    else:
        key = ident
    if face is None and _face(mood) and (hosts / f"{key}_{mood}.png").is_file():
        return Image.open(hosts / f"{key}_{mood}.png").convert("RGBA"), mood
    neutral = hosts / f"{key}_neutral.png"
    if posed is not None:
        upper = posed
    else:
        upper = Image.open(neutral).convert("RGBA") if neutral.is_file() else _upper_body(member)
    if not neutral.is_file():
        hosts.mkdir(parents=True, exist_ok=True)
        with atomic_output(neutral) as staged:
            upper.save(staged, format="PNG")
    if face:  # a screen / sticker face: drawn by code for every mood, no LivePortrait
        return drawn_faces.draw(upper, face, mood), mood if mood in drawn_faces.MOODS else "neutral"
    if not make or _face(mood) is None or expressions.available() is not None:
        return upper, "neutral"
    board = Image.new("RGB", upper.size, composite.SHEET)
    board.paste(upper, (0, 0), upper)
    box = expressions.face_box(board, member) if face_id.boxes(board) else _marked_face(member, upper.size)
    if box is None:
        return upper, "neutral"  # no face to place and no mouth mark: the design as drawn
    try:
        warped = expressions.warp([(board, [(box, _face(mood))])])[0].convert("RGBA")
    except (RuntimeError, ValueError, OSError) as e:
        log.warning("showcase: %s expression for %s failed: %s", mood, ident, e)
        return upper, "neutral"
    warped.putalpha(upper.getchannel("A"))
    with atomic_output(hosts / f"{key}_{mood}.png") as staged:
        warped.save(staged, format="PNG")
    return warped, mood


# ------------------------------------------------------------------ slides

def _font(size: int, kind: str = "bold"):
    path = {"regular": REGULAR, "mono": MONO}.get(kind)
    if path and Path(path).is_file():
        return ImageFont.truetype(path, size)
    return carousel._font(size)


def _frame(index: int, info: dict, accent, handle: str):
    img, draw = carousel._background(accent)
    muted = (160, 164, 178)
    draw.text((PAD, PAD - 30), clean(info.get("name", "")).upper(), font=_font(30), fill=accent)
    draw.text((W - PAD, PAD - 30), f"{index}/{SLIDES}", font=_font(30), fill=muted, anchor="ra")
    if handle:
        draw.text((PAD, H - PAD + 20), handle, font=_font(34), fill=muted, anchor="ls")
    if index < SLIDES:
        draw.text((W - PAD, H - PAD + 20), "swipe →", font=_font(34), fill=accent, anchor="rs")
    return img, draw


def _place_host(img: Image.Image, host: Image.Image, box: tuple[int, int, int, int], accent) -> tuple[int, int, int,
                                                                                                         int]:
    """Fit the host inside box (x0, y0, x1, y1), bottom-aligned, on a soft accent disc; returns where it went."""
    x0, y0, x1, y1 = box
    scale = min((x1 - x0) / host.width, (y1 - y0) / host.height)
    size = (max(1, round(host.width * scale)), max(1, round(host.height * scale)))
    figure = host.resize(size, Image.LANCZOS)
    left, top = x0 + ((x1 - x0) - size[0]) // 2, y1 - size[1]
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    radius = int(max(size) * 0.48)
    cx, cy = left + size[0] // 2, top + int(size[1] * 0.45)
    ImageDraw.Draw(glow).ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(*accent, 70))
    img.paste(glow, (0, 0), glow)
    img.paste(figure, (left, top), figure)
    return left, top, left + size[0], top + size[1]


def _lines(draw, text: str, font, width: int, y: int, fill, x: int = PAD, gap: int = 14) -> int:
    for line in wrap(draw, clean(text), font, width):
        draw.text((x, y), line, font=font, fill=fill)
        y += font.size + gap
    return y


def _bubble(img: Image.Image, text: str, x: int, y: int, width: int, tip: tuple[int, int]) -> int:
    """A white speech bubble at (x, y), its tail pointing at tip; returns its bottom."""
    draw = ImageDraw.Draw(img)
    font = _font(48)
    lines = wrap(draw, clean(text), font, width - 72)
    height = len(lines) * (font.size + 12) + 60
    root = min(max(tip[0] - 120, x + 60), x + width - 120)
    draw.polygon([(root, y + height - 30), (root + 70, y + height - 30), tip], fill=(250, 250, 252))
    draw.rounded_rectangle([x, y, x + width, y + height], radius=36, fill=(250, 250, 252))
    for k, line in enumerate(lines):
        draw.text((x + 36, y + 30 + k * (font.size + 12)), line, font=font, fill=(20, 22, 30))
    return y + height


def _title_block(draw, kicker: str, title: str, accent, y: int = 210) -> int:
    draw.text((PAD, y), clean(title), font=_font(40), fill=(160, 164, 178))
    draw.rectangle([PAD, y + 76, PAD + 90, y + 88], fill=accent)
    return _lines(draw, kicker, _font(78), W - 2 * PAD, y + 112, (240, 241, 245), gap=10) + 40


def render(entry: dict, text: dict, host: Image.Image, wink: Image.Image, out_dir: Path,
           info: dict | None = None) -> list[str]:
    """6 slides → out_dir/slide_N.png; returns the file names."""
    info = info or series()
    accent, handle = carousel._hex(brand.accent()), brand.handle()
    white, soft, muted = (240, 241, 245), (215, 217, 225), (160, 164, 178)
    out_dir.mkdir(parents=True, exist_ok=True)
    slides = []

    img, draw = _frame(1, info, accent, handle)  # 1: the host says the hook
    chip = clean(entry["category"]).upper()
    chip_font = _font(30)
    chip_w = int(draw.textlength(chip, font=chip_font)) + 44
    draw.rounded_rectangle([PAD, 170, PAD + chip_w, 222], radius=26, fill=accent)
    draw.text((PAD + 22, 196), chip, font=chip_font, fill=(14, 15, 19), anchor="lm")
    y = _lines(draw, entry["name"], _font(92), W - 2 * PAD, 260, white, gap=10)
    bubble_w = 560
    lines = wrap(draw, clean(text["hook"]), _font(48), bubble_w - 72)
    bubble_bottom = y + 30 + len(lines) * 60 + 60
    placed = _place_host(img, host, (W - 40 - 500, max(bubble_bottom + 40, 600), W - 40, H - 140), accent)
    face = (placed[0] + (placed[2] - placed[0]) // 4, placed[1] + (placed[3] - placed[1]) // 5)
    _bubble(img, text["hook"], PAD - 20, y + 30, bubble_w, (min(face[0], PAD + bubble_w + 40), face[1]))
    slides.append(img)

    for index, (kicker, body) in enumerate((("What it does", text["what"]), ("Why it helps", text["value"])), 2):
        img, draw = _frame(index, info, accent, handle)
        y = _title_block(draw, kicker, entry["name"], accent)
        _lines(draw, body, _font(58, "regular"), W - 2 * PAD, y + 20, soft, gap=20)
        draw.text((W - PAD + 10, H - PAD - 70), f"{index:02}", font=_font(260), anchor="rs",
                  fill=tuple(int(c * 0.3) for c in accent))
        _place_host(img, host, (PAD - 20, H - 140 - 400, PAD + 340, H - 140), accent)
        slides.append(img)

    img, draw = _frame(4, info, accent, handle)  # 4: use it for
    y = _title_block(draw, "Use it for", entry["name"], accent) + 20
    for case in text["use_cases"]:
        draw.ellipse([PAD, y + 14, PAD + 28, y + 42], fill=accent)
        y = _lines(draw, case, _font(52, "regular"), W - 2 * PAD - 60, y, soft, x=PAD + 60, gap=14) + 40
    if H - 140 - y >= 300:  # wrapped bullets leave no room: no thumbnail-sized host
        _place_host(img, host, (W - PAD - 360, max(y, H - 140 - 400), W - PAD + 20, H - 140), accent)
    slides.append(img)

    img, draw = _frame(5, info, accent, handle)  # 5: how to run it (from docs/setup.md, never model text)
    y = _title_block(draw, "How to run it", entry["name"], accent)
    draw.text((PAD, y), clean(entry["install"]["label"]), font=_font(38), fill=muted)
    y += 70
    mono = _font(30, "mono")
    for command in entry["install"]["commands"]:
        lines = wrap(draw, command, mono, W - 2 * PAD - 60)
        height = len(lines) * (mono.size + 10) + 40
        draw.rounded_rectangle([PAD, y, W - PAD, y + height], radius=18, fill=(28, 30, 38))
        for k, line in enumerate(lines):
            draw.text((PAD + 30, y + 20 + k * (mono.size + 10)), line, font=mono, fill=(170, 230, 170))
        y += height + 18
    notes = [entry["install"].get("note", "")]
    notes.append(f"In the app: {entry['where']}" if entry["kind"] == "feature" else
                 f"Licence: {entry['licence']}")
    for note in filter(None, notes):
        y = _lines(draw, note, _font(38, "regular"), W - 2 * PAD, y + 16, soft, gap=10)
    slides.append(img)

    img, draw = _frame(6, info, accent, handle)  # 6: try it
    _place_host(img, wink, (W // 2 - 330, 640, W // 2 + 330, H - 140), accent)
    y = _lines(draw, "Try it", _font(96), W - 2 * PAD, 190, accent, gap=10)
    y = _lines(draw, info.get("local_line", ""), _font(46, "regular"), W - 2 * PAD, y + 10, white, gap=12)
    if entry.get("link"):
        y = _lines(draw, entry["link"], _font(36, "mono"), W - 2 * PAD, y + 24, soft, gap=8)
    _lines(draw, "Follow for tomorrow's tool", _font(40, "regular"), W - 2 * PAD, y + 24, muted)
    slides.append(img)

    names = []
    for index, picture in enumerate(slides, 1):
        name = f"slide_{index}.png"
        with atomic_output(out_dir / name) as staged:
            picture.save(staged, format="PNG", optimize=True)
        names.append(name)
    return names


# ------------------------------------------------------------------ the post

def post_dir(ident: str) -> Path:
    return folder() / "posts" / ident


def _publish(entry: dict, text: dict, make_faces: bool) -> dict:
    info = series()
    ident = info.get("host") or _starter()["series"]["host"]
    member = host_member(ident)
    mood = _starter()["moods"].get(entry["category"], "happy")
    host, shown = host_image(ident, mood, make=make_faces)
    wink, _ = host_image(ident, "wink", make=make_faces)
    files = render(entry, text, host, wink, post_dir(entry["id"]), info)
    words = caption(entry, text, info)
    with atomic_output(post_dir(entry["id"]) / "caption.txt") as staged:
        staged.write_text(words + "\n", encoding="utf-8")
    return _store(entry["id"], text=text, files=files, caption=words, host=member.id, mood=shown,
                  version=int(entry.get("version") or 0) + 1)


def generate(ident: str, llm) -> dict:
    """Write and draw one post (model call + LivePortrait faces when installed). Status → generated."""
    entry = get(ident)
    if entry["status"] == "published":
        raise ValueError(f"{entry['name']} is already posted: set it back to queued to make it again")
    started = time.time()
    member = host_member(series().get("host") or _starter()["series"]["host"])
    notes = history()
    text = write(entry, llm, member.name, notes.recent_openers("showcase"))
    notes.record("showcase", entry["category"], text["hook"])
    result = _publish(entry, text, make_faces=True)
    result = _store(ident, status="generated", generated_at=round(time.time()))
    log.info("showcase: %s in %.1f s", ident, time.time() - started)
    return result


def edit(ident: str, patch: dict) -> dict:
    """Your changes: text fields (slides + caption redrawn, no model), link, status, url."""
    entry = get(ident)
    if patch.get("text") is not None:
        if not entry.get("text"):
            raise ValueError("Make the post first")
        text = {**entry["text"]}
        for key in ("hook", "what", "value", "caption_hook", "caption_body"):
            if key in patch["text"]:
                text[key] = str(patch["text"][key]).strip()[:LIMITS[key]]
        if "use_cases" in patch["text"]:
            text["use_cases"] = [str(c).strip()[:LIMITS["use_case"]] for c in patch["text"]["use_cases"]
                                 if str(c).strip()][:3]
        if "hashtags" in patch["text"]:
            text["hashtags"] = norm_tags(patch["text"]["hashtags"], IG_MAX_HASHTAGS)
        if not all(text.get(key) for key in ("hook", "what", "value")) or not text.get("use_cases"):
            raise ValueError("Hook, what, value and at least one use case are needed")
        entry = _publish(entry, text, make_faces=False)
    fields = {}
    if "link" in patch and entry["kind"] == "feature":
        fields["link_override"] = str(patch["link"] or "").strip()[:300]
    if patch.get("status"):
        if patch["status"] not in STATUSES:
            raise ValueError(f"Status is one of {', '.join(STATUSES)}")
        if patch["status"] != "queued" and not entry.get("files"):
            raise ValueError("Make the post first")
        fields["status"] = patch["status"]
        fields["published_at"] = round(time.time()) if patch["status"] == "published" else None
    if "url" in patch:
        fields["url"] = str(patch["url"] or "").strip()[:500]
        if fields["url"] and entry.get("files"):
            fields["status"], fields["published_at"] = "published", entry.get("published_at") or round(time.time())
    if fields:
        entry = _store(ident, **fields)
        if "link_override" in fields and entry.get("text"):
            entry = _publish(entry, entry["text"], make_faces=False)
    return entry
