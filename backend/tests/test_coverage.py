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


def test_an_opening_wide_keeps_the_lead_in_and_the_first_speaker_talks_on_screen():
    plan = [Shot(kind="two_shot", cast=["a", "b"], location="workshop"),
            Shot(kind="close_up", cast=["b"], speaker="b", look="screen_left")]
    out, starts = coverage.opening(plan, [0, 2], ["a", "a", "b"], {"a": "Zara", "b": "Tiko"})
    assert starts == [0, 0, 2] and out[0] == plan[0]
    assert out[1].kind == "close_up" and out[1].speaker == "a" and out[1].location == "workshop"
    assert "Tiko" in out[1].action
    assert coverage.opening(out, starts, ["a", "a", "b"]) == (out, starts)  # once
    talking = [Shot(kind="close_up", cast=["a"], speaker="a")]
    assert coverage.opening(talking, [0], ["a"]) == (talking, [0])  # already opens on a talking face


def test_script_short_cuts_to_the_speaker_when_line_0_starts():
    from app.pipeline import script_short

    narration = {"lines": [{"start": 1.5, "end": 2.5}, {"start": 3.0, "end": 4.0}], "duration": 4.2}
    assert script_short._scene_frames(narration, 3, [0, 0, 1]) == [0, 36, 72, 101]
    import pytest

    with pytest.raises(ValueError):  # no lead-in: the two scenes would start on the same frame
        script_short._scene_frames({**narration, "lines": [{"start": 0.0, "end": 1.0}, narration["lines"][1]]},
                                   3, [0, 0, 1])
    with pytest.raises(ValueError):  # only the first two may share line 0
        script_short._scene_frames(narration, 3, [0, 1, 1])


def test_a_closing_wide_over_dialogue_becomes_the_speakers_close_ups():
    """Cake Chaos ended on a two-shot over Zara's last line."""
    plan = [Shot(kind="two_shot", cast=["a", "b"], location="kitchen"),
            Shot(kind="close_up", cast=["a"], speaker="a", look="screen_right"),
            Shot(kind="two_shot", cast=["a", "b"], location="kitchen", action="Tiko holds a lopsided cake")]
    out, starts = coverage.closing(plan, [0, 1, 3], ["a", "a", "b", "b", "a"], {"a": "Tiko", "b": "Zara"})
    assert starts == [0, 1, 3, 4] and [s.speaker for s in out[2:]] == ["b", "a"]
    assert all(s.kind == "close_up" and "lopsided cake" in s.action for s in out[2:])
    assert out[3].look == "screen_right"  # Tiko faces the way his own singles do
    quiet = [plan[0], plan[1], Shot(kind="close_up", cast=["b"], speaker="b")]
    assert coverage.closing(quiet, [0, 1, 3], ["a"] * 5) == (quiet, [0, 1, 3])  # already ends on a talking face


def test_every_line_plays_over_its_speaker_or_a_silent_reaction():
    """The Cake Race: short scenes were never split, so Bolt's reaction covered Miso's line AND his own reply, and an
    over-the-shoulder of Bolt played while Miso spoke."""
    plan = [Shot(kind="two_shot", cast=["bolt", "miso"]),
            Shot(kind="close_up", cast=["bolt"], speaker="bolt", look="screen_right", location="kitchen"),
            Shot(kind="over_shoulder", cast=["bolt"], location="kitchen"),
            Shot(kind="reaction", cast=["miso"], look="screen_left", location="kitchen"),
            Shot(kind="reaction", cast=["bolt"], location="kitchen")]
    speakers = ["bolt", "miso", "bolt", "miso", "bolt"]
    out, starts = coverage.sync_speakers(plan, [0, 0, 1, 2, 3], speakers, {"bolt": "Bolt", "miso": "Miso"})
    assert starts == [0, 0, 1, 2, 3, 4]
    assert out[0] == plan[0] and out[1] == plan[1]  # the silent opening wide and a shot already on its speaker
    assert (out[2].kind, out[2].cast, out[2].speaker, out[2].look) == ("close_up", ["miso"], "miso", "screen_left")
    assert out[2].location == "kitchen" and out[2].action == "talking to Bolt"
    assert out[3] == plan[3]  # Miso's silent reaction to Bolt's line stays
    assert out[4] == plan[4]  # Bolt reacts to Miso's line...
    assert (out[5].kind, out[5].cast, out[5].speaker) == ("close_up", ["bolt"], "bolt")  # ...then says his own
    two, _ = coverage.sync_speakers([Shot(kind="two_shot", cast=["a", "b"])], [0], ["a", "b"])
    assert [(s.kind, s.speaker) for s in two] == [("two_shot", "a"), ("two_shot", "b")]  # the mouth follows the line
    assert coverage.sync_speakers(plan[:2], [0, 0], ["bolt"]) == (plan[:2], [0, 0])


def test_coverage_shots_carry_the_props_of_their_beat():
    lines, duration = spans([1.0] * 6)
    speakers = ["a", "b", "a", "b", "a", "b"]
    plan = [Shot(kind="two_shot", cast=["a", "b"], location="kitchen", props=["a lopsided cake"])]
    out, _ = coverage.cover(plan, [0], lines, speakers, duration, max_seconds=2.0)
    out, starts = coverage.sync_speakers(out, [0] * 1 if len(out) == 1 else list(range(len(out))), speakers)
    assert len(out) > 1 and all(shot.props == ["a lopsided cake"] for shot in out)
