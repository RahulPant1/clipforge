"""Make a cast from a theme (Character Studio → "Make a cast"): one theme ("Indian office comedy", "school kids")
→ the story model suggests COUNT distinct characters (role, name, look, voice, height) → you edit the list → each
gets character_studio.make_takes (TAKES designs to pick from, same style), one after another in one background task.
Nothing joins the cast until you pick a take. The model never chooses the style: the form does.
"""
import re

from ..pipeline.llm import LLM
from ..voice import kokoro
from . import cast, character_studio

COUNT = (2, 6)
VOICES = {"woman": "kokoro:af_heart", "man": "kokoro:am_michael", "girl": "kokoro:af_bella",
          "boy": "kokoro:am_michael", "old woman": "kokoro:bf_emma", "old man": "kokoro:bm_george",
          "creature": "kokoro:af_bella", "robot": "kokoro:bm_george"}
HINDI = {"woman": "kokoro:hf_alpha", "girl": "kokoro:hf_beta", "old woman": "kokoro:hf_beta",
         "man": "kokoro:hm_omega", "boy": "kokoro:hm_psi", "old man": "kokoro:hm_omega"}
HEIGHTS = {"girl": 0.7, "boy": 0.7, "creature": 0.6, "robot": 0.9}

PROMPT = """You design a recurring cast of {count} cartoon characters for short videos and posters.
Theme: {theme}

Rules:
- {count} DIFFERENT types: vary age, body shape, role and personality (for example a boss, an intern, a grandparent,
  a child, a pet or a robot), so each reads at a glance in a small picture.
- name: a short, original first name or nickname that fits the theme (never a real or famous person, never a
  character from an existing show, film, game or comic). Not one of: {taken}.
- role: 2-5 words, their part in the theme ("the strict boss").
- look: ONE line a character artist can draw, 15-40 words: age, build, face, hair, clothes with colours, one
  signature item. Only what can be SEEN: no personality words, no names, no background, no text on clothes.
- voice_type: woman | man | girl | boy | old woman | old man | creature | robot.
- personality: 3-8 words, how they talk and react.
"""


def _schema(count: int) -> dict:
    return {"type": "object", "properties": {"cast": {"type": "array", "minItems": count, "maxItems": count, "items": {
        "type": "object", "required": ["name", "role", "look", "voice_type", "personality"],
        "properties": {"name": {"type": "string"}, "role": {"type": "string"}, "look": {"type": "string"},
                       "voice_type": {"type": "string", "enum": list(VOICES)},
                       "personality": {"type": "string"}}}}}, "required": ["cast"]}


def suggest(theme: str, count: int, llm: LLM, hindi: bool = False) -> list[dict]:
    """COUNT characters for the theme: [{name, role, description, personality, voice, height}], checked (names
    unique and not already in the cast, a drawable description). Raises ValueError when nothing usable came back."""
    theme = re.sub(r"\s+", " ", theme).strip()[:120]
    if len(theme) < 3:
        raise ValueError("Describe the theme in a few words")
    count = min(max(int(count), COUNT[0]), COUNT[1])
    taken = {member.name.lower() for member in cast.members()} | {r["name"].lower()
                                                                   for r in character_studio.pending_takes()}
    raw = llm.chat_json(PROMPT.format(count=count, theme=theme, taken=", ".join(sorted(taken)) or "none"),
                        _schema(count), temperature=0.8)
    people, seen = [], set(taken)
    for entry in raw.get("cast") or [] if isinstance(raw, dict) else []:
        if not isinstance(entry, dict):
            continue
        name = re.sub(r"[^\w '\-]", "", str(entry.get("name") or "")).strip()[:40]
        look = re.sub(r"\s+", " ", str(entry.get("look") or "")).strip().rstrip(".")[:350]
        if not name or name.lower() in seen or len(look) < 10:
            continue  # one bad entry never fails the cast
        seen.add(name.lower())
        kind = entry.get("voice_type") if entry.get("voice_type") in VOICES else "woman"
        voice = (HINDI.get(kind) if hindi else None) or VOICES[kind]
        if not kokoro.is_preset(voice):
            voice = "kokoro:af_heart"
        people.append({"name": name, "role": str(entry.get("role") or "").strip()[:60], "description": look,
                       "personality": str(entry.get("personality") or "").strip()[:80], "voice": voice,
                       "height": HEIGHTS.get(kind, 1.0)})
    if not people:
        raise ValueError("The model suggested no usable characters: try again or reword the theme")
    return people


def make(people: list[dict], style: str, seed: int | None = None, progress=None) -> list[dict]:
    """Takes for every suggested character (one after another); a failed one is reported, the rest go on."""
    made, failed = [], []
    for k, person in enumerate(people):
        if progress:
            progress(k / len(people), f"Drawing {person['name']} ({k + 1}/{len(people)})")
        try:
            made.append(character_studio.make_takes(person["name"], person["description"], person.get("voice")
                                                    or "kokoro:af_heart", float(person.get("height") or 1.0),
                                                    seed=None if seed is None else seed + 10 * k, style=style))
        except (RuntimeError, ValueError) as error:
            failed.append(f"{person['name']}: {error}")
    if failed and not made:
        raise RuntimeError("; ".join(failed))
    return made
