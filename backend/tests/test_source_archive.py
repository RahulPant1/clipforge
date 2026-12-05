"""Archived sources: finished YouTube jobs drop source.mp4, keep the link, and get it back on demand."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models import Job, JobStatus
from app.pipeline import ingest_cache, source_archive

URL = "https://www.youtube.com/watch?v=OISvlkfbntY"


@pytest.fixture
def fetches(monkeypatch):
    calls = []

    def source_for(source, job_dir, fetch):
        calls.append(source)
        (job_dir / "source.mp4").write_bytes(b"video again")
        return job_dir / "source.mp4"

    monkeypatch.setattr(ingest_cache, "source_for", source_for)
    monkeypatch.setattr(source_archive, "probe_duration", lambda path: 754.2, raising=False)
    from app.pipeline import nospeech

    monkeypatch.setattr(nospeech, "probe_duration", lambda path: 754.2)
    return calls


def test_only_finished_youtube_jobs_that_own_their_file(tmp_path, monkeypatch, fetches):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    job = Job(id="a", source=URL, status=JobStatus.done)
    assert source_archive.eligible(job, tmp_path) == "no source video"
    (tmp_path / "source.mp4").write_bytes(b"video")
    assert source_archive.eligible(job, tmp_path) is None
    assert "not finished" in source_archive.eligible(job.model_copy(update={"status": JobStatus.review}), tmp_path)
    upload = job.model_copy(update={"source": "talk.mp4"})
    assert "could not be fetched again" in source_archive.eligible(upload, tmp_path)
    cache = settings.data_dir / "cache/sources/key"
    cache.mkdir(parents=True)
    (cache / "source.mp4").hardlink_to(tmp_path / "source.mp4")  # a restore files it in the shared cache
    assert source_archive.eligible(job, tmp_path) is None
    source_archive.archive(job, tmp_path)
    assert not (cache / "source.mp4").exists()  # the cache copy goes too, or nothing would be freed
    (tmp_path / "source.mp4").write_bytes(b"video")
    (tmp_path / "other.mp4").hardlink_to(tmp_path / "source.mp4")
    assert "frees nothing" in source_archive.eligible(job, tmp_path)


def test_archive_keeps_the_link_and_ensure_downloads_again(tmp_path, fetches):
    (tmp_path / "source.mp4").write_bytes(b"video")
    (tmp_path / "transcript.json").write_text("[]")
    freed = source_archive.archive(Job(id="a", source=URL, status=JobStatus.done), tmp_path)
    assert freed == 5 and not (tmp_path / "source.mp4").exists() and (tmp_path / "transcript.json").exists()
    saved = source_archive.record(tmp_path)
    assert saved["url"] == URL and saved["duration"] == 754.2
    progress = []
    assert source_archive.ensure(tmp_path, lambda p, m: progress.append(m)).read_bytes() == b"video again"
    assert fetches == [URL] and source_archive.record(tmp_path) is None and progress
    source_archive.ensure(tmp_path)  # already there: no download
    assert fetches == [URL]
    (tmp_path / "source.mp4").unlink()
    with pytest.raises(FileNotFoundError):
        source_archive.ensure(tmp_path)  # missing for another reason: nothing to restore from


def _wait(client, jid, status, cond=lambda job: True):
    for _ in range(200):
        job = client.get(f"/api/jobs/{jid}").json()
        if job["status"] == status and cond(job):
            return job
        time.sleep(0.02)
    raise AssertionError(job)


def test_api_hint_restore_and_render_fetch_again(tmp_path, monkeypatch, fetches):
    from app.main import create_app
    from tests.test_api import _fake_steps

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    steps, calls = _fake_steps(tmp_path)
    with TestClient(create_app(steps=steps)) as client:
        jid = client.post("/api/jobs", json={"url": URL, "num_clips": 1}).json()["id"]
        _wait(client, jid, "review", lambda job: job["timings"])  # the worker's last save (timings) is in
        client.post(f"/api/jobs/{jid}/produce")
        _wait(client, jid, "done")
        job_dir = tmp_path / "jobs" / jid
        (job_dir / "source.mp4").write_bytes(b"video")
        assert client.post(f"/api/jobs/{jid}/source/restore").status_code == 409  # nothing archived

        dry = client.post("/api/maintenance/archive-sources").json()
        assert dry["freed_bytes"] == 5 and (job_dir / "source.mp4").exists()  # a dry run deletes nothing
        assert client.post("/api/maintenance/archive-sources", params={"apply": "true"}).json()["freed_bytes"] == 5
        assert client.get(f"/api/jobs/{jid}").json()["source_archived"] is True
        waveform = client.get(f"/api/jobs/{jid}/waveform")
        assert waveform.status_code == 409 and "removed to save space" in waveform.json()["detail"]
        assert client.get(f"/api/jobs/{jid}").json()["source"] == URL  # the link stays

        restored = client.post(f"/api/jobs/{jid}/source/restore")
        assert restored.status_code == 200
        job = _wait(client, jid, "done", lambda job: not job["source_archived"])
        assert (job_dir / "source.mp4").is_file() and job["message"] == "Source video restored"

        client.post("/api/maintenance/archive-sources", params={"apply": "true"})  # again; a re-render fetches it
        client.post(f"/api/jobs/{jid}/clips/1/render")
        job = _wait(client, jid, "done", lambda job: not job["source_archived"])
        assert calls["render"] == [1] and (job_dir / "source.mp4").is_file() and len(fetches) == 2
        assert json.loads((job_dir / "job.json").read_text())["source_archived"] is False


def test_store_reads_the_flag_from_the_record_on_disk(tmp_path):
    from app.jobs import JobStore

    store = JobStore(tmp_path)
    job = store.create(URL, 1)
    store.update(job.id, status=JobStatus.done)
    job_dir = store.dir(job.id)
    (job_dir / source_archive.RECORD).write_text(json.dumps({"url": URL}))  # archived by another process
    assert JobStore(tmp_path).get(job.id).source_archived is True
    (job_dir / "source.mp4").write_bytes(b"back")  # restored by hand: the file wins
    assert JobStore(tmp_path).get(job.id).source_archived is False
