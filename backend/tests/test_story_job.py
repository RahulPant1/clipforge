"""Story jobs: queue, persisted progress, failures, restart recovery, summary and the API (pipeline faked)."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.pipeline import story_job


def fake_make(brief, cast_ids, out, options, progress):
    progress("writing", 0.1, "Writing")
    if brief == "boom":
        raise RuntimeError("Image generation failed: out of memory")
    out.mkdir(parents=True, exist_ok=True)
    (out / "short.mp4").write_bytes(b"video")
    return {"title": "Spare key", "seconds": 15.2, "passed": True}


def wait(jobs, ident, status):
    for _ in range(200):
        record = jobs.get(ident)
        if record["status"] == status:
            return record
        time.sleep(0.01)
    pytest.fail(str(record))


def test_jobs_persist_progress_results_and_failures(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    jobs = story_job.StoryJobs(make_fn=fake_make)
    ok = jobs.submit("a kitchen at night", ["asha", "vikram"], story_job.StoryOptions(), lambda fn: fn())
    done = wait(jobs, ok["id"], "done")
    assert done["result"]["seconds"] == 15.2 and (jobs.folder(ok["id"]) / "short.mp4").is_file()
    bad = jobs.submit("boom", ["asha"], story_job.StoryOptions(), lambda fn: fn())
    failed = wait(jobs, bad["id"], "failed")
    assert "out of memory" in failed["error"] and failed["stage"] == "writing"
    assert [record["id"] for record in jobs.list()] == [bad["id"], ok["id"]]  # newest first


def test_restart_marks_unfinished_stories_failed(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    jobs = story_job.StoryJobs(make_fn=fake_make)
    folder = jobs.folder("abcdef1234")
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(json.dumps({"id": "abcdef1234", "status": "running", "created": 1}))
    assert story_job.StoryJobs(make_fn=fake_make).get("abcdef1234")["status"] == "failed"
    with pytest.raises(KeyError):
        jobs.folder("../etc")


def test_summary_counts_failed_checks(tmp_path):
    (tmp_path / "story.json").write_text(json.dumps({"title": "T", "words": 40}))
    (tmp_path / "timings.json").write_text(json.dumps({"story_s": 10, "images_s": 50, "duration_s": 15.0}))
    shot = {"checks": [{"name": "cast", "value": {"asha": 0.61}, "passed": True},
                       {"name": "eyeline", "value": 0.0, "passed": False}]}
    (tmp_path / "check.json").write_text(json.dumps({"passed": False, "shots": [shot, shot],
                                                     "overall": [{"name": "loudness", "passed": True}]}))
    result = story_job.summary(tmp_path)
    assert result["failed"] == {"eyeline": 2} and result["cast_min"] == 0.61 and result["make_seconds"] == 60


def test_api_starts_lists_and_serves_a_story(monkeypatch, tmp_path):
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(story_job, "make", fake_make)
    client = TestClient(create_app(start_worker=False))
    assert client.post("/api/stories", json={"brief": "x", "cast": ["nobody"]}).status_code == 400
    started = client.post("/api/stories", json={"brief": "a kitchen", "cast": ["asha", "vikram"]})
    assert started.status_code == 202
    ident = started.json()["id"]
    for _ in range(200):
        if client.get(f"/api/stories/{ident}").json()["status"] == "done":
            break
        time.sleep(0.01)
    assert client.get("/api/stories").json()["items"][0]["id"] == ident
    assert client.get(f"/api/stories/{ident}/files/short.mp4").content == b"video"
    assert client.get(f"/api/stories/{ident}/files/missing.mp4").status_code == 404


def test_regression_table_flags_more_failures():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("regression", Path("benchmarks/regression.py"))
    regression = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(regression)
    briefs = {"a": {"seconds": [15, 30]}, "b": {"seconds": [20, 45]}}
    now = {"a": {"seconds": 16.0, "words": 40, "shots": 5, "failed": {"eyeline": 2}, "cast_min": 0.55,
                 "make_seconds": 600}, "b": {"skipped": "needs a saved video job"}}
    text = regression.table(now, briefs, {"a": {"failed": {"eyeline": 1}}})
    assert "| a | 16.0 (15-30) | 40 | 5 | eyeline 2 | 0.55 | 10.0 | **+1 failures** |" in text
    assert "needs a saved video job" in text
