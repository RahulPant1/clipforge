import pytest
from fastapi.testclient import TestClient

from app.social import medium_drafts

DRAFT = """# Dough at the Door

*Draft for Rahul to edit. A poem from a listener's letter.*

*(Opening note for Medium: "Inspired by a listener's letter. Written with AI assistance, edited by me.")*

---

Two sons in the city, with wives and with kids,

One old man at home, with the pots and the lids.

[your detail: the place you left]
"""


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(medium_drafts, "ROOT", tmp_path)
    (tmp_path / "drafts").mkdir()
    (tmp_path / "drafts" / "05-dough-at-the-door.md").write_text(DRAFT, encoding="utf-8")
    (tmp_path / "voice.md").write_text("# Voice\n\n" + "He writes about the person next to him. " * 10, "utf-8")
    return tmp_path


def test_listing_reading_and_the_medium_text(root):
    [row] = medium_drafts.drafts()
    assert row["title"] == "Dough at the Door" and row["kind"] == "poem" and row["placeholders"] == 1
    entry = medium_drafts.read("05-dough-at-the-door.md")
    text = entry["publishable"]
    assert "Draft for Rahul" not in text and "Opening note" not in text
    assert text.splitlines()[2] == "*Inspired by a listener's letter. Written with AI assistance, edited by me.*"
    assert entry["missing"] == ["[your detail: the place you left]"]


def test_save_create_and_guards(root):
    saved = medium_drafts.save("05-dough-at-the-door.md", DRAFT.replace("Dough", "Bread"))
    assert saved["title"] == "Bread at the Door"
    with pytest.raises(ValueError, match="title"):
        medium_drafts.save("05-dough-at-the-door.md", "no title here")
    for bad in ("../voice.md", "voice.md", "x.txt", "99-missing.md"):
        with pytest.raises(KeyError):
            medium_drafts.read(bad)
    made = medium_drafts.create("The Radio That Waited!")
    assert made["name"] == "06-the-radio-that-waited.md" and made["title"] == "The Radio That Waited!"
    assert "voice.md" in medium_drafts.draft_prompt("my aunt's tuition days")
    with pytest.raises(ValueError):
        medium_drafts.save_voice("too short")


def test_api(root):
    from app.main import create_app

    client = TestClient(create_app(start_worker=False))
    assert [d["name"] for d in client.get("/api/medium-drafts").json()["drafts"]] == ["05-dough-at-the-door.md"]
    assert client.get("/api/medium-drafts/05-dough-at-the-door.md").json()["kind"] == "poem"
    assert client.get("/api/medium-drafts/nope.md").status_code == 404
    assert client.put("/api/medium-drafts/05-dough-at-the-door.md", json={"text": "x"}).status_code == 400
    assert client.post("/api/medium-drafts", json={"title": "New one"}).json()["name"] == "06-new-one.md"
    assert "Voice" in client.get("/api/medium-drafts/voice").json()["text"]
    assert "short story" in client.post("/api/medium-drafts/prompt", json={"idea": "x", "form": "story"}).json()["text"]
