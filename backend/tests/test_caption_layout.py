"""Captions move off faces per scene (caption_layout + build_ass placements + per-shot QA bands)."""
import pytest

from app.create import caption_layout, shot_qa
from app.models import Word
from app.pipeline import captions

CLOSE_UP = (0.35, 0.15, 0.65, 0.75)  # Spare Key close-up: face down to 75 % of the frame height
HIGH_FACE = (0.4, 0.1, 0.6, 0.4)


def test_bottom_kept_when_no_face_is_under_it():
    assert caption_layout.choose([HIGH_FACE], "bottom", None, 608, landscape=True) == ("bottom", 0.0)
    assert caption_layout.choose([], "bottom", None, 1920, landscape=False) == ("bottom", 0.0)


def test_close_up_moves_captions_low_on_landscape():
    position, covered = caption_layout.choose([CLOSE_UP], "bottom", None, 608, landscape=True)
    assert position == "low" and covered <= shot_qa.CAPTION_FACE_MAX
    assert shot_qa.covered_share(CLOSE_UP, shot_qa.caption_band("bottom", height=608)) > 0.05  # the old failure


def test_portrait_never_uses_low_and_falls_back_to_least_covered():
    face = (0.3, 0.2, 0.7, 0.85)
    position, _ = caption_layout.choose([face], "bottom", None, 1920, landscape=False)
    assert position in ("top", "middle") and position != "low"
    everywhere = (0.15, 0.1, 0.85, 0.9)  # a face filling the frame: nothing fits, pick the least bad
    position, covered = caption_layout.choose([everywhere], "bottom", None, 1920, landscape=False)
    assert covered > shot_qa.CAPTION_FACE_MAX and position in ("bottom", "top", "middle")


def test_top_band_sits_at_the_top():
    x0, y0, x1, y1 = shot_qa.caption_band("top", height=1920)
    assert y0 == pytest.approx(260 / 1920) and y1 < 0.3


def test_build_ass_uses_a_style_per_moved_scene():
    words = [Word(word=" one", start=0.1, end=0.5), Word(word=" two", start=2.1, end=2.5)]
    ass = captions.build_ass(words, [], n=1, position="bottom", animate=False, height=608,
                             placements=[(0, 2, "bottom"), (2, 4, "low")])
    styles = [line for line in ass.splitlines() if line.startswith("Style:")]
    assert [line.split(",")[0] for line in styles] == ["Style: Default", "Style: low"]
    assert styles[1].split(",")[-5] == "2" and styles[1].split(",")[-2] == str(round(0.04 * 608))
    events = [line.split(",")[3] for line in ass.splitlines() if line.startswith("Dialogue:")]
    assert events == ["Default", "low"]
    seam = captions.build_ass(words, [], middle=True, animate=False, placements=[(0, 4, "top")])
    assert "Style: top" not in seam and all(",Default," in line for line in seam.splitlines()
                                             if line.startswith("Dialogue:"))


def test_plan_keeps_requested_position_when_detection_fails(tmp_path, monkeypatch):
    def broken(video, sample_fps=caption_layout.SAMPLE_FPS):
        raise RuntimeError("no detector")

    monkeypatch.setattr(caption_layout, "scene_faces", broken)
    assert caption_layout.plan([tmp_path / "a.mp4"], "middle", None, 1920, False) == [
        {"position": "middle", "covered": None, "faces": None}]
    monkeypatch.setattr(caption_layout, "scene_faces", lambda video, sample_fps=2: [CLOSE_UP])
    assert caption_layout.plan([tmp_path / "a.mp4"], None, None, 608, True)[0]["position"] == "low"


def test_a_position_with_room_to_move_wins_over_a_tight_fit():
    """A chin just above the bottom band (Check shots then found 5-14 % as the animated head moved)."""
    chin = (0.3, 0.35, 0.7, 0.705)  # bottom band starts at 0.719 on 1280: clear by a hair
    position, covered = caption_layout.choose([chin], "bottom", None, 1280, landscape=False)
    assert position == "top" and covered == 0


def test_known_faces_move_captions_where_the_detector_saw_nothing(tmp_path, monkeypatch):
    """Cake Chaos shot 5: YuNet found Tiko's cartoon face in 1 of 7 frames and the captions covered his chin. The
    face box known from the composed still counts even when the detector misses it (or fails)."""
    chin = (0.3, 0.45, 0.7, 0.85)
    monkeypatch.setattr(caption_layout, "scene_faces", lambda video, sample_fps=2: [])
    videos = [tmp_path / "a.mp4", tmp_path / "b.mp4"]
    layout = caption_layout.plan(videos, "bottom", None, 1920, False, known=[[list(chin)], None])
    assert layout[0]["position"] != "bottom" and layout[0]["known"] == 1 and layout[0]["faces"] == 0
    assert layout[1] == {"position": "bottom", "covered": 0.0, "faces": 0}  # nothing known: unchanged

    def broken(video, sample_fps=2):
        raise RuntimeError("no detector")

    monkeypatch.setattr(caption_layout, "scene_faces", broken)
    assert caption_layout.plan(videos[:1], "bottom", None, 1920, False, known=[[list(chin)]])[0]["position"] != \
        "bottom"
    assert caption_layout.plan(videos[:1], "bottom", None, 1920, False)[0]["covered"] is None
