"""Talking lips with LivePortrait (lips.py): never runs the real worker — run_worker is faked."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.models import Shot
from app.pipeline import broll, lips, mouth, script_short, story_job, visuals


def _still(path: Path) -> Image.Image:
    """A cartoon-ish face: skin oval, two eyes, a dark mouth (textured so patch tracking has something to follow)."""
    picture = Image.new("RGB", (240, 320), (90, 120, 160))
    draw = ImageDraw.Draw(picture)
    draw.ellipse((50, 60, 190, 240), fill=(230, 180, 150))
    for x in (90, 150):
        draw.ellipse((x - 12, 120, x + 12, 140), fill=(30, 30, 30))
    draw.ellipse((95, 185, 145, 200), fill=(80, 20, 30))
    draw.line((100, 192, 140, 192), fill=(250, 250, 250), width=2)
    picture.save(path)
    return picture


def _clip(still: Path, out: Path, seconds: float) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(still), "-t", str(seconds), "-r", "24",
                    "-vf", "scale=240:320", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def _voice(out: Path, seconds: float = 2.0) -> Path:
    """Speech-like bursts: a tone switched on and off at syllable rate from 0.5 s to 1.5 s."""
    rate = 16000
    t = np.arange(int(seconds * rate)) / rate
    tone = 0.3 * np.sin(2 * np.pi * 220 * t) * ((t > 0.5) & (t < 1.5)) * (np.sin(2 * np.pi * 4 * t) > 0)
    raw = out.with_suffix(".f32")
    raw.write_bytes(tone.astype(np.float32).tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", str(raw),
                    str(out)], check=True)
    return out


class FakeWorker:
    """Writes what the real worker would: <k>.png (the crop tinted red = "edited") and n<k>.png (the crop as is)."""

    def __init__(self):
        self.jobs = []

    def __call__(self, job_file, progress=None):
        job = json.loads(Path(job_file).read_text())
        self.jobs.append(job)
        frames = 0
        for item in job["items"]:
            out = Path(item["out_dir"])
            out.mkdir(parents=True, exist_ok=True)
            for k, crop in enumerate(item["crops"]):
                face = Image.open(crop).convert("RGB").resize((512, 512))
                face.save(out / f"n{k}.png")
                edited = np.asarray(face).astype(np.int16)
                edited[..., 0] = np.minimum(255, edited[..., 0] + 120 * (item["frames"][k]["open"] > 0))
                Image.fromarray(edited.astype(np.uint8)).save(out / f"{k}.png")
                frames += 1
            if progress:
                progress(frames, frames)
        return {"frames": frames, "seconds": 0.1}


@pytest.fixture
def library(tmp_path, monkeypatch):
    root = tmp_path / "library"
    root.mkdir()
    monkeypatch.setattr(broll, "library_root", lambda: root)
    return root


def test_blinks_are_regular_brief_and_repeatable():
    closing = lips.blinks(240, "shot-1")
    assert closing.max() == 1.0 and closing.min() == 0.0
    starts = [k for k in range(1, 240) if closing[k] > 0 and closing[k - 1] == 0] + ([0] if closing[0] else [])
    assert len(starts) >= 2 and all(b - a >= lips.BLINK_GAP[0] for a, b in zip(starts, starts[1:], strict=False))
    assert (closing > 0).mean() < 0.15  # eyes open nearly all the time
    assert (lips.blinks(240, "shot-1") == closing).all() and not (lips.blinks(240, "shot-2") == closing).all()


def test_the_key_changes_with_the_voice_and_the_timing_only(tmp_path):
    voice = _voice(tmp_path / "voice.wav")
    other = _voice(tmp_path / "other.wav", seconds=1.2)
    job = lips.Job(clip=tmp_path / "a.mp4", narration=voice, start=0.0, end=2.0, gates=[(0.5, 1.5)], name="t")
    same = lips.Job(clip=tmp_path / "a.mp4", narration=voice, start=0.0, end=2.0, gates=[(0.5, 1.5)], name="t2")
    assert lips.key(job) == lips.key(same)  # the name (revision tag) alone does not matter
    for changed in (lips.Job(clip=tmp_path / "b.mp4", narration=voice, start=0, end=2, gates=[(0.5, 1.5)], name="t"),
                    lips.Job(clip=tmp_path / "a.mp4", narration=voice, start=0, end=2, gates=[(0.4, 1.5)], name="t"),
                    lips.Job(clip=tmp_path / "a.mp4", narration=voice, start=0.3, end=2.3, gates=[(0.5, 1.5)],
                             name="t")):
        assert lips.key(changed) != lips.key(job)
    assert lips.key(lips.Job(clip=tmp_path / "a.mp4", narration=other, start=0, end=2, gates=[(0.5, 1.5)],
                             name="t")) != lips.key(job)  # a re-recorded voice (other samples)


def test_lips_follow_the_mark_and_open_only_on_the_speakers_words(tmp_path, library, monkeypatch):
    still = _still(tmp_path / "still.png")
    clip = _clip(tmp_path / "still.png", library / "shot.mp4", 1.0)  # shorter than the scene: held
    worker = FakeWorker()
    monkeypatch.setattr(lips, "run_worker", worker)
    job = lips.Job(clip=clip, narration=_voice(tmp_path / "voice.wav"), start=0.0, end=2.0, gates=[(0.5, 1.5)],
                   name="abc-1-0", anchor=(0.5, 0.6, 0.21), still=still, face=[0.2, 0.18, 0.8, 0.75])
    result = lips.talk_many([job])[0]
    item = worker.jobs[0]["items"][0]
    assert len(item["crops"]) == 48 and item["reference"] == item["crops"][0]  # 2 s at 24 fps, first frame = still
    opened = [k for k, frame in enumerate(item["frames"]) if frame["open"] > 0]
    assert opened and 0.5 * 24 <= opened[0] and opened[-1] <= 1.5 * 24 + 2  # shut outside the line (+2 to close)
    assert item["open_max"] == lips.OPEN_MAX and any(frame["blink"] > 0 for frame in item["frames"])
    assert result["tracker"] == "design mark" and result["frames"] == 48 and result["key"] == lips.key(job)
    video = library / result["name"]
    assert video.is_file() and result["name"].endswith("(lips).mp4")
    frames = mouth._frames(video)
    assert len(frames) == 48
    talking, silent = frames[opened[len(opened) // 2]], frames[2]
    mouth_box = (slice(180, 205), slice(95, 145))  # BGR: the "edited" (red-tinted) face pasted only while talking
    assert talking[mouth_box][..., 2].mean() > silent[mouth_box][..., 2].mean() + 20


def test_a_face_that_cannot_be_followed_is_left_alone(tmp_path, library, monkeypatch):
    plain = tmp_path / "plain.png"
    Image.new("RGB", (240, 320), (120, 120, 120)).save(plain)
    clip = _clip(plain, library / "plain.mp4", 2.0)
    worker = FakeWorker()
    monkeypatch.setattr(lips, "run_worker", worker)
    job = lips.Job(clip=clip, narration=_voice(tmp_path / "voice.wav"), start=0, end=2, gates=[(0.5, 1.5)],
                   name="x")  # no mark, and face_id finds no face (no models in tests)
    silent = lips.Job(clip=clip, narration=job.narration, start=0, end=2, gates=[], name="y")
    assert lips.talk_many([job, silent]) == [None, None] and worker.jobs == []


@pytest.fixture
def talking_story(tmp_path, library, monkeypatch):
    still = tmp_path / "still.png"
    _still(still)
    _clip(still, library / "zara.mp4", 2.0)
    monkeypatch.setattr(visuals, "image_path", lambda ident: still)
    voice = _voice(tmp_path / "voice.wav")
    monkeypatch.setattr(script_short, "preview_file", lambda ident: voice)
    planned = {"scene_starts": [0], "preview_id": "p", "talk": [None], "assets": [None], "images": ["img1"],
               "revisions": [0], "speakers": ["zara"], "mouth_marks": [{"zara": [0.5, 0.6, 0.21]}],
               "faces": [{"zara": [0.2, 0.18, 0.8, 0.75]}],
               "motion": [{"asset": "clip-asset", "name": "zara.mp4"}]}
    meta = {"lines": [{"start": 0.5, "end": 1.5}], "duration": 2.0}
    plan = [Shot(kind="close_up", cast=["zara"], speaker="zara")]
    return planned, plan, meta


def test_a_story_talks_with_lips_and_keeps_them_while_nothing_changed(talking_story, monkeypatch):
    planned, plan, meta = talking_story
    worker = FakeWorker()
    monkeypatch.setattr(lips, "available", lambda: None)
    monkeypatch.setattr(lips, "run_worker", worker)
    messages = []
    story_job._talk(planned, plan, [0], meta, story_job.StoryOptions(), lambda *a: messages.append(a[-1]))
    record = planned["talk"][0]
    assert record["kind"] == "lips" and record["applied"] and planned["assets"][0] == record["asset"] != "clip-asset"
    assert any("Talking lips on 1 shot" in m for m in messages)
    story_job._talk(planned, plan, [0], meta, story_job.StoryOptions(), lambda *a: None)  # a line edit elsewhere
    assert len(worker.jobs) == 1 and planned["assets"][0] == record["asset"]  # same clip + voice: kept
    planned["revisions"][0] += 1
    planned["motion"][0] = {"asset": "new-clip", "name": "zara.mp4"}
    meta["lines"][0]["end"] = 1.2  # the line was re-recorded shorter
    story_job._talk(planned, plan, [0], meta, story_job.StoryOptions(), lambda *a: None)
    assert len(worker.jobs) == 2


def test_without_liveportrait_or_when_it_fails_the_painted_mouth_takes_over(talking_story, monkeypatch):
    planned, plan, meta = talking_story
    painted = []
    monkeypatch.setattr(mouth, "flap_scene", lambda *a, **k: painted.append(a) or {
        "asset": "painted", "speaking": 0.5, "tracker": "design mark"})
    story_job._talk(planned, plan, [0], meta, story_job.StoryOptions(), lambda *a: None)  # not installed (tests)
    assert planned["talk"][0]["kind"] == "mouth" and planned["assets"][0] == "painted"

    def broken(job_file, progress=None):
        raise RuntimeError("CUDA out of memory")

    monkeypatch.setattr(lips, "available", lambda: None)
    monkeypatch.setattr(lips, "run_worker", broken)
    story_job._talk(planned, plan, [0], meta, story_job.StoryOptions(), lambda *a: None)
    assert planned["talk"][0]["kind"] == "mouth" and len(painted) == 2


def test_the_painted_mouth_draws_no_line_past_its_corners():
    """The Reminder App: a 1-2 px line of mouth colour ran across the whole face at the mouth line."""
    frame = np.full((200, 300, 3), 180, np.uint8)
    left, right = np.array([130.0, 100.0], np.float32), np.array([170.0, 100.0], np.float32)
    opened = mouth.open_mouth(frame, left, right, 1.0)
    row = opened[98:102]
    assert (row[:, :100] == 180).all() and (row[:, 200:] == 180).all()  # beyond the corners: untouched
    assert (opened[100:110, 145:155] < 150).any()  # the opening itself is still there


def test_the_time_estimate_counts_quick_lips_only_when_they_run(tmp_path, monkeypatch):
    plain = story_job.estimate(20, 2, talking="mouth", motion="ltx", root=tmp_path, draft=True)
    monkeypatch.setattr(lips, "available", lambda: None)
    with_lips = story_job.estimate(20, 2, talking="mouth", motion="ltx", root=tmp_path, draft=True)
    from app.pipeline import story

    footage = (20 - story.ESTABLISH) * 0.8
    extra = (story_job.LIPS_START + story_job.LIPS_PER_SECOND * footage) / 60
    assert with_lips["minutes"][1] > plain["minutes"][1]  # the draft talks with lips too
    assert abs((with_lips["minutes"][0] - plain["minutes"][0]) - extra * 0.8) <= 1  # _range: low = ×0.8, rounded
