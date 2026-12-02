"""Story planner: Gemma's dialogue + shot list repaired by rule (fake model, no Ollama)."""
import pytest

from app.models import Shot
from app.pipeline import cast, story

RAW = {
    "title": "The sticky note",
    "lines": [
        {"speaker": "asha", "text": "Kabir, why is your password on a sticky note?"},
        {"speaker": "kabir", "text": "So I don't forget it. Obviously."},
        {"speaker": "asha", "text": "Anyone who walks past can read it."},
        {"speaker": "kabir", "text": "Okay, okay, password manager it is."},
    ],
    "shots": [
        {"first_line": 0, "kind": "two_shot", "cast": ["asha"], "location": "a sunny living room",
         "action": "pointing at a laptop"},
        {"first_line": 1, "kind": "close_up", "cast": ["kabir"], "speaker": "kabir", "location": "a sunny living room",
         "action": "shrugging"},
        {"first_line": 1, "kind": "wide", "cast": [], "location": "", "action": "duplicate start"},
        {"first_line": 2, "kind": "close_up", "cast": ["asha"], "speaker": "asha", "location": "a sunny living room",
         "action": "frowning"},
        {"first_line": 3, "kind": "reaction", "cast": [], "location": "a sunny living room", "action": "sighing"},
        {"first_line": 9, "kind": "insert", "cast": [], "location": "", "action": "out of range"},
    ],
}


class Gemma:
    def __init__(self, raw):
        self.raw, self.prompts = raw, []

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        self.prompts.append((prompt, schema))
        return self.raw


def test_story_lines_voices_and_scene_starts():
    result = story.build(RAW, ["asha", "kabir"])
    assert result["text"].splitlines() == [
        "Kabir, why is your password on a sticky note?", "So I don't forget it.", "Obviously.",
        "Anyone who walks past can read it.", "Okay, okay, password manager it is."]
    assert result["speakers"] == ["asha", "kabir", "kabir", "asha", "kabir"]  # a split line keeps its speaker
    assert result["line_voices"] == {0: cast.get("asha").voice, 1: cast.get("kabir").voice,
                                     2: cast.get("kabir").voice, 3: cast.get("asha").voice, 4: cast.get("kabir").voice}
    assert result["pauses"] == {1: story.TURN_PAUSE, 3: story.TURN_PAUSE, 4: story.TURN_PAUSE}
    assert result["scene_starts"] == [0, 1, 3, 4]  # Gemma's line 2 → split line 3; duplicate and out-of-range dropped


def test_story_shots_are_repaired_and_face_each_other():
    result = story.build(RAW, ["asha", "kabir"])
    plan = [Shot.model_validate(shot) for shot in result["shots"]]
    assert (plan[0].kind, plan[0].cast, plan[0].speaker) == ("over_shoulder", ["asha"], "asha")  # one face per shot
    assert "over the blurred shoulder of Kabir" in plan[0].action
    assert (plan[1].speaker, plan[1].look) == ("kabir", "screen_left")
    assert (plan[2].speaker, plan[2].look) == ("asha", "screen_right")  # opposite sides: the cut matches
    assert plan[3].kind == "reaction" and plan[3].cast == ["kabir"]  # empty reaction → the line's speaker
    assert result["problems"] == []


def test_write_calls_gemma_with_the_cast_and_rejects_bad_output():
    gemma = Gemma(RAW)
    assert story.write("password safety", ["asha", "kabir"], gemma)["title"] == "The sticky note"
    prompt, schema = gemma.prompts[0]
    assert cast.get("asha").description in prompt
    assert schema["properties"]["lines"]["items"]["properties"]["speaker"]["enum"] == ["asha", "kabir"]
    with pytest.raises(ValueError):
        story.write("x", ["asha", "asha"], gemma)
    with pytest.raises(RuntimeError, match="invalid story"):
        story.build({"title": "x", "lines": [], "shots": []}, ["asha"])
    long = {**RAW, "lines": [{"speaker": "asha", "text": "word " * 40 + "."}] * 3}
    with pytest.raises(RuntimeError, match="too long"):
        story.build(long, ["asha", "kabir"])
