"""Story autopilot (story_fix.py): failing shots retaken once, kept only when the story gets better; the rest is a
"needs you" list; the Activity screen gathers what needs a person (activity.attention)."""
import json
import threading

from app.activity import attention
from app.config import settings
from app.models import Clip, Job
from app.pipeline import story_fix, story_job, visuals


def _check(name, passed):
    return {"name": name, "value": 0.1, "target": "", "passed": passed}


def _checked(*shots, overall=()):
    shots = [{"checks": [_check(name, passed) for name, passed in shot], "passed": all(p for _, p in shot)}
             for shot in shots]
    return {"shots": shots, "overall": [_check(name, passed) for name, passed in overall],
            "passed": all(shot["passed"] for shot in shots)}


def _story(tmp_path, checked, **planned):
    planned = {"images": ["a" * 12, "b" * 12, "c" * 12, "d" * 12], "motion": [{}, {}, {}, {}],
               "shots": [{"kind": "wide", "cast": ["zara"]}] * 4, **planned}
    (tmp_path / "story.json").write_text(json.dumps(planned))
    (tmp_path / "check.json").write_text(json.dumps(checked))
    (tmp_path / "short.mp4").write_bytes(b"old short")
    return tmp_path


def test_only_shots_a_retake_can_change_are_retaken(monkeypatch):
    monkeypatch.setattr(settings, "story_autofix_s2v", False)
    checked = _checked([("motion", False)], [("eyeline", False), ("motion", False)], [("captions", False)],
                       [("jumps", False)])
    planned = {"motion": [{}, {}, {}, {"engine": "s2v"}]}
    assert story_fix.retakes(checked, planned) == [
        {"shot": 0, "what": "motion", "checks": ["motion"]},
        {"shot": 1, "what": "image", "checks": ["eyeline", "motion"]}]
    # a quick draft: motion is made again by the final version anyway, so only still problems are retaken
    assert [item["shot"] for item in story_fix.retakes(checked, {**planned, "draft": {"motion": "ltx"}})] == [1]
    monkeypatch.setattr(settings, "story_autofix_s2v", True)
    assert [item["shot"] for item in story_fix.retakes(checked, planned)] == [0, 1, 3]


def test_a_better_retake_is_kept_and_recorded(tmp_path):
    out = _story(tmp_path, _checked([("motion", False)], [("motion", True)]))
    calls = []

    def edit(folder, change, progress):
        calls.append(change)
        (folder / "check.json").write_text(json.dumps(_checked([("motion", True)], [("motion", True)])))
        (folder / "short.mp4").write_bytes(b"new short")

    tried = story_fix.autofix(out, edit, budget=2)
    assert calls == [{"op": "regenerate", "shot": 0, "what": "motion"}]
    assert tried[0]["kept"] and (out / "short.mp4").read_bytes() == b"new short"
    assert json.loads((out / "story.json").read_text())["autofix"][0]["kept"] is True
    assert not (out / story_fix.SNAPSHOT).exists()


def test_a_retake_that_is_not_better_puts_the_story_back(tmp_path, monkeypatch):
    out = _story(tmp_path, _checked([("eyeline", False)], [("motion", True)]))
    before = (out / "story.json").read_text()
    discarded, linked = [], []
    monkeypatch.setattr(visuals, "discard", discarded.append)
    monkeypatch.setattr(story_job, "_link_stills", lambda folder, planned: linked.append(planned["images"][0]))

    def edit(folder, change, progress):  # a new still, but the eyeline still fails and now the motion too
        planned = json.loads((folder / "story.json").read_text())
        planned["images"][0] = "e" * 12
        (folder / "story.json").write_text(json.dumps(planned))
        (folder / "check.json").write_text(json.dumps(_checked([("eyeline", False)], [("motion", False)])))
        (folder / "short.mp4").write_bytes(b"worse short")

    tried = story_fix.autofix(out, edit, budget=2)
    assert tried[0]["what"] == "image" and tried[0]["kept"] is False
    assert (out / "short.mp4").read_bytes() == b"old short"
    assert json.loads((out / "check.json").read_text())["shots"][1]["passed"] is True
    restored = json.loads((out / "story.json").read_text())
    assert restored["images"] == json.loads(before)["images"] and restored["autofix"][0]["kept"] is False
    assert discarded == ["e" * 12] and linked == ["a" * 12]


def test_a_failing_retake_never_fails_the_story_and_the_budget_holds(tmp_path, monkeypatch):
    monkeypatch.setattr(story_job, "_link_stills", lambda folder, planned: None)
    out = _story(tmp_path, _checked([("motion", False)], [("jumps", False)], [("identity", False)]))

    def edit(folder, change, progress):
        raise RuntimeError("ComfyUI is not running")

    tried = story_fix.autofix(out, edit, budget=2)
    assert [item["shot"] for item in tried] == [0, 1] and all("ComfyUI" in item["error"] for item in tried)
    assert (out / "short.mp4").read_bytes() == b"old short"
    assert story_fix.autofix(out, edit, budget=0) == []


def test_needs_you_says_what_is_left_and_offers_the_edit():
    checked = _checked([("motion", False)], [("captions", False)], [("motion", True)], [("captions", False)],
                       overall=[("loudness", False), ("true_peak", True)])
    planned = {"shots": [{"kind": "wide", "cast": ["zara"]}, {"kind": "close_up", "cast": ["zara"]},
                         {"kind": "wide", "cast": ["zara"]}, {"kind": "wide", "cast": ["zara"]}],
               "motion": [{"engine": "s2v"}, {}, {}, {}],
               "autofix": [{"shot": 0, "what": "motion", "checks": ["motion"], "kept": False}],
               "identity": [None, None, {"zara": 0.8}, None]}
    items = story_fix.needs_you(checked, planned)
    assert [item["shot"] for item in items] == [1, 2, 3, 4, None]
    first, caption, drift, wide, sound = items
    assert first["tried"] and first["action"] == {"op": "regenerate", "shot": 0, "what": "motion"}
    assert first["minutes"] == 15  # a voice-driven talking shot
    assert caption["action"] == {"op": "shot", "shot": 1, "kind": "wide"} and "captions" in caption["text"]
    assert drift["checks"] == ["character"] and drift["action"]["what"] == "motion"
    assert wide["action"] is None  # captions over a face on a wide shot: nothing to suggest
    assert sound["checks"] == ["loudness"] and sound["text"].startswith("The sound")


def test_story_jobs_run_the_autopilot_after_a_make(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    fixed, done = [], threading.Event()

    def make(brief, cast_ids, out, options, progress):
        _story(out, _checked([("motion", True)]))
        (out / "timings.json").write_text(json.dumps({"duration_s": 5.0}))
        return {"title": "before fixes"}

    def fix(folder, edit_fn, progress):
        fixed.append(folder.name)
        done.set()
        return [{"shot": 0, "kept": True}]

    jobs = story_job.StoryJobs(make_fn=make, fix_fn=fix)
    record = jobs.submit("A cake", ["zara"], story_job.StoryOptions(), run=lambda fn: fn())
    assert done.wait(5)
    for _ in range(100):
        if jobs.get(record["id"])["status"] == "done":
            break
        threading.Event().wait(0.02)
    result = jobs.get(record["id"])["result"]
    assert fixed == [record["id"]] and result["needs_you"] == [] and "seconds" in result


def _clip(**fields):
    return Clip(index=1, start=0, end=30, title="t", hook="h", score=7, **fields)


def test_attention_lists_what_needs_a_person_and_hides_dismissed():
    jobs = [Job(id="j1", source="https://youtu.be/a", title="Talk", status="failed", error="Download blocked"),
            Job(id="j2", source="https://youtu.be/b", status="review", clips=[_clip()]),
            Job(id="j3", source="https://youtu.be/c", status="done",
                clips=[_clip(render_error="4:5 version failed")]),
            Job(id="j4", source="https://youtu.be/d", status="done")]
    stories = [{"id": "s1", "status": "done", "brief": "Cake", "result": {
                   "title": "Cake Chaos", "needs_you": [{"shot": 6, "text": "The captions cover a face",
                                                         "checks": ["captions"]}]}},
               {"id": "s2", "status": "done", "brief": "Fine", "result": {"needs_you": []}},
               {"id": "s3", "status": "failed", "brief": "Boom", "error": "out of memory"}]
    explainers = [{"id": "e1", "status": "failed", "title": "DNS", "error": "no voice"}]
    items = attention(jobs, stories, explainers)
    assert [(item["kind"], item["id"]) for item in items] == [
        ("video", "j1"), ("video", "j2"), ("video", "j3"), ("story", "s1"), ("story", "s3"), ("explainer", "e1")]
    assert items[3]["text"] == "shot 6: The captions cover a face" and items[3]["open"] == {"screen": "story",
                                                                                              "id": "s1"}
    hidden = attention(jobs, stories, explainers, {items[3]["key"]})
    assert "s1" not in [item["id"] for item in hidden]
    stories[0]["result"]["needs_you"].append({"shot": 2, "text": "Moves too much", "checks": ["motion"]})
    assert "s1" in [item["id"] for item in attention(jobs, stories, explainers, {items[3]["key"]})]


def test_dismiss_api_hides_an_item(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    folder = tmp_path / "stories" / "abcdef0123"
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(json.dumps({"id": "abcdef0123", "status": "failed", "brief": "x",
                                                 "error": "boom", "created": 1}))
    client = TestClient(main.create_app(start_worker=False))
    items = client.get("/api/activity").json()["attention"]
    assert [item["id"] for item in items] == ["abcdef0123"]
    assert client.post("/api/activity/dismiss", json={"key": "../../etc"}).status_code == 400
    assert client.post("/api/activity/dismiss", json={"key": items[0]["key"]}).status_code == 200
    assert client.get("/api/activity").json()["attention"] == []


def test_older_stories_get_their_needs_you_list_once(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    folder = tmp_path / "stories" / "abcdef0123"
    folder.mkdir(parents=True)
    _story(folder, _checked([("captions", False)]))
    (folder / "timings.json").write_text(json.dumps({"duration_s": 5.0}))
    (folder / "job.json").write_text(json.dumps({"id": "abcdef0123", "status": "done", "brief": "x",
                                                 "result": {"title": "Old"}, "created": 1}))
    jobs = story_job.StoryJobs()
    assert jobs.get("abcdef0123")["result"]["needs_you"][0]["checks"] == ["captions"]
