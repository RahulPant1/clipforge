"""Talking mouths for animated characters, driven by their own lines in the narration (CPU, no model download).

A cartoon that speaks with a closed mouth is the clearest "AI video" giveaway. MuseTalk (removed 2026-12-07) is trained
on real faces; for the stylised cast a puppet-style jaw is both closer to how animation reads and cheap:
  track()      YuNet mouth corners in every frame of the shot's clip (works on the 3D cast: Zara in every
               close-up, Tiko in most), gaps filled by interpolation; under TRACK_MIN of frames found → leave
               the shot alone rather than flap a mouth in the wrong place
  envelope()   loudness of the narration per video frame, ONLY inside this character's own lines (gates), fast
               attack / slower release so syllables read as separate openings
  open_mouth() the lower lip and jaw pulled down along the face's own axis (remap, falloff to the chin), and the
               opening between the lips painted as a soft dark mouth with a hint of teeth
flap_scene() runs that on a motion clip held to the scene's length and saves it as B-roll
"Generated/AI motion … (mouth).mp4" (video only — the short mixes the narration itself).
"""
import logging
import subprocess
from pathlib import Path

import numpy as np

from ..files import atomic_output
from . import broll

log = logging.getLogger(__name__)

FPS = 24
TRACK_MIN = 0.4  # share of frames with a found mouth below which the shot is left unchanged
MAX_TURN = 0.3  # head turn (nose off the eye midpoint / eye distance) beyond which a frame is skipped
MIN_FACE = 0.08  # face height share of the frame for a usable mouth
OPEN_MAX = 0.32  # jaw drop at full voice, as a share of the mouth width (0.42 read as a slot, not a mouth)
INSIDE = np.array([38, 28, 70], np.float32)  # BGR: dark warm mouth interior
TEETH = np.array([225, 230, 238], np.float32)


def envelope(samples: np.ndarray, rate: int, frames: int, gates: list[tuple[float, float]]) -> np.ndarray:
    """Mouth opening 0..1 per video frame from mono samples; zero outside the gates (seconds from the start)."""
    hop = rate / FPS
    level = np.zeros(frames, np.float32)
    for index in range(frames):
        window = samples[int(index * hop):int((index + 1) * hop)]
        level[index] = float(np.sqrt(np.mean(window ** 2))) if window.size else 0.0
    gate = np.zeros(frames, bool)
    for start, end in gates:
        gate[max(0, int(start * FPS)):min(frames, int(np.ceil(end * FPS)))] = True
    if not gate.any() or level[gate].max() <= 0:
        return np.zeros(frames, np.float32)
    level = np.clip(level / max(1e-6, float(np.percentile(level[gate], 90))), 0, 1) * gate
    level[level < 0.12] = 0.0  # room tone and breaths keep the mouth shut
    smooth, value = np.zeros(frames, np.float32), 0.0
    for index, target in enumerate(level):
        value += (target - value) * (0.7 if target > value else 0.45)
        smooth[index] = value
    closing = gate.copy()  # the mouth may take two frames to close after a line, then it is shut
    closing[1:] |= gate[:-1]
    closing[2:] |= gate[:-2]
    smooth[~closing | (smooth < 0.03)] = 0.0
    return smooth ** 0.8


def _detect(frame, detector) -> tuple[np.ndarray, np.ndarray] | None:
    height, width = frame.shape[:2]
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame)
    if faces is None:
        return None
    faces = [face for face in faces if face[3] / height >= MIN_FACE and face[14] >= 0.6]
    if not faces:
        return None
    face = max(faces, key=lambda item: item[2] * item[3])
    eyes = np.array([face[4:6], face[6:8]], np.float32)
    nose, left, right = np.array(face[8:10]), np.array(face[10:12], np.float32), np.array(face[12:14], np.float32)
    spread = float(np.linalg.norm(eyes[1] - eyes[0]))
    turn = (nose[0] - eyes[:, 0].mean()) / max(spread, 1.0)
    # a turned head (Zara in profile) put the "corners" on her cheek and ear: only near-frontal faces with the
    # mouth below the nose and about as wide as the eyes are apart
    if abs(turn) > MAX_TURN or (left[1] + right[1]) / 2 <= nose[1] or not 0.5 < np.linalg.norm(right - left) / max(
            spread, 1.0) < 1.6:
        return None
    return left, right


def near_found(found: list, reach: int = 2) -> np.ndarray:
    """True for frames within `reach` frames of a real detection: the mouth only opens where we saw it (a head
    turning away mid-shot would otherwise get a mouth interpolated onto its cheek)."""
    seen = np.array([item is not None for item in found], bool)
    near = seen.copy()
    for shift in range(1, reach + 1):
        near[shift:] |= seen[:-shift]
        near[:-shift] |= seen[shift:]
    return near


def track(frames: list[np.ndarray], detector, found: list | None = None
          ) -> list[tuple[np.ndarray, np.ndarray]] | None:
    """Mouth corners (image-left, image-right) per frame, gaps interpolated and lightly smoothed; None if lost."""
    found = found if found is not None else [_detect(frame, detector) for frame in frames]
    known = [i for i, item in enumerate(found) if item is not None]
    if len(known) < TRACK_MIN * len(frames):
        return None
    points = np.array([np.concatenate(found[i]) for i in known], np.float32)
    every = np.stack([np.interp(range(len(frames)), known, points[:, k]) for k in range(4)], axis=1)
    kernel = np.ones(3) / 3
    padded = np.pad(every, ((1, 1), (0, 0)), mode="edge")
    every = np.stack([np.convolve(padded[:, k], kernel, mode="valid") for k in range(4)], axis=1)
    return [(row[:2], row[2:]) for row in every]


PATCH_MATCH = 0.45  # normalised correlation below which the mouth patch is lost for that frame
SEARCH = 0.7  # how far (× mouth width) the mouth may move between frames


def to_clip(anchor: tuple[float, float, float], still: tuple[int, int], clip: tuple[int, int]
            ) -> tuple[float, float, float]:
    """A mouth mark (fractions of the still) → pixels in a clip frame made from it by a centred cover crop
    (animate._fit / the motion clips scale to fill, then crop the overflow)."""
    (sw, sh), (cw, ch) = still, clip
    scale = max(cw / sw, ch / sh)
    off_x, off_y = (sw * scale - cw) / 2, (sh * scale - ch) / 2
    x, y, w = anchor
    return x * sw * scale - off_x, y * sh * scale - off_y, w * sw * scale


def track_patch(frames: list[np.ndarray], centre: tuple[float, float], width: float, detector=None
                ) -> tuple[list[tuple[np.ndarray, np.ndarray]], list]:
    """Follow the mouth from a known start (a design character's marked mouth) by matching its patch frame to frame
    — works on faces YuNet cannot find (Tiko, Rook's beak, side views). → (corners per frame, found per frame:
    a truthy value where the match held, None where it was lost and the last position is held)."""
    import cv2

    grey = [cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) for frame in frames]
    height, width_px = grey[0].shape
    half_w, half_h = max(6, int(width * 0.8)), max(5, int(width * 0.45))
    x, y = float(centre[0]), float(centre[1])

    def cut(image, cx, cy):
        x0, y0 = int(round(cx)) - half_w, int(round(cy)) - half_h
        if x0 < 0 or y0 < 0 or x0 + 2 * half_w > width_px or y0 + 2 * half_h > height:
            return None
        return image[y0:y0 + 2 * half_h, x0:x0 + 2 * half_w].astype(np.float32)

    template = cut(grey[0], x, y)
    corners, found = [], []
    reach = int(width * SEARCH) + 2
    for index, image in enumerate(grey):
        hit = index == 0 and template is not None
        if index and template is not None:
            x0, y0 = int(round(x)) - half_w - reach, int(round(y)) - half_h - reach
            x0c, y0c = max(0, x0), max(0, y0)
            window = image[y0c:min(height, y0 + 2 * (half_h + reach)), x0c:min(width_px, x0 + 2 * (half_w + reach))]
            if window.shape[0] > template.shape[0] and window.shape[1] > template.shape[1]:
                scores = cv2.matchTemplate(window.astype(np.float32), template, cv2.TM_CCOEFF_NORMED)
                _, best, _, (bx, by) = cv2.minMaxLoc(scores)
                if best >= PATCH_MATCH:
                    x, y, hit = x0c + bx + half_w, y0c + by + half_h, True
                    fresh = cut(image, x, y)
                    if fresh is not None:  # adapt slowly: expression changes, a slow push grows the face
                        template = 0.85 * template + 0.15 * fresh
        seen = _detect(frames[index], detector) if detector is not None else None
        if seen is not None:  # a frontal face near the tracked mouth: snap to it and restart the patch there —
            mid = (seen[0] + seen[1]) / 2  # the patch alone drifted up to Zara's nose when LTX moved her head
            if np.hypot(mid[0] - x, mid[1] - y) < 1.5 * width:
                x, y, hit = float(mid[0]), float(mid[1]), True
                template = cut(image, x, y) if cut(image, x, y) is not None else template
        corners.append((np.array([x - width / 2, y], np.float32), np.array([x + width / 2, y], np.float32)))
        found.append(True if hit else None)
    return corners, found


def open_mouth(frame: np.ndarray, left: np.ndarray, right: np.ndarray, amount: float) -> np.ndarray:
    """The frame with the jaw dropped by `amount` (0..1) below the mouth line from `left` to `right`."""
    import cv2

    width = float(np.linalg.norm(right - left))
    if amount <= 0.02 or width < 6:
        return frame
    axis = (right - left) / width
    down = np.array([-axis[1], axis[0]], np.float32)
    if down[1] < 0:
        down = -down
    centre = (left + right) / 2
    drop = amount * OPEN_MAX * width
    reach_u, reach_v = 0.78 * width, 1.7 * width
    height_px, width_px = frame.shape[:2]
    x0, x1 = int(max(0, centre[0] - reach_v)), int(min(width_px, centre[0] + reach_v))
    y0, y1 = int(max(0, centre[1] - 0.3 * width)), int(min(height_px, centre[1] + reach_v))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return frame
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    du, dv = xs - centre[0], ys - centre[1]
    u = du * axis[0] + dv * axis[1]
    v = du * down[0] + dv * down[1]
    across = np.clip(1 - (u / reach_u) ** 2, 0, 1) ** 0.9  # widest at the middle of the lips, none at the corners
    along = np.where(v < 0, 0, np.clip(1 - (v - 0.35 * width) / (reach_v - 0.35 * width), 0, 1))
    shift = drop * across * along
    map_x = (xs - shift * down[0]).astype(np.float32)  # tracked corners are float64; remap takes float32 only
    map_y = (ys - shift * down[1]).astype(np.float32)
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    moved = cv2.remap(frame, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    gap = drop * across  # the opening: pixels whose source would lie above the mouth line
    # only where the jaw really drops: without the last factor a 1-2 px line of mouth colour ran across the whole
    # face at the mouth line, past the corners to the ear (The Reminder App, 2026-12-07)
    inside = np.clip((gap - v) / 1.5, 0, 1) * np.clip(v / 1.5 + 1, 0, 1) * (v >= -1) * np.clip(gap, 0, 1)
    teeth = np.clip(1 - v / max(1.0, 0.22 * gap.max()), 0, 1) * (amount > 0.35)
    colour = INSIDE * (1 - teeth[..., None] * 0.85) + TEETH * teeth[..., None] * 0.85
    out = moved * (1 - inside[..., None]) + colour * inside[..., None]
    result = frame.copy()
    result[y0:y1, x0:x1] = np.clip(out if out.shape == roi.shape else roi, 0, 255).astype(np.uint8)
    return result


def _frames(clip: Path) -> list[np.ndarray]:
    import cv2

    capture = cv2.VideoCapture(str(clip))
    frames = []
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        frames.append(frame)
    capture.release()
    return frames


def _audio(narration: Path, start: float, end: float, rate: int = 16000) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(narration), "-af",
                          f"atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS", "-ac", "1", "-ar",
                          str(rate), "-f", "f32le", "-"], check=True, capture_output=True, timeout=120).stdout
    return np.frombuffer(raw, np.float32)


def flap_scene(clip: Path, narration: Path, start: float, end: float, gates: list[tuple[float, float]],
               name: str, anchor: tuple[float, float, float] | None = None,
               still: tuple[int, int] | None = None) -> dict | None:
    """→ {"asset", "name", "frames", "speaking", "tracker"}, or None when no mouth could be followed (unchanged).
    gates: this character's lines, seconds from the scene start. anchor + still: the design character's mouth as
    fractions of the still the clip starts from → patch tracking; else YuNet on every frame."""
    from . import face_id

    frames = _frames(clip)
    if not frames or not gates:
        return None
    needed = max(len(frames), round((end - start) * FPS))
    frames += [frames[-1]] * (needed - len(frames))  # held to the scene's length, so the mouth keeps moving
    if anchor and still:
        x, y, width = to_clip(anchor, still, (frames[0].shape[1], frames[0].shape[0]))
        models = face_id._models()
        corners, found = track_patch(frames, (x, y), width, models[0] if models else None)
        tracker = "design mark"
        if sum(item is not None for item in found) < TRACK_MIN * len(frames):
            log.info("mouth: the marked mouth was lost in %s", clip.name)
            return None
    else:
        models = face_id._models()
        if models is None:
            return None
        found = [_detect(frame, models[0]) for frame in frames]
        corners, tracker = track(frames, models[0], found), "face detector"
        if corners is None:
            log.info("mouth: no face to follow in %s", clip.name)
            return None
    opening = envelope(_audio(narration, start, end), 16000, needed, gates) * near_found(found)
    height, width = frames[0].shape[:2]
    relative = Path("Generated") / f"AI motion {name} (mouth).mp4"
    output = broll.library_root() / relative
    output.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(output) as staged:
        encoder = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                                    "-s", f"{width}x{height}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf",
                                    "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(staged)],
                                   stdin=subprocess.PIPE)
        for frame, (left, right), amount in zip(frames, corners, opening, strict=True):
            encoder.stdin.write(open_mouth(frame, left, right, float(amount)).tobytes())
        encoder.stdin.close()
        if encoder.wait(timeout=300):
            raise RuntimeError("Encoding the talking shot failed")
    return {"asset": broll.asset_id(relative), "name": relative.as_posix(), "frames": needed,
            "speaking": round(float((opening > 0).mean()), 3), "tracker": tracker}
