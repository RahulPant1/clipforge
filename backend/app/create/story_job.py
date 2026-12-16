"""Story → short as one background job: brief + cast in, a checked vertical short out (the app's "Story" flow).

make() is the whole chain the story benchmarks proved, in one place for the app and the regression suite:
  write (story.py, STORY_MODEL) → cast stills with best-of-N (shots.best_of: face, outfit, eyeline, two-shot face
  pass) → narration (Kokoro / Chatterbox / saved voices per character) → motion (animate.py: LTX default, Wan, or
  a still move) → talking mouths / S2V speaking shots → optional score (ACE-Step) → the Script → Short
  cut (room tone, captions off faces, levelled audio) → Check shots → contact sheet.
Everything lands in data/stories/<id>/: short.mp4, story.json, check.json, timings.json, contact.jpg.
StoryJobs runs one at a time in a background thread (the caller passes `run`, which holds the GPU lock) and keeps
each job's progress in job.json, so it survives the browser closing; a server restart marks a running job failed.
"""
from __future__ import annotations  # StoryJobs.list() would shadow the builtin in annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import time
from contextvars import ContextVar
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from uuid import uuid4

from .. import cancel
from ..config import settings
from ..files import atomic_output

log = logging.getLogger(__name__)

STAGES = ("writing", "images", "narration", "motion", "music", "cut", "check")


@dataclass
class StoryOptions:
    motion: str = "ltx"  # ltx | wan | parallax | push | pan-zoom | auto
    music: bool = True
    expressive: bool = False  # Chatterbox clones of the cast's Kokoro voices
    attempts: int = 3
    seed: int | None = None
    upscale: bool = False
    template: str = "dialogue"  # a story_templates.json format
    series: str | None = None  # make this story the next episode of a series (series.py)
    coverage: bool = True  # split scenes longer than their footage into covered parts (coverage.py)
    mouths: bool = True  # animated speakers get a talking mouth from their own lines (mouth.py)
    talking: str = "auto"  # speaking shots: s2v (voice-driven video, talking.py) | mouth (LTX + painted mouth) |
    # key = S2V on the key lines only (key_shots), painted mouths elsewhere |
    # auto = s2v when talking.setup() allows it (files present, enough WSL RAM), else mouth
    seconds: int | None = None  # target length (story.target_seconds: else the brief's "about N seconds", else 20)
    draft: bool = False  # quick draft: camera moves + painted mouths (CPU, minutes); "final" edit renders the motion



def saved_options(saved: dict) -> StoryOptions:
    """StoryOptions from a story.json / job.json record, ignoring options that no longer exist (older stories
    saved "lipsync" before MuseTalk was removed)."""
    known = {f.name for f in fields(StoryOptions)}
    return StoryOptions(**{k: v for k, v in (saved or {}).items() if k in known})

# Quality presets (the story form's one choice; Advanced shows the options themselves). "best" asks for S2V talking
# shots; talking_mode() falls back to the painted mouth when this machine cannot run S2V (files, WSL RAM).
PRESETS = {
    "fast": {"motion": "parallax", "talking": "mouth", "draft": False},  # camera moves only: minutes, CPU
    "balanced": {"motion": "ltx", "talking": "mouth", "draft": True},  # draft, then AI motion + painted mouths
    "best": {"motion": "ltx", "talking": "auto", "draft": True},  # draft, then AI motion + voice-driven talking
}


def preset(quality: str) -> dict:
    """motion / talking / draft for a quality preset (KeyError for an unknown one)."""
    return dict(PRESETS[quality])


DRAFT_MOTION = "parallax"  # a draft's footage: depth parallax on each still (CPU, ~5 s a shot)


def _draft_options(options: StoryOptions) -> StoryOptions:
    """What a draft is made with: everything as asked, but camera moves and painted mouths instead of S2V/LTX."""
    return replace(options, motion=DRAFT_MOTION, talking="mouth") if options.draft else options


def _write(path: Path, data) -> None:
    with atomic_output(path) as staged:
        staged.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def make(brief: str, cast_ids: list[str], out: Path, options: StoryOptions | None = None, progress=None,
         llm_factory=None) -> dict:
    """Run the chain; progress(stage, fraction 0..1, message). Raises RuntimeError on a failed stage.
    story.json keeps everything an edit needs (images, motion clips, final assets, narration take, score)."""
    from ..clips import sfx
    from ..models import Shot
    from ..pipeline.llm import OllamaClient
    from ..voice import kokoro
    from . import cast, coverage, music, series, shots, story

    options = options or StoryOptions()
    final = options  # coverage plans the FINAL motion's shot lengths, so the draft has the final shots
    options = _draft_options(options)
    seed = options.seed if options.seed is not None else int(time.time()) % 100000
    report = progress or (lambda stage, fraction, message: None)
    factory = llm_factory or (lambda model=None: OllamaClient(model=model))
    out.mkdir(parents=True, exist_ok=True)
    timings = {}

    def timed(name, began):
        timings[f"{name}_s"] = round(time.monotonic() - began, 1)

    template = series.template(options.template)
    show = series.get(options.series) if options.series else None
    episode = series.next_number(show) if show else None
    report("writing", 0.02, f"Writing episode {episode}" if show else "Writing the dialogue and shot list")
    began = time.monotonic()
    llm = factory(settings.story_model or None)
    # Gemma puts Hindi-voiced characters' lines into Hindi (story.to_hindi); made only when one is in the cast
    hindi = settings.story_model and story.hindi_speakers([cast.get(ident) for ident in cast_ids])
    translator = factory(None) if hindi else None
    try:
        planned = story.write(brief, cast_ids, llm, template=template, translator=translator,
                              previously=series.previously(show) if show else "", seconds=options.seconds)
    finally:
        llm.unload()
        if translator is not None:
            translator.unload()
    timed("story", began)
    plan = [Shot.model_validate(shot) for shot in planned["shots"]]
    if options.expressive:
        # Chatterbox clones speak English only: Hindi voices stay Kokoro
        planned["line_voices"] = {line: voice if kokoro.speaks_hindi(voice) else voice.replace("kokoro:", "chatterbox:")
                                  for line, voice in planned["line_voices"].items()}
    planned.update(brief=brief, cast=cast_ids, options=asdict(options), seed=seed, template=options.template,
                   series=options.series, episode=episode)
    if options.draft:  # what "Make the final version" renders with
        planned["draft"] = {"motion": final.motion, "talking": final.talking}
    if coverage.opens_wide(plan):  # the opening wide plays over a short silence; the first speaker talks on screen
        planned["pauses"] = {**planned["pauses"], 0: coverage.ESTABLISH_SECONDS}
        planned["establish"] = coverage.ESTABLISH_SECONDS
    if show:
        planned["sets"] = dict(show.get("sets", {}))  # the show's sets: same workshop every episode
    _write(out / "story.json", planned)

    # the voices first: real line times decide how many shots the story needs (coverage)
    report("narration", 0.06, "Recording the voices")
    began = time.monotonic()
    meta = _narrate(planned)
    timed("narration", began)
    spans = [(line["start"], line["end"]) for line in meta["lines"]]
    if options.coverage and len(spans) == len(planned["speakers"]):
        names = {ident: cast.get(ident).name for ident in cast_ids}
        before = len(plan)
        plan, planned["scene_starts"] = coverage.cover(
            plan, planned["scene_starts"], spans, planned["speakers"], meta["duration"],
            footage_seconds(final.motion), names)
        planned["coverage"] = {"story_shots": before, "shots": len(plan)}
    if planned.get("establish"):
        plan, planned["scene_starts"] = coverage.opening(plan, planned["scene_starts"], planned["speakers"],
                                                         {ident: cast.get(ident).name for ident in cast_ids})
    plan, planned["scene_starts"] = coverage.closing(plan, planned["scene_starts"], planned["speakers"],
                                                     {ident: cast.get(ident).name for ident in cast_ids})
    if len(planned["speakers"]) == len(spans):
        plan, planned["scene_starts"] = coverage.sync_speakers(plan, planned["scene_starts"], planned["speakers"],
                                                               {ident: cast.get(ident).name for ident in cast_ids})
    # coverage rebuilt the last shots: the brief's ending (held cake) goes back in
    plan = story.show_ending(plan, planned.get("ending"), brief, {ident: cast.get(ident).name for ident in cast_ids})
    plan = story.fill_props(plan)  # a prop first named by the ending: earlier shots whose action holds it get it too
    if settings.story_expressions and planned.get("moods"):  # after coverage: it re-plans the shots
        plan = story.assign_expressions(plan, planned["scene_starts"], planned["speakers"], planned["moods"])
    if settings.story_looks:  # who holds what, flour on a face: from the story's own words (looks.py)
        from . import looks

        plan = looks.assign(plan, planned["scene_starts"], planned["text"].split("\n"), planned["speakers"],
                            {ident: cast.get(ident).name for ident in cast_ids}, brief=brief)
    if options.motion in ("ltx", "wan"):  # the cut is checked as AI motion (shots.qa_kind)
        plan = [shot.model_copy(update={"render": "ltx"}) for shot in plan]
    elif options.draft:  # camera moves on every shot: Check shots judges them as such
        plan = [shot.model_copy(update={"render": "pan_zoom"}) for shot in plan]
    planned["shots"] = [shot.model_dump() for shot in plan]
    planned["problems"] = shots.check(plan)
    planned["revisions"] = [0] * len(plan)
    planned["talking"], planned["talking_note"] = talking_mode(options)
    planned["images"], planned["motion"], planned["assets"] = [None] * len(plan), [None] * len(plan), \
        [None] * len(plan)
    _write(out / "story.json", planned)

    everything = list(range(len(plan)))
    began = time.monotonic()
    _stills(out, planned, plan, everything, options, report)
    timed("images", began)
    began = time.monotonic()
    _motion(planned, plan, everything, meta, options, report)
    _check_identity(planned, plan, everything, meta, options, report)
    _talk(planned, plan, everything, meta, options, report)
    timed("motion", began)
    timings.update(planned.pop("s2v_timing", None) or {})
    _write(out / "story.json", planned)

    planned["music"] = ""
    theme = (show or {}).get("music") or ""
    if options.music and theme and (sfx.music_dir() / theme).is_file():
        planned["music"] = theme  # the series theme, made once
    elif options.music and music.available():
        report("music", 0.8, "Composing the score")
        began = time.monotonic()
        if template and template.get("music"):
            planned["music_prompt"] = template["music"]
        else:
            llm = factory(None)
            try:
                planned["music_prompt"] = music.suggest(planned["text"], llm)
            finally:
                llm.unload()
        length = 30 if show else min(30, max(10, round(meta["duration"]) + 1))  # a theme outlasts any episode
        planned["music"] = music.generate(planned["music_prompt"], length)
        timed("music", began)
    result = _finish(out, planned, plan, meta, report, timings)
    if show:
        series.add_episode(show["id"], out.name, episode, planned["title"], planned["text"].split("\n"),
                           planned.get("sets", {}), planned["music"])
    return result


def _first_voice(planned: dict) -> str:
    voices = {int(k): v for k, v in planned["line_voices"].items()}
    return voices.get(0) or next(iter(voices.values()))


def _narrate(planned: dict, previous: str | None = None) -> dict:
    """Record (or, with `previous`, re-record only the changed lines of) the narration → its metadata."""
    from ..models import ScriptNarrationRequest
    from . import script_short

    request = ScriptNarrationRequest(text=planned["text"], voice=_first_voice(planned),
                                     line_voices=planned["line_voices"], pauses=planned["pauses"],
                                     **({"previous_id": previous} if previous else {}))
    planned["preview_id"] = script_short.preview(request)["id"]
    meta = script_short._preview_metadata(planned["preview_id"])
    planned["lines"] = [{"text": line["text"], "speaker": speaker, "start": line["start"], "end": line["end"]}
                        for line, speaker in zip(meta["lines"], planned["speakers"], strict=False)]
    return meta


def _edges(meta: dict, starts: list[int]) -> list[float]:
    edges = [meta["lines"][line]["start"] for line in starts] + [meta["duration"]]
    edges[0] = 0.0
    return edges


def _request(plan, index: int, planned: dict, options: StoryOptions):
    from . import shots

    seed = planned["seed"] + index + 1000 * planned["revisions"][index]
    return shots.visual_prompt(plan[index], seed=seed).model_copy(update={"upscale": options.upscale})


def _stills(out: Path, planned: dict, plan, indices: list[int], options: StoryOptions, report) -> None:
    """Generate the stills of `indices` (design characters composited, others best-of-N) into planned["images"]."""
    from . import composite, shots

    requests = {i: _request(plan, i, planned, options) for i in indices}
    report("images", 0.12, f"Generating {len(indices)} shot{'s' if len(indices) != 1 else ''}")
    designed = [i for i in indices if composite.is_design_shot(plan[i])]
    drawn = [i for i in indices if i not in designed]
    made = {}
    if drawn:  # people and older animated cast: generated per shot, best-of-N on face, outfit and eyeline
        results = shots.best_of([requests[i] for i in drawn], [plan[i] for i in drawn], attempts=options.attempts,
                                progress=lambda k, r: r and report("images", 0.12 + 0.25 * (k + 1) / len(indices),
                                                                   f"Shot {drawn[k] + 1}"))
        made.update(zip(drawn, results, strict=True))
    if designed:  # design characters: composited from their one design sheet, so they cannot drift
        report("images", 0.3, f"Placing the animated characters in {len(designed)} shots")
        seed = planned["seed"] + 1000 * max(planned["revisions"][i] for i in designed)
        results = composite.shot_images([plan[i] for i in designed], [requests[i].prompt for i in designed],
                                        seed=seed, sets=planned.setdefault("sets", {}),
                                        props=planned.setdefault("props", {}))
        made.update(zip(designed, results, strict=True))
    failed = [item["error"] for item in made.values() if "error" in item]
    if failed:
        raise RuntimeError(f"Image generation failed: {failed[0]}")
    prompts = planned.setdefault("prompts", [""] * len(plan))
    marks = planned.setdefault("mouth_marks", [None] * len(plan))
    for i, item in made.items():
        planned["images"][i] = item["id"]
        prompts[i] = requests[i].prompt
        marks[i] = item.get("mouths") or None  # design characters: where each mouth is in the still
        planned.setdefault("boxes", [None] * len(plan))[i] = item.get("boxes") or None  # for the identity check
        _per_shot(planned, "faces", len(plan))[i] = item.get("faces") or None  # captions keep clear of them
        _per_shot(planned, "base_images", len(plan))[i] = item["id"]  # the still before any expression
    _faces(planned, plan, list(made), report)


def _per_shot(planned: dict, key: str, count: int) -> list:
    values = planned.setdefault(key, [None] * count)
    values.extend([None] * (count - len(values)))
    return values


def _faces(planned: dict, plan, indices: list[int], report) -> None:
    """Expressions (shot.expressions) warped onto the base stills of `indices` → planned["images"]; a shot without
    any gets its base still back. The speaker keeps a closed mouth (the talking shot moves the lips). LivePortrait
    missing or failing → the design faces, never a failed story (noted in planned["expression_note"])."""
    from PIL import Image

    from . import composite, expressions, visuals

    bases = _per_shot(planned, "base_images", len(plan))
    wanted = []
    for i in indices:
        bases[i] = bases[i] or planned["images"][i]
        planned["images"][i] = bases[i]
        if plan[i].expressions and bases[i]:
            wanted.append(i)
    if not wanted:
        return
    problem = expressions.available()
    if problem:
        planned["expression_note"] = problem
        return
    report("images", 0.4, f"Expressions on {len(wanted)} shot{'s' if len(wanted) != 1 else ''}")
    work = []
    for i in wanted:
        still = Image.open(visuals.image_path(bases[i])).convert("RGB")
        faces = []
        for ident, name in plan[i].expressions.items():
            if name not in expressions.PRESETS:
                continue
            box = expressions.face_in_still(still, ((planned.get("boxes") or [None] * len(plan))[i] or {}).get(ident),
                                            ((planned.get("mouth_marks") or [None] * len(plan))[i] or {}).get(ident))
            if box:
                faces.append((box, expressions.edit_for(name, speaking=ident == plan[i].speaker)))
        work.append((i, still, faces))
    try:
        edited = expressions.warp([(still, faces) for _, still, faces in work])
    except RuntimeError as error:
        log.warning("Expressions skipped: %s", error)
        planned["expression_note"] = str(error)[:300]
        return
    planned.pop("expression_note", None)
    for (i, _, faces), picture in zip(work, edited, strict=True):
        if faces:
            planned["images"][i] = composite._save_png(picture)


def _link_stills(out: Path, planned: dict) -> None:
    """shot-N.png = hard links to the current stills (renumbered after a shot is added or deleted)."""
    from . import visuals

    for old in out.glob("shot-*.png"):
        old.unlink()
    for index, ident in enumerate(planned["images"]):
        if ident and visuals.image_path(ident).is_file():
            os.link(visuals.image_path(ident), out / f"shot-{index + 1}.png")


RESUME = "resume.json"  # AI shots an edit already finished, kept until the edit lands (an S2V shot takes minutes)
_resume: ContextVar[Path | None] = ContextVar("story_resume", default=None)


def _shot_key(*parts) -> str:
    """What makes a shot's clip: the same key = the same still, prompt, voice span and revision → reusable."""
    return hashlib.sha1(json.dumps(parts, default=str).encode()).hexdigest()[:20]


def _resumed(keys: dict[int, str]) -> dict[int, dict]:
    """Shots an interrupted or failed run of this same edit already rendered, whose clip is still on disk."""
    from . import broll

    path = _resume.get()
    done = _read(path, {}) if path else {}
    return {i: done[key] for i, key in keys.items() if key in done and done[key].get("name")
            and (broll.library_root() / done[key]["name"]).is_file()}


def _journal(key: str, entry: dict) -> None:
    """Remember one finished shot at once, so a later failure (or a restart) does not render it again."""
    path = _resume.get()
    if path is None:
        return
    done = _read(path, {})
    done[key] = entry
    _write(path, done)


def resumable(out: Path) -> int:
    """How many rendered shots a retry of the last edit would keep."""
    return len(_read(out / RESUME, {}))


def _motion(planned: dict, plan, indices: list[int], meta: dict, options: StoryOptions, report,
            *, force_ai: bool = False) -> None:
    """Footage for `indices` → planned["motion"][i] = {"asset", "name"} (the clip before any mouth/lip-sync)."""
    from . import animate, shots, visuals

    edges = _edges(meta, planned["scene_starts"])
    lengths = [round(b - a, 2) for a, b in zip(edges, edges[1:], strict=False)]
    voiced = [i for i in indices if shot_talking(planned, plan, i) == "s2v"]
    if voiced:  # speaking shots: the voice drives the whole frame (lips, head, gestures)
        indices = [i for i in indices if i not in voiced] + _speak(planned, plan, voiced, meta, edges, report)
    if options.motion in animate.ENGINES:
        steady = [] if force_ai else [i for i in indices if camera_only(plan[i], shot_talking(planned, plan, i))]
        for i in indices:  # Check shots judges a camera move as a reaction, AI motion by its own bands
            _set_render(planned, plan, i, "pan_zoom" if i in steady else "ltx")
        if steady:
            report("motion", 0.44, f"Camera moves on {len(steady)} still-faced shot{'s' if len(steady) != 1 else ''}")
            for i in steady:
                planned["motion"][i] = {"asset": visuals.save(planned["images"][i], "parallax")["id"], "name": None,
                                        "engine": "camera"}
            indices = [i for i in indices if i not in steady]
    if not indices:
        return
    if options.motion in animate.ENGINES:
        prompts = {i: _with_faces(planned["prompts"][i], plan[i]) for i in indices}
        keys = {i: _shot_key("motion", options.motion, planned["images"][i], planned["revisions"][i], prompts[i],
                             lengths[i], options.attempts) for i in indices}
        done = _resumed(keys)
        for i, entry in done.items():  # rendered before an interruption: kept
            planned["motion"][i] = entry
        indices = [i for i in indices if i not in done]
        if not indices:
            return
        report("motion", 0.45, f"Animating {len(indices)} shots ({options.motion.upper()})")

        def finished(k, item):
            if "error" not in item:
                _journal(keys[indices[k]], _motion_entry(item))
            report("motion", 0.45 + 0.3 * (k + 1) / len(indices), f"Shot {indices[k] + 1} moving")

        moved = animate.animate_many(
            [(planned["images"][i], prompts[i], lengths[i]) for i in indices],
            engine=options.motion,
            seed=planned["seed"] + 1000 * max(planned["revisions"][i] for i in indices), attempts=options.attempts,
            portraits=[shots.portraits(plan[i]) for i in indices],
            variant=max(planned["revisions"][i] for i in indices), progress=finished,
            step=lambda k, f, text: report("motion", 0.45 + 0.3 * (k + f) / len(indices),
                                           f"Shot {indices[k] + 1} moving · {text}"))
        failed = [item["error"] for item in moved if "error" in item]
        if failed:
            raise RuntimeError(f"{options.motion} motion failed: {failed[0]}")
        for i, item in zip(indices, moved, strict=True):
            planned["motion"][i] = _motion_entry(item)
    else:
        report("motion", 0.45, "Adding camera moves")
        for i in indices:
            move = options.motion if options.motion != "auto" else (
                "pan-zoom" if plan[i].kind in ("wide", "establishing") else "push")
            saved = visuals.save(planned["images"][i], move)  # the file is kept: a draft's mouths are painted on it
            planned["motion"][i] = {"asset": saved["id"], "name": saved["name"], "engine": "camera"}


def key_shots(planned: dict, plan, limit: int | None = None) -> list[int]:
    """The speaking shots worth a voice-driven render when only a few can have one (talking "key"), in order of
    worth: the shot with the LAST line (the punchline / decision), the FIRST speaking shot (the hook), then shots
    whose lines carry a mood (story.MOODS other than neutral), then the longest-speaking. ≤ limit
    (STORY_S2V_KEY_SHOTS)."""
    limit = settings.story_s2v_key_shots if limit is None else limit
    starts, speakers = planned["scene_starts"], planned.get("speakers") or []
    moods = planned.get("moods") or []
    total = len(speakers)

    def lines_of(i: int) -> range:
        return range(starts[i], starts[i + 1] if i + 1 < len(starts) else total)

    speaking = [i for i, shot in enumerate(plan) if shot.speaker and i < len(starts)]
    said = {i: [k for k in lines_of(i) if k < total and speakers[k] == plan[i].speaker] for i in speaking}
    speaking = [i for i in speaking if said[i]]
    if not speaking or limit <= 0:
        return []
    last = next((i for i in reversed(speaking) if total - 1 in said[i]), speaking[-1])
    moody = [i for i in speaking if any(k < len(moods) and moods[k] not in ("", "neutral") for k in said[i])]
    rest = sorted(speaking, key=lambda i: -len(said[i]))
    return list(dict.fromkeys([last, speaking[0], *moody, *rest]))[:limit]


def shot_talking(planned: dict, plan, i: int) -> str | None:
    """How shot i speaks: "s2v" (voice-driven), "mouth" (AI motion + painted mouth), None = nobody speaks."""
    if not plan[i].speaker:
        return None
    if planned.get("talking") != "s2v":
        return "mouth"
    if (planned.get("options") or {}).get("talking") == "key":
        return "s2v" if i in key_shots(planned, plan) else "mouth"
    return "s2v"


def _motion_entry(item: dict) -> dict:
    return {k: item.get(k) for k in ("asset", "name", "seconds", "frames", "cast", "passed", "tries")}


def camera_only(shot, talking: str | None = None) -> bool:
    """A camera move (depth parallax) instead of AI motion, so no mouth moves that should not:
      - a silent reaction shot: LTX moves listeners' mouths on someone else's words ("The Cake Race": Miso and Bolt
        both "talked" through the other's lines), and its refine redraws faces (Tiko's warped laugh softened to a
        grin, Cake Chaos copy, shot 8) — the still's face is kept exactly;
      - with painted mouths (talking "mouth"), a speaker who has no mouth to paint (a design character without a
        mouth mark: Bolt's screen face): LTX drew him a toothy mouth that moved off the words."""
    if not settings.story_reaction_camera:
        return False
    if shot.kind == "reaction" and not shot.speaker:
        return True
    return talking == "mouth" and bool(shot.speaker) and _mouthless(shot.speaker)


def _mouthless(ident: str) -> bool:
    from . import cast

    try:
        member = cast.get(ident)
    except KeyError:
        return False
    return bool(member.design) and not member.mouth


def _set_render(planned: dict, plan, i: int, render: str) -> None:
    if plan[i].render != render:
        plan[i] = plan[i].model_copy(update={"render": render})
        if i < len(planned.get("shots") or []):
            planned["shots"][i]["render"] = render


def _with_faces(prompt: str, shot) -> str:
    """The shot's expressions in words, after its prompt (motion only: the stills keep their own prompts)."""
    from . import cast, expressions

    if not shot.expressions:
        return prompt
    names = {}
    for ident in shot.expressions:
        try:
            names[ident] = cast.get(ident).name
        except KeyError:
            names[ident] = ident
    words = expressions.motion_words(shot.expressions, names)
    return f"{prompt.rstrip('. ')}, {words}" if words else prompt


def _speak(planned: dict, plan, indices: list[int], meta: dict, edges: list[float], report) -> list[int]:
    """S2V for speaking shots → planned["motion"][i] with engine "s2v"; returns the shots that failed (they get
    ordinary motion + the painted mouth instead, so one bad shot never stops a story)."""
    import tempfile

    from . import cast, script_short, talking

    narration = script_short.preview_file(planned["preview_id"])
    prompts, keys, gates = {}, {}, {}
    for i in indices:
        gates[i] = speaker_gates(meta["lines"], planned["speakers"], planned["scene_starts"], i, plan[i].speaker,
                                 edges)
        animated = cast.get(plan[i].speaker).kind == "animated"  # hold the cartoon look (no freckles, pores)
        prompt = _with_faces(planned["prompts"][i], plan[i])
        prompts[i] = f"{prompt.rstrip('. ')}. {talking.CARTOON}" if animated else prompt
        keys[i] = _shot_key("s2v", planned["images"][i], planned["revisions"][i], prompts[i], planned["preview_id"],
                            edges[i], edges[i + 1], gates[i], settings.s2v_steps)
    done = _resumed(keys)
    for i, entry in done.items():  # rendered before an interruption: kept
        planned["motion"][i] = entry
    indices = [i for i in indices if i not in done]
    if not indices:
        return []
    report("motion", 0.45, f"Voice-driven talking shots: {len(indices)} (Wan S2V, a few minutes each)"
           + (f"; {len(done)} kept from before" if done else ""))

    def finished(k, item):
        if "error" not in item:
            _journal(keys[indices[k]], _s2v_entry(item))
        report("motion", 0.45 + 0.3 * (k + 1) / len(indices), f"Shot {indices[k] + 1} talking")

    with tempfile.TemporaryDirectory(prefix="clipforge-s2v-") as folder:
        items = []
        for i in indices:
            wav = talking.voice_for(narration, edges[i], edges[i + 1], gates[i], Path(folder) / f"voice-{i}.wav")
            items.append((planned["images"][i], prompts[i], wav, edges[i + 1] - edges[i]))
        began = time.monotonic()
        made = talking.speak_many(items, seed=planned["seed"] + 1000 * max(planned["revisions"][i] for i in indices),
                                  variant=max(planned["revisions"][i] for i in indices), progress=finished,
                                  step=lambda k, f, text: report("motion", 0.45 + 0.3 * (k + f) / len(indices),
                                                                 f"Shot {indices[k] + 1} talking · {text}"))
    planned["s2v_timing"] = {"s2v_s": round(time.monotonic() - began, 1),  # history for estimate()
                             "s2v_footage_s": round(sum(item[3] for item in items), 2),
                             "s2v_steps": settings.s2v_steps, "s2v_reserve": settings.s2v_reserve_vram,
                             "ram_gb": _ram_gb()}
    failed = []
    for i, item in zip(indices, made, strict=True):
        if "error" in item:
            log.warning("S2V failed on shot %s (%s): ordinary motion instead", i + 1, item["error"])
            failed.append(i)
        else:
            planned["motion"][i] = _s2v_entry(item)
    return failed


def _s2v_entry(item: dict) -> dict:
    return {"asset": item["asset"], "name": item["name"], "seconds": item["seconds"], "frames": item["frames"],
            "engine": "s2v"}


def _ram_gb() -> float | None:
    try:
        with open("/proc/meminfo", encoding="utf-8") as info:
            return round(int(info.readline().split()[1]) / 1024 ** 2, 1)
    except (OSError, ValueError, IndexError):
        return None


# How long a story takes, from what stories took on this laptop (12 GB WSL, RTX 4060). Defaults = the runs measured
# before timings.json recorded S2V on its own: "Cake Chaos" 6817 s of motion for 16.5 s of talking footage, the
# Bolt/Miso re-run 5382 s for 10.2 s, Zara's test line 1073 s for 2.97 s — 361-520 s per second at 8 steps
S2V_RATE_8 = 413.0  # seconds of S2V work per second of talking footage at 8 steps (median; retakes included)
# those runs left 1.5 GB of VRAM free; S2V_RESERVE_VRAM 0.5 made a take 0.53x as long (data/story-tests/s2v-memory:
# 450-538 s vs 877-909 s, same frames). Timings without "s2v_reserve" are from before and are scaled by this
RESERVE_SPEEDUP = 0.53
REST_SECONDS = 330.0  # writing + voices + pictures + music + cut + check (measured 253-379 s)
LTX_SHOT, CAMERA_SHOT = 30.0, 5.0  # seconds of motion per shot: LTX (~300 s for 8-12 shots), parallax / push


def history(root: Path) -> dict:
    """Medians from finished stories' timings.json (each S2V rate scaled to the current S2V_STEPS)."""
    rates, rest = [], []
    for path in root.glob("*/timings.json"):
        timing = _read(path, {})
        rest.append(sum(value for key, value in timing.items()
                        if key in ("story_s", "narration_s", "images_s", "music_s", "cut_s", "check_s")))
        if timing.get("s2v_footage_s"):
            rate = timing["s2v_s"] / timing["s2v_footage_s"]
            if (timing.get("s2v_reserve") or 1.5) >= 1.5 > settings.s2v_reserve_vram:
                rate *= RESERVE_SPEEDUP
            rates.append(rate * settings.s2v_steps / (timing.get("s2v_steps") or 8))

    def median(values):
        values = sorted(value for value in values if value > 0)
        return values[len(values) // 2] if values else None
    return {"s2v_rate": median(rates), "rest": median(rest), "stories": len(rest), "s2v_stories": len(rates)}


FINISH_SECONDS = 60.0  # the final version re-cuts and re-checks after its motion (cut ~20 s, check ~30 s)
# quick lips (lips.py): ~0.3 s per frame = ~7.5 s per second of speaking footage + the worker's start; Cake Surprise
# 8 shots in 142 s (2026-12-07). The painted mouth (no LivePortrait) is ~1 s a shot: counted as nothing
LIPS_PER_SECOND, LIPS_START = 7.5, 20.0


def _range(total: float) -> list[int]:
    return [max(1, round(total * 0.8 / 60)), max(2, round(total * 1.3 / 60))]


def estimate(seconds: int, cast_size: int, talking: str = "auto", motion: str = "ltx", music: bool = True,
             expressive: bool = False, root: Path | None = None, draft: bool = False) -> dict:
    """Minutes a story of `seconds` with `cast_size` characters will take here: (low, high) + what drives it.
    draft: minutes = the quick draft (camera moves, quick lips); final_minutes = its "Make the final version"
    afterwards (the motion only: writing, voices, pictures and music are already done)."""
    from . import animate, story

    if talking in ("auto", "key"):
        from . import talking as talking_mod

        if talking == "key" and talking_mod.setup() is not None:
            talking = "mouth"
    if talking == "auto":
        from . import talking as talking_mod

        talking = "s2v" if motion in animate.ENGINES and talking_mod.setup() is None else "mouth"
    if motion not in animate.ENGINES:
        talking = "mouth"
    learned = history(root or StoryJobs.root())
    lead = story.ESTABLISH if cast_size > 1 else 0.0
    shots = max(4, min(14, round(seconds / 2.4) + 1 + max(0, cast_size - 2)))  # coverage: ~1 shot per 2.4 s
    speaking = max(1, round(shots * (0.7 if cast_size > 1 else 0.9)))
    key = talking == "key"
    if key:
        talking = "s2v" if motion in animate.ENGINES else "mouth"
    voiced = min(speaking, settings.story_s2v_key_shots) if key else speaking
    rest = (learned["rest"] or REST_SECONDS) + (60 if expressive else 0) - (0 if music else 80)
    footage = max(1.0, seconds - lead) * 0.8  # silent reactions and the lead-in are not voice-driven
    from . import lips

    def quick_lips(share: float) -> float:  # LivePortrait lips on that share of the speaking footage
        return LIPS_START + LIPS_PER_SECOND * footage * share if share > 0 and lips.available() is None else 0.0

    if talking == "s2v":
        speedup = RESERVE_SPEEDUP if settings.s2v_reserve_vram < 1.5 else 1.0
        rate = learned["s2v_rate"] or S2V_RATE_8 * speedup * settings.s2v_steps / 8
        moving = rate * footage * voiced / speaking + LTX_SHOT * (shots - voiced) + quick_lips(1 - voiced / speaking)
    elif motion in animate.ENGINES:
        moving = LTX_SHOT * shots + quick_lips(1.0)
    else:
        moving = CAMERA_SHOT * shots + quick_lips(1.0)
    total = rest + moving
    if draft:
        return {"minutes": _range(rest + CAMERA_SHOT * shots + quick_lips(1.0)),
                "final_minutes": _range(moving + FINISH_SECONDS),
                "draft": True, "talking": talking, "shots": shots, "seconds": seconds,
                "talking_shots": voiced if talking == "s2v" else 0,
                "basis": learned["s2v_stories"] if talking == "s2v" and learned["s2v_rate"] else 0,
                "ram_gb": _ram_gb()}
    return {"minutes": _range(total), "talking": talking,
            "shots": shots, "talking_shots": voiced if talking == "s2v" else 0, "seconds": seconds,
            "per_talking_shot": round(rate * footage / speaking / 60) if talking == "s2v" else None,
            "basis": learned["s2v_stories"] if talking == "s2v" and learned["s2v_rate"] else 0,
            "ram_gb": _ram_gb()}


IDENTITY_MIN = 0.75  # below: likely a different character (calibrated: another animated girl vs Zara = 0.738)
IDENTITY_CHECK = 0.85  # below: flagged for a look (head turns alone scored 0.78-0.82, so not re-rendered)


def _identity_scores(planned: dict, i: int) -> dict[str, float]:
    from PIL import Image

    from . import broll, identity, visuals

    clip, boxes = planned["motion"][i] or {}, (planned.get("boxes") or [None] * (i + 1))[i]
    if not clip.get("name") or not boxes or clip.get("engine") == "camera":  # a camera move keeps the still
        return {}
    try:
        with Image.open(visuals.image_path(planned["images"][i])) as still:
            return identity.drift(broll.library_root() / clip["name"], still, boxes)
    except Exception as error:  # the check is a guard; it never fails a story
        log.warning("Identity check on shot %s failed: %s", i + 1, error)
        return {}


def _check_identity(planned: dict, plan, indices: list[int], meta: dict, options: StoryOptions, report) -> None:
    """Design characters only: each shot's clip vs its still (identity.drift). A shot under IDENTITY_MIN is rendered
    once more with a new seed and the better take kept; IDENTITY_CHECK flags the rest for a look. DINOv2's global
    score punishes pose (head turns) and misses fine style drift (freckles), so it is a guard against a changed
    character, not a judge of small drift (calibration in app/create/CLAUDE.md)."""
    scores = planned.setdefault("identity", [None] * len(plan))
    for i in indices:
        scores[i] = _identity_scores(planned, i) or None
    failing = [i for i in indices if scores[i] and min(scores[i].values()) < IDENTITY_MIN]
    if not failing:
        return
    report("motion", 0.78, f"Re-rendering {len(failing)} shot(s) whose character drifted")
    before = {i: (planned["motion"][i], scores[i]) for i in failing}
    for i in failing:
        planned["revisions"][i] += 1
    _motion(planned, plan, failing, meta, options, report)
    for i in failing:
        again = _identity_scores(planned, i) or {}
        if again and min(again.values()) >= min(before[i][1].values()):
            scores[i] = again
        else:  # the first take was closer: keep it
            planned["motion"][i], scores[i] = before[i]


def identity_flags(planned: dict) -> list[dict]:
    """Shots worth a look: a character scored under IDENTITY_CHECK against its still."""
    return [{"shot": i + 1, "scores": score} for i, score in enumerate(planned.get("identity") or [])
            if score and min(score.values()) < IDENTITY_CHECK]


def talking_mode(options: StoryOptions) -> tuple[str, str | None]:
    """("s2v" | "mouth", why S2V is not used). auto = S2V when it can run on this machine with AI motion."""
    from . import animate, talking

    if options.talking == "mouth" or options.motion not in animate.ENGINES:
        return "mouth", None if options.talking == "mouth" else "S2V talking shots need AI motion (LTX or Wan)"
    problem = talking.setup()
    if problem and options.talking in ("s2v", "key"):
        raise ValueError(problem)
    return ("mouth", problem) if problem else ("s2v", None)


def _talk(planned: dict, plan, indices: list[int], meta: dict, options: StoryOptions, report) -> None:
    """Final asset per shot: the motion clip, with the speaker's lips moved by their own lines — lips.py
    (LivePortrait on the clip's own frames: design characters by their mouth mark, human cast by face detection),
    else the painted mouth (mouth.py, animated speakers only) when LivePortrait is not installed or fails — or
    lip-sync (opt-in). Re-run after any timing change: a shot whose clip and voice slice are unchanged keeps its lips
    (lips.key), so a line edit only re-makes the shots it touched."""
    from PIL import Image

    from . import broll, cast, lips, script_short, visuals

    edges = _edges(meta, planned["scene_starts"])
    narration = script_short.preview_file(planned["preview_id"])
    talk = planned.setdefault("talk", [None] * len(plan))
    marks = planned.get("mouth_marks") or [None] * len(plan)
    faces = planned.get("faces") or [None] * len(plan)
    use_lips = options.mouths and lips.available() is None
    pending: list[tuple[int, lips.Job]] = []
    for i in indices:
        shot, clip = plan[i], planned["motion"][i]
        previous = talk[i] or {}
        planned["assets"][i], talk[i] = clip["asset"], None
        talker = cast.get(shot.speaker) if shot.speaker else None
        if clip.get("engine") == "s2v":  # lips already come from the voice: nothing painted on top
            talk[i] = {"kind": "s2v", "applied": True}
            continue
        if talker is None or not clip.get("name"):
            continue
        tag = f"{planned['images'][i][:12]}-{i}-{planned['revisions'][i]}"
        mark = (marks[i] or {}).get(shot.speaker)
        if use_lips and (mark or talker.kind != "animated"):
            gates = speaker_gates(meta["lines"], planned["speakers"], planned["scene_starts"], i, shot.speaker,
                                  edges)
            still = None
            if mark:
                with Image.open(visuals.image_path(planned["images"][i])) as picture:
                    still = picture.convert("RGB")
            job = lips.Job(clip=broll.library_root() / clip["name"], narration=narration, start=edges[i],
                           end=edges[i + 1], gates=gates, name=tag, anchor=tuple(mark) if mark else None,
                           still=still, face=(faces[i] or {}).get(shot.speaker))
            if (previous.get("kind") == "lips" and previous.get("applied") and previous.get("key") == lips.key(job)
                    and (broll.library_root() / previous.get("name", "")).is_file()):
                planned["assets"][i], talk[i] = previous["asset"], previous  # same clip, same words: kept
                continue
            pending.append((i, job))
        elif talker.kind == "animated" and options.mouths:
            _paint(planned, plan, i, meta, edges, narration, tag, report)
    if not pending:
        return
    count = len(pending)
    report("motion", 0.76, f"Talking lips on {count} shot{'s' if count != 1 else ''}")

    def progress(done: int, total: int) -> None:
        report("motion", 0.76 + 0.1 * done / max(1, total), f"Talking lips · frame {done} of {total}")

    try:
        made = lips.talk_many([job for _, job in pending], progress)
        failed = False
    except Exception as error:  # lips never fail a story: the painted mouth takes over
        log.warning("Talking lips failed: %s", error)
        made, failed = [None] * count, True
    for (i, job), result in zip(pending, made, strict=True):
        if result:
            planned["assets"][i] = result["asset"]
            talk[i] = {"kind": "lips", "applied": True, **{k: result[k] for k in ("speaking", "tracker", "key",
                                                                                   "asset", "name")}}
        elif failed and cast.get(plan[i].speaker).kind == "animated":
            _paint(planned, plan, i, meta, edges, narration, job.name, report)
        else:
            talk[i] = {"kind": "lips", "applied": False}


def _paint(planned: dict, plan, i: int, meta: dict, edges: list[float], narration: Path, tag: str, report) -> None:
    """The painted mouth (mouth.py, CPU) on shot i: the fallback without LivePortrait."""
    from PIL import Image

    from . import broll, mouth, visuals

    shot, clip, talk = plan[i], planned["motion"][i], planned["talk"]
    report("motion", 0.76, f"Talking mouth on shot {i + 1}")
    gates = speaker_gates(meta["lines"], planned["speakers"], planned["scene_starts"], i, shot.speaker, edges)
    mark = ((planned.get("mouth_marks") or [None] * len(plan))[i] or {}).get(shot.speaker)
    try:
        still = None
        if mark:
            with Image.open(visuals.image_path(planned["images"][i])) as picture:
                still = picture.size
        talking = mouth.flap_scene(broll.library_root() / clip["name"], narration, edges[i], edges[i + 1],
                                   gates, tag, anchor=tuple(mark) if mark else None, still=still)
    except Exception as error:  # a mouth never fails a story (cv2.error is none of the usual types)
        log.warning("Talking mouth on shot %s failed: %s", i + 1, error)
        talking = None
    talk[i] = {"kind": "mouth", "applied": bool(talking), **({"speaking": talking["speaking"],
                                                               "tracker": talking["tracker"]}
                                                              if talking else {})}
    if talking:
        planned["assets"][i] = talking["asset"]


def _finish(out: Path, planned: dict, plan, meta: dict, report, timings: dict | None = None,
            *, take_preview: bool = False, link_stills: bool = True) -> dict:
    """Cut, check and contact sheet from planned["assets"]; writes story.json/check.json/timings.json."""
    from ..models import ScriptShortRequest
    from . import script_short

    timings = timings if timings is not None else _read(out / "timings.json", {})
    music_track = planned.get("music") or ""
    report("cut", 0.88, "Cutting the short")
    planned["sound_cues"] = sound_cues(planned, plan, meta)
    request = ScriptShortRequest(
        text=planned["text"], voice=_first_voice(planned), line_voices=planned["line_voices"],
        pauses=planned["pauses"], assets=planned["assets"], scene_starts=planned["scene_starts"], shots=plan,
        caption_style="karaoke", title=planned["title"], preview_id=planned["preview_id"], music=music_track,
        music_gain_db=-4 if music_track else 0, sound_cues=planned["sound_cues"],
        known_faces=known_faces(planned, len(plan)), caption_script=caption_script(planned),
        caption_spellings=planned.get("caption_spellings") or {})
    began = time.monotonic()
    video, starts, token = script_short.preview_cut(request)
    timings["cut_s"] = round(time.monotonic() - began, 1)
    with atomic_output(out / "short.mp4") as staged:
        staged.write_bytes(video)
    report("check", 0.95, "Checking every shot")
    began = time.monotonic()
    checked = script_short.check_cut(request.model_copy(update={"cut_token": token}))
    timings["check_s"] = round(time.monotonic() - began, 1)
    _write(out / "check.json", checked)
    if not take_preview:
        if link_stills:
            _link_stills(out, planned)
        contact_sheet(out, starts, plan)
    timings["duration_s"] = round(starts[-1], 2)
    planned["version"] = planned.get("version", 0) + 1
    _write(out / "timings.json", timings)
    _write(out / "story.json", planned)
    return summary(out)


def caption_script(planned: dict) -> str:
    """Hindi lines (Devanagari, story.to_hindi) are captioned in Hinglish unless the story asks for Devanagari:
    most viewers read Hinglish faster. A story without Devanagari keeps "as_written" (and its cut key)."""
    from ..voice.kokoro import DEVANAGARI

    if not DEVANAGARI.search(planned.get("text") or ""):
        return "as_written"
    return planned.get("caption_script") or "latin"


def known_faces(planned: dict, count: int) -> list[list[list[float]] | None] | None:
    """Per shot, where the design characters' faces are in the CUT (the still's face boxes through the 9:16 cover
    crop): the caption layout keeps clear of them even when the face detector misses a cartoon face — Cake Chaos
    shot 5 put captions on Tiko's chin while YuNet found his face in 1 of 7 frames. None = nothing known."""
    from PIL import Image

    from . import identity, visuals

    faces, images = planned.get("faces") or [], planned.get("images") or []
    out: list[list[list[float]] | None] = []
    for i in range(count):
        found = faces[i] if i < len(faces) else None
        image = images[i] if i < len(images) else None
        if not found or not image:
            out.append(None)
            continue
        try:
            with Image.open(visuals.image_path(image)) as still:
                size = still.size
        except OSError:
            out.append(None)
            continue
        out.append([identity.to_cover(box, size, (720, 1280)) for box in found.values()])  # stories are portrait
    return out if any(out) else None


def sound_cues(planned: dict, plan, meta: dict) -> list[dict]:
    """Action sounds from each shot's action (foley.cues_for), minus those switched off in the editor; [] when the
    library is missing or STORY_SOUNDS is off."""
    from . import foley

    if not settings.story_sounds or not foley.available():
        return []
    return foley.cues_for(plan, planned["scene_starts"], meta["lines"], meta["duration"], planned.get("sound_off"))


EDITS = ("line", "remove_line", "regenerate", "shot", "cut", "delete", "add", "sound", "expression", "talking",
         "final", "captions", "preview_motion", "accept_motion", "discard_motion", "pin_motion")
PER_SHOT = ("images", "motion", "assets", "talk", "revisions", "prompts", "mouth_marks", "boxes", "identity",
            "sound_off", "base_images", "faces")
TAKE_FILE = "motion-take.json"


def _clear_take(out: Path, take: dict | None) -> None:
    if take:
        (out / TAKE_FILE).unlink(missing_ok=True)
        (out / take["file"]).unlink(missing_ok=True)


def _preview_motion(out: Path, planned: dict, plan, index: int, meta: dict, options: StoryOptions, report,
                    previous: dict | None) -> dict:
    """Generate one LTX take, keeping the approved cut and all of its saved state intact."""
    base_version = planned.get("version", 0)
    if previous and previous["base_version"] == base_version and previous["shot"] == index:
        planned["revisions"][index] = max(planned["revisions"][index], previous["revision"])
    planned["revisions"][index] += 1
    saved_talking = planned.get("talking")
    planned["talking"] = "mouth"
    options = replace(options, motion="ltx", talking="mouth", attempts=1)
    _motion(planned, plan, [index], meta, options, report, force_ai=True)
    _talk(planned, plan, [index], meta, options, report)
    planned["talking"] = saved_talking
    planned.setdefault("identity", [None] * len(plan))[index] = _identity_scores(planned, index) or None
    planned["motion"][index]["approved"] = True
    planned["shots"] = [shot.model_dump() for shot in plan]
    start, end = _edges(meta, planned["scene_starts"])[index:index + 2]
    token = uuid4().hex[:12]
    name = f"motion-take-{token}.mp4"
    with TemporaryDirectory(dir=out) as directory:
        scratch = Path(directory)
        preview = _finish(scratch, planned, plan, meta, report, take_preview=True)
        candidate = {"id": token, "file": name, "shot": index, "start": start, "end": end,
                     "base_version": base_version, "revision": planned["revisions"][index],
                     "identity_check": next((flag["scores"] for flag in preview.get("identity_check", [])
                                             if flag["shot"] == index + 1), None),
                     "plan": planned}
        os.replace(scratch / "short.mp4", out / name)
        try:
            _write(out / TAKE_FILE, candidate)
        except OSError:
            (out / name).unlink(missing_ok=True)
            raise
    if previous:
        (out / previous["file"]).unlink(missing_ok=True)
    return summary(out)


def edit(out: Path, change: dict, progress=None) -> dict:
    """_edit() with a journal of the AI shots it renders (RESUME): when the edit fails or ClipForge restarts, running
    the same edit again keeps every shot that was finished (an S2V shot takes minutes). Cleared once it lands."""
    token = _resume.set(out / RESUME)
    try:
        result = _edit(out, change, progress)
    finally:
        _resume.reset(token)
    (out / RESUME).unlink(missing_ok=True)
    return result


def _edit(out: Path, change: dict, progress=None) -> dict:
    """Change one thing in a finished story and re-make only what it touches, then re-cut and re-check.
      line        {line, text}: re-record that line (other takes reused), mouths re-timed
      remove_line {line}: drop the line (other takes reused); a shot left with no line goes, turn pauses re-set
      regenerate  {shot, what: image|motion}: a new take of the shot (motion only keeps the still)
      shot        {shot, kind?, look?, action?, props?}: re-frame the shot, then a new still + motion
      cut         {shot, line}: the shot starts at another line (its neighbour gives or takes the lines)
      delete      {shot}: the shot before it (or after, for the first) covers its lines
      add         {line, kind?, action?}: a new shot from that line, on the same set
      sound       {shot, cue, on}: switch a shot's action sound on/off, or add any library sound (re-cut only)
      expression  {shot, cast, name}: the face a character makes ("" = the design's own) on the same still → motion
      talking     {mode: s2v|mouth}: re-make every speaking shot voice-driven (S2V) or with the painted mouth;
                  silent shots and every still are kept
      captions    {script: latin|as_written}: Hindi lines captioned in Hinglish or in Devanagari (re-cut only)
      final       {}: a quick draft → the final version: every shot's motion rendered with the motion and talking
                  mode the story was asked for (S2V / LTX); script, voices, stills, faces and music are kept
    Nothing on disk changes unless the whole edit succeeds (story.json and the stills are written at the end)."""
    from ..models import Shot
    from . import script_short, shots
    from .script_short import script_lines

    report = progress or (lambda stage, fraction, message: None)
    planned = _read(out / "story.json", None)
    if not planned or not planned.get("preview_id") or "assets" not in planned:
        raise ValueError("This story was made before editing existed; make it again to edit it.")
    options = saved_options(planned["options"])
    plan = [Shot.model_validate(shot) for shot in planned["shots"]]
    op = change.get("op")
    if op not in EDITS:
        raise ValueError(f"Unknown edit {op!r}")
    count, lines_total = len(plan), len(planned["speakers"])
    starts = planned["scene_starts"]

    def shot_index() -> int:
        index = change.get("shot")
        if not isinstance(index, int) or not 0 <= index < count:
            raise ValueError("Choose a shot of this story")
        return index

    take = _read(out / TAKE_FILE, None)
    if op == "pin_motion":
        index = shot_index()
        if not planned.get("draft") or not planned["motion"][index]:
            raise ValueError("Choose a rendered shot from a quick draft")
        if change.get("on", True):
            planned["motion"][index]["approved"] = True
        else:
            planned["motion"][index].pop("approved", None)
        planned["version"] = planned.get("version", 0) + 1
        _write(out / "story.json", planned)
        _clear_take(out, take)
        return summary(out)
    if op in ("accept_motion", "discard_motion"):
        if not take or take["id"] != change.get("take") or take["base_version"] != planned.get("version", 0):
            raise ValueError("This motion preview is no longer current. Try a new preview.")
        if op == "discard_motion":
            _clear_take(out, take)
            return summary(out)
    meta = script_short._preview_metadata(planned["preview_id"])
    if op == "preview_motion":
        return _preview_motion(out, planned, plan, shot_index(), meta, options, report, take)
    if op == "accept_motion":
        candidate = take["plan"]
        candidate["version"] = planned.get("version", 0)
        candidate.setdefault("edits", []).append({"op": op, "shot": take["shot"], "at": round(time.time())})
        timings = _read(out / "timings.json", {})
        with TemporaryDirectory(dir=out) as directory:
            scratch = Path(directory)
            result = _finish(scratch, candidate, [Shot.model_validate(shot) for shot in candidate["shots"]],
                             meta, report, timings, link_stills=False)
            # The trial uses the original stills. Publish only the revised cut and its review files.
            for name in ("short.mp4", "check.json", "timings.json", "contact.jpg", "story.json"):
                os.replace(scratch / name, out / name)
        _clear_take(out, take)
        return result
    stills, motion, talk = set(), set(), set()
    if op == "line":
        line, text = change.get("line"), (change.get("text") or "").strip()
        if not isinstance(line, int) or not 0 <= line < lines_total or not text:
            raise ValueError("Choose a line and write its new text")
        if len(script_lines(text)) != 1:
            raise ValueError("Keep the line to one sentence (it is one take)")
        rows = planned["text"].split("\n")
        rows[line] = script_lines(text)[0].strip()
        planned["text"] = "\n".join(rows)
        report("narration", 0.1, f"Re-recording line {line + 1}")
        meta = _narrate(planned, previous=planned["preview_id"])
        talk = set(range(count))
        scene = sum(start <= line for start in starts) - 1  # a voice-driven shot speaks its new take
        if (planned["motion"][scene] or {}).get("engine") == "s2v":
            planned["revisions"][scene] += 1
            motion.add(scene)
    elif op == "remove_line":
        line = change.get("line")
        if not isinstance(line, int) or not 0 <= line < lines_total or lines_total < 2:
            raise ValueError("Choose a line to remove (a story keeps at least one)")
        owner = sum(start <= line for start in starts) - 1  # the shot it is said in
        before = starts + [lines_total]
        rows = planned["text"].split("\n")
        rows.pop(line)
        planned["text"] = "\n".join(rows)
        for key in ("speakers", "moods"):
            if len(planned.get(key) or []) == lines_total:
                planned[key].pop(line)
        planned["line_voices"] = _without_line(planned.get("line_voices") or {}, line)
        planned["pauses"] = _turn_pauses(planned.get("pauses") or {}, planned["speakers"])
        shifted = [start - (start > line) for start in starts] + [lines_total - 1]
        emptied = [i for i in range(count) if before[i] < before[i + 1] and shifted[i] >= shifted[i + 1]]
        for i in reversed(emptied):  # it only said that line (an opening wide over the lead-in was empty before)
            plan.pop(i)
            shifted.pop(i)
            for key in PER_SHOT:
                if key in planned and len(planned[key]) == count:
                    planned[key].pop(i)
        starts[:] = shifted[:-1]
        starts[0] = 0
        planned["words"] = sum(len(row.split()) for row in rows)
        report("narration", 0.1, f"Removing line {line + 1}")
        meta = _narrate(planned, previous=planned["preview_id"])
        kept = [i for i in range(count) if i not in emptied]
        talk = set(range(len(plan)))
        for old in {owner, sum(start <= line - 1 for start in before[:-1]) - 1}:  # voice slices that changed
            if old in kept and (planned["motion"][kept.index(old)] or {}).get("engine") == "s2v":
                planned["revisions"][kept.index(old)] += 1
                motion.add(kept.index(old))
    elif op in ("regenerate", "shot"):
        index = shot_index()
        if op == "shot":
            fields = {key: change[key] for key in ("kind", "look", "action", "props", "held", "states")
                      if change.get(key) is not None}
            updated = Shot.model_validate({**plan[index].model_dump(), **fields})
            if ("action" in fields or "props" in fields) and "held" not in fields and settings.story_looks:
                from . import cast, looks  # who holds what follows the new action

                updated = updated.model_copy(update={"held": looks.held(
                    updated, {ident: cast.get(ident).name for ident in updated.cast})})
            if updated.kind in ("establishing", "insert") and updated.speaker:
                updated = updated.model_copy(update={"speaker": None})
            plan[index] = updated
        planned["revisions"][index] += 1
        if op == "shot" or change.get("what", "image") == "image":
            stills.add(index)
        motion.add(index)
        talk.add(index)
    elif op == "cut":
        index, line = shot_index(), change.get("line")
        upper = starts[index + 1] if index + 1 < count else lines_total
        if index == 0 or not isinstance(line, int) or not starts[index - 1] < line < upper:
            raise ValueError("A cut must fall between the lines of the shots around it")
        starts[index] = line
        talk = {index - 1, index}
        for shot in (index - 1, index):  # their slices of the voice changed
            if (planned["motion"][shot] or {}).get("engine") == "s2v":
                planned["revisions"][shot] += 1
                motion.add(shot)
    elif op == "delete":
        index = shot_index()
        if count == 1:
            raise ValueError("A story needs at least one shot")
        plan.pop(index)
        starts.pop(index)
        for key in PER_SHOT:
            if key in planned:
                planned[key].pop(index)
        starts[0] = 0
        talk = {max(0, index - 1)}
    elif op == "add":
        line = change.get("line")
        if not isinstance(line, int) or not 0 < line < lines_total or line in starts:
            raise ValueError("Add a shot at a line that does not start one already")
        index = sum(start < line for start in starts)
        base = plan[index - 1]
        speaker = planned["speakers"][line]
        kind = change.get("kind") or "close_up"
        visible = [speaker] if kind in ("close_up", "over_shoulder") else base.cast
        new = Shot.model_validate({**base.model_dump(), "kind": kind, "cast": visible,
                                   "speaker": speaker if speaker in visible and kind not in ("reaction",
                                                                                              "establishing") else None,
                                   "look": next((s.look for s in plan if s.cast == visible and s.look), base.look),
                                   "action": change.get("action") or base.action, "expressions": {}})
        plan.insert(index, new)
        starts.insert(index, line)
        for key, empty in (("images", None), ("motion", None), ("assets", None), ("talk", None), ("revisions", 0),
                           ("prompts", ""), ("mouth_marks", None), ("boxes", None), ("identity", None),
                           ("sound_off", []), ("base_images", None), ("faces", None)):
            planned.setdefault(key, [empty] * count).insert(index, empty)
        stills, motion, talk = {index}, {index}, {index - 1, index}
    elif op == "sound":
        from . import foley

        index, cue = shot_index(), change.get("cue")
        if cue not in foley.CUES or not isinstance(change.get("on"), bool):
            raise ValueError("Choose one of the shot's sounds and whether it plays")
        off = planned.setdefault("sound_off", [[] for _ in range(count)])
        off.extend([] for _ in range(count - len(off)))
        shot = plan[index]
        added = [name for name in shot.sounds if name != cue]
        if change["on"]:  # back on, or added by hand (hand-added sounds come first)
            off[index] = sorted(set(off[index]) - {cue})
            if cue not in foley.match(shot.action, shot.location):
                added = [cue, *added][:3]
        else:
            ruled = cue in foley.match(shot.action, shot.location)
            off[index] = sorted(set(off[index]) | {cue}) if ruled else sorted(set(off[index]) - {cue})
        plan[index] = shot.model_copy(update={"sounds": added})
    elif op == "captions":
        if change.get("script") not in ("latin", "as_written"):
            raise ValueError("Choose Hinglish or Devanagari captions")
        planned["caption_script"] = change["script"]
    elif op == "expression":
        from . import expressions

        index, ident, name = shot_index(), change.get("cast"), change.get("name") or ""
        if ident not in plan[index].cast or (name and name not in expressions.PRESETS):
            raise ValueError("Choose a character in the shot and one of the expressions")
        if name:
            problem = expressions.available()
            if problem:
                raise ValueError(problem)
        faces = {key: value for key, value in plan[index].expressions.items() if key != ident}
        plan[index] = plan[index].model_copy(update={"expressions": {**faces, **({ident: name} if name else {})}})
        _faces(planned, plan, [index], report)  # the same picture, a new face: no new still is drawn
        motion.add(index)
        talk.add(index)
    elif op == "talking":
        wanted = change.get("mode")
        if wanted not in ("s2v", "key", "mouth"):
            raise ValueError("Choose voice-driven (s2v), key lines only (key) or painted-mouth (mouth) talking shots")
        mode, note = talking_mode(replace(options, talking=wanted))  # ValueError: S2V can't run here
        if mode != ("mouth" if wanted == "mouth" else "s2v"):
            raise ValueError(note or "Voice-driven talking shots are not available for this story")
        before = [shot_talking(planned, plan, i) for i in range(count)]
        options = replace(options, talking=wanted)
        planned["options"]["talking"] = wanted
        planned["talking"], planned["talking_note"] = mode, None
        speaking = [i for i in range(count) if shot_talking(planned, plan, i) != before[i]]
        if not speaking:
            raise ValueError("Every speaking shot already talks that way")
        for i in speaking:
            planned["revisions"][i] += 1
        report("motion", 0.05, f"Re-making {len(speaking)} speaking shot{'s' if len(speaking) != 1 else ''}")
        motion, talk = set(speaking), set(speaking)
    elif op == "final":
        wanted = planned.get("draft")
        if not wanted:
            raise ValueError("This story is already the final version")
        options = replace(options, motion=wanted["motion"], talking=wanted["talking"], draft=False)
        remaining = {i for i in range(count) if not (planned["motion"][i] or {}).get("approved")}
        if remaining:
            planned["talking"], planned["talking_note"] = talking_mode(options)
        planned["options"] = asdict(options)
        planned.pop("draft")
        planned["drafted"] = True
        for i in remaining:  # approved takes kept; other clips and mouths get new revisions
            planned["revisions"][i] += 1
        report("motion", 0.05, f"Rendering the final motion for {len(remaining)} shots")
        motion, talk = remaining, remaining
    planned["shots"] = [shot.model_dump() for shot in plan]
    planned["problems"] = shots.check(plan)
    if stills:
        _stills(out, planned, plan, sorted(stills), options, report)
    if motion:
        _motion(planned, plan, sorted(motion), meta, options, report)
        _check_identity(planned, plan, sorted(motion), meta, options, report)
    _talk(planned, plan, sorted(talk), meta, options, report)
    if op == "final" and (out / "short.mp4").is_file():  # the draft stays watchable beside the final version
        (out / "draft.mp4").unlink(missing_ok=True)
        os.link(out / "short.mp4", out / "draft.mp4")
    planned.setdefault("edits", []).append({"op": op, "at": round(time.time()), **{
        key: value for key, value in change.items()
        if key in ("shot", "line", "what", "kind", "look", "cast", "name", "mode", "script")}})
    result = _finish(out, planned, plan, meta, report)
    _clear_take(out, take)
    return result


def _without_line(by_line: dict, line: int) -> dict:
    """A {line index: value} map (JSON keys are strings) with `line` dropped and later lines moved up."""
    return {int(key) - (int(key) > line): value for key, value in by_line.items() if int(key) != line}


def _turn_pauses(pauses: dict, speakers: list[str]) -> dict:
    """Pauses re-set after a line goes: the story's turn pause wherever the speaker changes, the lead-in kept."""
    from . import story

    lead = {int(key): value for key, value in pauses.items() if int(key) == 0}
    turn = max([float(value) for key, value in pauses.items() if int(key) != 0] or [story.TURN_PAUSE])
    return {**lead, **{i: turn for i in range(1, len(speakers)) if speakers[i] != speakers[i - 1]}}


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def footage_seconds(motion: str) -> float:
    """How long one shot's footage lasts before it would hold: an AI clip's frame cap (+ a short hold), or a
    comfortable edit pace for still moves (which loop)."""
    from . import animate

    if motion in animate.ENGINES:
        return round(animate.frames_for(60, motion) / animate.FPS + 0.4, 2)
    return 4.5


def speaker_gates(lines: list[dict], speakers: list[str], starts: list[int], scene: int, speaker: str,
                  edges: list[float]) -> list[tuple[float, float]]:
    """The scene's lines said by `speaker`, as (start, end) seconds from the scene start."""
    last = starts[scene + 1] if scene + 1 < len(starts) else len(lines)
    return [(max(0.0, lines[k]["start"] - edges[scene]), lines[k]["end"] - edges[scene])
            for k in range(starts[scene], last) if speakers[k] == speaker]


def contact_sheet(out: Path, starts: list[float], plan) -> None:
    from PIL import Image, ImageDraw

    tiles = []
    for index, start in enumerate(starts[:-1]):
        middle = (start + starts[index + 1]) / 2
        frame = out / f".frame-{index}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{middle:.2f}", "-i", str(out / "short.mp4"),
                        "-frames:v", "1", "-vf", "scale=270:480", str(frame)], check=True, capture_output=True)
        with Image.open(frame) as image:
            tiles.append(image.convert("RGB"))
        frame.unlink()
    sheet = Image.new("RGB", (270 * max(1, len(tiles)), 480 + 24), "white")
    draw = ImageDraw.Draw(sheet)
    for index, tile in enumerate(tiles):
        sheet.paste(tile, (270 * index, 0))
        draw.text((270 * index + 4, 486), f"{index + 1} {plan[index].kind} {'+'.join(plan[index].cast)}",
                  fill="black")
    sheet.save(out / "contact.jpg", quality=88)


def summary(out: Path) -> dict:
    """The numbers the Story screen and the regression table show for a finished story folder."""
    planned = json.loads((out / "story.json").read_text(encoding="utf-8"))
    checked = json.loads((out / "check.json").read_text(encoding="utf-8"))
    timings = json.loads((out / "timings.json").read_text(encoding="utf-8"))
    failed = {}
    for shot in checked["shots"]:
        for check in shot["checks"]:
            if check["passed"] is False:
                failed[check["name"]] = failed.get(check["name"], 0) + 1
    for check in checked["overall"]:
        if check["passed"] is False:
            failed[check["name"]] = failed.get(check["name"], 0) + 1
    from .story_fix import needs_you

    casts = [min(c["value"].values()) for s in checked["shots"] for c in s["checks"]
             if c["name"] == "cast" and c["value"]]
    return {"title": planned.get("title"), "seconds": timings.get("duration_s"), "words": planned.get("words"),
            "shots": len(checked["shots"]), "passed": checked["passed"], "failed": failed,
            "cast_min": round(min(casts), 3) if casts else None, "identity_check": identity_flags(planned),
            "talking": planned.get("talking"), "talking_note": planned.get("talking_note"),
            "target_seconds": planned.get("target_seconds"), "draft": bool(planned.get("draft")),
            "caption_script": caption_script(planned),
            "talking_choice": (planned.get("options") or {}).get("talking"),
            "talking_shots": sum(1 for item in planned.get("talk") or [] if item and item.get("kind") == "s2v"),
            "needs_you": needs_you(checked, planned),
            "autofixed": sum(1 for item in planned.get("autofix") or [] if item.get("kept")),
            "make_seconds": round(sum(v for k, v in timings.items() if k != "duration_s"), 1)}


class StoryJobs:
    """Background story jobs in data/stories/<id>/job.json (one at a time; `run` wraps the GPU lock).

    SCHEDULED edits ("Make the final version tonight"): job.json scheduled = {at, change}; the clock thread
    (start_clock, every CLOCK_SECONDS) queues it once `at` has passed and the story is not busy — after a restart
    too (a time already past runs at the next tick). `runner` = how it holds the GPU (create_app sets gpu_work)."""

    CLOCK_SECONDS = 30
    MAX_AHEAD = 3 * 86400

    def __init__(self, make_fn=None, edit_fn=None, queue=None, fix_fn=None):
        from ..activity import Queue
        from .story_fix import autofix

        self._queue = queue or Queue()  # create_app passes the one shared queue (activity.py)
        self._lock = Lock()
        self._make = make_fn or make
        self._edit = edit_fn or edit
        self._fix = fix_fn or autofix  # retakes failing shots after a make / the final version (story_fix.py)
        self.runner = None  # scheduled edits: lambda fn: gpu_work(fn, wait=True) (create_app)
        self._clock: Thread | None = None
        self._recover()

    @staticmethod
    def root() -> Path:
        return settings.data_dir / "stories"

    def folder(self, ident: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{10}", ident):
            raise KeyError(ident)
        return self.root() / ident

    def _save(self, ident: str, record: dict) -> None:
        folder = self.folder(ident)
        folder.mkdir(parents=True, exist_ok=True)
        _write(folder / "job.json", {key: value for key, value in record.items()
                                     if key not in ("scheduled", "motion_take")})

    def get(self, ident: str) -> dict:
        path = self.folder(ident) / "job.json"
        if not path.is_file():
            raise KeyError(ident)
        return self._with_plan(json.loads(path.read_text(encoding="utf-8")))

    def _with_plan(self, record: dict) -> dict:
        record.pop("scheduled", None)
        if not record.get("id"):
            return record
        ident = record["id"]
        planned = self.planned_edit(ident)
        if planned:
            record["scheduled"] = planned
        folder = self.folder(ident)
        take = _read(folder / TAKE_FILE, None)
        if take and (folder / take["file"]).is_file():
            current = _read(folder / "story.json", {}) or {}
            if take["base_version"] == current.get("version", 0):
                record["motion_take"] = {key: take[key] for key in
                                         ("id", "file", "shot", "start", "end", "identity_check")}
        return record

    def list(self) -> list[dict]:
        records = []
        for path in self.root().glob("*/job.json") if self.root().is_dir() else []:
            try:
                records.append(self._with_plan(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue
        return sorted(records, key=lambda record: record.get("created", 0), reverse=True)

    def _recover(self) -> None:
        for record in self.list():
            if record.get("status") == "editing":  # the story itself is intact: an edit only lands at the end
                record.update(status="done", stage="done", edit_error="ClipForge restarted during this edit.",
                              resumable=resumable(self.folder(record["id"])))
                self._save(record["id"], record)
            elif record.get("status") in ("queued", "running"):
                record.update(status="failed", error="ClipForge restarted while this story was being made.")
                self._save(record["id"], record)
            elif record.get("status") == "done" and "needs_you" not in (record.get("result") or {"needs_you": 0}):
                try:  # made before the autopilot: the same summary from its files, so it shows what needs you
                    record["result"] = summary(self.folder(record["id"]))
                    self._save(record["id"], record)
                except (KeyError, OSError, ValueError):
                    pass

    def submit(self, brief: str, cast_ids: list[str], options: StoryOptions, run) -> dict:
        with self._lock:
            if sum(record.get("status") in ("queued", "running") for record in self.list()) >= 4:
                raise RuntimeError("Four stories are already waiting; try again when one finishes.")
            ident = uuid4().hex[:10]
            record = {"id": ident, "status": "queued", "brief": brief, "cast": cast_ids, "options": asdict(options),
                      "stage": "queued", "progress": 0.0, "message": "Waiting for the GPU", "created": time.time()}
            self._save(ident, record)
        self._queue.submit(self._process, ident, run, kind="story", ident=ident, label=brief[:80],
                           on_cancel=lambda: self._stopped(ident, edit=False))
        return record

    def edit(self, ident: str, change: dict, run) -> dict:
        """Queue an edit of a finished story; its current short stays until the edit succeeds."""
        with self._lock:
            record = self.get(ident)
            if record.get("status") != "done":
                raise RuntimeError("Wait until this story is finished before editing it.")
            record.update(status="editing", stage="queued", progress=0.0, message="Waiting for the GPU",
                          edit_error=None, last_edit=change, resumable=0, stopped=False)
            if ((record.pop("scheduled", None) or {}).get("change") or {}).get("op") == change.get("op"):
                self._plan_file(ident).unlink(missing_ok=True)  # done now instead of later
            self._save(ident, record)
        title = (record.get("result") or {}).get("title") or record["brief"][:60]
        self._queue.submit(self._process_edit, ident, change, run, kind="story_edit", ident=ident,
                           label=f"{title}: {change.get('op')}", on_cancel=lambda: self._stopped(ident, edit=True))
        return record

    def _plan_file(self, ident: str) -> Path:
        return self.folder(ident) / "scheduled.json"  # its own file: a running edit rewrites job.json

    def planned_edit(self, ident: str) -> dict | None:
        return _read(self._plan_file(ident), None)

    def schedule(self, ident: str, change: dict, at: float) -> dict:
        """Run `change` at `at` (epoch seconds; ≤ MAX_AHEAD from now) instead of now; replaces an earlier one."""
        now = time.time()
        if not now - 60 <= at <= now + self.MAX_AHEAD:
            raise ValueError("Choose a time within the next three days")
        with self._lock:
            record = self.get(ident)
            if record.get("status") not in ("done", "editing"):
                raise RuntimeError("Wait until this story is finished before planning an edit.")
            _write(self._plan_file(ident), {"at": round(at), "change": change})
        return self.get(ident)

    def unschedule(self, ident: str) -> dict:
        with self._lock:
            path = self._plan_file(ident)
            if not path.is_file():
                raise RuntimeError("Nothing is planned for this story.")
            path.unlink()
        return self.get(ident)

    def scheduled(self) -> list[dict]:
        """Planned edits, soonest first: {id, label, at, op} (Activity)."""
        items = [{"id": record["id"], "label": (record.get("result") or {}).get("title") or record["brief"][:60],
                  "at": record["scheduled"]["at"], "op": record["scheduled"]["change"].get("op")}
                 for record in self.list() if record.get("scheduled")]
        return sorted(items, key=lambda item: item["at"])

    def due(self, now: float | None = None) -> list[str]:
        """Queue every planned edit whose time has come (the story must be finished, not mid-edit). Create switched
        off (Settings → Parts) = planned edits wait until it is on again."""
        from .. import parts

        if not parts.is_on("create"):
            return []
        now = time.time() if now is None else now
        started = []
        for record in self.list():
            planned = record.get("scheduled")
            if not planned or planned["at"] > now or record.get("status") != "done":
                continue
            with self._lock:  # taken off first: a failing edit is reported, never retried every tick
                self._plan_file(record["id"]).unlink(missing_ok=True)
            try:
                self.edit(record["id"], planned["change"], self.runner or (lambda fn: fn()))
                started.append(record["id"])
            except (RuntimeError, KeyError) as error:
                with self._lock:
                    fresh = json.loads((self.folder(record["id"]) / "job.json").read_text(encoding="utf-8"))
                    fresh["edit_error"] = f"The planned edit could not start: {error}"
                    self._save(record["id"], fresh)
        return started

    def start_clock(self) -> None:
        if self._clock is not None:
            return

        def tick():
            while True:
                try:
                    self.due()
                except Exception:  # the clock must keep going
                    log.exception("Planned story edits failed to start")
                time.sleep(self.CLOCK_SECONDS)

        self._clock = Thread(target=tick, name="clipforge-story-clock", daemon=True)
        self._clock.start()

    def _stopped(self, ident: str, edit: bool) -> None:
        """Stopped before it started: a make → failed (stopped), an edit → the story as it was."""
        record = self.get(ident)
        if edit:
            record.update(status="done", stage="done", progress=1.0, edit_error=cancel.MESSAGE, stopped=True,
                          resumable=resumable(self.folder(ident)))
        else:
            record.update(status="failed", error=cancel.MESSAGE, stopped=True)
        self._save(ident, record)

    def retry_edit(self, ident: str, run) -> dict:
        """Run the edit that failed (or was cut off by a restart) again: shots it already rendered are kept."""
        change = self.get(ident).get("last_edit")
        if not change:
            raise RuntimeError("There is no unfinished edit to try again.")
        return self.edit(ident, change, run)

    def _process_edit(self, ident: str, change: dict, run) -> None:
        record = self.get(ident)

        def progress(stage, fraction, message):
            cancel.checkpoint()
            record.update(stage=stage, progress=round(fraction, 3), message=message)
            self._save(ident, record)

        try:
            def apply():
                result = self._edit(self.folder(ident), change, progress)
                return self._fixed(result, ident, progress) if change.get("op") == "final" else result

            result = apply() if change.get("op") in ("accept_motion", "discard_motion", "pin_motion") else run(apply)
            record.update(result=result, edits=record.get("edits", 0) + 1, message="Edit done", last_edit=None,
                          stopped=False)
        except cancel.Cancelled:  # as with a failure: the story as it was, finished shots kept for "Try again"
            log.info("Editing story %s stopped", ident)
            record.update(edit_error=cancel.MESSAGE, stopped=True, resumable=resumable(self.folder(ident)))
        except Exception as error:  # the story stays as it was; finished shots wait in the journal for a retry
            log.exception("Editing story %s failed", ident)
            record.update(edit_error=getattr(error, "detail", None) or str(error)[:400],
                          resumable=resumable(self.folder(ident)))
        record.update(status="done", stage="done", progress=1.0)
        self._save(ident, record)

    def _fixed(self, result, ident: str, progress):
        """The story after its automatic retakes (inside the same GPU turn); the first result if none ran."""
        folder = self.folder(ident)
        try:
            tried = self._fix(folder, self._edit, progress)
        except cancel.Cancelled:  # stopped during the retakes: the story itself is finished
            log.info("Automatic retakes of story %s stopped", ident)
            return summary(folder)
        except Exception:  # the autopilot never fails a finished story
            log.exception("Automatic retakes of story %s failed", ident)
            return result
        return summary(folder) if tried else result

    def _process(self, ident: str, run) -> None:
        record = self.get(ident)
        options = saved_options(record["options"])

        def progress(stage, fraction, message):
            cancel.checkpoint()
            record.update(status="running", stage=stage, progress=round(fraction, 3), message=message)
            self._save(ident, record)

        try:
            result = run(lambda: self._fixed(self._make(record["brief"], record["cast"], self.folder(ident), options,
                                                        progress), ident, progress))
            record.update(status="done", stage="done", progress=1.0, message="Your story is ready", result=result)
        except cancel.Cancelled:
            log.info("Story %s stopped", ident)
            record.update(status="failed", error=cancel.MESSAGE, stopped=True)
        except Exception as error:  # one failed story must not stop the queue
            log.exception("Story %s failed", ident)
            record.update(status="failed", error=getattr(error, "detail", None) or str(error)[:400])
        self._save(ident, record)
