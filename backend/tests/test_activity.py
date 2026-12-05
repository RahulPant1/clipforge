"""One background queue across kinds, and the Activity view (activity.py, GET /api/activity)."""
import threading
import time

from app.activity import Queue, activity
from app.config import settings
from app.models import Job


def _wait(future):
    return future.result(timeout=5)


def test_one_queue_runs_every_kind_in_order_and_shows_what_waits():
    queue, gate, order = Queue(), threading.Event(), []
    first = queue.submit(lambda: (gate.wait(5), order.append("story")), kind="story", ident="a", label="Cake")
    time.sleep(0.05)
    second = queue.submit(order.append, "explainer", kind="explainer", ident="b", label="DNS")
    third = queue.submit(order.append, "character", kind="character", ident="c")
    entries = queue.entries()
    assert [(e["kind"], e["state"], e["position"]) for e in entries] == [
        ("story", "running", 0), ("explainer", "queued", 1), ("character", "queued", 2)]
    gate.set()
    for future in (first, second, third):
        _wait(future)
    assert order == ["story", "explainer", "character"] and queue.entries() == []


def test_a_failing_job_never_stops_the_queue():
    queue = Queue()
    _wait(queue.submit(lambda: 1 / 0, kind="story", ident="x"))
    assert _wait(queue.submit(lambda: "next", kind="story", ident="y")) == "next"


def test_activity_merges_video_jobs_with_queue_details():
    queue, gate = Queue(), threading.Event()
    queue.submit(gate.wait, 5, kind="story", ident="s1", label="Brief")
    time.sleep(0.05)
    jobs = [Job(id="j1", source="https://youtu.be/x", title="Talk", status="running", progress=0.4,
                message="Transcribing"),
            Job(id="j2", source="https://youtu.be/y", status="done")]
    details = {"story": lambda ident: {"progress": 0.25, "message": "Recording the voices",
                                       "open": {"screen": "story", "id": ident}}}
    result = activity(queue, jobs, details)
    gate.set()
    assert result["running"] == 2 and result["waiting"] == 0
    video, story = result["items"]
    assert video["kind"] == "video" and video["label"] == "Talk" and video["open"] == {"screen": "job", "id": "j1"}
    assert story["kind_label"] == "Story" and story["progress"] == 0.25 and story["open"]["id"] == "s1"


def test_activity_api_lists_a_queued_story(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.pipeline import story_job

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    gate = threading.Event()

    def slow_make(brief, cast_ids, out, options, progress):
        progress("writing", 0.1, "Writing")
        gate.wait(5)
        raise RuntimeError("stop")

    monkeypatch.setattr(story_job, "make", slow_make)
    monkeypatch.setattr(main, "StoryJobs", lambda queue: story_job.StoryJobs(make_fn=slow_make, queue=queue))
    client = TestClient(main.create_app(start_worker=False))
    made = client.post("/api/stories", json={"brief": "A cake", "cast": ["zara", "tiko"], "template": "dialogue"})
    assert made.status_code == 202, made.text
    for _ in range(50):
        items = client.get("/api/activity").json()["items"]
        if items and items[0].get("message") == "Writing":
            break
        time.sleep(0.05)
    gate.set()
    assert items[0]["kind"] == "story" and items[0]["state"] == "running" and items[0]["open"]["screen"] == "story"


def test_tests_never_point_at_the_real_data_folder():
    from pathlib import Path

    real = (Path(__file__).resolve().parents[1] / "data").resolve()
    assert settings.data_dir.resolve() != real and settings.library_dir is None


def test_importing_main_builds_nothing_and_app_is_built_on_first_access():
    """app/main.py used to run create_app() at import (during test collection, before any fixture), against the
    real data folder. Now `app` is built on first access (uvicorn app.main:app) — here, in the throwaway folder."""
    from pathlib import Path

    from app import main

    real = (Path(__file__).resolve().parents[1] / "data").resolve()
    built = main.app
    assert real not in built.state.store.root.resolve().parents
    assert real not in built.state.library.root.resolve().parents
    assert main.app is built  # once
