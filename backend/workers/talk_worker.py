"""Voice-driven lips (and blinks) on a talking shot's own frames with LivePortrait (KwaiVGI, MIT code + weights).

Runs in ComfyUI's venv (it has torch), never imported by ClipForge:
    <comfy venv>/bin/python workers/talk_worker.py <liveportrait dir> <job.json>
job.json = {"items": [{"crops": ["<256x256 png>", ...], "reference": "<256x256 png>", "out_dir": "<folder>",
                       "open_max": 80, "frames": [{"open": 0..1, "blink": 0..1}, ...]}]}
Writes <out_dir>/<k>.png (the frame's face with the new lips/eyes) and <out_dir>/n<k>.png (the frame's own round
trip, for the paste-back gate), 512x512 each. Prints "TALK_PROGRESS <done> <total>" as it goes and "TALK_DONE {…}".

Per frame: the frame's own keypoints (so the motion clip's head, pose and expression stay), but the LIP keypoints
(LivePortrait's lip set 6, 12, 14, 17, 19, 20) are taken from the reference face — the still the shot was animated
from, mouth as designed — so whatever the motion model did to the mouth is undone; then the mouth is opened by the
voice (LivePortrait's own mouth-open edit, lip_variation_three) and the eyes closed for a blink. Pixels are warped
from the frame itself, never painted.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import expression_worker as ew  # noqa: E402  (the LivePortrait edits and loader, same venv)

LIPS = [6, 12, 14, 17, 19, 20]
OPEN_MAX = 80.0   # mouth_open at full voice, LivePortrait slider units (laugh preset 45, surprised 70)
BLINK_MAX = 14.0  # eye-close amount at the bottom of a blink
BATCH = 4  # 8 frames peaked at 4.1 GB (ComfyUI may still hold its models); 4 ≈ 2.5 GB


def blink(v, delta):  # the eye part of gradio_pipeline's eyeball_direction (y only), v > 0 = closing
    delta[0, 11, 1] += v * 0.001
    delta[0, 13, 1] += v * -0.0003
    delta[0, 15, 1] += v * 0.001
    delta[0, 16, 1] += v * -0.0003
    return delta


def _load(lp, paths: list[str]) -> torch.Tensor:
    return torch.cat([lp.prepare_source(np.asarray(Image.open(path).convert("RGB").resize((256, 256))))
                      for path in paths])


def run_item(lp, item: dict, progress) -> int:
    out_dir = Path(item["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    open_max = float(item.get("open_max", OPEN_MAX))
    crops, controls = item["crops"], item["frames"]
    with torch.no_grad():
        lips = lp.get_kp_info(_load(lp, [item["reference"]]))["exp"][:, LIPS, :].clone()
        for first in range(0, len(crops), BATCH):
            ks = range(first, min(first + BATCH, len(crops)))
            source = _load(lp, [crops[k] for k in ks])
            info = lp.get_kp_info(source)
            feature = lp.extract_feature_3d(source)
            x_s = lp.transform_keypoint(info)
            exp = info["exp"].clone()
            exp[:, LIPS, :] = lips
            for row, k in enumerate(ks):  # the edits write sample 0 of a delta: apply them one sample at a time
                one = exp[row:row + 1]
                opening = float(controls[k].get("open", 0))
                if opening > 0:
                    one = ew.mouth_open(opening * open_max, one)
                closing = float(controls[k].get("blink", 0))
                if closing > 0:
                    one = blink(closing * BLINK_MAX, one)
                exp[row:row + 1] = one
            x_d = lp.transform_keypoint({**info, "exp": exp})  # same pose and shift: only the face changes
            out = lp.parse_output(lp.warp_decode(feature, x_s, lp.stitching(x_s, x_d))["out"])
            neutral = lp.parse_output(lp.warp_decode(feature, x_s, lp.stitching(x_s, x_s))["out"])
            for row, k in enumerate(ks):
                Image.fromarray(out[row]).save(out_dir / f"{k}.png", compress_level=1)
                Image.fromarray(neutral[row]).save(out_dir / f"n{k}.png", compress_level=1)
            progress(len(ks))
    return len(crops)


def main(root: str, job_path: str) -> None:
    started = time.time()
    lp, _ = ew.load(Path(root))
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    total, done = sum(len(item["crops"]) for item in job["items"]), [0]
    loaded = time.time()

    def progress(count: int) -> None:
        done[0] += count
        print(f"TALK_PROGRESS {done[0]} {total}", flush=True)

    count = sum(run_item(lp, item, progress) for item in job["items"])
    peak = round(torch.cuda.max_memory_allocated() / 2**20) if torch.cuda.is_available() else 0
    print("TALK_DONE", json.dumps({"frames": count, "seconds": round(time.time() - started, 1),
                                   "load_seconds": round(loaded - started, 1), "peak_mib": peak}))


if __name__ == "__main__":
    main(*sys.argv[1:3])
