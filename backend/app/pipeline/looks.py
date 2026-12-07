"""What the story does to its characters, shown in the stills: who HOLDS which prop, and how a character's look has
CHANGED (flour on the face, soaked, mud on the fur). Rules over the writer's own words (shot actions, the lines),
never model text: nothing is drawn that the story does not say.

  held(shot)          "Zara holds the cake" → {zara: "a lopsided cake"}: the prop is placed in front of her body on
                      the side she faces (composite._place_props), not stood on the floor beside her
  assign(plan, ...)   STATES found in a shot's action ("Tiko, face dusted with flour") or a line ("You've got flour on
                      your nose!" = the other character; "I'm soaked" = the speaker) → Shot.states from that shot on
                      for that character, until an action cleans it ("wipes", "washes")
  paint(piece, ...)   composite draws the state on the character's cut-out before it is placed: the design's own
                      pixels with powder / splashes / smears / a wet sheen on top (seeded: the same in every shot)

"Cake Chaos" (2026-12-03): "why's your face white?" while Tiko had no flour on him; no cake in the last shot. The
writer was told props are never worn or stuck on a character (they were stood on the floor), so states had no way
to reach the picture.
"""
import re
from zlib import crc32

import numpy as np
from PIL import Image, ImageFilter

# state → (RGB, texture, coverage of the region, words that name it). Textures: powder (soft dust + specks),
# splat (round splashes + drips), smear (wide strokes), wet (darker + highlights + drops), cap (on top of the head)
STATES: dict[str, tuple[tuple[int, int, int], str, float, tuple[str, ...]]] = {
    "flour": ((246, 244, 238), "powder", 0.42, ("flour", "floury")),
    "mud": ((98, 72, 46), "splat", 0.30, ("mud", "muddy")),
    "paint": ((226, 72, 96), "splat", 0.26, ("paint", "painted")),
    "frosting": ((250, 222, 234), "smear", 0.24, ("frosting", "icing", "cream")),
    "chocolate": ((92, 54, 32), "smear", 0.24, ("chocolate",)),
    "sauce": ((196, 42, 30), "splat", 0.22, ("sauce", "ketchup")),
    "jam": ((170, 30, 62), "smear", 0.22, ("jam",)),
    "soot": ((48, 44, 42), "powder", 0.40, ("soot", "sooty", "ash")),
    "wet": ((190, 215, 235), "wet", 0.0, ("wet", "soaked", "drenched", "dripping", "soggy")),
    "snow": ((250, 252, 255), "cap", 0.0, ("snow", "snowy")),
}
PAINT_COLOURS = {"red": (214, 52, 56), "blue": (60, 120, 220), "green": (70, 170, 90), "yellow": (240, 200, 60),
                 "pink": (236, 110, 170), "purple": (140, 80, 190), "orange": (240, 140, 50)}
# what the shot editor offers (value = Shot.states value): paint in the four clearest colours
CHOOSABLE = [{"value": f"{name}:{region}", "label": f"{name.replace('_', ' ')} {where}"}
             for name in ("flour", "mud", "paint_red", "paint_blue", "paint_green", "paint_yellow", "frosting",
                          "chocolate", "sauce", "jam", "soot", "wet", "snow")
             for region, where in (("face", "on the face"), ("body", "all over"))
             if not (name == "snow" and region == "body")]
FACE_WORDS = ("face", "nose", "cheek", "cheeks", "head", "whiskers", "muzzle", "beak", "forehead", "chin", "snout",
              "ears", "hair", "goggles")
BODY_WORDS = ("covered", "all over", "clothes", "shirt", "apron", "fur", "coat", "body", "paws", "hands", "feet",
              "dress", "jacket", "head to toe", "soaked", "drenched", "dripping", "feathers", "tail")
ON_WORDS = ("covered", "coated", "dusted", "splattered", "smeared", "streaked", "soaked", "drenched", "dripping",
            "caked", "sprinkled", "speckled", "spattered", "plastered", "with flour", " on your", " on my", " on his",
            " on her", " on its", " on their", "in your", "in my", "all over")
CLEAN_WORDS = ("wipes", "wiped", "wiping", "washes", "washed", "washing", "cleans", "cleaned", "cleaning", "dries",
               "dried", "towel", "brushes off", "dusts off", "shakes off")
HOLD_WORDS = ("holds", "holding", "held", "carries", "carrying", "carried", "lifts", "lifting", "raises", "raising",
              "grips", "gripping", "clutches", "clutching", "hugs", "hugging", "cradles", "cradling", "presents",
              "presenting", "offers", "offering", "balances", "balancing", "waves", "waving", "brandishes",
              "brandishing", "shows off", "showing off", "hands over", "hold", "carry", "lift", "clutch", "hug")
HOLD_REACH = 8  # words between the verb and the prop's object word
YOU = re.compile(r"\b(you|your|you're|youre|yours)\b")
ME = re.compile(r"\b(i|i'm|im|my|me|mine)\b")


def _clauses(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"[.;!?\n]+|,\s*(?:while|as|and then|but)\b", text.lower()) if part]


def state_in(text: str) -> tuple[str, str] | None:
    """(state, region) a clause puts ON a character, or None. "pours flour into the bowl" is not on anyone."""
    text = f" {text.lower()} "
    if not any(word in text for word in ON_WORDS) and not any(f" {w} " in text for w in FACE_WORDS + BODY_WORDS):
        return None
    for name, (_, _, _, words) in STATES.items():
        if any(re.search(rf"\b{word}\b", text) for word in words):
            if name == "frosting" and "ice cream" in text:
                continue
            face = any(re.search(rf"\b{word}\b", text) for word in FACE_WORDS)
            body = any(word in text for word in BODY_WORDS)
            # "face covered in flour" = the face; "covered in flour" / "flour all over" = everywhere
            # "all over his face" = the face; "flour all over his face and fur" = everywhere
            everywhere = "head to toe" in text or (("all over" in text or "covered" in text) and not face)
            specific = any(word in text for word in BODY_WORDS if word not in ("covered", "all over"))
            region = "face" if face and not everywhere and not specific else "body" if body else "face"
            if name == "paint":
                colour = next((c for c in PAINT_COLOURS if re.search(rf"\b{c}\b", text)), "")
                return (f"paint_{colour}" if colour else "paint"), region
            return name, region
    return None


def _names_in(text: str, names: dict[str, str]) -> list[str]:
    """Cast ids named in the text, in the order they appear (first names, any case)."""
    found = []
    for ident, name in names.items():
        match = re.search(rf"\b{re.escape(name.split()[0].lower())}\b", text.lower())
        if match:
            found.append((match.start(), ident))
    return [ident for _, ident in sorted(found)]


def _who(clause: str, cast: list[str], names: dict[str, str], before: int | None = None) -> str | None:
    """The character a clause is about: the one named (before `before`, the verb, if given), else the only one."""
    named = _names_in(clause[:before] if before is not None else clause, {i: names[i] for i in cast if i in names})
    if named:
        return named[-1] if before is not None else named[0]
    named = _names_in(clause, {i: names[i] for i in cast if i in names})
    if named:
        return named[0]
    return cast[0] if len(cast) == 1 else None


def _owner(clause: str, names: dict[str, str]) -> str | None:
    """The character whose face/body a clause is about by possessive ("Zara laughs at Tiko's face, flour-covered" =
    Tiko), any character of the story, in the shot or not."""
    for ident, name in names.items():
        first = re.escape(name.split()[0].lower())
        if re.search(rf"\b{first}['’]s\b", clause.lower()):
            return ident
    return None


def _object_words(prop: str) -> list[str]:
    from .story import _nouns

    return [noun[:5] for noun in _nouns(prop)]


def held(shot, names: dict[str, str]) -> dict[str, str]:
    """cast id → the prop that character holds in this shot, from its action ("Zara holds the cake up")."""
    out: dict[str, str] = {}
    for clause in _clauses(shot.action):
        words = re.findall(r"[a-z']+", clause)
        for index, word in enumerate(words):
            pair = " ".join(words[index:index + 2])
            if word not in HOLD_WORDS and pair not in HOLD_WORDS:
                continue
            after = {w[:5] for w in words[index + 1:index + 1 + HOLD_REACH]}
            prop = next((p for p in shot.props if p not in out.values() and set(_object_words(p)) & after), None)
            if prop is None:
                continue
            verb_at = clause.find(word)
            named = _names_in(clause[:verb_at], names)
            if named and named[-1] not in shot.cast:  # "Tiko holds the cake" in a shot of Zara alone
                continue
            ident = _who(clause, list(shot.cast), names, before=verb_at)
            if ident and ident not in out:
                out[ident] = prop
    return out


def brief_states(brief: str, names: dict[str, str]) -> dict[str, str]:
    """ident → "state:region" the brief puts on a character ("Tiko bakes…; flour gets everywhere, including all over
    his face"): the owner is the character named in the clause, else the first one named in that sentence."""
    out: dict[str, str] = {}
    for sentence in re.split(r"(?<=[.!?])\s+", brief):
        in_sentence = _names_in(sentence, names)
        for clause in _clauses(sentence):
            found = state_in(clause)
            if not found:
                continue
            # "his face" in a clause naming no one: the sentence's subject (its first name)
            ident = _owner(clause, names) or next(iter(_names_in(clause, names)), None) or next(iter(in_sentence),
                                                                                                None)
            if ident:
                out.setdefault(ident, ":".join(found))
    return out


def assign(plan: list, starts: list[int], lines: list[str], speakers: list[str], names: dict[str, str],
           brief: str = "") -> list:
    """Shot.held from each shot's action, and Shot.states carried forward from where the story first puts a state on
    a character (an action, or a line: "your nose" = the other character of a two-hander, "my"/"I'm" = the speaker)
    until an action cleans it; a state first named where it is wiped off was there from earlier. Pure: tested
    without a model. Shots with states/held chosen by hand are kept."""
    everyone = list(dict.fromkeys(ident for shot in plan for ident in shot.cast))
    begins: dict[int, dict[str, str]] = {}  # shot index → {ident: "state:region"} starting there
    cleaned: dict[int, set[str]] = {}

    def shot_of(line: int) -> int:
        return max((k for k, start in enumerate(starts) if start <= line), default=0)

    was_on: list[tuple[int, str, str]] = []  # (shot, ident, state) wiped off in a shot that never put it on

    for k, shot in enumerate(plan):
        for clause in _clauses(shot.action):
            found = state_in(clause)
            cleaning = any(word in clause for word in CLEAN_WORDS)
            if found:
                ident = _owner(clause, names) or _who(clause, list(shot.cast), names)
                if ident:
                    begins.setdefault(k, {}).setdefault(ident, ":".join(found))
                    if cleaning:
                        was_on.append((k, ident, ":".join(found)))
            if cleaning:
                ident = _owner(clause, names) or _who(clause, list(shot.cast), names)
                if ident:
                    cleaned.setdefault(k, set()).add(ident)
    for index, (line, speaker) in enumerate(zip(lines, speakers, strict=False)):
        for clause in _clauses(line):
            found = state_in(clause)
            if not found:
                continue
            named = _names_in(clause, names)
            if named:
                ident = named[0]
            elif YOU.search(clause):
                others = [i for i in everyone if i != speaker]
                ident = others[0] if len(others) == 1 else None
            elif ME.search(clause):
                ident = speaker
            else:
                ident = None
            if ident:
                begins.setdefault(shot_of(index), {}).setdefault(ident, ":".join(found))
    # "Tiko wipes flour from his face" with no earlier word of flour: it was on him before this shot ("Cake
    # Surprise" showed it only in the shot that wipes it off) → from his first shot since he was last cleaned
    for k, ident, state in was_on:
        since = max((j + 1 for j in range(k) if ident in cleaned.get(j, ())), default=0)
        if not any(ident in begins.get(j, {}) for j in range(since, k)):  # nothing on them since the last clean
            begins.setdefault(since, {}).setdefault(ident, state)
    # the brief puts flour on Tiko but no line or action of the story says it ("Cake Surprise", 2026-12-07): it is
    # on him from the start — only when the story shows no state on him at all
    for ident, state in brief_states(brief, names).items():
        if not any(ident in found for found in begins.values()):
            begins.setdefault(0, {}).setdefault(ident, state)
    current: dict[str, str] = {}
    out = []
    for k, shot in enumerate(plan):
        current.update(begins.get(k, {}))
        update = {}
        if not shot.states:
            states = {ident: value for ident, value in current.items() if ident in shot.cast}
            if states:
                update["states"] = states
        if not shot.held:
            holding = held(shot, names)
            if holding:
                update["held"] = holding
        out.append(shot.model_copy(update=update) if update else shot)
        for ident in cleaned.get(k, ()):  # seen being cleaned in this shot: clean from the next one
            current.pop(ident, None)
    return out


def _colour(state: str) -> tuple[tuple[int, int, int], str, float]:
    if state.startswith("paint_"):
        rgb, texture, coverage, _ = STATES["paint"]
        return PAINT_COLOURS.get(state[6:], rgb), texture, coverage
    rgb, texture, coverage, _ = STATES.get(state, STATES["flour"])
    return rgb, texture, coverage


def _blob(yy, xx, cx: float, cy: float, r: float, angle: float = 0.0, stretch: float = 1.0) -> np.ndarray:
    dx, dy = xx - cx, yy - cy
    u = (dx * np.cos(angle) + dy * np.sin(angle)) / (r * stretch)
    v = (-dx * np.sin(angle) + dy * np.cos(angle)) / r
    return np.clip(1.25 - np.sqrt(u * u + v * v), 0, 1)


def _noise(shape: tuple[int, int], rng, grain: float) -> np.ndarray:
    """Smooth full-resolution noise 0..1 (blurred white noise, normalised): no blocky upscaling."""
    raw = Image.fromarray((rng.random(shape) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(grain))
    out = np.asarray(raw).astype(np.float32)
    return (out - out.min()) / max(1.0, float(out.max() - out.min()))


def _rough(mark: np.ndarray, rng, amount: float = 0.45) -> np.ndarray:
    """Ragged edges and a powdery inside: the mark minus smooth noise, re-hardened."""
    grain = max(1.0, float(np.sqrt(mark.size)) * 0.012)
    return np.clip((mark - amount * _noise(mark.shape, rng, grain)) * 1.8, 0, 1)


# where marks may land, as (x, y) shares of the region: face = nose, cheeks, forehead, chin, never the eyes (y
# ~0.42); body = below the head. The spots that CONTRAST most with the substance win (spots()): white flour on Tiko's
# white muzzle vanished, on his orange cheek or black nose it reads
FACE_SPOTS = ((0.5, 0.64), (0.2, 0.7), (0.8, 0.7), (0.5, 0.14), (0.3, 0.16), (0.7, 0.16), (0.32, 0.86),
              (0.68, 0.86))  # the face box: forehead at the top, the mouth at 0.8 (face_box)
BODY_SPOTS = tuple((x, y) for y in (0.42, 0.52, 0.62, 0.72, 0.82) for x in (0.3, 0.45, 0.6, 0.72))
SPREAD = 0.22  # two marks at least this far apart (share of the region)


def spots(pixels: np.ndarray | None, region: str, rgb: tuple[int, int, int], count: int) -> list[tuple[float, float]]:
    """The `count` candidate spots where the character's own pixels differ most from the substance's colour, spread
    apart (greedy). Without pixels: the first candidates."""
    candidates = FACE_SPOTS if region == "face" else BODY_SPOTS
    if pixels is None:
        return list(candidates[:count])
    height, width = pixels.shape[:2]
    scored = []
    for x, y in candidates:
        x0, x1 = int(max(0, (x - 0.07) * width)), int(min(width, (x + 0.07) * width))
        y0, y1 = int(max(0, (y - 0.05) * height)), int(min(height, (y + 0.05) * height))
        patch = pixels[y0:y1, x0:x1]
        solid = patch[..., 3] > 200
        if solid.mean() < 0.6:  # mostly off the character
            continue
        distance = np.abs(patch[..., :3][solid] - np.array(rgb, np.float32)).sum(axis=1).mean()
        scored.append((distance, (x, y)))
    chosen: list[tuple[float, float]] = []
    for _, (x, y) in sorted(scored, reverse=True):
        if all((x - a) ** 2 + (y - b) ** 2 >= SPREAD ** 2 for a, b in chosen):
            chosen.append((x, y))
        if len(chosen) == count:
            break
    return chosen or list(candidates[:count])


def _marks(kind: str, size: tuple[int, int], region: str, rng, pixels: np.ndarray | None = None,
           rgb: tuple[int, int, int] = (255, 255, 255)) -> np.ndarray:
    """0..1 coverage of one state's marks over a region of `size` (pixels = the character there, RGBA)."""
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    unit = float(np.sqrt(width * height))
    out = np.zeros((height, width), np.float32)
    if kind == "powder":  # a few dusty patches where they show, soft-edged, and a faint dusting
        for k, (sx, sy) in enumerate(spots(pixels, region, rgb, 3 if region == "face" else 5)):
            r = unit * rng.uniform(0.09, 0.13) * (1.2 if k == 0 else 1.0)
            out = np.maximum(out, _blob(yy, xx, (sx + rng.uniform(-.04, .04)) * width,
                                        (sy + rng.uniform(-.03, .03)) * height, r, rng.uniform(-0.6, 0.6), 1.6))
        out = _rough(out, rng, 0.55) * 0.88
        out = np.maximum(out, 0.18 * np.clip(_noise((height, width), rng, 1.0) * 3 - 2, 0, 1))
    elif kind == "splat":  # splashes with a few droplets around each
        for sx, sy in spots(pixels, region, rgb, 3 if region == "face" else 5):
            cx, cy = (sx + rng.uniform(-.06, .06)) * width, (sy + rng.uniform(-.05, .05)) * height
            r = unit * rng.uniform(0.07, 0.11)
            out = np.maximum(out, _blob(yy, xx, cx, cy, r, rng.uniform(0, np.pi), rng.uniform(1, 1.6)))
            for _ in range(5):
                angle, far = rng.uniform(0, 2 * np.pi), rng.uniform(1.4, 2.4) * r
                out = np.maximum(out, _blob(yy, xx, cx + far * np.cos(angle), cy + far * np.sin(angle),
                                            r * rng.uniform(0.12, 0.25)))
        out = _rough(out, rng, 0.25)
    elif kind == "smear":  # finger-wide streaks on a cheek and the chin corner, slanted (never across the lip)
        places = ((0.22, 0.68, -0.7), (0.74, 0.86, 0.5)) if region == "face" else tuple(
            (x, y, rng.uniform(-0.8, 0.8)) for x, y in spots(pixels, region, rgb, 4))
        for sx, sy, angle in places:
            out = np.maximum(out, _blob(yy, xx, sx * width, sy * height, unit * rng.uniform(0.045, 0.06),
                                        angle, 2.6))
        out = _rough(out, rng, 0.2)
    elif kind == "cap":  # snow on the top
        for _ in range(8):
            out = np.maximum(out, _blob(yy, xx, rng.uniform(0.15, 0.85) * width, rng.uniform(0, 0.5) * height,
                                        unit * rng.uniform(0.1, 0.18), 0, 1.6))
        out = _rough(out, rng, 0.35)
    return np.clip(out, 0, 1)


def _drops(size: tuple[int, int], count: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """Water drops: (body, highlight) masks — a darker rim with a bright spot reads as a bead of water."""
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    unit = float(np.sqrt(width * height))
    body = np.zeros((height, width), np.float32)
    shine = np.zeros((height, width), np.float32)
    for _ in range(count):
        cx, cy, r = rng.uniform(0.1, 0.9) * width, rng.uniform(0.05, 0.95) * height, unit * rng.uniform(.018, .03)
        body = np.maximum(body, _blob(yy, xx, cx, cy, r, np.pi / 2, 1.35))  # a drop: taller than wide
        shine = np.maximum(shine, _blob(yy, xx, cx - 0.3 * r, cy - 0.45 * r, 0.28 * r))
    return np.clip(body, 0, 1), np.clip(shine, 0, 1)


def face_box(square: tuple[float, float, float], mouth: list[float] | None) -> tuple[float, float, float, float]:
    """The face inside a head square (x, y, side): from the mouth mark when there is one (the square also holds
    ears, hair and on Tiko his scarf), else the square's middle. → (x0, y0, x1, y1) in the piece."""
    sx, sy, side = square
    if mouth:
        mx, my, _ = mouth
        return sx + (mx - 0.32) * side, sy + (my - 0.52) * side, sx + (mx + 0.32) * side, sy + (my + 0.13) * side
    return sx + 0.14 * side, sy + 0.18 * side, sx + 0.86 * side, sy + 0.8 * side


def find_eyes(piece: Image.Image, square: tuple[float, float, float] | None, mouth: list[float] | None
              ) -> list[tuple[float, float, float]]:
    """(x, y, radius) of each eye in the piece: YuNet on the head (on grey, the cut-out's alpha flattened), else
    estimated from the mouth mark (eyes ~0.19 of the head square above and beside it). Marks never cover them."""
    if not square:
        return []
    from . import face_id

    sx, sy, side = square
    box = (int(max(0, sx)), int(max(0, sy)), int(min(piece.width, sx + side)), int(min(piece.height, sy + side)))
    if box[2] - box[0] > 32 and box[3] - box[1] > 32:
        head = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), (128, 128, 128))
        crop = piece.crop(box)
        head.paste(crop, (0, 0), crop)
        found = face_id.eyes(head)
        if len(found) == 2:
            (ax, ay), (bx, by) = found
            radius = 0.62 * float(np.hypot(ax - bx, ay - by))  # cartoon eyes are big: YuNet puts them inward
            return [(box[0] + ax, box[1] + ay, radius), (box[0] + bx, box[1] + by, radius)]
    if mouth:
        mx, my, _ = mouth
        return [(sx + (mx + dx) * side, sy + (my - 0.19) * side, 0.13 * side) for dx in (-0.19, 0.19)]
    return []


def paint(piece: Image.Image, state: str, square: tuple[float, float, float] | None, seed: str = "",
          mouth: list[float] | None = None, eyes: list[tuple[float, float, float]] | None = None) -> Image.Image:
    """The character's cut-out (RGBA) with the state drawn on it: inside its own alpha only, on the face (the lower
    two-thirds of the head square) or the whole body. Seeded by character + state: identical in every shot."""
    name, _, region = state.partition(":")
    region = region or "face"
    rgb, texture, _ = _colour(name)
    picture = np.asarray(piece.convert("RGBA")).astype(np.float32)
    height, width = picture.shape[:2]
    alpha = picture[..., 3] / 255
    rng = np.random.default_rng(crc32(f"{seed}:{state}".encode()))
    area = np.zeros((height, width), np.float32)
    if region == "face" and square:  # mouth mark (x, y, width as shares of the square; mirrored by the caller)
        sx, sy, side = square
        if name == "snow":  # on top of the head
            x0, y0, x1, y1 = sx + 0.1 * side, sy, sx + 0.9 * side, sy + 0.4 * side
        else:
            x0, y0, x1, y1 = face_box(square, mouth)
        x0, y0, x1, y1 = int(max(0, x0)), int(max(0, y0)), int(min(width, x1)), int(min(height, y1))
        if x1 > x0 and y1 > y0:
            area[y0:y1, x0:x1] = 1
    else:
        area[:] = 1
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    for ex, ey, radius in eyes if eyes is not None else find_eyes(piece, square, mouth):
        area *= 1 - np.clip(1.3 - np.sqrt(((xx - ex) / radius) ** 2 + ((yy - ey) / (0.8 * radius)) ** 2), 0, 1)
    area = np.asarray(Image.fromarray((np.clip(area, 0, 1) * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(2, width // 60)))).astype(np.float32) / 255 * alpha
    if not area.any():
        return piece
    box = np.argwhere(area > 0.05)
    (top, left), (bottom, right) = box.min(0), box.max(0) + 1
    size = (int(right - left), int(bottom - top))
    out = picture.copy()
    rgb_f = np.array(rgb, np.float32)
    local = np.zeros((height, width), np.float32)
    if texture == "wet":  # soaked: darker, a cool sheen and beads of water
        out[..., :3] = out[..., :3] * (1 - area[..., None] * 0.22) + rgb_f * (area[..., None] * 0.06)
        body, shine = np.zeros_like(local), np.zeros_like(local)
        body[top:bottom, left:right], shine[top:bottom, left:right] = _drops(size, 14 if region == "face" else 34,
                                                                             rng)
        body, shine = body * area, shine * area
        rim = np.clip(body - np.asarray(Image.fromarray((body * 255).astype(np.uint8)).filter(
            ImageFilter.MinFilter(3))).astype(np.float32) / 255, 0, 1)
        out[..., :3] = out[..., :3] * (1 - 0.18 * body[..., None]) + rgb_f * (0.22 * body[..., None])
        out[..., :3] = out[..., :3] * (1 - 0.45 * rim[..., None])
        out[..., :3] = out[..., :3] * (1 - shine[..., None]) + 255 * shine[..., None]
    else:
        seen = picture[top:bottom, left:right].copy()  # spots are chosen where marks may go: eyes are not
        seen[..., 3] = 255 * area[top:bottom, left:right]
        local[top:bottom, left:right] = _marks(texture, size, region, rng, seen, rgb)
        mark = local * area
        # a soft shadow just under each mark so it sits ON the surface, not printed flat over it
        under = np.asarray(Image.fromarray((mark * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(max(1, size[0] // 120)))).astype(np.float32) / 255
        out[..., :3] = out[..., :3] * (1 - 0.25 * np.clip(under - mark, 0, 1)[..., None])
        out[..., :3] = out[..., :3] * (1 - mark[..., None]) + rgb_f * mark[..., None]
    out[..., 3] = picture[..., 3]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")
