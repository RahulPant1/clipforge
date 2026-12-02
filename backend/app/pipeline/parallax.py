"""Depth parallax: a still becomes a 2.5D camera move (near things move more than far ones).

depth_map() runs workers/depth_worker.py (Depth Anything V2 Small, Apache-2.0) in ComfyUI's venv on CPU and
caches <image>.depth.png next to the still. render() warps the still per frame with cv2.remap: a gentle dolly
(scale grows with nearness) plus a small sideways drift (offset grows with nearness), both on a cosine cycle so
the clip loops without a jump (visuals.save loops short B-roll). The depth is blurred first so edges stretch
softly instead of tearing; amounts stay small (AMOUNT of the width) because a single image has no pixels behind
the subject.
"""
import logging
import subprocess
from pathlib import Path

import numpy as np

from ..config import settings

log = logging.getLogger(__name__)

AMOUNT = 0.025  # sideways drift of the nearest plane, share of the width
DOLLY = 0.06  # extra scale of the nearest plane at the peak of the move
MARGIN = 1.08  # render from a slightly larger canvas so the warp never reveals an edge
WORKER = Path(__file__).resolve().parents[2] / "workers/depth_worker.py"


def model_dir() -> Path:
    return settings.data_dir / "models/depth-anything-v2-small"


def available() -> str | None:
    """None when depth maps can be made, else what is missing."""
    python = settings.comfyui_dir.expanduser() / "venv/bin/python"
    if not python.is_file():
        return "Depth parallax needs the ComfyUI venv (torch + transformers)"
    if not (model_dir() / "model.safetensors").is_file():
        return "Depth parallax needs Depth Anything V2 Small in data/models/depth-anything-v2-small"
    return None


def depth_map(image: Path) -> Path:
    cached = image.with_suffix(".depth.png")
    if cached.is_file() and cached.stat().st_mtime >= image.stat().st_mtime:
        return cached
    missing = available()
    if missing:
        raise RuntimeError(missing)
    python = settings.comfyui_dir.expanduser() / "venv/bin/python"
    result = subprocess.run([str(python), str(WORKER), str(model_dir()), str(image), str(cached)],
                            capture_output=True, text=True, timeout=180, env={"PATH": "/usr/bin:/bin",
                                                                              "CUDA_VISIBLE_DEVICES": "",
                                                                              "HF_HUB_OFFLINE": "1"})
    if result.returncode or "DEPTH_DONE" not in result.stdout:
        raise RuntimeError(f"Depth map failed: {(result.stderr or result.stdout)[-400:]}")
    return cached


def _fit(array, size, interpolation):
    """Centre-crop to the output aspect, then resize to size * MARGIN."""
    import cv2

    height, width = array.shape[:2]
    target = size[0] / size[1]
    if width / height > target:
        crop = round(height * target)
        array = array[:, (width - crop) // 2:(width - crop) // 2 + crop]
    else:
        crop = round(width / target)
        array = array[(height - crop) // 2:(height - crop) // 2 + crop]
    return cv2.resize(array, (round(size[0] * MARGIN), round(size[1] * MARGIN)), interpolation=interpolation)


def render(image: Path, depth: Path, output: Path, *, frames: int = 192, size: tuple[int, int] = (720, 1280),
           amount: float = AMOUNT, dolly: float = DOLLY) -> None:
    import cv2

    picture = _fit(cv2.imread(str(image)), size, cv2.INTER_LANCZOS4)
    near = cv2.imread(str(depth), cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535.0
    near = _fit(near, size, cv2.INTER_LINEAR)
    near = cv2.GaussianBlur(near, (0, 0), sigmaX=size[0] * 0.01)
    height, width = picture.shape[:2]
    out_w, out_h = size
    ys, xs = np.mgrid[0:out_h, 0:out_w].astype(np.float32)
    left, top = (width - out_w) / 2, (height - out_h) / 2
    xs += left
    ys += top
    cx, cy = width / 2, height / 2
    row, column = round(top), round(left)
    depth_here = near[row:row + out_h, column:column + out_w]
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s",
               f"{out_w}x{out_h}", "-r", "24", "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as encoder:
        try:
            for index in range(frames):
                angle = 2 * np.pi * index / frames
                push = (1 - np.cos(angle)) / 2  # 0 → 1 → 0: loops without a jump
                drift = np.sin(angle)
                scale = 1 + dolly * push * (0.25 + depth_here)
                map_x = cx + (xs - cx) / scale - drift * amount * out_w * (depth_here - 0.5)
                map_y = cy + (ys - cy) / scale
                frame = cv2.remap(picture, map_x.astype(np.float32), map_y.astype(np.float32), cv2.INTER_LINEAR,
                                  borderMode=cv2.BORDER_REFLECT)
                encoder.stdin.write(frame.tobytes())
        finally:
            encoder.stdin.close()
        if encoder.wait(timeout=120):
            raise RuntimeError(f"Parallax encode failed: {encoder.stderr.read().decode(errors='replace')[-300:]}")
