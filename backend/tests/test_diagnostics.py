"""Report a problem: the zip has the record's JSON, its log lines with the traceback and the machine — never media,
transcripts or secrets."""
import io
import json
import logging
import zipfile

from fastapi.testclient import TestClient

from app import diagnostics
from app.config import settings


def unzip(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_a_story_report_has_its_json_and_log_lines_but_no_media(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "ytdlp_cookies", tmp_path / "cookies.txt")
    diagnostics.install_log()
    diagnostics.install_log()  # once per process: no second handler
    assert sum(getattr(h, "clipforge", False) for h in logging.getLogger().handlers) == 1
    folder = tmp_path / "stories" / "abc123"
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(json.dumps({"id": "abc123", "edit_error": "out of memory"}))
    (folder / "story.json").write_text("{}")
    (folder / "transcript.json").write_text("{}")
    (folder / "short.mp4").write_bytes(b"video")
    (folder / "shot-1.png").write_bytes(b"still")
    log = logging.getLogger("app.pipeline.story_job")
    log.info("Other story zz9 started")
    try:
        raise RuntimeError("ComfyUI went away")
    except RuntimeError:
        log.exception("Editing story %s failed", "abc123")
    log.info("Other story zz9 done")
    for handler in logging.getLogger().handlers:
        handler.flush()

    files = unzip(diagnostics.bundle("story", "abc123"))
    assert {"record/job.json", "record/story.json", "log/this.log", "log/recent.log", "machine.json",
            "README.txt"} == set(files)
    this = files["log/this.log"].decode()
    assert "abc123" in this and "ComfyUI went away" in this and "Traceback" in this and "zz9" not in this
    machine = json.loads(files["machine.json"])
    assert machine["settings"]["ytdlp_cookies"] == "(set)" and "memory_gib" in machine
    assert "features" in machine and "tts_max_new_tokens" in machine["settings"]  # only real secrets blanked


def test_characters_people_and_unknown_records(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    tasks = tmp_path / "characters" / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "t1.json").write_text(json.dumps({"id": "t1", "kind": "expressions", "target": "zara"}))
    (tasks / "t2.json").write_text(json.dumps({"id": "t2", "kind": "takes", "target": "p1", "note": "zara"}))
    files = unzip(diagnostics.bundle("character", "zara"))  # a starter character
    assert json.loads(files["record/cast_member.json"])["id"] == "zara"
    assert "record/tasks/t1.json" in files and "record/tasks/t2.json" not in files
    person = tmp_path / "people" / "p1"
    (person / "photos").mkdir(parents=True)
    (person / "person.json").write_text("{}")
    (person / "photos" / "1.jpg").write_bytes(b"photo")
    files = unzip(diagnostics.bundle("person", "p1"))
    assert "record/person.json" in files and "record/tasks/t2.json" in files
    assert not any(name.endswith(".jpg") for name in files)
    for kind, ident in (("story", "nope"), ("person", "nope"), ("character", "nope"), ("bogus", "x")):
        try:
            diagnostics.bundle(kind, ident)
            raise AssertionError(kind)
        except KeyError:
            pass


def test_report_api(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    from app.main import create_app

    with TestClient(create_app(start_worker=False)) as c:
        r = c.get("/api/diagnostics/system/-")
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        assert "clipforge-report.zip" in r.headers["content-disposition"]
        assert "machine.json" in unzip(r.content)
        assert c.get("/api/diagnostics/story/missing").status_code == 404
        assert c.get("/api/diagnostics/secrets/x").status_code == 404
        assert c.get("/api/diagnostics/job/..").status_code == 404
    assert diagnostics.log_path().is_file()  # create_app sends the log there
