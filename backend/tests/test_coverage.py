"""Shot coverage: long scenes are split at line starts and covered like an editor would (pure)."""
from app.models import Shot
from app.pipeline import coverage


def spans(lengths, gap=0.5):
    out, t = [], 0.0
    for length in lengths:
        out.append((t, t + length))
        t += length + gap
    return out, t - gap


def test_short_scenes_are_left_alone():
    lines, duration = spans([1.0, 1.2, 1.0])
    plan = [Shot(kind="two_shot", cast=["a", "b"]), Shot(kind="close_up", cast=["b"], speaker="b", look="screen_left")]
    out, starts = coverage.cover(plan, [0, 2], lines, ["a", "a", "b"], duration, max_seconds=3.4)
    assert out == plan and starts == [0, 2]


def test_a_long_last_scene_gets_coverage_on_the_same_set():
    """Tiny Wings: the last close-up held 11 s over six lines from both characters."""
    lines, duration = spans([1.0] * 8)
    speakers = ["a", "b", "a", "a", "a", "b", "a", "a"]
    plan = [Shot(kind="two_shot", cast=["a", "b"], location="workshop"),
            Shot(kind="close_up", cast=["a"], speaker="a", look="screen_right", location="workshop", action="grins")]
    out, starts = coverage.cover(plan, [0, 2], lines, speakers, duration, max_seconds=3.4,
                                 names={"a": "Zara", "b": "Tiko"})
    lengths = coverage.scene_lengths(starts, lines, duration)
    assert len(out) > 2 and max(lengths) <= 3.4 + 1e-6
    assert starts == sorted(set(starts)) and starts[0] == 0  # line starts, increasing
    assert all(shot.location == "workshop" for shot in out)
    for shot, line in zip(out, starts, strict=True):  # whoever talks in a close-up is the line's speaker
        if shot.kind == "close_up":
            assert shot.speaker == speakers[line]
    kinds = [shot.kind for shot in out[1:]]
    assert "reaction" in kinds and "close_up" in kinds
    reaction = next(shot for shot in out if shot.kind == "reaction")
    assert reaction.cast == ["b"] and reaction.look == "screen_left" and "Zara" in reaction.action


def test_one_character_alternates_close_and_wide_and_long_lines_stay_whole():
    lines, duration = spans([1.5, 1.5, 4.5, 1.5, 1.5])
    plan = [Shot(kind="close_up", cast=["a"], speaker="a", look="screen_right")]
    out, starts = coverage.cover(plan, [0], lines, ["a"] * 5, duration, max_seconds=3.0)
    assert [shot.kind for shot in out][:3] == ["close_up", "wide", "close_up"]
    assert 2 in starts and 3 in starts  # the 4.5 s line is one part (no mid-sentence cut)


def test_shot_count_is_capped_keeping_the_story_shots():
    lines, duration = spans([1.0] * 40, gap=0.1)
    plan = [Shot(kind="two_shot", cast=["a", "b"]), Shot(kind="close_up", cast=["a"], speaker="a")]
    out, starts = coverage.cover(plan, [0, 20], lines, ["a", "b"] * 20, duration, max_seconds=1.5)
    assert len(out) == coverage.MAX_SHOTS and 0 in starts and 20 in starts
