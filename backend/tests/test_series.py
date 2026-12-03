"""Story formats and series: writer guidance, talk-to-camera eyelines, episode memory, shared sets and theme."""
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.pipeline import series, story

SOLO = {"title": "POV: your robot friend", "lines": [{"speaker": "bolt", "text": f"Line number {i} for you."}
                                                      for i in range(8)],
        "shots": [{"first_line": 0, "kind": "wide", "cast": ["bolt"], "location": "a lab", "action": "waves"},
                  {"first_line": 3, "kind": "close_up", "cast": ["bolt"], "speaker": "bolt", "location": "a lab",
                   "action": "leans in"}]}


class Writer:
    def __init__(self, raw):
        self.raw, self.prompts = raw, []

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        self.prompts.append(prompt)
        return self.raw


def test_templates_are_valid_and_known():
    items = series.templates()
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids)) and "dialogue" in ids and "pov" in ids
    for item in items:
        low, high = item["cast"]
        assert 1 <= low <= high <= 4 and item["name"] and item["description"]
    assert series.template(None) is None
    with pytest.raises(KeyError):
        series.template("nope")


def test_template_guidance_and_camera_eyeline_reach_the_story():
    writer = Writer(SOLO)
    result = story.write("a robot greets you", ["bolt"], writer, template=series.template("pov"),
                         previously="This is an episode of the series \"Bolt\".")
    prompt = writer.prompts[0]
    assert "Format: POV" in prompt and "episode of the series" in prompt and "two_shot of both" not in prompt
    assert all(shot["look"] == "camera" for shot in result["shots"] if shot["kind"] == "close_up")
    calm = story.build(story._Story.model_validate({**SOLO, "lines": [
        {"speaker": "bolt" if i % 2 else "pip", "text": f"Line {i} here."} for i in range(8)]}).model_dump(),
        ["bolt", "pip"], two_shots=False, pause=0.8)
    assert set(calm["pauses"].values()) == {0.8}


def test_series_remembers_episodes_sets_and_theme(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    show = series.create("Workshop Days", "Zara invents, Tiko worries.", ["zara", "tiko"], "comedy")
    assert series.next_number(show) == 1 and "Workshop Days" in series.previously(show)
    series.add_episode(show["id"], "aaaaaaaaaa", 1, "Tiny Wings", ["You built it?", "It flies."],
                       {"workshop": "f" * 32}, "theme.wav")
    series.add_episode(show["id"], "bbbbbbbbbb", 2, "Second", ["Again?"], {"workshop": "0" * 32, "roof": "1" * 32},
                       "other.wav")
    saved = series.get(show["id"])
    assert saved["sets"] == {"workshop": "f" * 32, "roof": "1" * 32}  # the first workshop stays the workshop
    assert saved["music"] == "theme.wav" and series.next_number(saved) == 3
    told = series.previously(saved)
    assert "Episode 1 \"Tiny Wings\": You built it? / It flies." in told and "NEW situation" in told
    assert '"workshop", "roof"' in told and "exact location names" in told
    with pytest.raises(KeyError):
        series.get("../x")


def test_api_formats_series_and_cast_rules(monkeypatch, tmp_path):
    from app.main import create_app
    from app.pipeline import story_job

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(story_job, "make", lambda *a, **k: {"title": "x"})
    client = TestClient(create_app(start_worker=False))
    assert any(item["id"] == "fable" for item in client.get("/api/story-templates").json()["items"])
    show = client.post("/api/series", json={"name": "Bolt", "cast": ["bolt"], "template": "pov"}).json()
    assert client.get("/api/series").json()["items"][0]["id"] == show["id"]
    too_many = client.post("/api/stories", json={"brief": "x", "cast": ["bolt", "pip"], "template": "pov"})
    assert too_many.status_code == 400 and "1 character" in too_many.json()["detail"]
    stranger = client.post("/api/stories", json={"brief": "x", "cast": ["asha"], "series": show["id"]})
    assert stranger.status_code == 400
    started = client.post("/api/stories", json={"brief": "x", "cast": ["bolt"], "template": "pov",
                                                "series": show["id"]})
    assert started.status_code == 202
    for _ in range(200):  # let the background story finish while data_dir still points at tmp_path
        if client.get(f"/api/stories/{started.json()['id']}").json()["status"] == "done":
            break
        time.sleep(0.01)
    assert (tmp_path / "stories" / started.json()["id"]).is_dir()
