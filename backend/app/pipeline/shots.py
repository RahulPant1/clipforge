"""Shot spec → image prompts and shot QA inputs (plan phase 1).

A storyboard scene used to be one prompt and one asset. A Shot says what the scene shows: framing (kind), cast
members from the cast bible, who speaks, where they look, location, action and the render route. This module
is the only place that turns a Shot into
  - an image prompt: framing words + look direction + location + action, wrapped by cast.shot_prompt() so each
    character's fixed description is repeated word for word, and the first human's portrait for the face adapter;
  - shot QA inputs for shot_qa.score_cut: the motion band (kind), the eyeline side, and an identity reference
    only for an approved keyframe of the shot itself (SSIM against a cast portrait on grey would be meaningless).
Older drafts carry no shot: from_scene() reads them as one untyped "insert" with the scene prompt as action.
"""
from pathlib import Path

from ..models import Shot, StoryboardScene, VisualPrompt
from . import cast, visuals

FRAMING = {
    "establishing": "wide establishing shot",
    "wide": "wide shot, full figures",
    "two_shot": "medium two-shot, both characters in frame",
    "over_shoulder": "over-the-shoulder shot",
    "close_up": "close-up shot, head and shoulders",
    "reaction": "close-up reaction shot, silent, listening",
    "insert": "detail insert shot",
}
LOOK = {"camera": "looking at the camera", "screen_left": "looking toward screen left",
        "screen_right": "looking toward screen right"}


def from_scene(scene: StoryboardScene) -> Shot:
    if scene.shot is not None:
        return scene.shot
    return Shot(kind="insert", action=scene.prompt, render="still" if scene.motion == "still" else "pan_zoom")


def action_text(shot: Shot) -> str:
    parts = [FRAMING[shot.kind]]
    if shot.speaker:
        speaker = cast.get(shot.speaker).name
        parts.append(f"{speaker} speaking" if shot.kind != "reaction" else f"{speaker} listening")
    if shot.look:
        parts.append(LOOK[shot.look])
    if shot.action.strip():
        parts.append(shot.action.strip().rstrip("."))
    if shot.location.strip():
        parts.append(f"in {shot.location.strip().rstrip('.')}")
    return ", ".join(parts)


def prompt(shot: Shot) -> str:
    return cast.shot_prompt(shot.cast, action_text(shot))


def visual_prompt(shot: Shot, *, aspect: str = "portrait", seed: int | None = None,
                  reference_image: str | None = None) -> VisualPrompt:
    """The first human character's portrait goes to the face adapter (identity_image). The portrait is never the
    img2img start image: at denoise 0.65 that copies its head-and-shoulders layout into every shot. Animated cast
    get text only — the adapter did not hold their designs at a late start (ipadapter_trial). reference_image =
    the draft's own continuity image, unchanged."""
    humans = [ident for ident in shot.cast if cast.get(ident).kind == "human"]
    return VisualPrompt(prompt=prompt(shot)[:1000], aspect=aspect, seed=seed, reference_image=reference_image,
                        identity_image=cast.reference(humans) if humans else None)


def qa_kind(shot: Shot | None) -> str:
    if shot is None:
        return "any"
    if shot.render == "still":
        return "still"
    if shot.kind == "reaction":
        return "reaction"
    if shot.speaker and shot.kind in ("close_up", "over_shoulder", "two_shot"):
        return "speaking"
    if shot.kind in ("establishing", "wide"):
        return "establishing"
    return "insert" if shot.kind == "insert" else "any"


def qa_inputs(shots: list[Shot | None]) -> tuple[list[str], list[str | None], list[Path | None]]:
    """(kinds, looks, references) for shot_qa.score_cut, one per scene."""
    kinds = [qa_kind(shot) for shot in shots]
    looks = [shot.look if shot and shot.look in ("screen_left", "screen_right") else None for shot in shots]
    references = []
    for shot in shots:
        path = None
        if shot and shot.reference_image:
            try:
                path = visuals.image_path(shot.reference_image)
            except KeyError:
                path = None
        references.append(path)
    return kinds, looks, references


def check(shots: list[Shot | None]) -> list[str]:
    """Plan problems before anything renders: unknown cast, a close-up/reaction with nobody in it, two shots in
    a row facing the same way in a dialogue (breaks the eyeline match)."""
    known = {member.id for member in cast.members()}
    problems = []
    for index, shot in enumerate(shots):
        if shot is None:
            continue
        missing = [ident for ident in shot.cast if ident not in known]
        if missing:
            problems.append(f"Shot {index + 1}: unknown character {', '.join(missing)}")
        if shot.kind in ("close_up", "reaction", "over_shoulder", "two_shot") and not shot.cast:
            problems.append(f"Shot {index + 1}: a {shot.kind.replace('_', ' ')} needs a character")
        if shot.kind == "two_shot" and len(shot.cast) < 2:
            problems.append(f"Shot {index + 1}: a two-shot needs two characters")
    for index in range(1, len(shots)):
        before, after = shots[index - 1], shots[index]
        if (before and after and before.look and before.look == after.look and before.look != "camera"
                and before.cast and after.cast and set(before.cast) != set(after.cast)):
            problems.append(f"Shots {index} and {index + 1}: different characters look the same way; in a "
                            "conversation they should face each other")
    return problems
