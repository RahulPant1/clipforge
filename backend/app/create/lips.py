"""Talking lips from the voice, on the shot's own frames, with LivePortrait (MIT code + weights, LIVEPORTRAIT_DIR —
the install expressions.py uses). Replaces the painted mouth (mouth.open_mouth) wherever LivePortrait is installed.

The painted mouth dropped the jaw under a straight mouth line and painted a flat dark slot: on The Reminder App
(2026-12-07) it read as a bar pasted under the lips, a 1-2 px line ran across the whole face at mouth height, Dadi's
slot sat on her chin (her mark was low) and LTX had already opened her real mouth above it — two mouths.

Here every frame of the motion clip is cropped around the face (LivePortrait's framing), its implicit keypoints read,
the LIP keypoints reset to the still's (the face the shot was animated from) so whatever the motion model did to the
mouth is undone, then the mouth opened by the speaker's own voice envelope (mouth.envelope: their lines only, shut
between them) and the eyes closed for a blink every few seconds → warped from the frame's own pixels (never painted)
→ pasted back with expressions.paste (LivePortrait's mask × where the face changed, so untouched eyes/hair keep the
sharp original). Works on faces YuNet cannot find (Tiko's muzzle: the design mouth mark places the crop and
mouth.track_patch follows it) and on human cast (YuNet face boxes per frame).

Trial (data/story-tests/lips-trial, 2026-12-07): Munna, Dadi, Tiko, Zara — the characters' own lips open and close
with the syllables, no line, no slot; lip-sync proxy (mouth darkness vs voice, r) 0.80-0.85 vs −0.08-0.62 for the raw
LTX clip. ~0.3 s per frame on the RTX 4060 (batches of 4, ~2.5 GB), one worker run per story.
"""
import hashlib
import json
import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from ..files import atomic_output
from . import expressions, face_id, mouth

log = logging.getLogger(__name__)

WORKER = Path(__file__).resolve().parents[2] / "workers" / "talk_worker.py"
VERSION = 1           # bump when the look changes: shots made by an older version are re-made, not reused
OPEN_MAX = 80.0       # LivePortrait mouth_open at full voice (55 hid Munna's mouth under his moustache)
BLINK_SHAPE = (0.5, 1.0, 1.0, 0.6, 0.2)
BLINK_GAP = (60, 110)  # frames between blinks (2.5-4.5 s at 24 fps)
STEADY = 5            # frames the crop's movement is averaged over: a jittering crop makes the face swim
TRACK_MIN = 0.4       # share of frames with a face (no mouth mark) below which the shot is left unchanged


@dataclass
class Job:
    """One speaking shot. still + anchor (+ face, a box in fractions of the still) for design characters; without
    them the face is found in every frame (human cast)."""
    clip: Path
    narration: Path
    start: float
    end: float
    gates: list[tuple[float, float]]
    name: str
    anchor: tuple[float, float, float] | None = None
    still: Image.Image | None = None
    face: list[float] | None = None
    frames: int = 0
    boxes: list[tuple[int, int, int]] = field(default_factory=list)
    opening: np.ndarray | None = None


def available() -> str | None:
    """None when lips can be made, else what is missing (same install as expressions)."""
    return expressions.available()


def key(job: Job) -> str:
    """What the result depends on: the clip, this shot's slice of the voice, the speaker's gates, the look version."""
    samples = mouth._audio(job.narration, job.start, job.end)
    digest = hashlib.sha1(samples.tobytes())
    digest.update(json.dumps([str(job.clip.name), round(job.end - job.start, 3),
                              [[round(a, 3), round(b, 3)] for a, b in job.gates], OPEN_MAX, VERSION]).encode())
    return digest.hexdigest()[:16]


def blinks(count: int, seed: str) -> np.ndarray:
    """0..1 eye closing per frame: a blink (BLINK_SHAPE) every BLINK_GAP frames, the same for the same shot."""
    rng = np.random.default_rng(int(hashlib.sha1(seed.encode()).hexdigest()[:8], 16))
    out, at = np.zeros(count, np.float32), int(rng.integers(12, 40))
    while at < count:
        for offset, value in enumerate(BLINK_SHAPE):
            if at + offset < count:
                out[at + offset] = value
        at += int(rng.integers(*BLINK_GAP))
    return out


def _steady(points: np.ndarray) -> np.ndarray:
    if len(points) < 2:
        return points
    kernel = np.ones(STEADY) / STEADY
    half = STEADY // 2
    return np.stack([np.convolve(np.pad(points[:, axis], half, mode="edge"), kernel, "valid")
                     for axis in range(points.shape[1])], axis=1)


def _frames(job: Job) -> list[np.ndarray]:
    frames = mouth._frames(job.clip)
    if not frames:
        return []
    needed = max(1, round((job.end - job.start) * mouth.FPS))
    return (frames + [frames[-1]] * needed)[:needed]  # held to the scene's length, no longer


def boxes(frames: list[np.ndarray], job: Job) -> tuple[list[tuple[int, int, int]], str] | None:
    """Crop box (x0, y0, side) per frame + how it was found, or None when the face cannot be followed."""
    height, width = frames[0].shape[:2]
    if job.anchor and job.still is not None:
        start = expressions.face_in_still(job.still, job.face, list(job.anchor))
        if start is None:
            return None
        scale = max(width / job.still.width, height / job.still.height)  # the motion clip = a cover crop
        off_x, off_y = (job.still.width * scale - width) / 2, (job.still.height * scale - height) / 2
        x0, y0, side = start[0] * scale - off_x, start[1] * scale - off_y, start[2] * scale
        mx, my, mw = mouth.to_clip(job.anchor, job.still.size, (width, height))
        models = face_id._models()
        corners, found = mouth.track_patch(frames, (mx, my), mw, models[0] if models else None)
        if sum(item is not None for item in found) < mouth.TRACK_MIN * len(frames):
            return None
        centres = np.array([(left + right) / 2 for left, right in corners], np.float32)
        shift = _steady(centres - centres[0])
        return [(int(round(x0 + dx)), int(round(y0 + dy)), int(round(side))) for dx, dy in shift], "design mark"
    seen = []
    for frame in frames:
        found = face_id.boxes(frame)
        seen.append(max(found, key=lambda box: box[2] * box[3]) if found else None)
    known = [k for k, box in enumerate(seen) if box is not None]
    if len(known) < TRACK_MIN * len(frames):
        return None
    rows = np.array([[seen[k][0] + seen[k][2] / 2, seen[k][1] + seen[k][3] / 2, max(seen[k][2], seen[k][3])]
                     for k in known], np.float32)
    every = np.stack([np.interp(range(len(frames)), known, rows[:, axis]) for axis in range(3)], axis=1)
    every = _steady(every)
    out = []
    for cx, cy, size in every:
        side = size * expressions.CROP_SCALE
        cy -= side * expressions.CROP_LIFT
        out.append((int(round(cx - side / 2)), int(round(cy - side / 2)), int(round(side))))
    return out, "face detector"


def run_worker(job_file: Path, progress=None) -> dict:
    """The LivePortrait talk worker in ComfyUI's venv; returns its summary. Tests replace this."""
    environment = dict(os.environ)
    environment.pop("LD_LIBRARY_PATH", None)  # ClipForge's CUDA 12 wheels break its cuDNN (expressions.run_worker)
    process = subprocess.Popen([str(expressions._python()), str(WORKER), str(expressions.root()), str(job_file)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=environment)
    summary, tail = None, []
    for line in process.stdout:
        if line.startswith("TALK_PROGRESS") and progress:
            done, total = (int(v) for v in line.split()[1:3])
            progress(done, total)
        elif line.startswith("TALK_DONE"):
            summary = json.loads(line.split(" ", 1)[1])
    errors = process.stderr.read()
    tail.append(errors.strip()[-400:])
    if process.wait(timeout=3600) != 0 or summary is None:
        raise RuntimeError(f"LivePortrait lips failed: {' '.join(tail)}")
    return summary


def talk_many(jobs: list[Job], progress=None) -> list[dict | None]:
    """Lips for several shots in ONE worker run. Per job → {"asset", "name", "frames", "speaking", "tracker", "key"},
    or None where the face could not be followed or the speaker never speaks (the shot stays as it was).
    progress(done, total) per finished frame batch. Raises when the worker itself fails."""
    from . import broll

    results: list[dict | None] = [None] * len(jobs)
    with TemporaryDirectory() as work:
        work = Path(work)
        items, ready = [], []
        for index, job in enumerate(jobs):
            frames = _frames(job)
            if not frames or not job.gates:
                continue
            found = boxes(frames, job)
            if found is None:
                log.info("lips: no face to follow in %s", job.clip.name)
                continue
            job.boxes, tracker = found
            job.frames = len(frames)
            job.opening = mouth.envelope(mouth._audio(job.narration, job.start, job.end), 16000, len(frames),
                                         job.gates)
            if not job.opening.any():
                continue
            folder = work / f"shot{index}"
            folder.mkdir()
            crops = []
            for k, (frame, box) in enumerate(zip(frames, job.boxes, strict=True)):
                expressions.crop(Image.fromarray(frame[..., ::-1]), box).save(folder / f"c{k}.png",
                                                                               compress_level=1)
                crops.append(str(folder / f"c{k}.png"))
            closing = blinks(len(frames), job.name)
            items.append({"crops": crops, "reference": crops[0], "out_dir": str(folder / "out"),
                          "open_max": OPEN_MAX, "frames": [{"open": round(float(o), 3), "blink": round(float(b), 3)}
                                                           for o, b in zip(job.opening, closing, strict=True)]})
            ready.append((index, tracker, folder / "out"))
            del frames  # one shot's frames in memory at a time
        if not items:
            return results
        (work / "job.json").write_text(json.dumps({"items": items}), encoding="utf-8")
        log.info("LivePortrait lips: %s", run_worker(work / "job.json", progress))
        for index, tracker, out_dir in ready:
            job = jobs[index]
            relative = Path("Generated") / f"AI motion {job.name} (lips).mp4"
            output = broll.library_root() / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            frames = _frames(job)
            height, width = frames[0].shape[:2]
            with atomic_output(output) as staged:
                encoder = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt",
                                            "rgb24", "-s", f"{width}x{height}", "-r", str(mouth.FPS), "-i", "-",
                                            "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags",
                                            "+faststart", str(staged)], stdin=subprocess.PIPE)
                for k, (frame, box) in enumerate(zip(frames, job.boxes, strict=True)):
                    # every frame: silent ones too get the still's lips back (LTX moves mouths off the words)
                    picture = expressions.paste(Image.fromarray(frame[..., ::-1]), box,
                                                Image.open(out_dir / f"{k}.png"), Image.open(out_dir / f"n{k}.png"))
                    encoder.stdin.write(np.asarray(picture.convert("RGB")).tobytes())
                encoder.stdin.close()
                if encoder.wait(timeout=300):
                    raise RuntimeError("Encoding the talking shot failed")
            results[index] = {"asset": broll.asset_id(relative), "name": relative.as_posix(), "frames": job.frames,
                              "speaking": round(float((job.opening > 0.1).mean()), 3), "tracker": tracker,
                              "key": key(job)}
    return results
