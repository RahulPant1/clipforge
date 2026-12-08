"""Keep burned-in captions off faces: one caption position per scene, chosen from where the faces are.

Script → Short places captions at one fixed height, which sat on both close-up chins in the Spare Key pilot
(17.6 % and 18.8 % of the face under the text). Each rendered scene file is sampled at SAMPLE_FPS, every face
box is compared with the caption band of each candidate position (shot_qa.caption_band), and the first
candidate that covers at most shot_qa.CAPTION_FACE_MAX of every face wins. No candidate fits → the one that
covers least. Faces smaller than MIN_FACE (crowds, posters) are ignored. Never fails a render: any detector
error keeps the requested position.
"""
import logging
from pathlib import Path

from . import shot_qa

log = logging.getLogger(__name__)

SAMPLE_FPS = 4.0  # 2/s missed the in-between positions of an AI-animated head (Check shots then found 5-14 %)
FACE_PAD = 0.12  # face boxes grown by this share of their height above and below: a chin moves between samples
MIN_FACE = 0.08  # face height as a share of the frame
PLAN_LINES = 1  # chunks are a few words (one line); two would leave no room under a landscape close-up
CANDIDATES = {  # tried in order; "low" only on landscape (portrait keeps clear of the Shorts bottom UI)
    ("bottom", True): ("bottom", "low", "top", "middle"),
    ("bottom", False): ("bottom", "top", "middle"),
    ("middle", True): ("middle", "bottom", "low", "top"),
    ("middle", False): ("middle", "bottom", "top"),
}


def scene_faces(video: Path, sample_fps: float = SAMPLE_FPS) -> list[tuple[float, float, float, float]]:
    """Face boxes (x0, y0, x1, y1 fractions) seen in the video, sampled every 1/sample_fps seconds."""
    import cv2

    from ..pipeline.reframe import DETECT_WIDTH, get_detector

    detector = get_detector()
    capture = cv2.VideoCapture(str(video))
    try:
        fps = capture.get(cv2.CAP_PROP_FPS) or 24.0
        step = max(1, round(fps / sample_fps))
        boxes, index = [], 0
        while capture.grab():
            if index % step == 0:
                ok, frame = capture.retrieve()
                if not ok:
                    break
                scale = DETECT_WIDTH / frame.shape[1]
                small = cv2.resize(frame, (DETECT_WIDTH, int(frame.shape[0] * scale)))
                for face in shot_qa.real_faces(detector.detect(small)):
                    box = shot_qa.face_box(face)
                    if box and box[3] - box[1] >= MIN_FACE:
                        boxes.append(tuple(float(value) for value in box))
            index += 1
        return boxes
    finally:
        capture.release()


def _padded(box):
    pad = (box[3] - box[1]) * FACE_PAD
    return box[0], max(0.0, box[1] - pad), box[2], min(1.0, box[3] + pad)


def worst_cover(boxes, position: str, preset: str | None, height: int, pad: bool = False) -> float:
    band = shot_qa.caption_band(position, preset, height=height, lines=PLAN_LINES)
    return max((shot_qa.covered_share(_padded(box) if pad else box, band) for box in boxes), default=0.0)


def choose(boxes, requested: str, preset: str | None, height: int, landscape: bool) -> tuple[str, float]:
    """(position, worst share of a face under it) for one scene's face boxes: the first position clear of every
    face even with FACE_PAD margin, else the first clear of the faces as sampled, else the least covered."""
    options = CANDIDATES.get((requested, landscape), (requested,))
    for position in options:
        if worst_cover(boxes, position, preset, height, pad=True) <= shot_qa.CAPTION_FACE_MAX:
            return position, round(worst_cover(boxes, position, preset, height), 3)
    scored = []
    for position in options:
        share = worst_cover(boxes, position, preset, height)
        if share <= shot_qa.CAPTION_FACE_MAX:
            return position, round(share, 3)
        scored.append((share, position))
    share, position = min(scored)
    return position, round(share, 3)


def plan(videos: list[Path], requested: str | None, preset: str | None, height: int,
         landscape: bool, known: list | None = None) -> list[dict]:
    """Per scene file: {"position", "covered", "faces"}. Detector failure → the requested position (or, with known
    faces for that scene, a position chosen from those alone).
    known[i] = face boxes known from how scene i was made (story stills: composite face boxes through the cover
    crop). They join the detected boxes: YuNet finds a cartoon face in only some frames (Cake Chaos shot 5: 1 of 7),
    and a face it missed was covered. A known face is where the still put it; motion moves it a little (FACE_PAD)."""
    requested = requested or "bottom"
    layout = []
    for index, video in enumerate(videos):
        given = [tuple(float(v) for v in box) for box in ((known[index] if known and index < len(known) else None)
                                                           or [])]
        try:
            boxes = scene_faces(video)
        except Exception as error:  # a detector problem must never fail a render
            log.warning("Caption layout: face check failed for %s: %s", video.name, error)
            if not given:
                layout.append({"position": requested, "covered": None, "faces": None})
                continue
            boxes = []
        position, covered = choose(boxes + given, requested, preset, height, landscape)
        entry = {"position": position, "covered": covered, "faces": len(boxes)}
        if given:
            entry["known"] = len(given)
        layout.append(entry)
    return layout
