"""Autopilot (auto mode): complete moments only, every short checked, captions moved off a face when the other
position is clear, the rest listed for you; the Worker parks a job with nothing complete in review."""
import json

import pytest

from app.activity import attention
from app.config import settings
from app.create import caption_layout, shot_qa
from app.models import Clip, ClipFix, ClipReview, Job, JobMode, JobStatus
from app.pipeline import autopilot


def _clip(index, score, verdict=None, fix=None, approved=False, start=0.0, end=30.0, **fields):
    review = ClipReview(verdict=verdict, start=start, end=end, fix=ClipFix(start=fix[0], end=fix[1]) if fix else None
                        ) if verdict else None
    return Clip(index=index, start=start, end=end, title=f"c{index}", hook="h", score=score, approved=approved,
                review=review, **fields)


def test_choose_approves_the_best_complete_moments_and_applies_their_trims():
    clips = [_clip(1, 9, "needs_context", approved=True), _clip(2, 8, "trim", fix=(2.0, 28.0), approved=True),
             _clip(3, 7, "reject"), _clip(4, 6, "ready"), _clip(5, 5, "ready"), _clip(6, 4, "trim", fix=(1, 20))]
    summary = autopilot.choose(clips, 3)
    assert summary["approved"] == [2, 4, 5] and summary["short_by"] == 0
    assert [c.index for c in clips if c.approved] == [2, 4, 5]
    assert (clips[1].start, clips[1].end) == (2.0, 28.0) and summary["trimmed"] == [2]
    assert clips[5].start == 0.0  # not chosen: its suggested trim is left for you
    assert summary["incomplete"] == 1 and summary["rejected"] == 1


def test_choose_makes_fewer_rather_than_incomplete_shorts_and_keeps_unjudged_picks():
    clips = [_clip(1, 9, "needs_context", approved=True), _clip(2, 8, "ready"), _clip(3, 7, "reject")]
    summary = autopilot.choose(clips, 3)
    assert summary["approved"] == [2] and summary["short_by"] == 2
    plain = [_clip(1, 9, approved=True), _clip(2, 8, approved=True), _clip(3, 7)]
    assert autopilot.choose(plain, 2) == {"asked": 2, "judged": False, "approved": [1, 2], "trimmed": [],
                                          "incomplete": 0, "rejected": 0, "short_by": 0}


@pytest.fixture
def measured(monkeypatch, tmp_path):
    """A rendered short whose loudness and faces the test decides."""
    state = {"lufs": (-14.2, -2.0), "faces": [(0.3, 0.62, 0.7, 0.8)]}  # a face low in the frame
    monkeypatch.setattr(shot_qa, "loudness", lambda video: state["lufs"])
    monkeypatch.setattr(caption_layout, "scene_faces", lambda video, sample_fps=2: state["faces"])
    (tmp_path / "short_1.mp4").write_bytes(b"mp4")
    return state


def test_check_short_scores_both_caption_positions_from_one_face_scan(measured, tmp_path):
    clip = _clip(1, 9, file="short_1.mp4")
    bottom = caption_layout.worst_cover(measured["faces"], "bottom", settings.caption_preset, 1920)
    middle = caption_layout.worst_cover(measured["faces"], "middle", settings.caption_preset, 1920)
    checks = autopilot.check_short(tmp_path, clip)
    assert checks["loudness"]["passed"] and checks["true_peak"]["passed"]
    assert checks["captions"]["value"] == round(bottom, 3)
    assert checks["captions"]["passed"] is (bottom <= shot_qa.CAPTION_FACE_MAX)
    assert checks["captions"]["clear"] == ("middle" if middle <= shot_qa.CAPTION_FACE_MAX else None)
    split = _clip(1, 9, file="short_1.mp4", reframe="split")  # captions on the seam by design: not checked
    assert "captions" not in autopilot.check_short(tmp_path, split)
    measured["lufs"] = (-24.0, 0.4)
    loud = autopilot.check_short(tmp_path, clip)
    assert loud["loudness"]["passed"] is False and loud["true_peak"]["passed"] is False and not loud["passed"]


def test_captions_move_when_the_other_position_is_clear(measured, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "caption_position", "bottom")
    measured["faces"] = [(0.3, 0.70, 0.7, 0.95)]  # a face down at the bottom; the middle band is clear
    assert autopilot.check_short(tmp_path, _clip(1, 9, file="short_1.mp4"))["captions"]["clear"] == "middle"
    renders = []

    def render_one(job_dir, clip):
        renders.append(clip.options.caption_position)
        measured["faces"] = [(0.3, 0.70, 0.7, 0.95)]

    clip = _clip(1, 9, file="short_1.mp4")
    fixed = autopilot.check_and_fix(tmp_path, [clip], render_one)
    assert renders == ["middle"] and fixed == [{"index": 1, "what": "captions", "from": "bottom", "to": "middle"}]
    assert clip.options.caption_position == "middle" and clip.checks["passed"] and clip.checks["fixed"]


def test_a_worse_retake_puts_the_first_version_back(measured, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "caption_position", "bottom")
    measured["faces"] = [(0.3, 0.70, 0.7, 0.95)]
    renders = []

    def render_one(job_dir, clip):  # the face moved in the new render: the middle is now covered more
        renders.append(clip.options.caption_position)
        measured["faces"] = [(0.3, 0.70, 0.7, 0.95)] if clip.options.caption_position is None else [
            (0.3, 0.45, 0.7, 0.55)]

    clip = _clip(1, 9, file="short_1.mp4")
    autopilot.check_and_fix(tmp_path, [clip], render_one)
    assert renders == ["middle", None] and clip.options.caption_position is None
    assert clip.checks["captions"]["passed"] is False


def test_needs_you_lists_missing_shorts_and_failed_checks():
    summary = {"asked": 3, "approved": [2], "short_by": 2, "incomplete": 1, "rejected": 1}
    clip = _clip(2, 8, checks={"captions": {"value": 0.11, "passed": False}, "loudness": {"passed": True},
                               "passed": False})
    items = autopilot.needs_you(summary, [clip])
    assert items[0]["text"].startswith("Made 1 of the 3 shorts") and "1 cut-off idea" in items[0]["text"]
    assert items[1] == {"index": 2, "text": "short 2: the captions cover a face"}


def test_the_worker_parks_a_job_with_nothing_complete_in_review(tmp_path, monkeypatch):
    from app.jobs import JobStore, Worker
    from app.pipeline.orchestrator import Steps

    def run(source, job_dir, n, report, **kwargs):
        autopilot.write(job_dir, {"asked": n, "approved": [], "short_by": n,
                                  "needs_you": [{"index": None, "text": "No complete moment found"}]})
        raise autopilot.NeedsReview("Autopilot found no complete moment", [_clip(1, 9, "needs_context")])

    store = JobStore(tmp_path)
    job = store.create("https://youtu.be/x", 2, JobMode.auto)
    Worker(store, steps=Steps(run=run))._run("run", job.id, "https://youtu.be/x")
    parked = store.get(job.id)
    assert parked.status == JobStatus.review and len(parked.clips) == 1 and parked.error is None
    assert parked.autopilot["short_by"] == 2 and "no complete moment" in parked.message

    def run_ok(source, job_dir, n, report, **kwargs):
        autopilot.write(job_dir, {"asked": n, "approved": [1], "short_by": 1,
                                  "needs_you": [{"index": None, "text": "Made 1 of the 2 shorts"}]})
        return [_clip(1, 9, "ready", approved=True, file="short_1.mp4")]

    again = store.create("https://youtu.be/y", 2, JobMode.auto)
    Worker(store, steps=Steps(run=run_ok))._run("run", again.id, "https://youtu.be/y")
    done = store.get(again.id)
    assert done.status == JobStatus.done and done.autopilot["approved"] == [1]
    items = attention([done], [], [])
    assert items[0]["text"] == "Autopilot: Made 1 of the 2 shorts" and items[0]["open"]["id"] == again.id


def test_autopilot_json_round_trips(tmp_path):
    autopilot.write(tmp_path, {"asked": 1})
    assert json.loads((tmp_path / "autopilot.json").read_text()) == {"asked": 1}
    assert Job(id="x", source="s", autopilot={"asked": 1}).autopilot == {"asked": 1}


def test_cli_writes_clips_with_dates_and_stops_cleanly_when_nothing_is_complete(tmp_path, monkeypatch, capsys):
    import sys
    from datetime import UTC, datetime

    from app import cli
    from app.models import Post

    clip = _clip(1, 9, "ready", approved=True, file="short_1.mp4")
    clip.content = {"x": Post(platform="x", angle="hot_take", text="hi", posted_at=datetime.now(UTC))}
    monkeypatch.setattr(cli, "run_pipeline", lambda *a, **k: [clip])
    monkeypatch.setattr(sys, "argv", ["cli", "video.mp4", "--out", str(tmp_path)])
    cli.main()
    assert json.loads((tmp_path / "clips.json").read_text())[0]["content"]["x"]["posted_at"]

    def stop(*a, **k):
        raise autopilot.NeedsReview("Autopilot found no complete moment", [])

    monkeypatch.setattr(cli, "run_pipeline", stop)
    with pytest.raises(SystemExit) as code:
        cli.main()
    assert code.value.code == 2 and "no complete moment" in capsys.readouterr().out


def test_judging_stops_once_enough_are_complete_and_choose_picks_the_same(monkeypatch):
    from app.pipeline import judge

    verdicts = {1: "needs_context", 2: "ready", 3: "reject", 4: "trim", 5: "ready", 6: "ready"}
    judged = []

    def review(segs, clip, llm, scenes=None):
        judged.append(clip.index)
        return ClipReview(verdict=verdicts[clip.index], start=clip.start, end=clip.end,
                          fix=ClipFix(start=1.0, end=29.0) if verdicts[clip.index] == "trim" else None)

    monkeypatch.setattr(judge, "review", review)

    def candidates():  # listed by time, not by score: the early stop must go best first
        return [_clip(i, score) for i, score in ((5, 5), (1, 9), (3, 7), (6, 4), (2, 8), (4, 6))]

    full = candidates()
    judge.review_all([], full, None)
    early = candidates()
    counts = judge.review_all([], early, None, enough=2)
    assert judged[6:] == [1, 2, 3, 4] and counts == {"needs_context": 1, "ready": 1, "reject": 1, "trim": 1,
                                                       "unjudged": 2}
    assert autopilot.choose(early, 2)["approved"] == autopilot.choose(full, 2)["approved"] == [2, 4]
    assert [c.start for c in early if c.index == 4] == [1.0]  # the trim was applied
    few = candidates()
    assert "unjudged" not in judge.review_all([], few, None, enough=5)  # not enough complete: every one judged
