"""Daily tool post: catalog, facts and install text from the docs, rotation, slides, caption, API."""
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.pipeline import showcase

SETUP = Path(__file__).resolve().parents[2] / "docs" / "setup.md"

ANSWER = {"hook": "I turned a two-hour talk into ten shorts before lunch. Want the trick?",
          "what": "Paste a link or upload a video: ClipForge finds the best moments and cuts them into shorts.",
          "value": "Hours of footage become ready-to-post shorts without editing by hand.",
          "use_cases": ["Podcast highlights", "Webinar clips", "Interview moments", "a fourth one"],
          "caption_hook": "Your long video already has ten shorts in it.",
          "caption_body": "ClipForge finds them.\nYou approve them.",
          "hashtags": ["shorts", "#creator", "videoediting", "contentcreation", "ai", "local", "extra"]}


class Writer:
    def __init__(self, answer=None):
        self.answer = answer or ANSWER
        self.prompts = []
        self.unloaded = False

    def chat_json(self, prompt, schema, temperature=None, think=None):
        self.prompts.append(prompt)
        return json.loads(json.dumps(self.answer))

    def unload(self):
        self.unloaded = True


@pytest.fixture
def host(monkeypatch):
    """A drawn stand-in host: tests have no design sheets (and never run LivePortrait)."""
    figure = Image.new("RGBA", (400, 500), (0, 0, 0, 0))
    figure.paste((230, 120, 60, 255), (100, 100, 300, 500))
    monkeypatch.setattr(showcase, "host_member", lambda ident: SimpleNamespace(id=ident, name="Zara", design=True))
    monkeypatch.setattr(showcase, "host_image", lambda ident, mood, make=True: (figure.copy(), mood))
    return figure


def test_catalog_lists_features_first_and_never_advertises_blocked_or_retired_models():
    entries = showcase.catalog()
    kinds = [e["kind"] for e in entries]
    assert kinds == sorted(kinds, key=lambda k: k != "feature")  # every feature before any model
    ids = {e["id"] for e in entries}
    assert "rembg-u2net-human-seg" not in ids and "demucs" not in ids  # non-commercial / unknown licence
    assert "musetalk-1.5" not in ids and "wav2lip-gan" not in ids
    starter = json.loads(showcase.STARTER.read_text())
    assert {f["id"] for f in starter["features"]} <= ids  # every feature still has its guide section
    for entry in entries:
        assert entry["facts"] and entry["status"] == "queued"
    live = showcase.get("liveportrait")
    assert live["link"] == "https://github.com/KwaiVGI/LivePortrait"
    assert ".py" not in live["facts"]  # code pointers left out of what the model reads
    assert "USD 10M" in showcase.get("ltxv-2b-0.9.8-distilled-fp8")["facts"]  # a conditional licence says why


def test_install_commands_are_the_setup_docs_word_for_word():
    setup = SETUP.read_text(encoding="utf-8")
    starter = json.loads(showcase.STARTER.read_text())
    for name, tier in starter["tiers"].items():
        for command in tier["commands"]:
            assert command in setup, f"tier {name}: {command!r} is not in docs/setup.md"
    for item in starter["features"] + starter["models"]:
        assert item["tier"] in starter["tiers"]
        assert item["category"] in starter["moods"]


def test_guide_section_stops_at_the_next_heading_of_its_level(tmp_path):
    guide = tmp_path / "guide.md"
    guide.write_text("# Guide\n## A\nintro\n### A1\nsub\n## B\nother\n")
    assert showcase.guide_section("## A", guide) == "intro\n### A1\nsub"
    assert showcase.guide_section("### A1", guide) == "sub"
    assert showcase.guide_section("## Missing", guide) == ""


def test_next_up_rotates_categories_and_features_come_first(host):
    first = showcase.next_up()
    assert first["id"] == "shorts-from-video"
    showcase._store("shorts-from-video", status="generated", generated_at=1000)
    second = showcase.next_up()
    assert second["kind"] == "feature" and second["category"] != "Shorts"  # another category, not pick-moments
    starter = json.loads(showcase.STARTER.read_text())
    for feature in starter["features"]:
        showcase._store(feature["id"], status="published", published_at=2000)
    assert showcase.next_up()["kind"] == "model"


def test_write_keeps_to_the_limits_and_needs_the_slide_text():
    entry = showcase.get("shorts-from-video")
    llm = Writer({**ANSWER, "what": "word " * 80})
    text = showcase.write(entry, llm, "Zara", ["Ever wondered"])
    assert len(text["what"]) <= showcase.LIMITS["what"] and text["what"].endswith("…")
    assert len(text["use_cases"]) == 3 and len(text["hashtags"]) <= 5
    prompt = llm.prompts[0]
    assert entry["facts"][:200] in prompt and "Ever wondered" in prompt and "Never invent" in prompt
    with pytest.raises(ValueError):
        showcase.write(entry, Writer({**ANSWER, "value": ""}), "Zara")


def test_caption_has_five_tags_at_most_and_a_link_only_when_set():
    entry = showcase.get("whiteboard")
    text = showcase.write(entry, Writer(), "Zara")
    words = showcase.caption(entry, text)
    assert "More:" not in words and "Projects → Whiteboard explainer" in words
    assert words.split(".\n.\n.\n")[1].count("#") <= 5
    model = showcase.get("liveportrait")
    assert "More: https://github.com/KwaiVGI/LivePortrait" in showcase.caption(model, text)


def test_generate_draws_six_slides_and_edits_redraw_without_the_model(host):
    llm = Writer()
    entry = showcase.generate("whiteboard", llm)
    assert entry["status"] == "generated" and entry["version"] == 1
    folder = showcase.post_dir("whiteboard")
    assert entry["files"] == [f"slide_{k}.png" for k in range(1, 7)]
    for name in entry["files"]:
        assert Image.open(folder / name).size == (1080, 1350)
    assert (folder / "caption.txt").read_text().startswith(ANSWER["caption_hook"])
    edited = showcase.edit("whiteboard", {"text": {"hook": "New hook"}})
    assert edited["text"]["hook"] == "New hook" and edited["version"] == 2 and len(llm.prompts) == 1
    posted = showcase.edit("whiteboard", {"url": "https://instagram.com/p/abc"})
    assert posted["status"] == "published" and posted["published_at"]
    with pytest.raises(ValueError):
        showcase.generate("whiteboard", llm)  # posted: set it back to queued first
    with pytest.raises(ValueError):
        showcase.edit("learn", {"status": "generated"})  # nothing made yet


def test_api_makes_today_post_serves_it_and_waits_for_the_gpu(host):
    from app.jobs import GPU_LOCK
    from app.main import create_app

    llm = Writer()
    app = create_app(pipeline=lambda *a, **k: [], start_worker=False, llm_factory=lambda: llm)
    with TestClient(app) as c:
        listing = c.get("/api/showcase").json()
        assert listing["next_up"] == "shorts-from-video" and "facts" not in listing["entries"][0]
        with GPU_LOCK:
            assert c.post("/api/showcase/generate", json={}).status_code == 409
        made = c.post("/api/showcase/generate", json={}).json()
        assert made["id"] == "shorts-from-video" and made["status"] == "generated" and llm.unloaded
        assert c.get("/api/showcase").json()["next_up"] != "shorts-from-video"
        assert c.get("/api/showcase/shorts-from-video/files/slide_1.png").status_code == 200
        assert c.get("/api/showcase/shorts-from-video/files/..%2Fcatalog.json").status_code == 404
        assert c.get("/api/showcase/nope/files/slide_1.png").status_code == 404
        pack = zipfile.ZipFile(io.BytesIO(c.get("/api/showcase/shorts-from-video/zip").content))
        assert sorted(pack.namelist()) == sorted([*made["files"], "caption.txt"])
        assert c.patch("/api/showcase/shorts-from-video", json={"status": "posted"}).status_code == 400
        assert c.put("/api/showcase/series", json={"link": "https://example.com/clipforge"}).json()["link"]
        assert c.get("/api/showcase").json()["entries"][0]["link"] == "https://example.com/clipforge"
