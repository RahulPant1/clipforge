"""Text that a video model invented: S2V drew fake subtitle glyphs under Tiko in "Cake Chaos" (its training videos carry
burned-in subtitles; at cfg 1 the negative prompt "subtitles, text" has no effect).

PP-OCRv4 text DETECTION only (PaddleOCR, Apache-2.0; the det model from the rapidocr-onnxruntime 1.4.4 wheel, 4.7 MB in
data/models — the package itself is not installed: it would replace ClipForge's OpenCV 5 with opencv-python 4) on
onnxruntime, CPU. A probability map → threshold → boxes. new_text() samples a clip and reports the largest share of a
frame covered by text boxes that are NOT in the still (a sign painted on the set is not invented text).
"""
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from ..config import settings

# RapidOCR 1.4.4's own settings for this model (config.yaml): mean/std 0.5, shortest side >= 736, pixel threshold 0.3,
# dilation, and a box kept only when its mean probability >= 0.5. With ImageNet normalisation and a longest-side cap the
# real subtitle was MISSED and eyes were hit.
SIDE = 736
THRESHOLD = 0.3
BOX_SCORE = 0.5
MIN_BOX = 0.0008  # boxes smaller than this share of the frame are noise (fur, sparkles)
LINE_ASPECT = 5.0  # a line of text is long and thin: Cake Chaos' fake subtitle ~16:1; eye/nose hits were 2-4:1
SAMPLES = 8
_lock = threading.Lock()
_session = None


def _model_path() -> Path:
    return settings.data_dir / "models" / "ppocr-v4-det.onnx"


def available() -> bool:
    return _model_path().is_file()


def _load():
    """The ONNX session. Replaced in tests."""
    global _session
    with _lock:
        if _session is None:
            import onnxruntime

            _session = onnxruntime.InferenceSession(str(_model_path()), providers=["CPUExecutionProvider"])
    return _session


def boxes(image: Image.Image) -> list[tuple[float, float, float, float]]:
    """Text-line boxes as fractions of the image (x0, y0, x1, y1): long thin regions the detector is sure about."""
    import cv2

    rgb = np.asarray(image.convert("RGB"))
    height, width = rgb.shape[:2]
    scale = max(1.0, SIDE / min(height, width))
    size_h, size_w = (max(32, round(v * scale / 32) * 32) for v in (height, width))
    array = (cv2.resize(rgb, (size_w, size_h)).astype(np.float32) / 255 - 0.5) / 0.5
    probability = _load().run(None, {"x": array.transpose(2, 0, 1)[None]})[0][0, 0]
    mask = cv2.dilate((probability > THRESHOLD).astype(np.uint8), np.ones((2, 2), np.uint8))
    found = []
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w * h / (size_w * size_h) < MIN_BOX or w < LINE_ASPECT * h:
            continue
        inside = mask[y:y + h, x:x + w] > 0
        if float(probability[y:y + h, x:x + w][inside].mean()) >= BOX_SCORE:
            found.append((x / size_w, y / size_h, (x + w) / size_w, (y + h) / size_h))
    return found


def _overlaps(box, others) -> bool:
    return any(min(box[2], o[2]) > max(box[0], o[0]) and min(box[3], o[3]) > max(box[1], o[1]) for o in others)


def new_text(clip: Path, still: Image.Image | None = None, samples: int = SAMPLES) -> float:
    """Largest share of a sampled frame covered by text boxes that the still does not have (0 = none)."""
    from . import identity

    frames = identity._frames(clip, samples)
    if not frames:
        return 0.0
    known = []
    if still is not None:
        from PIL import ImageOps

        known = boxes(ImageOps.fit(still.convert("RGB"), frames[0].size, Image.LANCZOS))
    worst = 0.0
    for frame in frames:
        invented = [b for b in boxes(frame) if not _overlaps(b, known)]
        worst = max(worst, sum((b[2] - b[0]) * (b[3] - b[1]) for b in invented))
    return round(worst, 4)
