"""Trial: which LTX setup keeps small characters on model in a wide shot (roadmap item 4).

LTX's first pass is 256x448, so a character in a wide is ~30 px high in the face; the upscaler + refine pass then
invent detail and re-draw them (Rhyme Time: Zara's goggles and shirt changed). Renders ONE new-pipeline wide still
(2x design sheets, light match, the story's own set) with several setups in one ComfyUI session and reports, per
setup: time, motion beyond a camera move (how much the characters act), and identity.drift() per character.

    python benchmarks/wide_motion_trial.py --story data/story-tests/s2v-story-1 --out data/story-tests/wide-trial
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from app.models import Shot  # noqa: E402
from app.pipeline import animate, composite, identity, visuals  # noqa: E402

SETUPS = {  # name → (first-pass size, upscale, refine)
    "current_256_up_refine": ((256, 448), True, True),
    "256_up_norefine": ((256, 448), True, False),
    "384_up_refine": ((384, 672), True, True),
    "512_single": ((512, 896), False, False),
}


def motion(video: Path) -> float:
    """Mean frame-to-frame change after removing a global camera move (ECC affine), at 180x320."""
    import cv2

    capture, frames = cv2.VideoCapture(str(video)), []
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(cv2.resize(frame, (180, 320)), cv2.COLOR_BGR2GRAY).astype(np.float32))
    values = []
    for a, b in zip(frames, frames[1:], strict=False):
        warp = np.eye(2, 3, dtype=np.float32)
        try:
            _, warp = cv2.findTransformECC(a, b, warp, cv2.MOTION_AFFINE,
                                           (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 50, 1e-4))
            aligned = cv2.warpAffine(b, warp, (180, 320), flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP)
            values.append(float(np.abs(aligned[20:-20, 20:-20] - a[20:-20, 20:-20]).mean()))
        except cv2.error:
            pass
    return round(float(np.mean(values)), 2) if values else 0.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=2.5)
    parser.add_argument("--seed", type=int, default=7300)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    planned = json.loads((args.story / "story.json").read_text())
    shot = Shot.model_validate({**planned["shots"][0], "kind": "two_shot"})
    set_id = next(iter(planned["sets"].values()))
    boxes = {}
    with Image.open(visuals.image_path(set_id)) as picture:
        still = composite.compose(composite.set_view(picture, shot), shot, boxes=boxes)
    still.save(args.out / "still.png")
    prompt = (planned["prompts"][0].rstrip(". ") + ". the two friends talk and react to each other, small natural "
              "gestures, head turns, blinking; keep the exact same characters, clothes and place")
    frames = animate.frames_for(args.seconds, "ltx")
    report = {}
    with visuals._server(video=True) as (session, base):
        upload = animate._upload(session, base, still, "wide-still.png")
        for name, (size, upscale, refine) in SETUPS.items():
            began = time.monotonic()
            graph = animate.ltx_graph(upload, animate.motion_prompt(prompt), args.seed, frames, size,
                                      upscale=upscale, refine=refine)
            video = visuals._run_graph(session, base, graph, output="13", timeout=1800, limit=200 * 2**20)
            path = args.out / f"{name}.mp4"
            path.write_bytes(video)
            report[name] = {"seconds": round(time.monotonic() - began, 1), "motion": motion(path),
                            "identity_min": identity.drift(path, still, boxes, samples=8)}
            print(name, report[name], flush=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
