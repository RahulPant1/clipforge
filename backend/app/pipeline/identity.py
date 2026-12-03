"""Is it still the same character? Appearance similarity for animated (design) characters, on the CPU.

SFace (face_id.py) only reads human faces; it found nothing on Tiko or Rook and calls cartoon faces unreliable.
Design characters are composed from their sheet's own pixels (composite.py), so the composed still IS the design: a
shot keeps its character when each character's crop in the animated frames still looks like the same crop of the
still. DINOv2-small (Meta, Apache-2.0; the onnx-community ONNX export, 88 MB in data/models, fetched once) embeds each
crop; cosine similarity of the image tokens (CLS) is the score.

  embed(image)                 → unit vector (crop padded to a square on grey, 224 px, ImageNet normalisation)
  similarity(a, b)             → cosine of two images
  drift(video, still, boxes)   → per character: the LOWEST similarity of its box over sampled frames vs the still
                                 (boxes = composite.compose()'s character boxes, fractions of the frame)
Calibration (see benchmarks/identity_calibrate.py and CLAUDE.md): thresholds come from measured shots, not guesses.
"""
import logging
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from ..config import settings
from ..files import atomic_output

log = logging.getLogger(__name__)

URL = "https://huggingface.co/onnx-community/dinov2-small/resolve/main/onnx/model.onnx"
SIZE = 224
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
SAMPLES = 6  # frames sampled per shot for drift()
_lock = threading.Lock()
_session = None


def _model_path() -> Path:
    return settings.data_dir / "models" / "dinov2-small.onnx"


def _load():
    """The ONNX session (downloaded once). Replaced in tests."""
    global _session
    with _lock:
        if _session is None:
            import onnxruntime

            path = _model_path()
            if not path.is_file():
                import urllib.request

                path.parent.mkdir(parents=True, exist_ok=True)
                with urllib.request.urlopen(URL, timeout=120) as response, atomic_output(path) as staged:
                    staged.write_bytes(response.read())
            _session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    return _session


def _prepare(image: Image.Image) -> np.ndarray:
    square = ImageOps.pad(image.convert("RGB"), (SIZE, SIZE), Image.BICUBIC, color=(128, 128, 128))
    array = (np.asarray(square, np.float32) / 255 - MEAN) / STD
    return array.transpose(2, 0, 1)


def embed_many(images: list[Image.Image]) -> np.ndarray:
    if not images:
        return np.zeros((0, 384), np.float32)
    batch = np.stack([_prepare(image) for image in images])
    tokens = _load().run(["last_hidden_state"], {"pixel_values": batch})[0]
    cls = tokens[:, 0, :]
    return cls / np.maximum(np.linalg.norm(cls, axis=1, keepdims=True), 1e-6)


def embed(image: Image.Image) -> np.ndarray:
    return embed_many([image])[0]


def similarity(a: Image.Image, b: Image.Image) -> float:
    first, second = embed_many([a, b])
    return float(first @ second)


def _crop(frame: Image.Image, box: list[float], pad: float = 0.08) -> Image.Image:
    width, height = frame.size
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * pad, (y1 - y0) * pad
    return frame.crop((max(0, int((x0 - dx) * width)), max(0, int((y0 - dy) * height)),
                       min(width, int((x1 + dx) * width)), min(height, int((y1 + dy) * height))))


def _frames(video: Path, count: int) -> list[Image.Image]:
    import cv2

    capture = cv2.VideoCapture(str(video))
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    picks = sorted({min(total - 1, round(i * (total - 1) / max(1, count - 1))) for i in range(count)})
    frames = []
    for index in picks:
        capture.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = capture.read()
        if ok:
            frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
    capture.release()
    return frames


def to_cover(box: list[float], still: tuple[int, int], clip: tuple[int, int]) -> list[float]:
    """A box in fractions of the still → fractions of a clip made from it by a centred cover crop (a 3:4 still
    becomes a 9:16 clip by losing its sides)."""
    (sw, sh), (cw, ch) = still, clip
    scale = max(cw / sw, ch / sh)
    seen_w, seen_h = cw / (sw * scale), ch / (sh * scale)  # visible share of the still
    off_x, off_y = (1 - seen_w) / 2, (1 - seen_h) / 2
    x0, y0, x1, y1 = box
    return [min(1, max(0, (x0 - off_x) / seen_w)), min(1, max(0, (y0 - off_y) / seen_h)),
            min(1, max(0, (x1 - off_x) / seen_w)), min(1, max(0, (y1 - off_y) / seen_h))]


def drift(video: Path, still: Image.Image, boxes: dict[str, list[float]], samples: int = SAMPLES
          ) -> dict[str, float]:
    """ident → lowest similarity of that character's box over `samples` frames of the clip, vs the still.
    The clip may be a different size than the still (both are the same picture scaled/cropped to cover): boxes are
    fractions, mapped through the same centred cover crop."""
    frames = _frames(video, samples)
    if not frames or not boxes:
        return {}
    clip = frames[0].size
    reference = ImageOps.fit(still.convert("RGB"), clip, Image.LANCZOS)
    scores = {}
    for ident, box in boxes.items():
        box = to_cover(box, still.size, clip)
        if box[2] - box[0] < 0.02 or box[3] - box[1] < 0.02:  # the character is outside the clip's crop
            continue
        base = embed(_crop(reference, box))
        seen = embed_many([_crop(frame, box) for frame in frames])
        scores[ident] = round(float((seen @ base).min()), 3)
    return scores
