"""Sound effects for what happens in a story (roadmap "Sound effects for actions").

Library   data/sounds/sfx/kenney-{rpg-audio,impact-sounds,interface-sounds} — Kenney's CC0 packs (License.txt in each
          folder; downloaded 2026-12-03, registry "kenney-audio") — plus three made here with numpy (whir, puff, splash)
          and sfx.py's starter whoosh/pop. CUES maps a cue name to files (one picked per use, seeded) + level + repeats.
Cues      cues_for(): rule-based from each SHOT'S ACTION (what is shown), never from dialogue ("I'll knock later" must
          not knock): RULES = word patterns → cue; ≤ PER_SHOT per shot, ≥ MIN_GAP apart, ≤ MAX_CUES per story.
          Placed in OUTPUT time a little after the shot starts, never on a spoken line's onset (moved past it), and
          DUCK_DB quieter while someone is speaking.
Mix       mix_into(bed, cues): added into the story's room-tone bed (script_short._room_tone), which is mixed under
          the narration; the bed is kept ≤ PEAK_DBFS so the export's true-peak check holds.
"""
import re
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import settings

RATE = 48000
PEAK_DBFS = -3.0
SFX_PEAK_DB = -16.0  # each effect's peak before its own gain: under dialogue levelled to -14 LUFS
DUCK_DB = -6.0
LEAD = 0.25  # seconds after the shot starts
MIN_GAP, PER_SHOT, MAX_CUES = 1.0, 2, 10

# cue → (file patterns under data/sounds/sfx, gain dB, repeats, seconds between repeats)
CUES: dict[str, tuple[tuple[str, ...], float, int, float]] = {
    "footsteps": (("kenney-impact-sounds/footstep_wood_*", "kenney-impact-sounds/footstep_concrete_*"), -2, 4, 0.36),
    "footsteps_outside": (("kenney-impact-sounds/footstep_grass_*",), -2, 4, 0.36),
    "door_open": (("kenney-rpg-audio/doorOpen_*",), 0, 1, 0),
    "door_close": (("kenney-rpg-audio/doorClose_*",), 0, 1, 0),
    "knock": (("kenney-impact-sounds/impactWood_light_*",), 0, 3, 0.2),
    "thud": (("kenney-impact-sounds/impactSoft_heavy_*",), 0, 1, 0),
    "crash": (("kenney-impact-sounds/impactGlass_heavy_*", "kenney-impact-sounds/impactPlate_heavy_*"), 0, 1, 0),
    "clink": (("kenney-impact-sounds/impactPlate_light_*", "kenney-impact-sounds/impactGlass_light_*"), -3, 1, 0),
    "pot": (("kenney-rpg-audio/metalPot*",), -2, 1, 0),
    "chop": (("kenney-rpg-audio/chop", "kenney-rpg-audio/knifeSlice*"), -2, 2, 0.3),
    "page": (("kenney-rpg-audio/bookFlip*",), -4, 1, 0),
    "book": (("kenney-rpg-audio/bookOpen", "kenney-rpg-audio/bookClose"), -3, 1, 0),
    "cloth": (("kenney-rpg-audio/cloth*",), -5, 1, 0),
    "coins": (("kenney-rpg-audio/handleCoins*",), -3, 1, 0),
    "creak": (("kenney-rpg-audio/creak*",), -3, 1, 0),
    "click": (("kenney-interface-sounds/click_*", "kenney-interface-sounds/switch_*"), -4, 1, 0),
    "ding": (("kenney-interface-sounds/confirmation_*",), -3, 1, 0),
    "error": (("kenney-interface-sounds/error_*",), -4, 1, 0),
    "bonk": (("kenney-impact-sounds/impactPunch_medium_*",), -2, 1, 0),
    "bell": (("kenney-impact-sounds/impactBell_heavy_*",), -4, 1, 0),
    "metal": (("kenney-impact-sounds/impactMetal_medium_*",), -3, 1, 0),
    "wood": (("kenney-impact-sounds/impactWood_medium_*",), -2, 1, 0),
    "whir": (("@whir",), -4, 1, 0),
    "puff": (("@puff",), -2, 1, 0),
    "splash": (("@splash",), -2, 1, 0),
    "whoosh": (("@whoosh",), -4, 1, 0),
    "pop": (("@pop",), -4, 1, 0),
}

# (pattern on the shot's action, cue) — first matches win, at most PER_SHOT per shot
RULES: list[tuple[str, str]] = [  # things being DONE, not things in view ("squints at the whisk" is silent)
    (r"\bknock(s|ing|ed)?\b", "knock"),
    (r"\b(opens?|opening|opened|swings? open|bursts? (in|through))\b.{0,20}\bdoor|\bdoor\b.{0,20}\bopen", "door_open"),
    (r"\b(closes?|closing|closed|shuts?|slams?|slamming)\b.{0,20}\bdoor|\bdoor\b.{0,20}\b(close|shut|slam)",
     "door_close"),
    (r"\b(whisk(s|es|ing)|spinning (whisk|mixer|blender|drill|fan)|blend(s|ing)|mixer (runs|whirs|spins)|"
     r"drill(s|ing)|whirr?(s|ing)?|buzz(es|ing))\b", "whir"),
    (r"\b(flour|dust|powder|puff(s|ing)?|sneez(e|es|ing)|smoke)\b", "puff"),
    (r"\b(splash(es|ing)?|spill(s|ing|ed)?|pour(s|ing)?|puddle|dunk(s|ing)?)\b", "splash"),
    (r"\b(crash(es|ing)?|smash(es|ing)?|shatter(s|ing)?|breaks?|broke|knocks? over)\b", "crash"),
    (r"\b(drops?|dropping|falls?|falling|fell|tumbl(e|es|ing)|trips?|thud|lands?)\b", "thud"),
    (r"\b(walk(s|ing)?|steps? (in|out|forward|back|closer)|stepping|tiptoe(s|ing)?|runs?|running|hurr(y|ies|ying)|"
     r"paces?)\b", "footsteps"),
    (r"\b(clink(s|ing)?|toast(s|ing)?|(sets?|puts?|stacks?|places?) (down )?(the |a )?(plates?|dishes|cups?|mugs?|"
     r"glass(es)?))\b", "clink"),
    (r"\b(bangs?|clangs?|stirs?|stirring|rattles?) (the |a )?(pans?|pots?|kettle|saucepan)\b", "pot"),
    (r"\b(chop(s|ping)?|slic(e|es|ing)|cut(s|ting)? (up|the))\b", "chop"),
    (r"\b(flips?|turns?|leaf(s|ing)?) (through )?(the )?(pages?|book|notebook)\b", "page"),
    (r"\b(opens?|closes?|slams?|shuts?|drops?) (the |a )?(book|notebook|journal|diary)\b", "book"),
    (r"\b(counts?|drops?|jingles?|spills?|tosses?) (the |a |some )?(coins?|money|cash)\b", "coins"),
    (r"\bcreak(s|ing|y)?\b", "creak"),
    (r"\b(click(s|ing)?|press(es|ing)? (a|the) button|switch(es)? (on|off)|types?|typing)\b", "click"),
    (r"\b(gets? an idea|lights? up|ding|realis(es|ing)|realiz(es|ing)|eureka)\b", "ding"),
    (r"\b(bell rings?|rings? (the |a )?bell|doorbell)\b", "bell"),
    (r"\b(bonk(s)?|bumps?|bumping|bangs? (his|her|their)? ?head)\b", "bonk"),
    (r"\b(whoosh(es)?|zooms?|zooming|dash(es|ing)?|leaps?|leaping|jumps?|jumping|spins? around|swoop(s|ing)?)\b",
     "whoosh"),
    (r"\b(pops?|popping|bubbles? (up|over))\b", "pop"),
    (r"\b(hammer(s|ing)|bolts? (on|in)|tightens?|wrench(es|ing))\b", "metal"),
]
_RULES = [(re.compile(pattern, re.IGNORECASE), cue) for pattern, cue in RULES]
OUTSIDE = ("garden", "park", "forest", "street", "field", "beach", "yard", "outside", "outdoors", "meadow", "road")


def root() -> Path:
    return settings.data_dir / "sounds" / "sfx"


def available() -> bool:
    return root().is_dir() and any(root().glob("kenney-*/*.ogg"))


CHOOSABLE = [name for name in CUES if name not in ("error", "wood")]  # names the editor offers to add


def chosen(sounds) -> list[str]:
    """Hand-added sound names that the library knows (others dropped), no duplicates."""
    return [name for name in dict.fromkeys(sounds or []) if name in CUES]


def match(action: str, location: str = "", sounds=None) -> list[str]:
    """Cue names for a shot: hand-added `sounds` first, then the action-text rules (no duplicates, ≤ PER_SHOT).
    The story writer does NOT choose sounds: measured on two briefs with qwen3:8b it gave quiet actions sounds
    ("points at the vase" → clink, "wipes flour" → splash); the verb rules were right more often."""
    outside = any(word in (location or "").lower() for word in OUTSIDE)
    found = []
    for cue in [*chosen(sounds), *(cue for pattern, cue in _RULES if pattern.search(action or ""))]:
        cue = "footsteps_outside" if cue == "footsteps" and outside else cue
        if cue not in found:
            found.append(cue)
    return found[:PER_SHOT]


def cues_for(plan, starts: list[int], lines: list[dict], duration: float,
             off: list[list[str]] | None = None) -> list[dict]:
    """[{t, cue, shot, gain_db}] in OUTPUT seconds. lines = [{start, end}] (narration line times); plan = Shots."""
    onsets = [line["start"] for line in lines]
    spans = [(line["start"], line["end"]) for line in lines]
    cues, last = [], -1e9
    for index, shot in enumerate(plan):
        begin = 0.0 if index == 0 else lines[starts[index]]["start"]
        end = lines[starts[index + 1]]["start"] if index + 1 < len(plan) else duration
        muted = set((off or [])[index] if off and index < len(off) else [])
        action = getattr(shot, "action", "")
        names = match(action, getattr(shot, "location", ""), getattr(shot, "sounds", None))
        before = plan[index - 1] if index else None
        if before is not None and action and getattr(before, "action", "") == action:
            earlier = set(chosen(getattr(before, "sounds", None)))  # one action split over shots: plays once
            names = [name for name in chosen(getattr(shot, "sounds", None)) if name not in earlier]
        for number, cue in enumerate(names):
            if cue in muted:
                continue
            t = begin + LEAD + 0.9 * number
            for onset in onsets:  # never on a spoken line's first syllable
                if onset - 0.08 <= t <= onset + 0.2:
                    t = onset + 0.22
            if t >= end - 0.2 or t - last < MIN_GAP or len(cues) >= MAX_CUES:
                continue
            speaking = any(a <= t <= b for a, b in spans)
            cues.append({"t": round(t, 3), "cue": cue, "shot": index, "gain_db": DUCK_DB if speaking else 0.0})
            last = t
    return cues


# --------------------------------------------------------------------------- sounds


def _decode(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f",
                          "f32le", "-"], capture_output=True, check=True, timeout=60).stdout
    return np.frombuffer(raw, np.float32).copy()


def _made(name: str, seed: int) -> np.ndarray:
    """whir / puff / splash made with numpy (CC0 by construction); whoosh / pop from sfx.py's starters."""
    rng = np.random.default_rng(seed)
    if name in ("whoosh", "pop"):
        from ..pipeline import sfx

        return sfx.load_sound(name)
    if name == "whir":  # a mixer / whisk: buzzy noise, wobbling at ~14 Hz, 1.2 s
        n = round(1.2 * RATE)
        t = np.arange(n) / RATE
        tone = np.sign(np.sin(2 * np.pi * 180 * t)) * 0.3 + rng.normal(0, 0.5, n)
        wobble = 0.65 + 0.35 * np.sin(2 * np.pi * 14 * t)
        envelope = np.minimum(1, t / 0.08) * np.minimum(1, (t[-1] - t) / 0.2)
        return _lowpass(tone * wobble * envelope, 2200)
    if name == "puff":  # flour / dust: a soft noise burst, 0.45 s
        n = round(0.45 * RATE)
        t = np.arange(n) / RATE
        return _lowpass(rng.normal(0, 1, n) * np.exp(-t / 0.09) * np.minimum(1, t / 0.01), 1800)
    if name == "splash":  # bright noise burst + a low plop, 0.7 s
        n = round(0.7 * RATE)
        t = np.arange(n) / RATE
        spray = _highpass(rng.normal(0, 1, n), 1500) * np.exp(-t / 0.16)
        plop = np.sin(2 * np.pi * (220 - 140 * t) * t) * np.exp(-t / 0.05)
        return spray * 0.7 + plop
    raise KeyError(name)


def _lowpass(signal: np.ndarray, cutoff: float) -> np.ndarray:
    """One-pole low-pass."""
    from scipy.signal import lfilter

    alpha = 1 - np.exp(-2 * np.pi * cutoff / RATE)
    return lfilter([alpha], [1, alpha - 1], signal)


def _highpass(signal: np.ndarray, cutoff: float) -> np.ndarray:
    return signal - _lowpass(signal, cutoff)


@lru_cache(maxsize=64)
def _files(cue: str) -> tuple[str, ...]:
    patterns = CUES[cue][0]
    found = []
    for pattern in patterns:
        if pattern.startswith("@"):
            found.append(pattern)
        else:
            found.extend(sorted(str(p) for p in root().glob(pattern + ".ogg")))
    return tuple(found)


def sound(cue: str, seed: int) -> np.ndarray | None:
    """One take of `cue` (mono float32 at RATE, peak at SFX_PEAK_DB + the cue's gain, repeats laid out)."""
    files = _files(cue)
    if not files:
        return None
    _, gain, repeats, spacing = CUES[cue]
    rng = np.random.default_rng(seed)
    parts = []
    for _ in range(repeats):
        choice = files[int(rng.integers(len(files)))]
        audio = _made(choice[1:], int(rng.integers(1 << 30))) if choice.startswith("@") else _decode(Path(choice))
        peak = float(np.abs(audio).max()) or 1.0
        parts.append(audio / peak * 10 ** ((SFX_PEAK_DB + gain) / 20))
    if repeats == 1:
        return parts[0].astype(np.float32)
    step = round(spacing * RATE)
    out = np.zeros(step * (repeats - 1) + max(len(p) for p in parts), np.float32)
    for k, part in enumerate(parts):
        out[k * step:k * step + len(part)] += part * (0.85 + 0.15 * (k % 2))
    return out


def mix_into(bed: Path, cues: list[dict], seed: int = 0) -> Path:
    """Add the cues into the stereo 48 kHz bed WAV in place (same length), peak kept ≤ PEAK_DBFS."""
    with wave.open(str(bed), "rb") as source:
        channels, rate, frames = source.getnchannels(), source.getframerate(), source.getnframes()
        pcm = np.frombuffer(source.readframes(frames), "<i2").astype(np.float32) / 32767
    audio = pcm.reshape(-1, channels).T.copy()
    for number, cue in enumerate(cues):
        effect = sound(cue["cue"], seed + number * 7919)
        if effect is None:
            continue
        start = round(cue["t"] * rate)
        effect = effect * 10 ** (cue.get("gain_db", 0.0) / 20)
        end = min(audio.shape[1], start + len(effect))
        if end > start:
            audio[:, start:end] += effect[:end - start]
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    limit = 10 ** (PEAK_DBFS / 20)
    if peak > limit:
        audio *= limit / peak
    out = (np.clip(audio, -1, 1) * 32767).astype("<i2").T.copy()
    with wave.open(str(bed), "wb") as target:
        target.setnchannels(channels)
        target.setsampwidth(2)
        target.setframerate(rate)
        target.writeframes(out.tobytes())
    return bed


def silent_bed(path: Path, seconds: float) -> Path:
    """A silent stereo bed to carry the cues when room tone is off."""
    with wave.open(str(path), "wb") as target:
        target.setnchannels(2)
        target.setsampwidth(2)
        target.setframerate(RATE)
        target.writeframes(np.zeros((round(seconds * RATE), 2), "<i2").tobytes())
    return path
