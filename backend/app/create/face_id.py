"""Who is this face? Cast identity check for shot QA with OpenCV SFace (Apache-2.0, opencv_zoo).

OpenCV documents 0.363 (cosine) as its same-identity threshold; generated cast members from similar prompts
look alike enough to pass that, so the cast check uses CAST_MATCH (below). Faces come from YuNet with its
landmark-aligned crop (alignCrop), which SFace needs. Both models live in data/models; SFace downloads once
(~37 MB) from media.githubusercontent.com like YuNet. No model, no face → None (the check is unmeasured, never
failed). Tests stub `_models`.
"""
import logging
from functools import cache
from pathlib import Path

import numpy as np

from ..config import settings
from ..pipeline.reframe import YUNET_URL

log = logging.getLogger(__name__)

SAME_PERSON = 0.363  # OpenCV's general threshold: too loose for generated people from similar prompts
# Calibrated on the cast trials (2026-12-02): different generated characters scored up to 0.495 against each
# other's portraits (Asha vs Lucía), the right character with the face adapter 0.49-0.71 (close/medium shots).
# A thin margin from 18 + 9 shots: re-measure when the cast grows. Full-body faces score lower (0.29-0.39).
CAST_MATCH = 0.5
SFACE_URL = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
             "face_recognition_sface/face_recognition_sface_2021dec.onnx")
MIN_FACE = 0.06  # face height share; smaller faces are background people


def _fetch(url: str, path: Path, minimum: int) -> Path | None:
    if path.is_file() and path.stat().st_size > minimum:
        return path
    try:
        import requests

        path.parent.mkdir(parents=True, exist_ok=True)
        response = requests.get(url, timeout=120)
        response.raise_for_status()
        if len(response.content) < minimum:
            raise ValueError("downloaded file is not the model (LFS pointer?)")
        path.write_bytes(response.content)
        return path
    except Exception as error:  # offline etc.: identity checks report "unmeasured"
        log.warning("Could not fetch %s: %s", path.name, error)
        return None


@cache
def _models():
    import cv2

    folder = settings.data_dir / "models"
    detector = _fetch(YUNET_URL, folder / "face_detection_yunet_2023mar.onnx", 50_000)
    recognizer = _fetch(SFACE_URL, folder / "face_recognition_sface_2021dec.onnx", 1_000_000)
    if not detector or not recognizer:
        return None
    return (cv2.FaceDetectorYN.create(str(detector), "", (320, 320), 0.6, 0.3, 50),
            cv2.FaceRecognizerSF.create(str(recognizer), ""))


def features(frame) -> list:
    """SFace features of every face ≥ MIN_FACE in a BGR frame, largest first."""
    models = _models()
    if models is None:
        return []
    detector, recognizer = models
    height, width = frame.shape[:2]
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame)
    if faces is None:
        return []
    faces = sorted((face for face in faces if face[3] / height >= MIN_FACE), key=lambda f: -f[2] * f[3])
    return [recognizer.feature(recognizer.alignCrop(frame, face)) for face in faces]


def similarity(a, b) -> float:
    import cv2

    _, recognizer = _models()
    return float(recognizer.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


def image_feature(path: Path):
    import cv2

    frame = cv2.imread(str(path))
    found = features(frame) if frame is not None else []
    return found[0] if found else None


def frames(video: Path, start: float, end: float, count: int = 3) -> list:
    import cv2

    capture = cv2.VideoCapture(str(video))
    try:
        result = []
        for index in range(count):
            capture.set(cv2.CAP_PROP_POS_MSEC, (start + (end - start) * (index + 0.5) / count) * 1000)
            ok, frame = capture.read()
            if ok:
                result.append(frame)
        return result
    finally:
        capture.release()


def cast_match(video: Path, start: float, end: float, portraits: dict[str, Path]) -> tuple[dict | None, bool | None]:
    """Best similarity per expected cast member over a few frames of the shot, and whether every one of them
    is recognised (≥ CAST_MATCH). (None, None) when it cannot be measured (no model, no portrait, no face)."""
    if not portraits or _models() is None:
        return None, None
    references = {ident: image_feature(path) for ident, path in portraits.items()}
    references = {ident: feature for ident, feature in references.items() if feature is not None}
    seen = [feature for frame in frames(video, start, end) for feature in features(frame)]
    if not references or not seen:
        return None, None
    best = {ident: round(max(similarity(reference, face) for face in seen), 3)
            for ident, reference in references.items()}
    return best, all(value >= CAST_MATCH for value in best.values())


def available() -> bool:
    return _models() is not None



def as_shown(frame, size: tuple[int, int] | None):
    """The still as the B-roll shows it: centre crop to the output aspect, scaled to the output size. Scores
    differ by geometry alone (story run 4: 0.554 on the 3:4 still, 0.505 cropped, 0.404 at 720x1280), so the
    best-of-N judge must see the same pixels Check shots will."""
    import cv2

    if frame is None or size is None:
        return frame
    height, width = frame.shape[:2]
    target = size[0] / size[1]
    if width / height > target:
        crop = round(height * target)
        frame = frame[:, (width - crop) // 2:(width - crop) // 2 + crop]
    else:
        crop = round(width / target)
        frame = frame[(height - crop) // 2:(height - crop) // 2 + crop]
    return cv2.resize(frame, size, interpolation=cv2.INTER_LANCZOS4)


def image_match(image: Path, portraits: dict[str, Path],
                size: tuple[int, int] | None = None) -> tuple[dict | None, bool | None]:
    """cast_match for one still (best-of-N judging before anything renders); size = the output frame."""
    import cv2

    if not portraits or _models() is None:
        return None, None
    frame = as_shown(cv2.imread(str(image)), size)
    seen = features(frame) if frame is not None else []
    references = {ident: image_feature(path) for ident, path in portraits.items()}
    references = {ident: feature for ident, feature in references.items() if feature is not None}
    if not references:
        return None, None
    if not seen:
        return {ident: 0.0 for ident in references}, False
    best = {ident: round(max(similarity(reference, face) for face in seen), 3)
            for ident, reference in references.items()}
    return best, all(value >= CAST_MATCH for value in best.values())


def boxes(picture) -> list[tuple[float, float, float, float]]:
    """(x, y, w, h) pixel boxes of faces ≥ MIN_FACE of the height in a PIL image or BGR array."""
    import cv2

    models = _models()
    if models is None:
        return []
    frame = picture if isinstance(picture, np.ndarray) else cv2.cvtColor(np.asarray(picture), cv2.COLOR_RGB2BGR)
    height, width = frame.shape[:2]
    detector = models[0]
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame)
    if faces is None:
        return []
    return [tuple(float(v) for v in face[:4]) for face in faces if face[3] / height >= MIN_FACE]


def eyes(picture) -> list[tuple[float, float]]:
    """Both eye centres (pixels) of the largest face YuNet finds, [] when none (no model, a non-human design)."""
    import cv2

    models = _models()
    if models is None:
        return []
    frame = picture if isinstance(picture, np.ndarray) else cv2.cvtColor(np.asarray(picture), cv2.COLOR_RGB2BGR)
    height, width = frame.shape[:2]
    detector = models[0]
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame)
    if faces is None or not len(faces):
        return []
    face = max(faces, key=lambda f: f[2] * f[3])
    return [(float(face[4]), float(face[5])), (float(face[6]), float(face[7]))]


def _clothes(frame, region) -> "np.ndarray | None":
    """Hue/saturation histogram of a BGR region (clothing colour), normalised; None when empty."""
    import cv2

    x0, y0, x1, y1 = (int(round(v)) for v in region)
    height, width = frame.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    histogram = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
    return cv2.normalize(histogram, histogram).flatten()


def assign(picture, found: list[tuple[float, float, float, float]], portraits: list[Path]) -> list[int]:
    """Which found face is which character: result[i] = index into `found` for portraits[i]. Scored by face
    similarity to the portrait plus clothing colour just below the face against the portrait's lower part —
    screen position is NOT trusted (SDXL put Kabir left when the prompt said right; faces were swapped)."""
    import itertools

    import cv2

    frame = picture if isinstance(picture, np.ndarray) else cv2.cvtColor(np.asarray(picture), cv2.COLOR_RGB2BGR)
    models = _models()
    faces = []
    for x, y, w, h in found:
        feature = None
        if models is not None:
            crop = features(frame[max(0, int(y - h)):int(y + 2 * h), max(0, int(x - w)):int(x + 2 * w)])
            feature = crop[0] if crop else None
        faces.append((feature, _clothes(frame, (x - 0.6 * w, y + 1.3 * h, x + 1.6 * w, y + 3.2 * h))))
    refs = []
    for path in portraits:
        image = cv2.imread(str(path))
        rows = image.shape[0]
        refs.append((image_feature(path), _clothes(image, (0, rows * 0.7, image.shape[1], rows))))
    score = np.zeros((len(refs), len(faces)))
    for i, (ref_feature, ref_clothes) in enumerate(refs):
        for j, (feature, clothes) in enumerate(faces):
            if ref_feature is not None and feature is not None:
                score[i, j] += similarity(ref_feature, feature)
            if ref_clothes is not None and clothes is not None:
                score[i, j] += 0.5 * float(cv2.compareHist(ref_clothes, clothes, cv2.HISTCMP_CORREL))
    best = max(itertools.permutations(range(len(faces)), len(refs)),
               key=lambda order: sum(score[i, j] for i, j in enumerate(order)))
    return list(best)
