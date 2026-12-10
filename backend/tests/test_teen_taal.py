"""Teen Taal library + API: episodes read from files, safe file access, agent prompts, local stages in the queue."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.social import teen_taal_library as lib

ITEM = {"id": "e7-01", "type": "anecdote", "teller": "Taau", "title_en": "The lost buffalo", "title_hi": "खोई भैंस",
        "spans": [["0:01:00", "0:02:30"]], "worth": 4, "gist_en": "a buffalo", "completeness": 5}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "teen_taal_dir", tmp_path)
    work = tmp_path / "abcdefghijk"
    editorial = work / "claude"
    folder = editorial / "items" / "e7-01-lost-buffalo"
    folder.mkdir(parents=True)
    (editorial / "inventory.json").write_text(json.dumps({"items": [ITEM]}), encoding="utf-8")
    (editorial / "episode.json").write_text(json.dumps({"number": 7, "code": "e7"}), encoding="utf-8")
    (folder / "source.hi.md").write_text("ताऊ की भैंस", encoding="utf-8")
    (folder / "story.en.md").write_text("Taau's buffalo", encoding="utf-8")
    (editorial / "progress.md").write_text("- extract done (Opus)\n", encoding="utf-8")
    (tmp_path / "hosts.json").write_text("{}", encoding="utf-8")
    return tmp_path


def test_episode_list_and_stages_come_from_the_files(root):
    [ep] = lib.episodes()
    assert ep["number"] == 7 and ep["items"] == 1 and ep["drafts"] == 1
    states = {s["id"]: s["state"] for s in lib.detail("abcdefghijk")["stages"]}
    assert states["extract"] == "done" and states["drafts"] == "done"
    assert states["prepare"] == "skipped"  # a later stage is done: older episodes predate some stages
    assert states["review"] == "next"


def test_files_are_read_only_inside_the_bundle(root):
    assert lib.read_file("abcdefghijk", "items/e7-01-lost-buffalo/source.hi.md") == "ताऊ की भैंस"
    for bad in ("../episode.json", "items/../../hosts.json", "/etc/passwd", ".hidden.md", "items/x/a.wav"):
        with pytest.raises((ValueError, KeyError)):
            lib.read_file("abcdefghijk", bad)
    with pytest.raises(KeyError):
        lib.work_dir("..")


def test_search_and_prompt(root):
    assert [r["id"] for r in lib.search("भैंस")] == ["e7-01"]
    assert lib.search("tiger") == []
    p = lib.prompt("abcdefghijk", "review")
    assert p["model"] == "Sonnet" and "Episode 7" in p["text"] and str(root) in p["text"]
    with pytest.raises(ValueError):
        lib.prompt("abcdefghijk", "slices")


def test_create_reads_the_link_and_refuses_junk(root):
    assert lib.create("https://youtu.be/ZZZZZZZZZZZ?t=3", 12) == "ZZZZZZZZZZZ"
    assert lib.info(root / "ZZZZZZZZZZZ")["code"] == "e12"
    with pytest.raises(ValueError):
        lib.create("https://example.com/x", 12)


def test_api_runs_a_local_stage_once_at_a_time(root, monkeypatch):
    from app.main import create_app

    ran = []

    def slices(work, item):
        ran.append(work.name)
        time.sleep(0.3)
        return 1, None

    monkeypatch.setattr(lib.tt, "output_slices", slices)
    with TestClient(create_app(pipeline=lambda *a, **k: [], start_worker=False)) as c:
        assert c.get("/api/teen-taal/episodes").json()["episodes"][0]["id"] == "abcdefghijk"
        assert c.post("/api/teen-taal/episodes/abcdefghijk/run", json={"stage": "slices"}).status_code == 200
        assert c.post("/api/teen-taal/episodes/abcdefghijk/run", json={"stage": "slices"}).status_code == 409
        assert c.post("/api/teen-taal/episodes/abcdefghijk/run", json={"stage": "extract"}).status_code in (400, 409)
        for _ in range(50):
            if (lib.run_state(root / "abcdefghijk") or {}).get("state") == "done":
                break
            time.sleep(0.1)
        assert lib.run_state(root / "abcdefghijk")["state"] == "done" and ran == ["abcdefghijk"]
        assert c.get("/api/teen-taal/episodes/abcdefghijk/file", params={"path": "../hosts.json"}).status_code == 400
        assert c.get("/api/teen-taal/episodes/nope/file", params={"path": "index.md"}).status_code == 404
        r = c.put("/api/teen-taal/episodes/abcdefghijk/listening", json={"key": "e7-01", "done": True})
        assert r.json()["e7-01"]["done"] is True
        assert c.get("/api/teen-taal/episodes/abcdefghijk/audio", params={"start": 0, "end": 900}).status_code == 400


def test_item_status_and_the_write_prompt(root):
    [item] = lib.detail("abcdefghijk")["items"]
    assert item["status"] == {"kind": "story"}
    assert lib.status({"id": "e7-02", "worth": 4}, None, {}, set())["kind"] == "possible"
    assert lib.status({"id": "e7-03", "worth": 2}, None, {}, set())["kind"] == "thin"
    assert lib.status({"id": "e7-04", "worth": 4}, None, {"e7-04": "Taau"}, set()) == {"kind": "collection",
                                                                                       "host": "Taau"}
    text = lib.prompt("abcdefghijk", "write", ["e7-01", "e7-05"])["text"]
    assert "e7-01, e7-05" in text and "Episode 7" in text
    with pytest.raises(ValueError):
        lib.prompt("abcdefghijk", "write", ["../x"])


def test_host_characters_are_design_characters_mapped_per_host(root, monkeypatch):
    from app.create import cast

    (root / "hosts.json").write_text(json.dumps({"hosts": {"Taau": [0.1], "Sardar": [0.2]}}), encoding="utf-8")
    assert lib.host_names() == ["Taau", "Sardar"] and lib.host_cast() == {}
    design = cast.CastMember(id="stand-in", name="Stand In", kind="animated", description="a cartoon man",
                             design=True, images=["a" * 32])
    text_only = design.model_copy(update={"id": "words", "design": False})
    monkeypatch.setattr(cast, "get", lambda ident: {"stand-in": design, "words": text_only}[ident])
    assert lib.set_host_cast({"Taau": "stand-in", "Sardar": ""}) == {"Taau": "stand-in"}
    with pytest.raises(ValueError):
        lib.set_host_cast({"Nobody": "stand-in"})
    with pytest.raises(ValueError):
        lib.set_host_cast({"Taau": "words"})
