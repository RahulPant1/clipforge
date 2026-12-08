"""Stop: queued work is put back where it was at once, running work stops at its next checkpoint (progress report,
ComfyUI wait loop) and is recorded as stopped, not failed — "Needs you" leaves it out."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import activity, cancel
from app.config import settings
from app.create import story_job
from app.jobs import JobStore, Worker
from app.models import JobStatus, Stage
from app.pipeline import comfy


def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.01)
    pytest.fail("timed out")


def test_checkpoint_only_fires_inside_the_flagged_task():
    cancel.checkpoint()  # outside any task: nothing
    with cancel.scope("story:a"):
        cancel.checkpoint()
        cancel.request("story:b")
        cancel.checkpoint()  # another task's stop
        cancel.request("story:a")
        with pytest.raises(cancel.Cancelled):
            cancel.checkpoint()
    assert not cancel.requested("story:a")  # cleared when the task ends
    cancel.clear("story:b")
    assert not isinstance(cancel.Cancelled(), Exception)  # goes through `except Exception` fallbacks


def test_queue_removes_a_waiting_entry_and_stops_a_running_one():
    queue = activity.Queue()
    started, seen, stopped = threading.Event(), [], []

    def busy():
        started.set()
        try:
            while True:
                cancel.checkpoint()
                time.sleep(0.01)
        except cancel.Cancelled:
            seen.append("stopped")

    queue.submit(busy, kind="story", ident="a1", on_cancel=lambda: stopped.append("a1"))
    queue.submit(seen.append, "ran", kind="story", ident="b2", on_cancel=lambda: stopped.append("b2"))
    queue.submit(seen.append, "plain", kind="studio", ident="c3")
    started.wait(5)
    with pytest.raises(ValueError):
        queue.cancel("studio", "c3")  # no on_cancel: cannot be stopped
    with pytest.raises(KeyError):
        queue.cancel("story", "zz")
    assert queue.cancel("story", "b2") == "removed" and stopped == ["b2"]
    assert queue.cancel("story", "a1") == "stopping"
    assert [e["state"] for e in queue.entries()][0] == "stopping"
    until(lambda: seen == ["stopped", "plain"])
    assert stopped == ["b2"] and queue.entries() == []


def test_a_stopped_story_is_not_failed_work_and_a_stopped_edit_keeps_the_story(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    queue, gate = activity.Queue(), threading.Event()

    def make(brief, cast_ids, out, options, progress):
        out.mkdir(parents=True, exist_ok=True)
        (out / "short.mp4").write_bytes(b"video")
        if brief == "slow":
            while True:
                progress("images", 0.2, "Shot 1")
                gate.set()
                time.sleep(0.01)
        return {"title": "Done"}

    def edit(out, change, progress):
        while True:
            progress("motion", 0.5, "Shot 2")
            gate.set()
            time.sleep(0.01)

    jobs = story_job.StoryJobs(make_fn=make, edit_fn=edit, queue=queue, fix_fn=lambda *a: [])
    slow = jobs.submit("slow", ["zara"], story_job.StoryOptions(), lambda fn: fn())["id"]
    waiting = jobs.submit("quick", ["zara"], story_job.StoryOptions(), lambda fn: fn())["id"]
    gate.wait(5)
    assert queue.cancel("story", waiting) == "removed"
    assert jobs.get(waiting)["status"] == "failed" and jobs.get(waiting)["stopped"]
    assert queue.cancel("story", slow) == "stopping"
    until(lambda: jobs.get(slow)["status"] == "failed")
    assert jobs.get(slow)["error"] == cancel.MESSAGE and jobs.get(slow)["stopped"]

    done = jobs.submit("quick", ["zara"], story_job.StoryOptions(), lambda fn: fn())["id"]
    until(lambda: jobs.get(done)["status"] == "done")
    gate.clear()
    jobs.edit(done, {"op": "final"}, lambda fn: fn())
    gate.wait(5)
    queue.cancel("story_edit", done)
    until(lambda: jobs.get(done)["status"] == "done")
    record = jobs.get(done)
    assert record["edit_error"] == cancel.MESSAGE and record["last_edit"] == {"op": "final"}  # "Try again" works
    assert record["result"]["title"] == "Done"
    assert activity.attention([], jobs.list(), []) == []  # stopped ≠ needs you


def test_video_jobs_stop_while_waiting_and_while_running(tmp_path):
    from app.pipeline.orchestrator import Steps

    gate = threading.Event()

    def prepare(source, d, n, report, **kw):
        while True:
            report(Stage.transcribing, 0.4, "Transcribing")
            gate.set()
            time.sleep(0.01)

    store = JobStore(tmp_path)
    worker = Worker(store, steps=Steps(prepare=prepare))
    first, second = store.create("https://youtu.be/a", 2), store.create("https://youtu.be/b", 2)
    worker.submit(first.id, first.source)
    worker.submit(second.id, second.source)
    assert worker.stop(second.id) == "removed"
    assert store.get(second.id).status == JobStatus.failed and store.get(second.id).stopped
    with pytest.raises(KeyError):
        worker.stop(second.id)  # already stopped
    worker.start()
    gate.wait(5)
    assert worker.stop(first.id) == "stopping"
    until(lambda: store.get(first.id).status == JobStatus.failed)
    job = store.get(first.id)
    assert job.error == cancel.MESSAGE and job.stopped
    assert activity.attention(store.list(), [], []) == []
    worker.q.join()  # the skipped task was passed by, the worker keeps going


def test_comfy_interrupts_the_gpu_when_stopped():
    calls = []

    class Session:
        def post(self, url, timeout):
            calls.append(url)

        def get(self, *a, **k):
            raise AssertionError("no history poll after a stop")

    client = comfy.Comfy(Session(), "http://127.0.0.1:1")
    with cancel.scope("story:s1"):
        cancel.request("story:s1")
        with pytest.raises(cancel.Cancelled):
            client._follow("job", None, None, time.monotonic() + 30, 30)
    assert calls == ["http://127.0.0.1:1/interrupt"]


def test_stop_api(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    from app.main import create_app

    with TestClient(create_app(start_worker=False)) as c:
        assert c.post("/api/activity/stop", json={"kind": "story", "id": "../x"}).status_code == 400
        assert c.post("/api/activity/stop", json={"kind": "story", "id": "abc"}).status_code == 409
        job = c.post("/api/jobs", json={"url": "https://youtu.be/abc", "num_clips": 1}).json()
        r = c.post("/api/activity/stop", json={"kind": "video", "id": job["id"]})
        assert r.status_code == 200 and r.json() == {"state": "removed"}
        assert c.get(f"/api/jobs/{job['id']}").json()["stopped"] is True
        items = c.get("/api/activity").json()
        assert items["items"] == [] and items["attention"] == []
