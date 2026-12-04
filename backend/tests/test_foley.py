"""Action sounds: rules from shot actions, placement in output time, mixing under a peak limit, the story edit op."""
import json
import wave
from types import SimpleNamespace

import numpy as np

from app.config import settings
from app.pipeline import foley, story_job
from tests.test_story_job import story_folder  # noqa: F401  (fixture)


def shot(action, location="kitchen"):
    return SimpleNamespace(action=action, location=location)


def test_rules_follow_verbs_not_props():
    assert foley.match("whisks the batter furiously") == ["whir"]
    assert foley.match("squints at the whisk") == []  # a prop on screen makes no sound
    assert "door_open" in foley.match("opens the door and walks in")
    assert foley.match("walks across the garden", "garden") == ["footsteps_outside"]
    assert len(foley.match("knocks, opens the door, drops a plate and runs")) <= foley.PER_SHOT


def test_cues_sit_after_shot_starts_avoid_onsets_and_duck_under_speech():
    lines = [{"start": 0.0, "end": 1.5}, {"start": 2.0, "end": 3.5}, {"start": 4.0, "end": 5.5}]
    plan = [shot("whisks the batter"), shot("a cloud of flour puffs up"), shot("smiles")]
    cues = foley.cues_for(plan, [0, 1, 2], lines, 6.0)
    assert [c["cue"] for c in cues] == ["whir", "puff"]
    assert cues[0]["t"] == foley.LEAD and cues[0]["gain_db"] == foley.DUCK_DB  # inside line 0 → ducked
    assert not 2.0 - 0.08 <= cues[1]["t"] <= 2.2  # never on line 1's first syllable
    assert cues[1]["shot"] == 1
    assert foley.cues_for(plan, [0, 1, 2], lines, 6.0, off=[["whir"], [], []])[0]["cue"] == "puff"


def test_writer_sounds_come_first_and_a_continued_action_plays_once():
    lines = [{"start": 0.0, "end": 0.5}, {"start": 2.0, "end": 2.5}, {"start": 4.0, "end": 4.5}]
    stir = SimpleNamespace(action="stirs the batter slowly", location="kitchen", sounds=["clink", "kazoo"])
    plan = [stir, SimpleNamespace(**vars(stir)), shot("walks to the door")]
    cues = foley.cues_for(plan, [0, 1, 2], lines, 6.0)
    assert [(c["cue"], c["shot"]) for c in cues] == [("clink", 0), ("footsteps", 2)]  # kazoo unknown → dropped
    plan[1].sounds = ["bell"]  # added by hand on the continuation: it plays
    assert "bell" in [c["cue"] for c in foley.cues_for(plan, [0, 1, 2], lines, 6.0)]
    assert foley.match("walks", "park", ["footsteps"]) == ["footsteps_outside"]


def test_cues_keep_a_gap_and_a_cap():
    lines = [{"start": float(i), "end": i + 0.1} for i in range(40)]
    plan = [shot("knocks on the table" if i % 2 else "knocks on the door") for i in range(40)]
    cues = foley.cues_for(plan, list(range(40)), lines, 40.0)
    assert len(cues) == foley.MAX_CUES
    assert all(b["t"] - a["t"] >= foley.MIN_GAP for a, b in zip(cues, cues[1:], strict=False))


def _read(bed):
    with wave.open(str(bed)) as source:
        assert source.getnchannels() == 2 and source.getnframes() == 3 * foley.RATE
        return np.frombuffer(source.readframes(source.getnframes()), "<i2").reshape(-1, 2) / 32767


def test_mix_adds_sounds_and_keeps_the_peak(tmp_path):
    bed = foley.mix_into(foley.silent_bed(tmp_path / "room.wav", 3.0), [{"t": 0.5, "cue": "whir", "gain_db": 0.0}])
    audio = _read(bed)
    assert np.abs(audio[: foley.RATE // 4]).max() == 0  # silent before the cue
    assert np.abs(audio[foley.RATE // 2:]).max() > 0.01
    loud = foley.mix_into(foley.silent_bed(tmp_path / "loud.wav", 3.0), [{"t": 1.0, "cue": "puff", "gain_db": 40.0}])
    assert np.abs(_read(loud)).max() <= 10 ** (foley.PEAK_DBFS / 20) + 1e-3  # a +40 dB puff is limited


def test_room_tone_carries_cues_without_shot_specs(monkeypatch, tmp_path):
    from app.models import ScriptShortRequest, SoundCue
    from app.pipeline import script_short

    request = ScriptShortRequest(text="One line here.", voice="kokoro:af_heart", assets=["a"],
                                 sound_cues=[SoundCue(t=0.3, cue="whir")])
    monkeypatch.setattr(script_short, "_room_kinds", lambda request: None)
    bed = script_short._room_tone(tmp_path, request, [0, 48])
    assert bed is not None and bed.is_file()
    plain = ScriptShortRequest(text="One line here.", voice="kokoro:af_heart", assets=["a"])
    assert script_short._room_tone(tmp_path, plain, [0, 48]) is None


def test_story_cues_respect_the_setting(monkeypatch):
    planned = {"scene_starts": [0]}
    meta = {"lines": [{"start": 0.0, "end": 1.0}], "duration": 2.0}
    monkeypatch.setattr(foley, "available", lambda: True)
    assert story_job.sound_cues(planned, [shot("whisks eggs")], meta)[0]["cue"] == "whir"
    monkeypatch.setattr(settings, "story_sounds", False)
    assert story_job.sound_cues(planned, [shot("whisks eggs")], meta) == []


def test_sound_edit_switches_a_cue_off_and_on(story_folder):  # noqa: F811
    import pytest

    folder, calls = story_folder
    planned = json.loads((folder / "story.json").read_text())
    planned["shots"][1]["action"] = "whisks the batter"
    (folder / "story.json").write_text(json.dumps(planned))
    story_job.edit(folder, {"op": "sound", "shot": 1, "cue": "whir", "on": False})
    assert json.loads((folder / "story.json").read_text())["sound_off"] == [[], ["whir"], []]
    assert calls["stills"] == calls["motion"] == calls["narrate"] == []  # a re-cut only
    story_job.edit(folder, {"op": "sound", "shot": 1, "cue": "whir", "on": True})
    assert json.loads((folder / "story.json").read_text())["sound_off"] == [[], [], []]
    with pytest.raises(ValueError):
        story_job.edit(folder, {"op": "sound", "shot": 1, "cue": "kazoo", "on": True})


def test_a_sound_can_be_added_by_hand_and_removed(story_folder):  # noqa: F811
    folder, _ = story_folder
    story_job.edit(folder, {"op": "sound", "shot": 2, "cue": "bell", "on": True})
    saved = json.loads((folder / "story.json").read_text())
    assert saved["shots"][2]["sounds"] == ["bell"] and saved["sound_off"][2] == []
    story_job.edit(folder, {"op": "sound", "shot": 2, "cue": "bell", "on": False})
    saved = json.loads((folder / "story.json").read_text())
    assert saved["shots"][2]["sounds"] == [] and saved["sound_off"][2] == []  # not a rule cue: just gone
