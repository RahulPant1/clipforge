"""Facial expressions for character portraits with LivePortrait (KwaiVGI, MIT code + weights).

Runs in ComfyUI's venv (it has torch), never imported by ClipForge:
    <comfy venv>/bin/python workers/expression_worker.py <liveportrait dir> <job.json>
job.json = {"items": [{"crop": "<256x256 png>", "out_dir": "<folder>",
                       "edits": {"<name>": {"controls": {"smile": 0.9, ...}, "pose": [pitch, yaw, roll]}}}]}
Writes <out_dir>/neutral.png (the round trip, for the paste-back diff) and <out_dir>/<name>.png, 512x512 each.

Controls are LivePortrait's own image-retargeting edits of the implicit keypoints (its
gradio_pipeline.update_delta_new_*, copied below because that module imports gradio). No InsightFace
(non-commercial models): the caller crops the face.
The pixels are warped, never redrawn, so the design (eye colour, goggles, freckles) stays exactly the same.
"""
import json
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from PIL import Image


# ------------------------------------------ from LivePortrait src/gradio_pipeline.py (MIT, KwaiVGI), unchanged maths
def eyeball_direction(x, y, delta):
    if x > 0:
        delta[0, 11, 0] += x * 0.0007
        delta[0, 15, 0] += x * 0.001
    else:
        delta[0, 11, 0] += x * 0.001
        delta[0, 15, 0] += x * 0.0007
    delta[0, 11, 1] += y * -0.001
    delta[0, 15, 1] += y * -0.001
    blink = -y / 2.
    delta[0, 11, 1] += blink * -0.001
    delta[0, 13, 1] += blink * 0.0003
    delta[0, 15, 1] += blink * -0.001
    delta[0, 16, 1] += blink * 0.0003
    return delta


def smile(v, delta):
    delta[0, 20, 1] += v * -0.01
    delta[0, 14, 1] += v * -0.02
    delta[0, 17, 1] += v * 0.0065
    delta[0, 17, 2] += v * 0.003
    delta[0, 13, 1] += v * -0.00275
    delta[0, 16, 1] += v * -0.00275
    delta[0, 3, 1] += v * -0.0035
    delta[0, 7, 1] += v * -0.0035
    return delta


def wink(v, delta):
    delta[0, 11, 1] += v * 0.001
    delta[0, 13, 1] += v * -0.0003
    delta[0, 17, 0] += v * 0.0003
    delta[0, 17, 1] += v * 0.0003
    delta[0, 3, 1] += v * -0.0003
    return delta


def eyebrow(v, delta):
    if v > 0:
        delta[0, 1, 1] += v * 0.001
        delta[0, 2, 1] += v * -0.001
    else:
        delta[0, 1, 0] += v * -0.001
        delta[0, 2, 0] += v * 0.001
        delta[0, 1, 1] += v * 0.0003
        delta[0, 2, 1] += v * -0.0003
    return delta


def pursing(v, delta):  # lip_variation_one
    delta[0, 14, 1] += v * 0.001
    delta[0, 3, 1] += v * -0.0005
    delta[0, 7, 1] += v * -0.0005
    delta[0, 17, 2] += v * -0.0005
    return delta


def grin(v, delta):  # lip_variation_two
    delta[0, 20, 2] += v * -0.001
    delta[0, 20, 1] += v * -0.001
    delta[0, 14, 1] += v * -0.001
    return delta


def mouth_open(v, delta):  # lip_variation_three
    delta[0, 19, 1] += v * 0.001
    delta[0, 19, 2] += v * 0.0001
    delta[0, 17, 1] += v * -0.0001
    return delta
# -------------------------------------------------------------------------------------------------------------------


def eyes(v, delta):  # both eyelids, v > 0 = closing (the blink in talk_worker.py; ~14 = shut)
    delta[0, 11, 1] += v * 0.001
    delta[0, 13, 1] += v * -0.0003
    delta[0, 15, 1] += v * 0.001
    delta[0, 16, 1] += v * -0.0003
    return delta


EDITS = {"smile": smile, "wink": wink, "eyebrow": eyebrow, "pursing": pursing, "grin": grin, "mouth_open": mouth_open,
         "eyes": eyes}


def load(root: Path):
    sys.modules.setdefault("cv2", types.ModuleType("cv2"))  # the wrapper only resizes with it; crops arrive at 256
    sys.path.insert(0, str(root / "lp"))
    from src.live_portrait_wrapper import LivePortraitWrapper
    from src.utils.camera import get_rotation_matrix

    weights = root / "weights/liveportrait"
    config = SimpleNamespace(
        device_id=0, flag_do_torch_compile=False, flag_force_cpu=not torch.cuda.is_available(),
        flag_use_half_precision=torch.cuda.is_available(), input_shape=(256, 256),
        models_config=str(root / "lp/src/config/models.yaml"),
        checkpoint_F=str(weights / "base_models/appearance_feature_extractor.pth"),
        checkpoint_M=str(weights / "base_models/motion_extractor.pth"),
        checkpoint_W=str(weights / "base_models/warping_module.pth"),
        checkpoint_G=str(weights / "base_models/spade_generator.pth"),
        checkpoint_S=str(weights / "retargeting_models/stitching_retargeting_module.pth"))
    return LivePortraitWrapper(config), get_rotation_matrix


def run_item(lp, rotation, item: dict) -> int:
    out_dir = Path(item["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    source = lp.prepare_source(np.asarray(Image.open(item["crop"]).convert("RGB").resize((256, 256))))
    info = lp.get_kp_info(source)
    feature = lp.extract_feature_3d(source)
    x_s = lp.transform_keypoint(info)
    R_s = rotation(info["pitch"], info["yaw"], info["roll"])
    edits = {"neutral": {"controls": {}, "pose": [0, 0, 0]}, **item["edits"]}
    for name, edit in edits.items():
        with torch.no_grad():
            delta = info["exp"].clone()
            controls = edit.get("controls", {})
            for key, fn in EDITS.items():
                if controls.get(key):
                    delta = fn(float(controls[key]), delta)
            if controls.get("gaze_x") or controls.get("gaze_y"):
                delta = eyeball_direction(float(controls.get("gaze_x", 0)), float(controls.get("gaze_y", 0)), delta)
            pitch, yaw, roll = (float(v) for v in edit.get("pose", [0, 0, 0]))
            R_d = rotation(info["pitch"] + pitch, info["yaw"] + yaw, info["roll"] + roll)
            x_d = info["scale"] * (info["kp"] @ ((R_d @ R_s.permute(0, 2, 1)) @ R_s) + delta) + info["t"]
            x_d = lp.stitching(x_s, x_d)
            out = lp.parse_output(lp.warp_decode(feature, x_s, x_d)["out"])[0]
        Image.fromarray(out).save(out_dir / f"{name}.png")
    return len(edits)


def main(root: str, job_path: str) -> None:
    started = time.time()
    lp, rotation = load(Path(root))
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    count = sum(run_item(lp, rotation, item) for item in job["items"])
    peak = round(torch.cuda.max_memory_allocated() / 2**20) if torch.cuda.is_available() else 0
    print("EXPRESSIONS_DONE", json.dumps({"images": count, "seconds": round(time.time() - started, 1),
                                          "peak_mib": peak}))


if __name__ == "__main__":
    main(*sys.argv[1:3])
