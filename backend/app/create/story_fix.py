"""Story autopilot: the shot checks act instead of only reporting, and what is left becomes one short list.

After a story is made (and after a quick draft becomes the final version), Check shots has scored every shot. A shot
that failed a check a retake can change gets ONE new take through the ordinary edit (story_job.edit "regenerate"),
up to STORY_AUTOFIX shots per story; the new take is kept only when the story then fails fewer checks, otherwise the
story is put back exactly as it was. So the GPU only re-renders the shots that failed, never the whole story.

  motion / jumps / identity (the clip froze, jumped, or drifted from its still) → a new motion take
  cast / eyeline (a face not recognised, looking the wrong way)                 → a new still (+ its motion)

Voice-driven talking shots (S2V, ~10-20 min each on this laptop) are not retaken unless STORY_AUTOFIX_S2V is set:
they go on the list with a button instead. In a quick draft only still problems are retaken — the final version
renders every shot's motion again anyway.

needs_you() = what is left for a person: failed checks with plain words, whether a retake was tried, and the one
edit that may fix it (the Story editor shows a button for it). summary() carries it; the Activity screen counts it.
"""
import json
import logging
import shutil
from pathlib import Path

from ..config import settings

log = logging.getLogger(__name__)

FIXES = {  # failed check → (what a retake makes new, how it is said)
    "motion": ("motion", "the picture freezes or moves too much"),
    "jumps": ("motion", "the picture jumps inside the shot"),
    "identity": ("motion", "the shot drifts away from its still"),
    "cast": ("image", "a character's face is not recognisable"),
    "eyeline": ("image", "a character looks the wrong way"),
}
NOTES = {  # failed checks a retake does not change
    "captions": "the captions cover a face (no caption position was clear of it)",
    "loudness": "the sound is too quiet or too loud",
    "true_peak": "the sound clips (peaks too high)",
}
WIDER = ("close_up", "reaction", "over_shoulder")  # captions over a face: a wider framing leaves room under it
SNAPSHOT = ".before-fix"  # the story as it was before a retake, removed afterwards
KEPT_FILES = ("story.json", "check.json", "timings.json", "short.mp4", "contact.jpg")


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def failures(checked: dict) -> int:
    """Failed checks in the whole story (unmeasured ones never count)."""
    shots = sum(check["passed"] is False for shot in checked.get("shots") or [] for check in shot["checks"])
    return shots + sum(check["passed"] is False for check in checked.get("overall") or [])


def _failed(shot: dict) -> list[str]:
    return [check["name"] for check in shot["checks"] if check["passed"] is False]


def _s2v(planned: dict, index: int) -> bool:
    return ((planned.get("motion") or [None] * (index + 1))[index] or {}).get("engine") == "s2v"


def retakes(checked: dict, planned: dict) -> list[dict]:
    """Shots worth one automatic retake, in shot order: {shot (0-based), what: image|motion, checks}."""
    found = []
    motion = planned.get("motion") or []
    for index, shot in enumerate(checked.get("shots") or []):
        if index < len(motion) and (motion[index] or {}).get("approved"):
            continue
        names = [name for name in _failed(shot) if name in FIXES]
        if not names:
            continue
        what = "image" if any(FIXES[name][0] == "image" for name in names) else "motion"
        if what == "motion" and planned.get("draft"):  # the final version makes every shot's motion again
            continue
        if _s2v(planned, index) and not settings.story_autofix_s2v:
            continue
        found.append({"shot": index, "what": what, "checks": names})
    return found


def _snapshot(out: Path) -> Path:
    keep = out / SNAPSHOT
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir()
    for name in KEPT_FILES:
        if (out / name).is_file():
            shutil.copy2(out / name, keep / name)
    return keep


def _restore(out: Path, keep: Path) -> None:
    from . import story_job, visuals

    rejected = _read(out / "story.json", {})
    for name in KEPT_FILES:
        if (keep / name).is_file():
            shutil.copy2(keep / name, out / name)
    planned = _read(out / "story.json", {})
    in_use = set(planned.get("images") or []) | set(planned.get("base_images") or [])
    for ident in (rejected.get("images") or []) + (rejected.get("base_images") or []):
        if ident and ident not in in_use:  # the rejected take's still: never shown, never reused
            visuals.discard(ident)
    story_job._link_stills(out, planned)


def autofix(out: Path, edit_fn=None, progress=None, budget: int | None = None) -> list[dict]:
    """Retake failing shots (see the module doc). Returns what was tried: {shot, what, checks, kept, error?}.
    Never raises: a failed retake leaves the story as it was (edit only writes at its end; we restore anyway)."""
    from . import story_job

    edit_fn = edit_fn or story_job.edit
    report = progress or (lambda stage, fraction, message: None)
    budget = settings.story_autofix if budget is None else budget
    checked, planned = _read(out / "check.json", None), _read(out / "story.json", None)
    if not checked or not planned or budget <= 0:
        return []
    tried = []
    for item in retakes(checked, planned)[:budget]:
        index, reason = item["shot"], FIXES[item["checks"][0]][1]
        report("check", 0.96, f"Retaking shot {index + 1}: {reason}")
        before, keep = failures(checked), _snapshot(out)
        record = {**item, "kept": False}
        try:
            edit_fn(out, {"op": "regenerate", "shot": index, "what": item["what"]}, progress)
            after = _read(out / "check.json", checked)
            record["kept"] = failures(after) < before
            record["failures"] = [before, failures(after)]
        except Exception as error:  # one retake must never fail the story
            log.exception("Automatic retake of shot %s failed", index + 1)
            record["error"] = str(error)[:200]
        finally:  # also when stopped (cancel.Cancelled goes through): the story as it was before this retake
            if not record["kept"]:
                _restore(out, keep)
            shutil.rmtree(keep, ignore_errors=True)
        checked = _read(out / "check.json", checked)
        tried.append(record)
    if tried:
        planned = _read(out / "story.json", planned)
        planned["autofix"] = tried
        story_job._write(out / "story.json", planned)
    return tried


def needs_you(checked: dict | None, planned: dict) -> list[dict]:
    """What a person should look at, one item per shot (plus the sound): {shot (1-based) | None, text, checks,
    tried, action (an edit for the Story editor's button) | None, minutes (rough cost of that action) | None}."""
    from . import story_job

    items, tried = [], {item["shot"]: item for item in planned.get("autofix") or []}
    flagged = {flag["shot"]: flag for flag in story_job.identity_flags(planned)}
    shots = (checked or {}).get("shots") or []
    plan = planned.get("shots") or []
    for index, shot in enumerate(shots):
        names = _failed(shot)
        if index + 1 in flagged and "identity" not in names:
            names.append("character")
        if not names:
            continue
        reasons = [FIXES[name][1] if name in FIXES else NOTES.get(name, "a character may look different from "
                   "their design" if name == "character" else f"the {name} check failed") for name in names]
        action, minutes = None, None
        if any(name in FIXES or name == "character" for name in names):
            what = "image" if any(name in FIXES and FIXES[name][0] == "image" for name in names) else "motion"
            action = {"op": "regenerate", "shot": index, "what": what}
            minutes = 15 if _s2v(planned, index) else (2 if what == "image" else 1)
        elif "captions" in names and index < len(plan) and plan[index].get("kind") in WIDER:
            action = {"op": "shot", "shot": index, "kind": "two_shot" if len(plan[index].get("cast") or []) > 1
                      else "wide"}
            minutes = 15 if _s2v(planned, index) else 2
        attempt = tried.get(index)
        items.append({"shot": index + 1, "checks": names, "text": "; ".join(dict.fromkeys(reasons)).capitalize(),
                      "tried": bool(attempt), "retake_kept": bool(attempt and attempt.get("kept")),
                      "action": action, "minutes": minutes})
    sound = [check["name"] for check in (checked or {}).get("overall") or [] if check["passed"] is False]
    if sound:
        items.append({"shot": None, "checks": sound, "text": "; ".join(NOTES[name] for name in sound
                                                                       if name in NOTES).capitalize(),
                      "tried": False, "retake_kept": False, "action": None, "minutes": None})
    return items
