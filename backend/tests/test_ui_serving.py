"""The API serves the built UI (app/ui.py) for the desktop launcher: index.html on /, hashed assets, a clear page when
the UI isn't built, and no API path taken over."""
from fastapi.testclient import TestClient


def _client(tmp_path, monkeypatch, dist):
    from app.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(settings, "ui_dir", dist)
    return TestClient(create_app(start_worker=False))


def test_serves_the_built_ui(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)")
    client = _client(tmp_path, monkeypatch, dist)

    page = client.get("/")
    assert page.status_code == 200 and "id=root" in page.text
    assert page.headers["cache-control"] == "no-cache"
    asset = client.get("/assets/index-abc123.js")
    assert asset.status_code == 200 and asset.text == "console.log(1)"
    assert client.get("/api/activity").status_code == 200  # the API is still the API
    assert client.get("/api/nope").status_code == 404


def test_explains_when_the_ui_is_not_built(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, tmp_path / "missing")
    page = client.get("/")
    assert page.status_code == 503
    assert "npm run build" in page.text
