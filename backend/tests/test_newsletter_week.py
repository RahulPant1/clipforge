"""Newsletter Week (weekly one-pager) and Explainer topic ideas: checks, computed inflation, drawing, API."""
import copy
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import settings
from app.create import explainer_ideas
from app.social import newsletter_week as nw
from app.social import release_watch, showcase

URL = "https://huggingface.co/Qwen/Example-Model-2"
WEEK = {
    "id": "week-2026-12-07", "newsletters": 18, "headline": "Lots of noise, two real launches",
    "quote": "Eighteen newsletters, and half the claims had no page behind them.",
    "caption": {"hook": "What 18 AI newsletters said this week", "body": "Checked on the makers' own pages."},
    "stories": [
        {"title": "Example Model 2", "maker": "Qwen", "mentions": 9, "senders": ["The AI Report", "AI Agents Weekly"],
         "claims": [{"claim": "Open weights, 35B total", "status": "official", "source": URL,
                     "evidence": "We release Example Model 2 with 35B total parameters under Apache 2.0."},
                    {"claim": "Beats every closed model", "status": "no_source"}]},
        {"title": "Some Device", "maker": "Meta", "mentions": 4, "senders": ["Superhuman"],
         "claims": [{"claim": "Ships next month", "status": "no_source"}]},
        {"title": "Tool X", "maker": "Qwen", "mentions": 2, "senders": ["Simon Willison"],
         "claims": [{"claim": "Runs locally", "status": "official", "source": URL,
                     "evidence": "It runs locally on a single consumer GPU."}]},
    ],
}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(release_watch, "folder", lambda: tmp_path / "release_watch")
    monkeypatch.setattr(settings, "data_dir", tmp_path)


def test_inflation_is_computed_and_claims_need_official_evidence():
    assert nw.check(WEEK) == []
    assert [nw.inflation(s) for s in WEEK["stories"]] == [50, 100, 0]
    assert nw.week_inflation(WEEK) == 50 and nw.verdict(WEEK["stories"][1]) == "MOSTLY HYPE"
    bad = copy.deepcopy(WEEK)
    bad["stories"][0]["claims"][0]["source"] = "https://newsletter.example.com/issue"
    bad["stories"][0]["claims"][0]["claim"] = "Open weights, 70B total"
    bad["stories"][1]["claims"][0]["source"] = "https://superhuman.ai"  # a newsletter is never a source
    bad["stories"][2]["mentions"] = 40
    problems = " | ".join(nw.check(bad))
    assert "not an approved official page" in problems and "70" in problems
    assert "no_source claim has no source" in problems and "mentions" in problems


def test_render_and_api(monkeypatch):
    figure = Image.new("RGBA", (400, 500), (0, 0, 0, 0))
    figure.paste((230, 120, 60, 255), (100, 100, 300, 500))
    monkeypatch.setattr(showcase, "host_member", lambda ident: SimpleNamespace(id=ident, design=True))
    monkeypatch.setattr(showcase, "host_image", lambda ident, mood, make=True, pose=None: (figure.copy(), mood))
    nw.folder().mkdir(parents=True)
    (nw.folder() / "week-2026-12-07.json").write_text(json.dumps(WEEK))
    from app.main import create_app

    client = TestClient(create_app(start_worker=False))
    listed = client.get("/api/release-watch/weekly").json()["items"]
    assert listed[0]["ok"] and listed[0]["inflation"] == 50
    drawn = client.post("/api/release-watch/weekly/week-2026-12-07/render").json()
    assert drawn["status"] == "rendered" and "named in 9/18" in drawn["caption"]
    with Image.open(nw.out_dir("week-2026-12-07") / "page_1.png") as page:
        assert page.size == (release_watch.W, release_watch.H)
    assert client.get("/api/release-watch/weekly/week-2026-12-07/files/page_1.png").status_code == 200
    assert client.patch("/api/release-watch/weekly/week-2026-12-07", json={"status": "published"}).json()[
        "status"] == "published"
    assert client.get("/api/release-watch/weekly/nope/files/page_1.png").status_code == 404


def test_explainer_ideas_add_list_and_hide():
    idea = {"topic": "How LLM inference works at scale", "angle": "Batching and the KV cache, with one diagram",
            "sender": "ByteByteGo", "subject": "How LLM Inference Works at Scale"}
    added, refused = explainer_ideas.add([idea, idea, {"topic": "x"}])
    assert len(added) == 1 and len(refused) == 2
    from app.main import create_app

    client = TestClient(create_app(start_worker=False))
    items = client.get("/api/explainers/ideas").json()["items"]
    assert items[0]["topic"] == idea["topic"]
    assert client.patch(f"/api/explainers/ideas/{items[0]['id']}", json={"status": "used"}).status_code == 200
    assert client.get("/api/explainers/ideas").json()["items"] == []
    assert client.patch("/api/explainers/ideas/nope", json={"status": "used"}).status_code == 404


def test_explainer_poster_and_teen_taal_thumbnail_are_made_once(monkeypatch, tmp_path):
    import subprocess

    from app.create.explainer_jobs import ExplainerJobs
    from app.social import teen_taal_library

    folder = tmp_path / "explainers" / "0123456789"
    folder.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=white:s=320x180:d=2",
                    str(folder / "explainer.mp4")], check=True)
    jobs = ExplainerJobs.__new__(ExplainerJobs)
    poster = jobs.poster("0123456789")
    assert poster.name == "poster.jpg" and poster.read_bytes()[:2] == b"\xff\xd8"
    with pytest.raises(KeyError):
        jobs.poster("abcdefabcd")  # no video yet

    monkeypatch.setattr(teen_taal_library.tt, "data_root", lambda: tmp_path / "tt")
    (tmp_path / "tt" / "abcDEF12345" / "claude").mkdir(parents=True)
    calls = []

    class Reply:
        def __init__(self, data): self.data = data
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self.data

    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: calls.append(url) or Reply(b"\xff\xd8jpeg"))
    assert teen_taal_library.thumbnail("abcDEF12345").read_bytes() == b"\xff\xd8jpeg"
    teen_taal_library.thumbnail("abcDEF12345")
    assert calls == ["https://i.ytimg.com/vi/abcDEF12345/hqdefault.jpg"]  # fetched once, then kept
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: Reply(b"<html>"))
    (tmp_path / "tt" / "zzzDEF12345" / "claude").mkdir(parents=True)
    with pytest.raises(KeyError):
        teen_taal_library.thumbnail("zzzDEF12345")
