"""Autopilot = auto mode that checks its own work: pick complete moments, render, check every short, fix what it can,
and leave one short list of what still needs you (Activity → Needs you, the job's banner).

  choose()      the clip judge's verdicts decide (prepare asks for 2×N candidates so there are spares): the best N
                COMPLETE moments (ready, or complete after the judge's trim — the trim is applied) are approved;
                cut-off ideas (needs_context) and rejects never are. Fewer complete than asked → fewer shorts, said
                so. Nothing complete → NeedsReview: the job stops in review instead of rendering incomplete clips.
                No verdicts (judge off, no-speech videos) → prepare's own top N, as before.
  check_short() on the rendered file: loudness + true peak (render levels every short, so this guards it) and
                captions over a face (faces sampled at 2 fps, the caption band of the short's preset/position;
                shot_qa.CAPTION_FACE_MAX). Both caption positions are scored from the same faces, so a fix is only
                tried when the other position is really clear.
  fix           one re-render with the captions moved, kept only if it passes; a failed re-render keeps the first.

Measured on the 27 library shorts (2026-12-05): captions at the bottom covered 11 % of a face on 3; the middle was
worse on all three, so those go to "needs you" without a re-render. Loudness ran -26 to -7 LUFS before levels.py.
"""
import json
import logging
from pathlib import Path

from ..config import settings
from ..models import Clip

log = logging.getLogger(__name__)

COMPLETE = ("ready", "trim")


class NeedsReview(Exception):
    """Autopilot found nothing it should render on its own; the job goes to review with these clips."""

    def __init__(self, message: str, clips: list[Clip]):
        super().__init__(message)
        self.clips = clips


def choose(clips: list[Clip], n: int) -> dict:
    """Approve the best n complete clips (judge verdicts), apply their trims. Changes `clips` in place."""
    from .highlights import rank

    judged = [c for c in clips if c.review]
    if not judged:
        approved = [c.index for c in clips if c.approved]
        return {"asked": n, "judged": False, "approved": approved, "trimmed": [], "incomplete": 0, "rejected": 0,
                "short_by": max(0, n - len(approved))}
    complete = sorted((c for c in clips if c.review and c.review.verdict in COMPLETE), key=lambda c: -rank(c))
    chosen = {c.index for c in complete[:n]}
    trimmed = []
    for c in clips:
        c.approved = c.index in chosen
        if c.approved and c.review.verdict == "trim" and c.review.fix:
            c.start, c.end = c.review.fix.start, c.review.fix.end
            trimmed.append(c.index)
    verdicts = [c.review.verdict for c in judged]
    return {"asked": n, "judged": True, "approved": sorted(chosen), "trimmed": trimmed,
            "incomplete": verdicts.count("needs_context"), "rejected": verdicts.count("reject"),
            "short_by": max(0, n - len(chosen))}


def _caption_setup(clip: Clip) -> tuple[str, str] | None:
    """(position, preset) of the short's captions, or None when there is nothing to check (no captions, or the
    two-speaker stack, whose captions sit on the seam between the faces by design)."""
    o = clip.options
    if (o.caption_style or settings.caption_style) == "none" or clip.reframe == "split":
        return None
    return o.caption_position or settings.caption_position, o.caption_preset or settings.caption_preset


def check_short(job_dir: Path, clip: Clip) -> dict:
    """{"loudness"?, "true_peak"?, "captions"?: {value, passed, ...}, "passed"}; unmeasurable checks are left out."""
    from ..create import caption_layout, shot_qa

    video = job_dir / (clip.file or "")
    checks: dict = {}
    if not video.is_file():
        return {"passed": None}
    if settings.shorts_loudness_lufs is not None:
        lufs, peak = shot_qa.loudness(video)
        if lufs is not None:
            checks["loudness"] = {"value": lufs, "passed": shot_qa.LOUDNESS[0] <= lufs <= shot_qa.LOUDNESS[1]}
        if peak is not None:
            checks["true_peak"] = {"value": peak, "passed": peak <= shot_qa.TRUE_PEAK_MAX}
    setup = _caption_setup(clip)
    if setup:
        position, preset = setup
        try:
            boxes = caption_layout.scene_faces(video, sample_fps=2)
        except Exception as error:  # no detector: the check is skipped, never the short
            log.warning("Caption check on short %s skipped: %s", clip.index, error)
            boxes = None
        if boxes is not None:
            covers = {pos: round(caption_layout.worst_cover(boxes, pos, preset, 1920), 3)
                      for pos in ("bottom", "middle")}
            other = "middle" if position == "bottom" else "bottom"
            checks["captions"] = {"value": covers.get(position, covers["bottom"]), "position": position,
                                  "passed": covers.get(position, covers["bottom"]) <= shot_qa.CAPTION_FACE_MAX,
                                  "clear": other if covers[other] <= shot_qa.CAPTION_FACE_MAX else None}
    checks["passed"] = all(check["passed"] for check in checks.values() if isinstance(check, dict))
    return checks


def check_and_fix(job_dir: Path, clips: list[Clip], render_one, report=None) -> list[dict]:
    """Check every rendered short (clip.checks); move captions off a face when the other position is clear (one
    re-render, kept only if it passes). Returns the fixes made: [{index, what, from, to}]."""
    fixed = []
    rendered = [c for c in clips if c.file]
    for number, clip in enumerate(rendered, 1):
        if report:
            report(number / max(1, len(rendered)), f"Checking short {clip.index}")
        try:
            checks = check_short(job_dir, clip)
        except Exception as error:  # a check never fails a job
            log.warning("Checking short %s failed: %s", clip.index, error)
            continue
        captions = checks.get("captions") or {}
        if captions and not captions["passed"] and captions.get("clear"):
            before = clip.options
            clip.options = before.model_copy(update={"caption_position": captions["clear"]})
            try:
                render_one(job_dir, clip)
                again = check_short(job_dir, clip)
            except Exception as error:
                log.warning("Re-rendering short %s with moved captions failed: %s", clip.index, error)
                again = None
            moved = (again or {}).get("captions") or {}
            if moved and moved["value"] <= captions["value"]:  # better (or as good): keep the new render
                if moved["passed"]:
                    fixed.append({"index": clip.index, "what": "captions", "from": captions["position"],
                                  "to": captions["clear"]})
                checks = {**again, **({"fixed": ["captions"]} if moved["passed"] else {})}
            else:  # put the first version back (a failed re-render wrote nothing: atomic output)
                clip.options = before
                if again is not None:
                    try:
                        render_one(job_dir, clip)
                    except Exception as error:
                        log.warning("Restoring short %s failed: %s", clip.index, error)
        clip.checks = checks
    return fixed


def needs_you(summary: dict, clips: list[Clip]) -> list[dict]:
    """What is left for a person after the autopilot: [{index | None, text}]."""
    items = []
    if summary.get("short_by"):
        why = []
        if summary.get("incomplete"):
            why.append(f"{summary['incomplete']} cut-off idea{'s' if summary['incomplete'] > 1 else ''}")
        if summary.get("rejected"):
            why.append(f"{summary['rejected']} rejected")
        items.append({"index": None, "text": f"Made {len(summary.get('approved') or [])} of the {summary['asked']} "
                                             f"shorts you asked for: the other moments were not complete"
                                             + (f" ({', '.join(why)})" if why else "")})
    texts = {"captions": "the captions cover a face", "loudness": "the sound level is off",
             "true_peak": "the sound clips"}
    for clip in clips:
        failed = [name for name, check in (clip.checks or {}).items() if isinstance(check, dict)
                  and check.get("passed") is False]
        if failed:
            items.append({"index": clip.index, "text": f"short {clip.index}: "
                                                       + "; ".join(texts.get(name, name) for name in failed)})
    return items


def write(job_dir: Path, summary: dict) -> None:
    from ..files import atomic_output

    with atomic_output(job_dir / "autopilot.json") as staged:
        staged.write_text(json.dumps(summary, indent=2), encoding="utf-8")
