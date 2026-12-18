"""The four parts (parts.py): all on by default, switched off = hidden from Needs you / Ready to run? and their clocks
pause; nothing is deleted and at least one part stays on."""
import pytest
from fastapi.testclient import TestClient

from app import parts, readiness
from app.config import settings
from app.models import JobStatus


@pytest.fixture(autouse=True)
def own_data(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)


def test_every_part_is_on_until_switched_off_and_one_stays_on():
    assert [p["id"] for p in parts.listing()] == ["clips", "create", "voice", "social"]
    assert all(p["on"] for p in parts.listing())
    assert parts.save({"create": False, "voice": False})[1]["on"] is False
    assert not parts.is_on("create") and parts.is_on("clips") and parts.off() == {"create", "voice"}
    assert not parts.kind_on("story_edit") and parts.kind_on("video") and parts.kind_on("unknown")
    assert not parts.area_on("explainer") and parts.area_on("machine")
    with pytest.raises(ValueError, match="at least one"):
        parts.save({"clips": False, "social": False})
    with pytest.raises(ValueError, match="Unknown part"):
        parts.save({"music": False})
    assert parts.save({"create": True})[1]["on"] is True


def test_api_switches_parts_and_filters_needs_you_and_ready(monkeypatch):
    from app.main import create_app

    monkeypatch.setattr(readiness, "checks", lambda busy=False: [
        {"id": "gpu", "area": "machine", "label": "GPU", "state": "ok", "detail": "", "fix": ""},
        {"id": "ffmpeg", "area": "video", "label": "FFmpeg", "state": "fail", "detail": "", "fix": ""},
        {"id": "s2v", "area": "story", "label": "S2V", "state": "warn", "detail": "", "fix": ""}])
    app = create_app(pipeline=lambda *a, **k: [], start_worker=False)
    store = app.state.store
    job = store.create("talk.mp4", 1)
    store.update(job.id, status=JobStatus.failed, error="boom")
    with TestClient(app) as c:
        assert all(p["on"] for p in c.get("/api/parts").json()["parts"])
        assert [i["kind"] for i in c.get("/api/activity").json()["attention"]] == ["video"]
        assert c.get("/api/activity").json()["attention"][0]["part"] == "clips"
        assert c.get("/api/system/check").json()["fail"] == 1
        assert c.put("/api/parts", json={"clips": False}).status_code == 200
        assert c.get("/api/activity").json()["attention"] == []  # the failed job is still there, just not listed
        ready = c.get("/api/system/check").json()
        assert [i["id"] for i in ready["checks"]] == ["gpu", "s2v"] and ready["ready"] is True
        assert store.get(job.id).status == JobStatus.failed  # nothing deleted
        assert c.put("/api/parts", json={"create": "no"}).status_code == 400
        assert c.put("/api/parts", json={"create": False, "voice": False, "social": False}).status_code == 400
        assert c.put("/api/parts", json={"clips": True}).json()["parts"][0]["on"] is True


def test_clocks_pause_while_their_part_is_off(tmp_path):
    from app.clips.watch import Watcher
    from app.create.story_job import StoryJobs

    folder = tmp_path / "watched"
    folder.mkdir()
    (folder / "talk.mp4").write_bytes(b"x")
    submitted = []
    watcher = Watcher(None, lambda *a: submitted.append(a), folder=folder, interval=1)
    parts.save({"clips": False})
    assert watcher.scan() == [] and watcher._last == {}  # not even looked at while Clips is off
    parts.save({"clips": True, "create": False})
    jobs = StoryJobs()
    jobs.list = lambda: pytest.fail("planned edits must not be read while Create is off")
    assert jobs.due(now=10**12) == []
