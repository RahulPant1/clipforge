"""Shot QA: automatic checks for a rendered shot or a cut of several shots.

Turns the measurements from the Spare Key review into gates a render can pass or fail:

    identity   SSIM of each frame to the approved reference image (last frame >= IDENTITY_MIN)
    motion     mean frame-to-frame luma change, inside a band per shot kind (frozen / chaotic)
    jumps      scene changes (ffmpeg scdet) inside a shot: a loop restart or a jump
    eyeline    median head turn of the detected face (YuNet landmarks) on the planned side. This is head
               direction, not gaze: the Spare Key close-up's head turns toward him while her eyes glance away
    captions   share of a detected face box inside the caption band
    loudness   integrated loudness and true peak of the whole cut

Measured on the RTX 4060 pilot: drifting LTX takes scored last-frame SSIM 0.44-0.62 against their reference,
end-guided ones 0.83-0.93; motion 0.1 read as a still image and 4.6 as drift; a looped 2 s take showed one
scdet change inside its scene. A check that cannot run (no reference, no face, no landmarks) reports
`passed: None` and never fails the shot.

    python -m app.create.shot_qa cut.mp4 --boundaries 0,4.83,7.67 --kinds wide,speaking,reaction
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import statistics
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from ..pipeline import presets

log = logging.getLogger(__name__)

IDENTITY_MIN = 0.8
MOTION = {  # mean |frame difference| in luma levels (0-255), per shot kind
    "reaction": (0.3, 3.0),
    "speaking": (0.3, 4.0),
    "establishing": (0.2, 6.0),
    "insert": (0.2, 6.0),
    "still": (0.0, 0.3),
    "any": (0.2, 6.0),
    # image-to-video (LTX / Wan): 20 singles across 5 stories measured 0.9-8.3, the highest two (8.3, 7.6) checked
    # frame by frame = head turns and expression changes with the character on model. The live-action bands above
    # failed 10 of them; the floor still catches a frozen clip
    "ai_speaking": (0.3, 10.0),
    "ai_reaction": (0.3, 10.0),
    "ai": (0.2, 12.0),
}
SCENE_THRESHOLD = 10.0  # scdet score that counts as a visible cut
CUT_TOLERANCE = 1.5  # frames: a detected change this close to a planned boundary is that boundary
LOOK_MIN = 0.05  # |head turn| below this reads as facing the camera
CAPTION_FACE_MAX = 0.05  # share of a face box allowed under the caption band
LOUDNESS = (-16.0, -12.0)  # integrated LUFS; online platforms normalise near -14
TRUE_PEAK_MAX = -1.0  # dBTP


@dataclass
class Check:
    name: str
    value: float | list | None
    target: str
    passed: bool | None  # None = could not be measured


def _ffmpeg_lines(args: list[str]) -> str:
    result = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", *args], capture_output=True, text=True,
                            timeout=600)
    if result.returncode:
        raise RuntimeError(f"ffmpeg failed: {result.stderr[-300:]}")
    return result.stdout + result.stderr


def probe(video: Path) -> tuple[int, int, float, float]:
    """(width, height, fps, duration)."""
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(video)]))
    stream = data["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    return int(stream["width"]), int(stream["height"]), float(num) / float(den), float(data["format"]["duration"])


def _span(start: float, end: float | None) -> str:
    stop = f":end={end:.6f}" if end is not None else ""
    return f"trim=start={start:.6f}{stop},setpts=PTS-STARTPTS"


def frame_motion(video: Path, start: float = 0.0, end: float | None = None) -> list[float]:
    """Mean absolute luma change between consecutive frames, one value per frame pair."""
    out = _ffmpeg_lines(["-i", str(video), "-an", "-vf",
                         f"{_span(start, end)},format=gray,tblend=all_mode=difference,signalstats,"
                         "metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"])
    return [float(v) for v in re.findall(r"lavfi\.signalstats\.YAVG=([\d.]+)", out)]


def scene_changes(video: Path, threshold: float = SCENE_THRESHOLD) -> list[float]:
    out = _ffmpeg_lines(["-i", str(video), "-an", "-vf", f"scdet=threshold={threshold}", "-f", "null", "-"])
    return [float(t) for t in re.findall(r"lavfi\.scd\.time:\s*([\d.]+)", out)]


def reference_similarity(video: Path, reference: Path, start: float = 0.0, end: float | None = None) -> list[float]:
    """SSIM (0-1) of every frame against the reference image, scaled and cropped to the video's size."""
    width, height, _, _ = probe(video)
    with tempfile.TemporaryDirectory() as directory:
        stats = Path(directory) / "ssim.txt"
        _ffmpeg_lines([
            "-i", str(video), "-loop", "1", "-i", str(reference), "-filter_complex",
            f"[0:v]{_span(start, end)},format=yuv420p,setsar=1[v];"
            f"[1:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,"
            f"format=yuv420p[r];[v][r]ssim=stats_file='{stats.as_posix()}':shortest=1",
            "-an", "-f", "null", "-",
        ])
        return [float(v) for v in re.findall(r"All:([\d.]+)", stats.read_text())]


def loudness(video: Path) -> tuple[float | None, float | None]:
    """(integrated LUFS, true peak dBTP) of the first audio stream; (None, None) without audio."""
    try:
        out = _ffmpeg_lines(["-i", str(video), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
    except RuntimeError:
        return None, None
    summary = out[out.rfind("Summary:"):] if "Summary:" in out else ""
    integrated = re.search(r"I:\s*(-?[\d.]+|-inf)\s*LUFS", summary)
    peak = re.search(r"True peak:\s*Peak:\s*(-?[\d.]+|-inf)\s*dBFS", summary)

    def number(match):
        return None if match is None or match.group(1) == "-inf" else float(match.group(1))

    return number(integrated), number(peak)


def caption_band(position: str | None = None, preset: str | None = None, height: int = 1920,
                 lines: int = 1) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) as fractions of the frame where burned-in captions sit (centred text ~70 % wide)."""
    style = presets.get_preset(preset)
    alignment, margin = presets.placement(position, height)
    size = style.size if height == 1920 else round(style.size * (height / 1920) ** 0.5)  # = captions.text_scale
    text = size * 1.25 * lines / height
    if alignment == 5:
        y0 = 0.5 - text / 2
    elif alignment == 8:
        y0 = margin / height
    else:
        y0 = 1 - margin / height - text
    return 0.15, max(0.0, y0), 0.85, min(1.0, y0 + text)


WEAK_FACE = 0.75  # a detection under this score...
FACE_LEAD = 0.1  # ...this far below the frame's strongest face is a false face (Zara's goggles: 0.64-0.73 vs 0.83)


def real_faces(faces: list) -> list:
    """Drop weak detections next to a clearly stronger face in the same frame (props read as faces: goggles,
    buttons); two real people score alike and both stay."""
    if len(faces) < 2:
        return list(faces)
    best = max(float(face[2]) for face in faces)
    return [face for face in faces if float(face[2]) >= WEAK_FACE or float(face[2]) >= best - FACE_LEAD]


def face_box(face) -> tuple[float, float, float, float] | None:
    """A detector face (cx, area, score, cy, fh, …) → (x0, y0, x1, y1) fractions; None without cy/fh."""
    if len(face) < 5 or not face[4]:
        return None
    cx, area, cy, fh = face[0], face[1], face[3], face[4]
    fw = area / fh
    return cx - fw / 2, cy - fh / 2, cx + fw / 2, cy + fh / 2


def covered_share(face: tuple[float, float, float, float], band: tuple[float, float, float, float]) -> float:
    x0, y0 = max(face[0], band[0]), max(face[1], band[1])
    x1, y1 = min(face[2], band[2]), min(face[3], band[3])
    area = (face[2] - face[0]) * (face[3] - face[1])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0) / area if area > 0 else 0.0


def eyeline(looks: list[float], side: str) -> tuple[float | None, bool | None]:
    """Median head turn and whether it points to `side` (screen_left = turned toward image-left = negative)."""
    if not looks or side not in ("screen_left", "screen_right"):
        return None, None
    median = float(statistics.median(looks))
    sign = -1 if side == "screen_left" else 1
    return round(median, 3), median * sign >= LOOK_MIN


EDGE_GUARD = 0.06  # seconds sampled inside each end of a shot: a seek to 91/24 s decoded the previous shot's last
                  # frame (Tiko's close-up) and counted his face under the next shot's captions


def _faces(video: Path, start: float, end: float):
    from ..pipeline.reframe import get_detector, sample_faces

    if end - start > 3 * EDGE_GUARD:
        start, end = start + EDGE_GUARD, end - EDGE_GUARD
    try:
        samples, _, _ = sample_faces(video, start, end, get_detector())
    except RuntimeError as error:  # no detector: eyeline / caption checks report passed None
        log.warning("Shot QA: no face samples (%s)", error)
        return []
    return samples


def score_shot(video: Path, *, start: float = 0.0, end: float | None = None, kind: str = "any",
               reference: Path | None = None, look: str | None = None,
               band: tuple[float, float, float, float] | None = None,
               jumps: list[float] | None = None, cast: dict[str, Path] | None = None) -> dict:
    """Checks for one shot (the whole file, or start..end of it). `jumps` = scene changes already found
    inside this span (score_cut passes them); otherwise scdet runs on the file."""
    _, _, fps, duration = probe(video)
    end = duration if end is None else end
    checks: list[Check] = []

    if reference is not None:
        values = reference_similarity(video, reference, start, end)
        last = values[-1] if values else None
        checks.append(Check("identity", None if last is None else round(last, 3),
                            f"last-frame SSIM >= {IDENTITY_MIN}", None if last is None else last >= IDENTITY_MIN))

    low, high = MOTION.get(kind, MOTION["any"])
    motion = frame_motion(video, start, end)
    mean = round(sum(motion) / len(motion), 3) if motion else None
    checks.append(Check("motion", mean, f"{low}-{high} ({kind})", None if mean is None else low <= mean <= high))

    if jumps is None:
        jumps = [t for t in scene_changes(video) if start + CUT_TOLERANCE / fps < t < end - CUT_TOLERANCE / fps]
    checks.append(Check("jumps", [round(t, 3) for t in jumps], "none inside the shot", not jumps))

    if look or band:
        samples = _faces(video, start, end)
        if look:
            median, ok = eyeline([s.look for s in samples if s.look is not None], look)
            checks.append(Check("eyeline", median, f"head turned {look.replace('_', ' ')}", ok))
        if band:
            boxes = [face_box(f) for s in samples for f in real_faces(s.faces)]
            shares = [covered_share(box, band) for box in boxes if box]
            worst = round(float(max(shares)), 3) if shares else None
            checks.append(Check("captions", worst, f"face under captions <= {CAPTION_FACE_MAX}",
                                None if worst is None else worst <= CAPTION_FACE_MAX))

    if cast:  # every planned character recognised (SFace vs their cast portrait)
        from . import face_id

        best, ok = face_id.cast_match(video, start, end, cast)
        checks.append(Check("cast", best, f"each character's face >= {face_id.CAST_MATCH} (SFace)", ok))

    return {"start": round(start, 3), "end": round(end, 3), "kind": kind,
            "checks": [asdict(check) for check in checks],
            "passed": all(check.passed is not False for check in checks)}


def score_cut(video: Path, boundaries: list[float], *, kinds: list[str] | None = None,
              references: list[Path | None] | None = None, looks: list[str | None] | None = None,
              band: tuple[float, float, float, float] | None = None,
              bands: list[tuple[float, float, float, float] | None] | None = None,
              casts: list[dict[str, Path] | None] | None = None) -> dict:
    """Per-shot checks for a cut whose shots start at `boundaries` (seconds; the first is 0), plus
    loudness and whether every detected cut falls on a planned boundary. `bands` = a caption band per shot
    (captions moved off faces per scene), else `band` for all."""
    _, _, fps, duration = probe(video)
    edges = [*boundaries, duration]
    tolerance = CUT_TOLERANCE / fps
    found = scene_changes(video)
    shots = []
    for index, (start, end) in enumerate(zip(edges, edges[1:], strict=False)):
        inside = [t for t in found if start + tolerance < t < end - tolerance]
        shots.append(score_shot(
            video, start=start, end=end, jumps=inside,
            kind=(kinds or [])[index] if index < len(kinds or []) else "any",
            reference=(references or [])[index] if index < len(references or []) else None,
            look=(looks or [])[index] if index < len(looks or []) else None,
            band=bands[index] if bands is not None and index < len(bands) else band,
            cast=casts[index] if casts is not None and index < len(casts) else None))
    integrated, peak = loudness(video)
    overall = [
        Check("loudness", integrated, f"{LOUDNESS[0]} to {LOUDNESS[1]} LUFS",
              None if integrated is None else LOUDNESS[0] <= integrated <= LOUDNESS[1]),
        Check("true_peak", peak, f"<= {TRUE_PEAK_MAX} dBTP", None if peak is None else peak <= TRUE_PEAK_MAX),
    ]
    overall_dicts = [asdict(check) for check in overall]
    return {"video": str(video), "duration": round(duration, 3), "cuts": [round(t, 3) for t in found],
            "shots": shots, "overall": overall_dicts,
            "passed": all(shot["passed"] for shot in shots) and all(c.passed is not False for c in overall)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--boundaries", help="Comma-separated shot starts in seconds (default: one shot)")
    parser.add_argument("--kinds", help=f"Comma-separated shot kinds: {', '.join(MOTION)}")
    parser.add_argument("--references", help="Comma-separated reference images per shot (none = skip)")
    parser.add_argument("--looks", help="Comma-separated screen_left / screen_right / none per shot")
    parser.add_argument("--caption-position", choices=["bottom", "middle"],
                        help="Check faces against this caption band")
    parser.add_argument("--caption-height", type=int, help="ASS canvas height (Script → Short landscape: 608)")
    args = parser.parse_args(argv)

    def listed(text, convert=str):
        return [None if item in ("", "-", "none") else convert(item) for item in text.split(",")] if text else None

    width, height, _, _ = probe(args.video)
    band = None
    if args.caption_position:
        band = caption_band(args.caption_position, height=args.caption_height or round(1080 * height / width))
    report = score_cut(args.video, listed(args.boundaries, float) or [0.0], kinds=listed(args.kinds),
                       references=listed(args.references, Path), looks=listed(args.looks), band=band)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
