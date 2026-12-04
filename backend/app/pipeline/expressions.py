"""Character expressions: the design portrait with a smile, a laugh, a surprised face… (Character Studio).

LivePortrait (KwaiVGI, MIT code + weights, ~0.5 GB in LIVEPORTRAIT_DIR, scripts/setup_liveportrait.sh) WARPS the
portrait's own pixels from edited face keypoints — nothing is redrawn, so eye colour, goggles, glasses and freckles stay
exactly the design's. Trial (data/story-tests/liveportrait-trial, 2026-12-04, Zara/Juno/Ines/Asha/Tiko x 7): happy,
laugh, surprised clear on every character (Tiko too, with the human model); wink clear on realistic faces, a
half-squint on big cartoon eyes; sad/angry only slight (SUBTLE: warping cannot draw tears or deep frowns). DINOv2
identity ≥ 0.987 on all 35 edits vs 0.90 (SDXL masked repaint, Tiko's eyes turned green) and 0.54 (FLUX). ~0.13 s per
expression, 1.2 GB VRAM, ~10 s per character including the worker's start.

make(ident) → crop the face (YuNet box, else the mouth mark: Tiko) to LivePortrait's framing (CROP_SCALE × face,
lifted) → workers/expression_worker.py in ComfyUI's venv (torch) → paste back with LivePortrait's feathered mask, GATED
by where the expression changed the face vs a neutral round trip, so untouched eyes/lashes/hair keep the original's
sharp pixels (the 512 px output is softer than the 1024 portrait) → data/characters/expressions/<id>/<name>.png.
The studio sheet records each expression (strength, made). No InsightFace (non-commercial models) anywhere.
"""
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from ..config import settings
from ..files import atomic_output
from . import character_studio, face_id, visuals

log = logging.getLogger(__name__)

WORKER = Path(__file__).resolve().parents[2] / "workers" / "expression_worker.py"
WEIGHTS = ("base_models/appearance_feature_extractor.pth", "base_models/motion_extractor.pth",
           "base_models/warping_module.pth", "base_models/spade_generator.pth",
           "retargeting_models/stitching_retargeting_module.pth")
CROP_SCALE = 2.3    # crop side / face size (LivePortrait's own crop scale)
CROP_LIFT = 0.1     # crop centre moved up by this share of the side (forehead and hair in frame)
OUT_SIZE = 512
STRENGTHS = (0.5, 1.5)
GATE_FLOOR, GATE_RANGE = 3.0, 10.0  # mean |expression − neutral| (0-255) where pasting starts / is full

# name → label, LivePortrait controls (its own slider units), head pose change (pitch, yaw, roll in degrees)
PRESETS: dict[str, dict] = {
    "happy": {"label": "Happy", "controls": {"smile": 0.9}, "pose": (0, 0, 0)},
    "laugh": {"label": "Laughing", "controls": {"smile": 1.1, "mouth_open": 45, "eyebrow": 6}, "pose": (-3, 0, 0)},
    "surprised": {"label": "Surprised", "controls": {"eyebrow": 18, "mouth_open": 70, "pursing": 4},
                  "pose": (-2, 0, 0)},
    "wink": {"label": "Wink", "controls": {"wink": 22, "smile": 0.5}, "pose": (0, 0, 4)},
    "look_left": {"label": "Looks left", "controls": {"gaze_x": -18}, "pose": (0, -10, 0)},
    "look_right": {"label": "Looks right", "controls": {"gaze_x": 18}, "pose": (0, 10, 0)},
    # SUBTLE: only a slight change (warping cannot draw tears or deep frowns) — labelled so in the UI
    "sad": {"label": "Sad", "controls": {"smile": -0.3, "gaze_y": -10, "pursing": -6}, "pose": (6, 0, 0),
            "subtle": True},
    "angry": {"label": "Cross", "controls": {"eyebrow": -20, "smile": -0.3, "grin": 4}, "pose": (0, 0, 0),
              "subtle": True},
}


def root() -> Path:
    return settings.liveportrait_dir.expanduser()


def _python() -> Path:
    return settings.comfyui_dir.expanduser() / "venv/bin/python"


def available() -> str | None:
    """None when expressions can be made, else what is missing."""
    if not _python().is_file():
        return "Expressions need the ComfyUI venv (torch)"
    if not (root() / "lp/src/live_portrait_wrapper.py").is_file():
        return "LivePortrait is not installed: run scripts/setup_liveportrait.sh"
    missing = [name for name in WEIGHTS if not (root() / "weights/liveportrait" / name).is_file()]
    if missing:
        return f"LivePortrait weights missing ({len(missing)} files): run scripts/setup_liveportrait.sh"
    return None


def presets() -> list[dict]:
    return [{"name": name, "label": p["label"], "subtle": bool(p.get("subtle"))} for name, p in PRESETS.items()]


def folder(ident: str) -> Path:
    character_studio._sheet_path(ident)  # validates the id
    return settings.data_dir / "characters" / "expressions" / ident


def path(ident: str, name: str) -> Path:
    if name not in PRESETS:
        raise KeyError(name)
    return folder(ident) / f"{name}.png"


def edit_for(name: str, strength: float) -> dict:
    preset = PRESETS[name]
    return {"controls": {key: value * strength for key, value in preset["controls"].items()},
            "pose": [value * strength for value in preset["pose"]]}


def face_box(portrait: Image.Image, member) -> tuple[int, int, int]:
    """(x0, y0, side) of the square crop around the face, in portrait pixels (may reach past the edges)."""
    found = face_id.boxes(portrait)
    if found:
        x, y, w, h = max(found, key=lambda box: box[2] * box[3])
        size, cx, cy = max(w, h), x + w / 2, y + h / 2
    elif member.mouth:  # no human face for YuNet (Tiko, Rook): the marked mouth places and sizes the face
        mx, my, mw = member.mouth
        size = mw * portrait.width * 1.6
        cx, cy = mx * portrait.width, my * portrait.height - size * 0.25
    else:
        raise ValueError(f"No face found on {member.name}'s portrait and no mouth mark to place one")
    side = size * CROP_SCALE
    cy -= side * CROP_LIFT
    return int(round(cx - side / 2)), int(round(cy - side / 2)), int(round(side))


def _padded(image: np.ndarray, pad: int) -> np.ndarray:
    return np.pad(image, ((pad, pad), (pad, pad), (0, 0)), mode="edge")


def crop(portrait: Image.Image, box: tuple[int, int, int]) -> Image.Image:
    x0, y0, side = box
    big = _padded(np.asarray(portrait.convert("RGB")), side)
    return Image.fromarray(big[y0 + side:y0 + 2 * side, x0 + side:x0 + 2 * side]).resize((256, 256), Image.LANCZOS)


def _mask() -> np.ndarray:
    template = root() / "lp/src/utils/resources/mask_template.png"
    if template.is_file():
        return np.asarray(Image.open(template).convert("L").resize((OUT_SIZE, OUT_SIZE)), np.float32) / 255
    yy, xx = np.mgrid[0:OUT_SIZE, 0:OUT_SIZE] / OUT_SIZE - 0.5  # fallback: a soft ellipse
    return np.clip((0.42 - np.hypot(xx, yy * 0.9)) / 0.08, 0, 1).astype(np.float32)


def gate(expression: np.ndarray, neutral: np.ndarray) -> np.ndarray:
    """0..1 where the expression changed the face (vs LivePortrait's own neutral round trip), widened and feathered."""
    import cv2

    change = cv2.GaussianBlur(np.abs(expression - neutral).mean(axis=2), (0, 0), 4)
    weight = np.clip((change - GATE_FLOOR) / GATE_RANGE, 0, 1)
    weight = cv2.GaussianBlur(cv2.dilate(weight, np.ones((9, 9), np.uint8)), (0, 0), 6)
    return np.clip(weight * 1.5, 0, 1)


def paste(portrait: Image.Image, box: tuple[int, int, int], expression: Image.Image,
          neutral: Image.Image) -> Image.Image:
    """The edited face back into the portrait: LivePortrait's mask × the change gate, at the crop's size."""
    import cv2

    x0, y0, side = box
    edited = np.asarray(expression.convert("RGB").resize((OUT_SIZE, OUT_SIZE)), np.float32)
    alpha = _mask() * gate(edited, np.asarray(neutral.convert("RGB").resize((OUT_SIZE, OUT_SIZE)), np.float32))
    edited = cv2.resize(edited, (side, side), interpolation=cv2.INTER_CUBIC)
    alpha = cv2.resize(alpha, (side, side), interpolation=cv2.INTER_LINEAR)
    base = _padded(np.asarray(portrait.convert("RGB"), np.float32), side)
    layer, weight = base.copy(), np.zeros(base.shape[:2], np.float32)
    layer[y0 + side:y0 + 2 * side, x0 + side:x0 + 2 * side] = edited
    weight[y0 + side:y0 + 2 * side, x0 + side:x0 + 2 * side] = alpha
    out = layer * weight[..., None] + base * (1 - weight[..., None])
    height, width = portrait.height, portrait.width
    return Image.fromarray(out[side:side + height, side:side + width].clip(0, 255).astype(np.uint8))


def run_worker(job: Path) -> dict:
    """The LivePortrait worker in ComfyUI's venv; returns its summary. Tests replace this."""
    environment = dict(os.environ)
    environment.pop("LD_LIBRARY_PATH", None)  # ClipForge's CUDA 12 Whisper wheels broke its cuDNN (seen via dev.sh)
    result = subprocess.run([str(_python()), str(WORKER), str(root()), str(job)], capture_output=True, text=True,
                            timeout=600, env=environment)
    done = [line for line in result.stdout.splitlines() if line.startswith("EXPRESSIONS_DONE")]
    if result.returncode != 0 or not done:
        raise RuntimeError(f"LivePortrait failed: {(result.stderr or result.stdout).strip()[-400:]}")
    return json.loads(done[-1].split(" ", 1)[1])


def make(ident: str, names: list[str] | None = None, strength: float = 1.0) -> dict:
    """Make (or re-make) expressions of a design character's portrait; returns the studio sheet."""
    problem = available()
    if problem:
        raise ValueError(problem)
    member = character_studio._design(ident)
    names = list(dict.fromkeys(names or PRESETS))
    unknown = [name for name in names if name not in PRESETS]
    if unknown:
        raise ValueError(f"Unknown expression: {', '.join(unknown)}")
    if not STRENGTHS[0] <= strength <= STRENGTHS[1]:
        raise ValueError(f"Strength must be between {STRENGTHS[0]} and {STRENGTHS[1]}")
    portrait = Image.open(visuals.image_path(member.images[1])).convert("RGB")
    box = face_box(portrait, member)
    target = folder(ident)
    target.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with TemporaryDirectory() as work:
        work = Path(work)
        crop(portrait, box).save(work / "crop.png")
        job = {"items": [{"crop": str(work / "crop.png"), "out_dir": str(work / "out"),
                          "edits": {name: edit_for(name, strength) for name in names}}]}
        (work / "job.json").write_text(json.dumps(job), encoding="utf-8")
        summary = run_worker(work / "job.json")
        neutral = Image.open(work / "out" / "neutral.png")
        for name in names:
            with atomic_output(path(ident, name)) as staged:
                paste(portrait, box, Image.open(work / "out" / f"{name}.png"), neutral).save(staged, format="PNG")
    record = character_studio.sheet(ident)
    made = record.get("expressions") or {}
    for name in names:
        made[name] = {"strength": round(strength, 2), "made": round(time.time())}
    record["expressions"] = {name: made[name] for name in PRESETS if name in made}
    record["expressions_portrait"] = member.images[1]
    log.info("Expressions for %s: %d in %.1f s (worker %s)", ident, len(names), time.time() - started, summary)
    return character_studio._save_sheet(record)


def forget(ident: str) -> None:
    shutil.rmtree(folder(ident), ignore_errors=True)
