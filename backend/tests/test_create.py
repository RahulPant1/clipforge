"""Start from an idea: format recommendation (create.py) and story quality presets."""
import pytest

from app.create import story_job
from app.create.idea import recommend

CAST = [{"id": "zara", "name": "Zara"}, {"id": "tiko", "name": "Tiko"}, {"id": "asha", "name": "Asha Rao"}]


@pytest.mark.parametrize(("brief", "kind"), [
    ("Zara builds a robot arm; Tiko is sure it will go wrong", "story"),
    ("A funny scene where two friends argue about pizza", "story"),
    ("Explain how DNS works for beginners", "explainer"),
    ("What is a database index?", "explainer"),
    ("Five facts about the Mars rover", "studio"),
])
def test_the_brief_picks_the_kind_of_video(brief, kind):
    assert recommend(brief, CAST)["format"] == kind


def test_named_characters_are_preselected_and_an_empty_brief_picks_nothing():
    result = recommend("Asha explains to Zara how passwords leak", CAST)
    assert result["format"] == "story" and result["cast"] == ["zara", "asha"] and "2 characters" in result["why"]
    assert recommend("   ", CAST)["format"] is None


def test_quality_presets_set_motion_talking_and_draft():
    assert story_job.preset("fast") == {"motion": "parallax", "talking": "mouth", "draft": False}
    assert story_job.preset("best")["talking"] == "auto" and story_job.preset("best")["draft"]
    with pytest.raises(KeyError):
        story_job.preset("ultra")


def test_api_recommends_and_a_preset_overrides_the_options(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    seen = {}

    class Jobs(story_job.StoryJobs):
        def submit(self, brief, cast_ids, options, run):
            seen["options"] = options
            return {"id": "abcdef1234", "status": "queued"}

    monkeypatch.setattr(main, "StoryJobs", lambda queue: Jobs(queue=queue))
    client = TestClient(main.create_app(start_worker=False))
    picked = client.get("/api/create/recommend", params={"brief": "Explain how a vaccine works"}).json()
    assert picked["format"] == "explainer"
    body = {"brief": "Zara and Tiko bake", "cast": ["zara", "tiko"], "quality": "fast", "motion": "ltx"}
    assert client.post("/api/stories", json=body).status_code == 202
    assert (seen["options"].motion, seen["options"].talking, seen["options"].draft) == ("parallax", "mouth", False)
    assert client.get("/api/stories/estimate", params={"quality": "ultra"}).status_code == 400
    assert client.get("/api/stories/estimate", params={"quality": "best"}).json()["draft"]
