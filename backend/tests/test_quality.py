import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from app import quality, readiness
from app.config import settings
from app.main import create_app


def test_captions_and_timing(tmp_path):
    video = tmp_path / "short.mp4"
    captions = tmp_path / "captions.srt"
    assert quality.caption_check(video, 5)[0] == "unknown"
    captions.write_text("1\n00:00:00,000 --> 00:00:03,000\n" + "word " * 20)
    assert quality.caption_check(video, 5)[0] == "warn"
    captions.write_text("1\n00:00:00,000 --> 00:00:03,000\nHello")
    assert quality.caption_check(video, 5)[0] == "pass"
    assert quality.caption_check(video, 1)[0] == "warn"


def test_gpu_metric(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: type("R", (), {"stdout": "RTX, 8192, 4096, 63\n"}))
    assert readiness.gpu() == {"name": "RTX", "used_gb": 4, "total_gb": 8, "utilization": 63}


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_scan_saved_export(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    app = create_app(start_worker=False)
    store = app.state.store
    job = store.create("local.mp4", 1)
    path = store.dir(job.id) / "short_1.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=120x160:d=2",
                    "-f", "lavfi", "-i", "anullsrc=d=2", "-c:v", "libx264", str(path)], check=True)
    with TestClient(app) as client:
        url = f"/api/jobs/{job.id}/files/{path.name}/quality"
        result = client.post(url)
        assert result.status_code == 200
        states = {item["label"]: item["state"] for item in result.json()["checks"]}
        assert states == {"Decode": "pass", "Picture": "warn", "Audio": "warn", "Captions": "unknown"}
        path.write_bytes(b"broken")
        assert client.post(url).json()["checks"][0]["state"] == "fail"
        assert client.post(url.replace(path.name, "job.json")).status_code == 400
        assert client.post(url.replace(job.id, "unknown")).status_code == 404


def test_ass_width_and_missing_font(tmp_path, monkeypatch):
    from app.pipeline import fonts

    video = tmp_path / "short_1.mp4"
    video.with_suffix(".ass").write_text("PlayResX: 120\nStyle: Main,Test,30\n"
                                         "Dialogue: 0,0:00:00.00,0:00:01.00,Main,,0,0,0,,Too wide")
    monkeypatch.setattr(fonts, "pil_font", lambda *args: None)
    assert quality.caption_check(video, 2)[0] == "unknown"
    monkeypatch.setattr(fonts, "pil_font", lambda *args: type("Font", (), {"getlength": lambda self, line: 200})())
    assert quality.caption_check(video, 2)[0] == "warn"


def test_project_exports_only_returns_dashboard_fields(tmp_path, monkeypatch):
    from app.create import script_short

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    info = dict(id="123456abcd", title="Example", created=123, draft_id="saved")
    monkeypatch.setattr(script_short, "recent", lambda: [{**info, "sources": "private notes"}])
    with TestClient(create_app(start_worker=False)) as client:
        assert client.get("/api/script-shorts/exports").json() == {"items": [info]}
