"""Every short at one loudness (levels.py): fixed gain + limiter on the audio, video untouched."""
import subprocess

from app.create import shot_qa
from app.pipeline import levels


def test_gain_rules():
    assert levels.gain_for(None, None, -14) is None  # no audio
    assert levels.gain_for(-80, -60, -14) is None  # silence is not boosted
    assert levels.gain_for(-14.3, -3.0, -14) is None  # close enough, safe peaks
    assert levels.gain_for(-14.3, 0.4, -14) == 0.3  # at the level but clipping: the limiter pass runs
    assert levels.gain_for(-24.8, -8.8, -14) == 10.8
    assert levels.gain_for(-40, -20, -14) == levels.MAX_BOOST_DB  # a near-silent source is not raised all the way
    assert levels.gain_for(-7.2, 0.5, -14) == -6.8


def _video_md5(path):
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy", "-f", "md5", "-"],
                          capture_output=True, text=True, check=True).stdout


def test_a_quiet_short_is_levelled_and_its_picture_is_untouched(tmp_path):
    clip = tmp_path / "short_1.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=180x320:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-af", "volume=-4dB", "-t", "4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip)], check=True)
    picture = _video_md5(clip)
    before = levels.level(clip, -14.0)
    assert before["gain"] > 5
    lufs, peak = shot_qa.loudness(clip)
    assert abs(lufs - -14.0) < 1.5 and peak <= -1.0
    assert _video_md5(clip) == picture
    assert levels.level(clip, -14.0)["gain"] == 0.0  # already there: left alone
    assert not list(tmp_path.glob(".level-*"))


def test_off_means_untouched(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "shorts_loudness_lufs", None)
    clip = tmp_path / "x.mp4"
    clip.write_bytes(b"not a video")
    assert levels.level(clip) is None and clip.read_bytes() == b"not a video"
