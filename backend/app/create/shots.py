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
import uuid
from pathlib import Path

from ..models import FaceRef, Shot, StoryboardScene, VisualPrompt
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
    if len(shot.cast) >= 2 and shot.kind in ("two_shot", "wide", "establishing"):
        names = [cast.get(ident).name for ident in shot.cast]
        parts.append(f"{names[0]} on the left, {names[1]} on the right, facing each other")
    if shot.action.strip():
        parts.append(shot.action.strip().rstrip("."))
    if shot.props:  # drawn shots get them in words; design shots get the story's cut-outs (composite.py)
        parts.append("with " + " and ".join(text.strip().rstrip(".") for text in shot.props) + " in view")
    if shot.location.strip():
        parts.append(f"in {shot.location.strip().rstrip('.')}")
    return ", ".join(parts)


def prompt(shot: Shot) -> str:
    return cast.shot_prompt(shot.cast, action_text(shot))


def visual_prompt(shot: Shot, *, aspect: str = "portrait", seed: int | None = None,
                  reference_image: str | None = None) -> VisualPrompt:
    """A lone human character's portrait goes to the face adapter (identity_image). The portrait is never the
    img2img start image: at denoise 0.65 that copies its head-and-shoulders layout into every shot. Animated cast
    get text only — the adapter did not hold their designs at a late start (ipadapter_trial). reference_image =
    the draft's own continuity image, unchanged."""
    humans = [ident for ident in shot.cast if cast.get(ident).kind == "human"]
    # One identity per image: with two people in frame the adapter put the same face on both (story_e2e run 1).
    alone = len(shot.cast) == 1 and len(humans) == 1
    # Two or more humans: a per-face pass instead, matched to cast order = screen order left to right.
    faces = []
    if len(humans) >= 2 and len(humans) == len(shot.cast):
        for ident in shot.cast:
            portrait = cast.reference([ident])
            if portrait:
                member = cast.get(ident)
                faces.append(FaceRef(portrait=portrait, prompt=f"{cast.style_prompt(member)}, close-up of the face "
                                                              f"of {member.description}"[:600]))
        if len(faces) != len(humans):
            faces = []
    outfit = cast.outfit_reference(cast.get(humans[0])) if alone else None
    return VisualPrompt(prompt=prompt(shot)[:1000], aspect=aspect, seed=seed, reference_image=reference_image,
                        identity_image=cast.reference(humans) if alone else None, faces=faces, outfit_image=outfit)


def qa_kind(shot: Shot | None) -> str:
    if shot is None:
        return "any"
    if shot.render == "still":
        return "still"
    if shot.render == "ltx":  # AI motion (LTX or Wan) moves more than live action: its own bands
        return "ai_reaction" if shot.kind == "reaction" else "ai_speaking" if shot.speaker else "ai"
    if shot.kind == "reaction":
        return "reaction"
    if shot.speaker and shot.kind in ("close_up", "over_shoulder", "two_shot"):
        return "speaking"
    if shot.kind in ("establishing", "wide"):
        return "establishing"
    return "insert" if shot.kind == "insert" else "any"


def portraits(shot: Shot | None) -> dict[str, Path] | None:
    """Human cast in the shot → their portrait file, for the shot QA cast check (animated faces: not measured)."""
    if shot is None:
        return None
    found = {}
    for ident in shot.cast:
        try:
            member = cast.get(ident)
            if member.kind == "human" and member.images:
                found[ident] = visuals.image_path(member.images[0])
        except KeyError:
            continue
    return found or None


def _designed(shot: Shot) -> bool:
    """All design characters (composite.py): their eyeline is set by mirroring the design, and measuring it is
    noise on these near-frontal faces — a still Zara close-up read +0.12 and -0.12 on alternate samples."""
    try:
        return bool(shot.cast) and all(cast.get(ident).design for ident in shot.cast)
    except KeyError:
        return False


def qa_inputs(shots: list[Shot | None]) -> tuple[list[str], list[str | None], list[Path | None]]:
    """(kinds, looks, references) for shot_qa.score_cut, one per scene (portraits() gives the cast check)."""
    kinds = [qa_kind(shot) for shot in shots]
    looks = [shot.look if shot and shot.look in ("screen_left", "screen_right") and not _designed(shot) else None
             for shot in shots]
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


def head_turn(image: Path) -> float | None:
    """Head turn of the largest face (+ = toward image-right, reframe.head_turn); None without landmarks."""
    import cv2

    from ..pipeline.reframe import get_detector

    frame = cv2.imread(str(image))
    if frame is None:
        return None
    faces = get_detector().detect(frame)
    faces = [face for face in faces if len(face) > 5]
    if not faces:
        return None
    return float(max(faces, key=lambda face: face[1])[5])


def match_eyeline(image_id: str, shot: Shot | None) -> tuple[str, float | None, bool]:
    """Mirror a generated still whose head turns the wrong way for the planned look (screen_left/right).
    Image models mostly ignore "looking toward screen left"; a mirror fixes the cut for free (text in the frame
    would read backwards, so storyboard stills only). → (image id to use, measured turn, mirrored)."""
    if shot is None or shot.look not in ("screen_left", "screen_right"):
        return image_id, None, False
    from .shot_qa import LOOK_MIN

    try:
        turn = head_turn(visuals.image_path(image_id))
    except (KeyError, RuntimeError):
        return image_id, None, False
    wanted = 1 if shot.look == "screen_right" else -1
    if turn is None or turn * wanted >= 0 or abs(turn) < LOOK_MIN:
        return image_id, turn, False
    from PIL import Image, ImageOps

    from ..files import atomic_output

    ident = uuid.uuid4().hex
    with Image.open(visuals.image_path(image_id)) as source, atomic_output(visuals._root() / f"{ident}.png") as out:
        ImageOps.mirror(source).save(out, format="PNG")
    return ident, turn, True


FACE_SHOTS = ("close_up", "over_shoulder", "reaction", "two_shot")


OUTPUT = {"portrait": (720, 1280), "landscape": (1280, 720)}  # script_short frame sizes


def judge(image_id: str, shot: Shot | None, aspect: str = "portrait") -> dict:
    """Best-of-N verdict for one generated still: mirror it if the head turns the wrong way, then check the cast
    face (face_id.CAST_MATCH vs the portrait) and the eyeline (head turn toward the planned side ≥ LOOK_MIN).
    A face shot of a human with no detectable face fails (it is the wrong picture). Unmeasurable parts (no model,
    animated cast) count as passed. → {"id" (maybe mirrored), "passed", "score", "checks"}."""
    from . import face_id
    from .shot_qa import LOOK_MIN

    if shot is None:
        return {"id": image_id, "passed": True, "score": 0.0, "checks": {}}
    image_id, turn, mirrored = match_eyeline(image_id, shot)
    checks, score, passed = {"mirrored": mirrored}, 0.0, True
    expected = portraits(shot)
    if expected:
        best, ok = face_id.image_match(visuals.image_path(image_id), expected, OUTPUT.get(aspect))
        checks["cast"] = best
        if ok is not None:
            passed &= ok
            score += min(best.values())
    if shot.look in ("screen_left", "screen_right"):
        if mirrored:
            turn = -turn
        wanted = 1 if shot.look == "screen_right" else -1
        checks["turn"] = None if turn is None else round(turn, 3)
        humans_in_face_shot = expected and shot.kind in FACE_SHOTS
        if turn is not None:
            ok = turn * wanted >= LOOK_MIN
            passed &= ok
            score += max(-0.3, min(0.3, turn * wanted))
        elif humans_in_face_shot and face_id.available():
            passed = False
    return {"id": image_id, "passed": bool(passed), "score": round(score, 3), "checks": checks}


def best_of(images: list[VisualPrompt], specs: list[Shot | None], *, attempts: int | None = None, progress=None):
    """visuals.generate with shots.judge as the best-of-N gate (settings.shot_attempts)."""
    from ..config import settings

    return visuals.generate(images, progress=progress, attempts=attempts or settings.shot_attempts,
                            judge=lambda index, result: judge(result["id"], specs[index], images[index].aspect))
