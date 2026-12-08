"""Brief + cast → a 15-30 s dialogue story with a shot list (plan phase 1: story → shot list).

Gemma writes the dialogue (one sentence per line, each spoken by a cast member) and a shot per beat (framing,
who is in it, who speaks, action, location). Everything the model could get wrong in a way that shows on screen
is then fixed by rule, not trusted:
  - eyelines: the first speaker stands screen-left and looks screen_right, the second the reverse, so cuts
    between their singles always face each other (shots.check flags the opposite);
  - one human face per shot: the face adapter holds one identity per image (a two-shot got Asha's face twice),
    so a shot with two humans becomes an over-the-shoulder of the line's speaker;
  - line splitting: each line goes through script_short.script_lines, the same splitter narration uses, so
    line_voices / scene_starts indices match the narration exactly;
  - shot starts: sorted, unique, first at line 0; shots with no line of their own are dropped;
  - length: write() aims at a target in seconds (StoryOptions.seconds, "about 20 seconds" in the brief, else
    STORY_SECONDS) and estimate_seconds() checks each draft; one over by more than LENGTH_SLACK or under by more than
    SHORT_SLACK is written again (short: "add exactly N more lines", + "fuller lines" when they are terse).
The result plugs straight into a Script → Short request: text, line_voices, pauses, scene_starts, shots.
"""
import json
import logging
import math
import re

from pydantic import BaseModel, Field, ValidationError

from ..config import settings
from ..models import Shot
from ..pipeline.llm import LLM
from . import cast, shots
from .script_short import script_lines

log = logging.getLogger(__name__)

STORY_WORDS = (30, 120)
TURN_PAUSE = 0.5  # seconds before a line when the speaker changes (tense dialogue needs the beat)
# Kokoro takes per line, measured on 39 story lines of 2-7 words (rmse 0.14 s): every line costs ~0.7 s of its own,
# so "The Cake That Wasn't" (19 short lines, 61 words) ran 29 s when asked for about 20
LINE_SECONDS, WORD_SECONDS = 0.70, 0.157
WORDS_PER_LINE = 4  # what qwen3:8b really writes (3.3-4.4 a line on 15 drafts, 2026-12-07; 5 gave 9 lines for 20 s)
SECONDS_RANGE = (10, 45)
LENGTH_SLACK = 0.15  # a draft up to 15 % (at least 3 s) LONGER than the target is kept...
SHORT_SLACK = 1.5  # ...but at most this much shorter: qwen3:8b writes 3-4 word lines, and drafts estimated 16.5-18 s
# for 20 passed a ±3 s window and ran 14.8-17.3 s (cake drafts, 2026-12-07; the estimate itself is unbiased: mean
# error +0.04 s per line on 121 recorded story lines)
ESTABLISH = 1.5  # = coverage.ESTABLISH_SECONDS: the silent lead-in under an opening wide shot


# the face a speaker makes on a line (expressions.PRESETS names; "neutral" = the design's own face)
MOODS = ("neutral", "happy", "laugh", "surprised", "sad", "angry", "wink")
# what a LISTENER's face does in a reaction shot to a line said in that mood
REACTION = {"happy": "happy", "laugh": "laugh", "surprised": "surprised", "sad": "sad", "angry": "surprised",
            "wink": "happy"}


class _Line(BaseModel):
    speaker: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=240)
    mood: str = "neutral"


class _Shot(BaseModel):
    first_line: int = Field(ge=0)
    kind: str
    cast: list[str] = Field(default_factory=list, max_length=4)
    speaker: str | None = None
    location: str = Field("", max_length=200)
    action: str = Field("", max_length=300)
    props: list[str] = Field(default_factory=list)


class _Story(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    lines: list[_Line] = Field(min_length=2, max_length=26)
    shots: list[_Shot] = Field(min_length=1, max_length=8)


def _schema(ids: list[str]) -> dict:
    kinds = ["establishing", "wide", "two_shot", "over_shoulder", "close_up", "reaction", "insert"]
    return {"type": "object", "required": ["title", "lines", "shots"], "properties": {
        "title": {"type": "string", "minLength": 1, "maxLength": 120},
        "lines": {"type": "array", "minItems": 4, "maxItems": 24, "items": {
            "type": "object", "required": ["speaker", "text", "mood"], "properties": {
                "speaker": {"type": "string", "enum": ids}, "text": {"type": "string", "minLength": 1},
                "mood": {"type": "string", "enum": list(MOODS)}}}},
        "shots": {"type": "array", "minItems": 3, "maxItems": 6, "items": {
            "type": "object", "required": ["first_line", "kind", "cast", "action", "location"], "properties": {
                "first_line": {"type": "integer", "minimum": 0},
                "kind": {"type": "string", "enum": kinds},
                "cast": {"type": "array", "items": {"type": "string", "enum": ids}},
                "speaker": {"type": "string", "enum": ids},
                "location": {"type": "string"}, "action": {"type": "string"},
                "props": {"type": "array", "maxItems": 2, "items": {"type": "string", "maxLength": 60}}}}},
    }}


def estimate_seconds(lines: list[str], pauses: dict, lead_in: float = 0.0) -> float:
    """How long the narration of these (already split) lines runs, pauses and lead-in included."""
    speech = sum(LINE_SECONDS + WORD_SECONDS * len(line.split()) for line in lines)
    return round(speech + sum(float(value) for value in pauses.values()) + lead_in, 1)


def budget(seconds: float, cast_size: int, pause: float = TURN_PAUSE) -> tuple[int, int]:
    """(lines, words) that fill `seconds`: a two-hander opens on a silent wide and changes speaker on most lines."""
    lead = ESTABLISH if cast_size > 1 else 0.0
    per_line = LINE_SECONDS + WORD_SECONDS * WORDS_PER_LINE + (0.8 * pause if cast_size > 1 else 0.0)
    lines = max(3, round((seconds - lead) / per_line))
    return lines, lines * WORDS_PER_LINE


def target_seconds(brief: str, seconds: int | None = None) -> int:
    """The length asked for: explicit, else "about 20 seconds" / "20 s" / "20-second" in the brief, else the default."""
    if seconds:
        return max(SECONDS_RANGE[0], min(SECONDS_RANGE[1], int(seconds)))
    match = re.search(r"\b(\d{2})\s*(?:-|\s)?\s*(?:seconds?|secs?|s)\b", brief, re.IGNORECASE)
    if match and SECONDS_RANGE[0] <= int(match.group(1)) <= SECONDS_RANGE[1]:
        return int(match.group(1))
    return settings.story_seconds


def _prompt(brief: str, members, template: dict | None = None, previously: str = "", seconds: int = 20) -> str:
    people = [{"id": m.id, "name": m.name, "looks": m.description} for m in members]
    solo = len(members) == 1
    framing = ("Open with a wide shot of the character, then close-ups; add an insert of an object they mention "
               "if it helps. " if solo else
               "Open with ONE two_shot of both characters (cast = both), then singles: a "
               "close_up or over_shoulder on whoever speaks and a reaction shot of the listener for the key line. ")
    extra = "".join(f"{part}\n" for part in ((template or {}).get("guidance", ""), previously) if part)
    lines, words = budget(seconds, len(members), (template or {}).get("pause", TURN_PAUSE))
    return (
        f"Write a {seconds}-second dialogue scene for a vertical short, from the brief below, using ONLY these "
        f"characters. It must run about {seconds} seconds when spoken: {lines}-{lines + 1} lines and about "
        f"{words} spoken words in total. Each line is ONE short sentence (a line with two sentences counts as two "
        "lines), said by one character (speaker = their id), 2-14 words, most of them 4-9 words: a scene of "
        "three-word lines runs short. No narrator, no stage directions inside "
        "the lines.\n"
        "Write it like a screenwriter, with subtext:\n"
        "- Start in the middle of the moment; the first line is a hook that raises a question.\n"
        "- Each character wants something different; the scene turns once and ends on a decision or reveal.\n"
        "- People do not explain their feelings or the backstory; they deflect, answer a question with a question, "
        "or say less than they mean. Short lines hit harder than speeches.\n"
        "- Never state the brief's lesson out loud; let the last line imply it.\n"
        "- Follow the brief: every event it describes must actually happen in the dialogue, in the brief's order, and "
        "the scene must END the way the brief says (the last lines deliver that ending). Never repeat a line.\n"
        "- mood = the face the speaker makes saying the line: neutral unless the line clearly carries a feeling "
        "(happy, laugh at something funny, surprised, sad, angry, wink when teasing or in on a secret).\n"
        "Example of the style (different topic, do not reuse): "
        "A: \"You kept the receipt.\" B: \"In case it didn't fit.\" A: \"It fits.\" B: \"Then why is it in "
        "the box?\"\n"
        + extra +
        "Then plan 3-6 shots like a film editor: each shot starts at a line (first_line, 0 first, increasing) and "
        "lasts until the next shot. " + framing +
        "cast = who is "
        "visible; speaker = who talks in that shot (omit for reactions and establishing). location = one short "
        "place description reused across shots; action = what the visible character does, physically.\n"
        "props = the 0-2 objects the shot must SHOW because a line or the action is about them (the cake, the bowl "
        "of eggs), each one short noun phrase with its look (\"a lopsided birthday cake with pink frosting\"). Use "
        "the SAME words for the same object in every shot; a changed state is a new phrase (\"the cake under a tiny "
        "blanket\"). When a character holds a prop, say so in that shot's action (\"Zara holds the cake\"). "
        "Something that ends up ON a character (flour on a face, soaked by rain, paint on the fur) is not a prop: say "
        "it in the action of the shot where it happens (\"Tiko, his face covered in flour, sneezes\"). No props for "
        "talk about things that are not there.\n"
        + json.dumps({"brief": brief, "characters": people}, ensure_ascii=False)
    )


def _sides(ordered: list[str]) -> dict[str, str]:
    """First speaker on the left looking right, second on the right looking left; others to camera."""
    sides = {}
    for index, ident in enumerate(ordered):
        sides[ident] = "screen_right" if index == 0 else "screen_left" if index == 1 else "camera"
    return sides


STOP = {"with", "and", "the", "a", "an", "of", "on", "in", "under", "tiny", "small", "big", "little", "large",
        "some", "its", "his", "her", "their", "one", "two", "three"}


def _nouns(prop: str) -> list[str]:
    """Object words of a prop: the last content word of each part split at "with/of/on…"."""
    nouns = []
    for part in re.split(r"\b(?:with|of|on|in|under|full)\b", prop.lower()):
        words = [word for word in re.findall(r"[a-z]{3,}", part) if word not in STOP]
        nouns += words[-1:]
    return nouns


def fill_props(plan: list[Shot]) -> list[Shot]:
    """The writer often names an object in a shot's action but lists it only on a later shot ("Bolt stands, holding
    a bowl of eggs" with no props): a shot gets every prop of the story whose object word its action says (≤ 2),
    so the same cut-out shows up there too. Only props the story already has — nothing new is drawn."""
    known = list(dict.fromkeys(prop for shot in plan for prop in shot.props))
    filled = []
    for shot in plan:
        said = {word[:5] for word in re.findall(r"[a-z]{3,}", shot.action.lower())}
        props = list(shot.props)
        for prop in known:
            if len(props) < 2 and prop not in props and any(noun[:5] in said for noun in _nouns(prop)):
                props.append(prop)
        filled.append(shot if props == shot.props else shot.model_copy(update={"props": props}))
    return filled


def same_props(plan: list[Shot]) -> list[Shot]:
    """One object = one phrase for the whole story: props with the same object words are the same prop, named the way
    it was first named. "Cake Surprise" (2026-12-06) listed "a lopsided birthday cake with pink frosting" and, two
    shots later, "a lopsided birthday and cake with pink frosting": two cakes were drawn and both stood in one shot.
    A changed state stays its own prop ("the cake under a blanket" adds "blanket")."""
    first: dict[frozenset, str] = {}
    out = []
    for shot in plan:
        props = []
        for prop in shot.props:
            key = frozenset(noun[:5] for noun in _nouns(prop)) or frozenset([prop.lower()])
            name = first.setdefault(key, prop)
            if name not in props:
                props.append(name)
        out.append(shot if props == shot.props else shot.model_copy(update={"props": props}))
    return out


def grounded(props: list[str], text: str, people: tuple[str, ...] = ()) -> list[str]:
    """The writer's props that the story is really about: an object word of the prop (the last content word of each
    part split at "with/of/on…": "bowl" and "eggs" in "a bowl of eggs") must be said in the brief, a line or the
    shot's action — an invented vase never gets drawn. A prop naming a character ("a pancake on Tiko's head") is a
    state of that character, not an object: it would be stood on the floor, so it is left out."""
    said = {word[:5] for word in re.findall(r"[a-z]{3,}", text.lower())}
    kept, seen = [], set()
    for prop in props[:4]:
        if len(kept) == 2:
            break
        clean = re.sub(r"\s+", " ", re.sub(r"[*_`#\"]+", "", prop)).strip(" .,")[:60]
        named = {word for word in re.findall(r"[a-z]+", clean.lower())} & {name.lower() for name in people}
        if any(noun[:5] in said for noun in _nouns(clean)) and clean.lower() not in seen and not named:
            kept.append(clean)
            seen.add(clean.lower())
    return kept


SAME_PLACE = re.compile(r"(the )?(same( place| location| room| set| scene"
                        r"| as (before|above|previous|the last|shot \d+))?"
                        r"|as (before|above)|unchanged|ditto|cont(inued|\.)?|-)\.?", re.IGNORECASE)


def same_place(plan: list[Shot]) -> list[Shot]:
    """A shot whose location is empty or "same" / "same as before" is where the shot before it was: qwen3:8b wrote
    "same" for 7 of 10 shots of "The Reminder App" (2026-12-06) and a second set called "same" was drawn."""
    out, last = [], ""
    for shot in plan:
        place = shot.location.strip()
        if last and (not place or SAME_PLACE.fullmatch(place)):
            shot = shot.model_copy(update={"location": last})
        out.append(shot)
        last = shot.location.strip() or last
    return out


def build(raw: dict, ids: list[str], *, two_shots: bool | None = None, look: str | None = None,
          pause: float = TURN_PAUSE, brief: str = "") -> dict:
    """Validate and repair Gemma's story (pure: tested without a model). two_shots: keep shots with two humans
    (visuals' per-face identity pass); default = when the face adapter is installed."""
    if two_shots is None:
        from . import visuals

        two_shots = visuals.identity_setup() is None
    try:
        story = _Story.model_validate(raw)
    except ValidationError as error:
        raise RuntimeError("Gemma returned an invalid story. Try again.") from error
    allowed = set(ids)
    brief_text = brief
    lines, speakers, moods, first_index = [], [], [], []
    for line in story.lines:
        if line.speaker not in allowed:
            raise RuntimeError(f"Gemma gave a line to an unknown character ({line.speaker})")
        first_index.append(len(lines))
        clean = re.sub(r"[*_`#]+", "", line.text.replace("\n", " "))  # qwen marks emphasis (*for*): TTS reads it
        for part in script_lines(clean):
            lines.append(part.strip())
            speakers.append(line.speaker)
            moods.append(line.mood if line.mood in MOODS else "neutral")
    words = sum(len(line.split()) for line in lines)
    if words > STORY_WORDS[1] * 1.25:
        raise RuntimeError(f"The story is too long for a short ({words} words). Try again or narrow the brief.")

    order = list(dict.fromkeys(speakers))
    sides = _sides(order)
    planned = {}
    for shot in story.shots:
        if shot.first_line >= len(story.lines):
            continue
        start = first_index[shot.first_line]
        visible = [ident for ident in dict.fromkeys(shot.cast) if ident in allowed]
        speaker = shot.speaker if shot.speaker in visible else None
        kind = shot.kind if shot.kind in shots.FRAMING else "wide"
        if kind in ("close_up", "over_shoulder", "reaction") and not visible:
            visible = [speakers[start]]
        if kind == "two_shot" and len(visible) < 2:
            visible = order[:2] if len(order) >= 2 else visible
            kind = kind if len(visible) >= 2 else "wide"
        if kind in ("close_up", "over_shoulder") and speaker is None and len(visible) == 1:
            speaker = visible[0] if speakers[start] == visible[0] else None
        humans = [ident for ident in visible if cast.get(ident).kind == "human"]
        if len(humans) > 1 and kind in ("two_shot", "wide", "establishing") and two_shots:
            visible = [ident for ident in order if ident in visible] + [i for i in visible if i not in order]
            speaker = None  # screen order = speaking order (first speaker on the left); faces fixed per face
        elif len(humans) > 1:  # no per-face pass: show the line's speaker over the other's shoulder
            focus_on = speakers[start] if speakers[start] in humans else humans[0]
            others = [cast.get(ident).name for ident in humans if ident != focus_on]
            kind, visible, speaker = "over_shoulder", [focus_on], focus_on if speakers[start] == focus_on else None
            action = f"seen over the blurred shoulder of {others[0]} in the foreground, {shot.action.strip()}"
            shot = shot.model_copy(update={"action": action[:300]})
        focus = speaker or (visible[0] if len(visible) == 1 else None)
        eyeline = sides.get(focus) if focus and kind not in ("establishing", "wide", "insert") else None
        if look and len(visible) == 1:  # talk-to-camera formats (POV, explainer)
            eyeline = look
        planned.setdefault(start, Shot(kind=kind, cast=visible, speaker=speaker, look=eyeline,
                                       location=shot.location.strip(), action=shot.action.strip(), render="pan_zoom",
                                       props=grounded(shot.props, " ".join([brief_text, *lines, shot.action]),
                                                      tuple(cast.get(ident).name.split()[0] for ident in allowed))))
    if 0 not in planned:  # the first line always opens a shot: its speaker
        planned[0] = Shot(kind="close_up", cast=[speakers[0]], speaker=speakers[0],
                          look=look or sides.get(speakers[0]),
                          render="pan_zoom",
                          location=next((s.location for s in planned.values() if s.location), ""))
    starts = sorted(planned)[:6]
    plan = fill_props(same_props(same_place([planned[start] for start in starts])))
    voices = {index: cast.get(ident).voice for index, ident in enumerate(speakers) if cast.get(ident).voice}
    pauses = {index: pause for index in range(1, len(lines)) if speakers[index] != speakers[index - 1]}
    opens_wide = plan[0].kind in ("two_shot", "wide", "establishing") and plan[0].speaker is None
    return {"title": story.title.strip(), "text": "\n".join(lines), "speakers": speakers, "moods": moods,
            "line_voices": voices,
            "pauses": pauses, "scene_starts": starts, "shots": [shot.model_dump() for shot in plan],
            "words": words, "seconds": estimate_seconds(lines, pauses, ESTABLISH if opens_wide else 0.0),
            "problems": shots.check(plan)}


def assign_expressions(plan: list[Shot], starts: list[int], speakers: list[str], moods: list[str]) -> list[Shot]:
    """Each shot's faces from the mood of the line it opens on (pure; run after coverage, which re-plans shots):
    the speaker makes the line's face; in a reaction shot the listeners react to it (REACTION); a shot with nobody
    speaking that is not a reaction (establishing, insert, a silent wide) keeps the design faces. Shots that already
    carry expressions (chosen by hand) are kept."""
    out = []
    for shot, start in zip(plan, starts, strict=True):
        mood = moods[start] if start < len(moods) else "neutral"
        if shot.expressions or mood not in MOODS or mood == "neutral":
            out.append(shot)
            continue
        faces = {}
        if shot.speaker and shot.speaker == speakers[start]:
            faces[shot.speaker] = mood
        elif shot.kind == "reaction":
            faces = {ident: REACTION[mood] for ident in shot.cast if ident != speakers[start]}
        out.append(shot.model_copy(update={"expressions": faces}) if faces else shot)
    return out


BEAT_SCHEMA = {"type": "object", "required": ["beats", "ending", "in_order"], "properties": {
    "beats": {"type": "array", "minItems": 1, "maxItems": 5, "items": {
        "type": "object", "required": ["event", "happens"],
        "properties": {"event": {"type": "string"}, "happens": {"type": "boolean"}}}},
    "ending": {"type": "object", "required": ["event", "object", "in_last_lines"],
               "properties": {"event": {"type": "string"}, "object": {"type": "string", "maxLength": 60},
                              "in_last_lines": {"type": "boolean"}}},
    "in_order": {"type": "boolean"}}}
FIELD_NAMES = {"event", "object", "ending", "ending_object", "in_last_lines", "beats", "none", "n/a", "null"}


def repeats(text: str) -> list[str]:
    """Lines said twice ("Rhyme Time" looped on "you're not the one who needs to rhyme")."""
    seen, twice = set(), []
    for line in text.split("\n"):
        key = re.sub(r"[^a-z0-9 ]+", "", line.lower()).strip()
        if len(key.split()) >= 3 and key in seen and line not in twice:
            twice.append(line.strip())
        seen.add(key)
    return twice


def missing_beats(brief: str, text: str, llm: LLM) -> list[str]:
    return check_brief(brief, text, llm)[0]


def check_brief(brief: str, text: str, llm: LLM) -> tuple[list[str], dict]:
    """The brief's events the dialogue does not make happen, as judged by the writer model — its ENDING checked on its
    own (it must happen in the last two lines) and the events' order. "Cake Chaos" was asked to end with Tiko holding
    the cake and ended on "we'll clean it together"; a per-event check passed it. Any malformed answer counts as
    nothing missing (never blocks a story). Also → {"object", "event"}: the physical object the brief's ending shows
    and the ending event, so the last shot can show it (ensure_ending)."""
    lines = text.split("\n")
    numbered = "\n".join(f"{i + 1}. {line}" for i, line in enumerate(lines))
    prompt = ("Check a short dialogue against its brief. List the 2-5 concrete events the brief asks for, in order, "
              "and for each answer whether the dialogue makes it happen (a line says or clearly shows it). Then name "
              "the brief's ENDING: ending.event = how the brief says the scene ends, in the brief's words; "
              "ending.object = the one physical thing that ending shows, a short noun phrase with the look the brief "
              "gives it (\"the lopsided cake\"), or \"\" when the ending shows no object; ending.in_last_lines = "
              f"whether the ending happens in the last two lines ({max(1, len(lines) - 1)}-{len(lines)}). Then "
              "answer whether the events happen in the brief's order. Be strict: a hint, a different event or the "
              "right event in the wrong place does not count.\n"
              f"BRIEF: {brief}\nDIALOGUE:\n{numbered}")
    try:
        answer = llm.chat_json(prompt, BEAT_SCHEMA, temperature=0.1, think=settings.content_think)
        if not isinstance(answer, dict):
            return [], {}
        missing = [str(beat["event"]).strip() for beat in answer.get("beats") or []
                   if isinstance(beat, dict) and beat.get("happens") is False and str(beat.get("event", "")).strip()]
        ending = answer.get("ending")
        if isinstance(ending, dict) and ending.get("in_last_lines") is False and _field(ending.get("event")):
            missing.append(f"the ending ({_field(ending['event'])}) must happen in the LAST two lines")
        if answer.get("in_order") is False:
            missing.append("the brief's events must happen in the brief's order")
        ending = ending if isinstance(ending, dict) else {}
        thing, event = (_field(ending.get(key)) for key in ("object", "event"))
        return missing, {"object": thing, "event": event}
    except Exception:  # the check is advice; a failure must not stop the story
        return [], {}


def _field(value) -> str:
    """A model's text field, "" when it is empty or only echoes a field name: with the object an optional top-level
    "ending_object", qwen3:8b left it out and wrote "ending_object" as the ending event, every run (Cake Surprise)."""
    text = re.sub(r"\s+", " ", str(value or "")).strip(" .,\"'")
    return "" if text.lower().replace(" ", "_") in FIELD_NAMES else text


def ensure_ending(result: dict, ending: dict, brief: str, ids: list[str]) -> dict:
    """The brief's last image on screen: the object its ending is about (ending.object, said in the brief) is shown
    in the story's last shot — the story's own phrase for it when it already has one, else the brief's — and when
    the ending event has a character holding it ("Tiko holds the cake"), the last shot's action says so (looks.held
    puts it in their hands). "Cake Chaos" ended without the cake on screen. Changes `result` in place; the ending is
    kept in result["ending"] so story_job can show it again after coverage re-plans the last shots (show_ending)."""
    if isinstance(ending, dict) and (ending.get("object") or ending.get("event")):
        result["ending"] = {"object": str(ending.get("object") or ""), "event": str(ending.get("event") or "")}
    shots_ = result.get("shots") or []
    if not shots_:
        return result
    names = {ident: cast.get(ident).name for ident in ids}
    plan = [Shot.model_validate(shot) for shot in shots_]
    shown = show_ending(plan, ending, brief, names, tail=1)
    if shown[-1] is not plan[-1]:
        shots_[-1].update(props=shown[-1].props, action=shown[-1].action)
    return result


def show_ending(plan: list[Shot], ending: dict | None, brief: str, names: dict[str, str], tail: int = 2
                ) -> list[Shot]:
    """The ending's object in the last shot, and in the hands of the character the ending names in each of the last
    `tail` shots they are in. After coverage (story_job) the writer's last shot is often split or rebuilt as
    "talking to …" close-ups — "Cake Surprise" lost Tiko holding up the cake that way — so this runs again on the
    final plan. Pure: returns new Shots for the ones it changes."""
    ending = ending or {}
    thing = re.sub(r"\s+", " ", re.sub(r"[*_`#\"]+", "", str(ending.get("object") or ""))).strip(" .,")[:60]
    event = str(ending.get("event") or "")
    known = [prop for shot in plan for prop in shot.props]
    if not thing or not grounded([thing], brief):  # the checker named no object the brief says
        thing, event = _brief_ending(brief, known)
    if not thing or not plan:
        return plan
    wanted = {noun[:5] for noun in _nouns(thing)}
    same = next((prop for prop in known if {noun[:5] for noun in _nouns(prop)} & wanted), thing)
    from . import looks

    # who holds it: the character named before the hold verb ("Zara walks in, laughs, and Tiko holds up the cake")
    holding = looks.held(Shot(kind="wide", cast=list(names), action=event, props=[same]), names)
    holder = next(iter(holding), None)
    last_k = range(max(0, len(plan) - tail), len(plan))
    targets = [k for k in last_k if holder and holder in plan[k].cast] or [len(plan) - 1]
    out = list(plan)
    for k in targets:
        shot = out[k]
        props = list(shot.props)
        if same not in props:
            if len(props) < 2:
                props.append(same)
            elif k == len(plan) - 1:  # the ending's object matters more than a second prop
                props[-1] = same
        action = shot.action
        if same in props and holder in shot.cast:
            holding = looks.held(shot.model_copy(update={"props": props}), names)
            if holding.get(holder) != same and holder not in holding:
                action = f"{action.rstrip(' .;')}; {names[holder].split()[0]} holds {same}".strip("; ")[:300]
        if props != shot.props or action != shot.action:
            out[k] = shot.model_copy(update={"props": props, "action": action})
    return out


def _brief_ending(brief: str, props: list[str]) -> tuple[str, str]:
    """(object, event) from the brief's own last sentence: the story's first prop whose object word it says. The
    fallback when check_brief's model leaves ending_object empty."""
    sentences = [part.strip() for part in re.split(r"[.!?]+", brief) if part.strip()]
    if not sentences:
        return "", ""
    said = {word[:5] for word in re.findall(r"[a-z]{3,}", sentences[-1].lower())}
    thing = next((prop for prop in dict.fromkeys(props) if any(noun[:5] in said for noun in _nouns(prop))), "")
    return thing, sentences[-1] if thing else ""


def write(brief: str, ids: list[str], llm: LLM, *, template: dict | None = None, previously: str = "",
          seconds: int | None = None, translator: LLM | None = None) -> dict:
    """template: a story_templates.json format; previously: series context (series.previously); seconds: the
    target length (else the brief's "about N seconds", else STORY_SECONDS); translator: the model that puts
    Hindi-voiced characters' lines into Hindi (to_hindi; default = llm)."""
    if not brief.strip():
        raise ValueError("Enter a brief")
    if not 1 <= len(ids) <= 4 or len(set(ids)) != len(ids):
        raise ValueError("Choose one to four different characters")
    members = [cast.get(ident) for ident in ids]
    shape = {"look": (template or {}).get("look"), "pause": (template or {}).get("pause", TURN_PAUSE), "brief": brief}
    target = target_seconds(brief, seconds)
    prompt = _prompt(brief, members, template, previously, target)
    lines_wanted, _ = budget(target, len(members), shape["pause"])
    line_seconds = LINE_SECONDS + WORD_SECONDS * WORDS_PER_LINE + (0.8 * shape["pause"] if len(members) > 1 else 0)
    slack = max(3.0, LENGTH_SLACK * target)
    best, best_score, feedback = None, None, ""
    for attempt in range(3):  # a draft that misses the brief, repeats itself or misses the length is written again
        try:
            result = build(llm.chat_json(prompt + feedback, _schema(ids), temperature=0.6,
                                         think=settings.content_think), ids, **shape)
        except RuntimeError:
            if attempt == 2 and best is None:
                raise
            continue
        result["missing"], ending = check_brief(brief, result["text"], llm)
        ensure_ending(result, ending, brief, ids)
        result["repeats"] = repeats(result["text"])
        result["target_seconds"] = target
        off = abs(result["seconds"] - target)
        outside = result["seconds"] > target + slack or result["seconds"] < target - SHORT_SLACK
        score = (len(result["missing"]) + len(result["repeats"]), outside, off)
        if best_score is None or score < best_score:
            best, best_score = result, score
        if score[:2] == (0, False):
            break
        notes = []
        if result["missing"]:
            notes.append("it never made these parts of the brief happen: " + "; ".join(result["missing"]))
        if result["repeats"]:
            notes.append("it repeated lines: " + " / ".join(result["repeats"]))
        count = len(result["speakers"])
        if result["seconds"] > target + slack:
            notes.append(f"it runs about {result['seconds']:.0f} seconds with {count} lines but must run about "
                         f"{target}: use {lines_wanted} lines (every line costs about a second, so cut lines, not "
                         "just words)")
        elif result["seconds"] < target - SHORT_SLACK:  # the writer follows line counts, not word counts
            more = max(1, math.ceil((target - result["seconds"]) / line_seconds))
            terse = result["words"] < WORDS_PER_LINE * count
            notes.append(f"it runs only about {result['seconds']:.0f} seconds but must run about {target}: keep "
                         f"its lines and add exactly {more} more (so {count + more} lines in total)"
                         + (f"; its lines average only {result['words'] / count:.1f} words: make them fuller "
                            "(4-9 words; say what the character wants, not just \"You did?\")" if terse else ""))
        feedback = "\nYour last draft failed because " + "; and ".join(notes) + ". Write it again."
    if translator is not None and translator is not llm and hindi_speakers(members):
        llm.unload()  # one model on the GPU at a time
    return to_hindi(best, members, translator or llm)


def hindi_speakers(members) -> dict:
    from ..voice import kokoro

    return {m.id: m for m in members if kokoro.speaks_hindi(m.voice or "")}


HINDI_PROMPT = """Rewrite each numbered line as everyday spoken Hindi, the way a family in Delhi talks. English words
Indians use (app, phone, startup, rent) stay English but are written in Devanagari (ऐप, फ़ोन, स्टार्टअप, रेंट). Write in
DEVANAGARI script only. Keep the meaning, the tone and the joke, keep names, keep each line ONE short sentence.
Grammar: each line says who speaks and to whom. Verbs and adjectives take the gender of the person they are about,
from the descriptions below (a grandmother: "आप कभी नहीं भूलतीं", not "भूलता"). Respect as Indian families speak:
a grandchild or anyone younger says आप to an elder (a grandparent, parent, teacher, boss); an elder says तू or तुम
to a child or grandchild; friends of the same age say तुम or तू.

Also list every English word you wrote in Devanagari with its usual English spelling (english_words), e.g.
{{"hindi": "स्टार्टअप", "english": "startup"}}; names too ({{"hindi": "डाडीकेयर", "english": "DadiCare"}}).

Who speaks:
{people}

Lines (the others in the scene are given for context only; rewrite ONLY the numbered ones):
{lines}"""


def _one_sentence(text: str) -> str:
    """"अच्छा। फिर?" → "अच्छा, फिर?": sentence ends inside a line become commas, so line indices stay put; a
    leading "Name:" goes."""
    text = re.sub(r"\s+", " ", text).strip().strip("\"'“”").strip()
    # "चिंटू: …", "मुन्ना (दादी से): …": gemma4 copies the speaker labels of the prompt
    text = re.sub(r"^[^:.!?।\"“]{1,40}:\s*", "", text).strip("\"'“” ")
    if not text:
        return ""
    end = text[-1] if text[-1] in ".!?।" else "।"
    return re.sub(r"\s*[.!?।]+(?=\s*\S)", ",", text.rstrip(" .!?।")) + end


def to_hindi(result: dict, members, llm: LLM) -> dict:
    """A Hindi Kokoro voice pronounces Hindi only from Devanagari (Latin letters are read as English), so those
    characters' lines are put into Hindi AFTER the story is written. Measured 2026-12-06: asked to write Devanagari
    itself, qwen3:8b ignored it on three drafts (Dadi + Munna) or wrote gibberish ("क्या बर्बर बर्बर…"); a separate
    rewrite of finished lines is natural on gemma4 ("मैंने कभी गोली भूली नहीं।") while qwen3:8b translated word for
    word ("इंतजार करो" for "Wait") with the wrong gender. One sentence per line kept (script_lines splits on "।"); a
    line that comes back empty or without Devanagari stays English (still spoken, by the English phonemes)."""
    from ..voice import kokoro

    hindi = hindi_speakers(members)
    lines = script_lines(result["text"])
    wanted = [i for i, who in enumerate(result["speakers"]) if who in hindi and i < len(lines)
              and not kokoro.DEVANAGARI.search(lines[i])]
    if not wanted:
        return result
    names = {m.id: m.name for m in members}
    people = "\n".join(f"- {m.name}: {m.description}" for m in members)
    speakers = result["speakers"]

    def to_whom(i: int) -> str:  # the other one of two; else whoever spoke last before (or next after) this line
        others = [m.id for m in members if m.id != speakers[i]]
        if len(others) == 1:
            return names[others[0]]
        around = [*range(i - 1, -1, -1), *range(i + 1, len(speakers))]
        near = [speakers[k] for k in around if speakers[k] != speakers[i]]
        return names.get(near[0], near[0]) if near else "everyone"

    shown = "\n".join(f"{i + 1}. {names.get(who, who)} (to {to_whom(i)}): {line}" if i in wanted else
                      f"   ({names.get(who, who)} to {to_whom(i)}: {line})"
                      for i, (line, who) in enumerate(zip(lines, speakers, strict=False)))
    pair = {"type": "object", "required": ["n", "hindi"],
            "properties": {"n": {"type": "integer"}, "hindi": {"type": "string"}}}
    spelling = {"type": "object", "required": ["hindi", "english"],
                "properties": {"hindi": {"type": "string"}, "english": {"type": "string"}}}
    schema = {"type": "object", "required": ["lines", "english_words"], "properties": {
        "lines": {"type": "array", "items": pair}, "english_words": {"type": "array", "items": spelling}}}
    try:
        raw = llm.chat_json(HINDI_PROMPT.format(people=people, lines=shown), schema, temperature=0.3,
                            think=settings.content_think)
    except RuntimeError as error:
        log.warning("Hindi lines not written: %s", error)
        result["hindi_failed"] = len(wanted)
        return result
    done = 0
    for item in raw.get("lines") or []:
        index = item.get("n") - 1 if isinstance(item.get("n"), int) else -1
        text = _one_sentence(str(item.get("hindi") or ""))
        if index in wanted and kokoro.DEVANAGARI.search(text) and len(text) <= 240:
            lines[index] = text
            wanted.remove(index)
            done += 1
    said = " ".join(lines)
    spellings = {}
    for item in raw.get("english_words") or []:  # captions in Hinglish spell these the English way
        hindi, english = str(item.get("hindi") or "").strip(" .,!?।"), str(item.get("english") or "").strip(" .,!?")
        if (hindi and len(hindi) <= 40 and not re.search(r"[A-Za-z\s]", hindi) and hindi in said
                and re.fullmatch(r"[A-Za-z][A-Za-z'\-]{0,29}", english)):
            spellings[hindi] = english
    if spellings:
        result["caption_spellings"] = spellings
    lead = result["seconds"] - estimate_seconds(script_lines(result["text"]), result["pauses"])
    result.update(text="\n".join(lines), words=sum(len(line.split()) for line in lines),
                  seconds=estimate_seconds(lines, result["pauses"], max(lead, 0.0)), hindi_lines=done)
    if wanted:
        result["hindi_failed"] = len(wanted)
    return result
