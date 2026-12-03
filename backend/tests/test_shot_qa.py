"""Shot QA gates on synthetic clips (real ffmpeg, no GPU, no face model download)."""
import json
import shutil
import subprocess

import pytest

from app.pipeline import shot_qa

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *map(str, args)], check=True)


@pytest.fixture
def clips(tmp_path):
    red_blue = tmp_path / "red-blue.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=red:s=160x90:r=24:d=0.5", "-f", "lavfi",
           "-i", "color=c=blue:s=160x90:r=24:d=0.5", "-f", "lavfi", "-i", "sine=f=1000:d=1",
           "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v];[2:a]volume=0.1[a]", "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", red_blue)
    moving = tmp_path / "moving.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x90:r=24:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", moving)
    reference = tmp_path / "reference.png"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x180:r=1:d=1", "-frames:v", "1", reference)
    held = tmp_path / "held.mp4"
    ffmpeg("-loop", "1", "-framerate", "24", "-i", reference, "-t", "1", "-vf", "scale=160:90",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", held)
    return {"red_blue": red_blue, "moving": moving, "reference": reference, "held": held}


def checks(shot):
    return {check["name"]: check for check in shot["checks"]}


def test_motion_band_and_jumps(clips):
    still = checks(shot_qa.score_shot(clips["red_blue"], end=0.45, kind="reaction"))
    assert still["motion"]["value"] < 0.3 and still["motion"]["passed"] is False  # a frozen reaction fails
    assert shot_qa.score_shot(clips["red_blue"], end=0.45, kind="still")["passed"]
    moving = checks(shot_qa.score_shot(clips["moving"], kind="any"))
    assert moving["motion"]["value"] > 0.2 and moving["jumps"]["passed"]

    found = shot_qa.scene_changes(clips["red_blue"])
    assert found == [pytest.approx(0.5, abs=0.05)]
    planned = shot_qa.score_cut(clips["red_blue"], [0, 0.5], kinds=["still", "still"])
    assert all(checks(shot)["jumps"]["passed"] for shot in planned["shots"])
    unplanned = shot_qa.score_cut(clips["red_blue"], [0], kinds=["still"])
    assert checks(unplanned["shots"][0])["jumps"]["value"] == [pytest.approx(0.5, abs=0.05)]
    assert not unplanned["passed"]


def test_identity_against_reference(clips, tmp_path):
    same = checks(shot_qa.score_shot(clips["held"], kind="still", reference=clips["reference"]))
    assert same["identity"]["value"] > 0.9 and same["identity"]["passed"]
    other = tmp_path / "other.png"
    ffmpeg("-f", "lavfi", "-i", "color=c=green:s=320x180", "-frames:v", "1", other)
    different = checks(shot_qa.score_shot(clips["held"], kind="still", reference=other))
    assert different["identity"]["passed"] is False


def test_loudness_and_missing_audio(clips):
    integrated, peak = shot_qa.loudness(clips["red_blue"])
    assert -44 < integrated < -38 and peak < -1  # lavfi sine is 1/8 amplitude; x0.1 → about -38 dBFS peak
    report = shot_qa.score_cut(clips["red_blue"], [0, 0.5], kinds=["still", "still"])
    overall = {check["name"]: check for check in report["overall"]}
    assert overall["loudness"]["passed"] is False and overall["true_peak"]["passed"]
    assert shot_qa.loudness(clips["moving"]) == (None, None)
    silent = {c["name"]: c for c in shot_qa.score_cut(clips["moving"], [0])["overall"]}
    assert silent["loudness"]["passed"] is None  # cannot be measured, so it does not fail the cut


def test_caption_band_faces_and_eyeline():
    x0, y0, x1, y1 = shot_qa.caption_band("bottom", height=608)  # Script → Short landscape (text scaled √(608/1920))
    assert (x0, x1) == (0.15, 0.85) and y0 == pytest.approx(0.69, abs=0.01) and y1 == pytest.approx(0.78, abs=0.01)
    middle = shot_qa.caption_band("middle", height=1920)
    assert middle[1] < 0.5 < middle[3]

    chin = shot_qa.face_box((0.5, 0.18, 1.0, 0.45, 0.6))  # a close-up: 30 % wide, 60 % tall, centred at 45 %
    assert chin == pytest.approx((0.35, 0.15, 0.65, 0.75))
    assert shot_qa.covered_share(chin, (x0, y0, x1, y1)) == pytest.approx(0.06 / 0.6, abs=0.02)
    assert shot_qa.covered_share((0.1, 0.1, 0.3, 0.3), (x0, y0, x1, y1)) == 0
    assert shot_qa.face_box((0.5, 0.1, 1.0)) is None  # simple detectors without a box

    assert shot_qa.eyeline([-0.2, -0.15, 0.1], "screen_left") == (-0.15, True)
    assert shot_qa.eyeline([0.01, -0.02, 0.0], "screen_left") == (0.0, False)  # facing the camera
    assert shot_qa.eyeline([], "screen_left") == (None, None)  # Haar: no landmarks


def test_cli_reports_json_and_exit_code(clips, capsys):
    code = shot_qa.main([str(clips["red_blue"]), "--boundaries", "0,0.5", "--kinds", "still,still",
                         "--references=none,none"])
    report = json.loads(capsys.readouterr().out)
    assert code == 1 and report["cuts"] == [pytest.approx(0.5, abs=0.05)]
    assert [shot["start"] for shot in report["shots"]] == [0, 0.5]


def test_cast_check_uses_face_identity(clips, monkeypatch):
    from app.pipeline import face_id

    monkeypatch.setattr(face_id, "cast_match", lambda video, start, end, cast: ({"asha": 0.62, "kabir": 0.21}, False))
    shot = checks(shot_qa.score_shot(clips["moving"], kind="any", cast={"asha": clips["reference"],
                                                                         "kabir": clips["reference"]}))
    assert shot["cast"]["value"] == {"asha": 0.62, "kabir": 0.21} and shot["cast"]["passed"] is False
    assert "cast" not in checks(shot_qa.score_shot(clips["moving"], kind="any"))
    monkeypatch.undo()
    monkeypatch.setattr(face_id, "_models", lambda: None)  # no model: unmeasured, never a failure
    assert face_id.cast_match(clips["moving"], 0, 1, {"asha": clips["reference"]}) == (None, None)


def test_props_read_as_faces_are_dropped_next_to_a_real_face():
    real, goggles, other_person = (0.5, 0.1, 0.83, 0.5, 0.4), (0.7, 0.05, 0.68, 0.1, 0.2), (0.2, 0.1, 0.81, 0.5, 0.4)
    assert shot_qa.real_faces([real, goggles]) == [real]
    assert shot_qa.real_faces([real, other_person]) == [real, other_person]  # two people score alike
    assert shot_qa.real_faces([goggles]) == [goggles]  # alone, a weak face is still a face
