"""Teen Taal library + API: episodes read from files, safe file access, agent prompts, local stages in the queue."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.social import teen_taal as workflow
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


def test_editorial_packet_preflight_checkpoint_and_changes(root, capsys):
    work = root / "abcdefghijk"
    editorial = work / "claude"
    folder = editorial / "items" / "e7-01-lost-buffalo"
    (editorial / "inventory.final.json").write_text(json.dumps({"items": [ITEM]}), encoding="utf-8")
    for name in ("source.en.md", "notes.md", "additions.md", "review.md"):
        (folder / name).write_text("Checked text.", encoding="utf-8")
    (folder / "raw.txt").write_text("RAW EVIDENCE", encoding="utf-8")
    workflow.editorial_packet(work, "e7-01", "write")
    packet = capsys.readouterr().out
    assert "## source.en.md" in packet and "## story.en.md" not in packet and "RAW EVIDENCE" not in packet
    with pytest.raises(ValueError, match="story.hi.md"):
        workflow.editorial_packet(work, "e7-01", "review")
    credit = "\n[Episode](https://www.youtube.com/watch?v=abcdefghijk)\n"
    for name in ("story.hi.md", "story.en.md"):
        (folder / name).write_text("Draft." + credit, encoding="utf-8")
    workflow.editorial_packet(work, "e7-01", "checkpoint")
    workflow.editorial_packet(work, "e7-01", "changes")
    assert "unchanged" in capsys.readouterr().out
    (folder / "story.en.md").write_text("Revised draft." + credit, encoding="utf-8")
    workflow.editorial_packet(work, "e7-01", "changes")
    assert "+Revised draft." in capsys.readouterr().out
    (folder / "notes.md").write_text("Different evidence.", encoding="utf-8")
    with pytest.raises(ValueError, match="full review"):
        workflow.editorial_packet(work, "e7-01", "changes")


def test_episode_list_and_stages_come_from_the_files(root):
    [ep] = lib.episodes()
    assert ep["number"] == 7 and ep["items"] == 1 and ep["drafts"] == 1
    states = {s["id"]: s["state"] for s in lib.detail("abcdefghijk")["stages"]}
    assert states["extract"] == "done" and states["drafts"] == "done"
    assert states["prepare"] == "skipped"  # a later stage is done: older episodes predate some stages
    assert states["review"] == "next"


def test_podcast_library_accepts_an_english_only_bundle(root, monkeypatch, capsys):
    podcast_root = root / "experiments"
    work = podcast_root / "example-show" / "local-markets"
    folder = work / "claude" / "items" / "e7-01-market"
    folder.mkdir(parents=True)
    monkeypatch.setattr(lib, "podcast_root", lambda: podcast_root)
    url = "https://example.org/episode"
    (work / "episode.info.json").write_text(json.dumps({
        "title": "Local markets", "show_title": "Example Show", "webpage_url": url,
        "language": "en", "draft_languages": ["en"],
    }))
    (work / "claude" / "inventory.final.json").write_text(json.dumps({
        "items": [{**ITEM, "title_hi": None, "title_en": "A local market", "region": "Karnataka"}],
    }))
    for name in ("source.en.md", "notes.md", "story.en.md", "additions.md", "review.md"):
        (folder / name).write_text(f"Checked text. [Episode]({url})")
    for name in ("check-notes.md", "review-summary.md", "index.md", "shortlist.md", "audio-checks.md"):
        (work / "claude" / name).write_text("Checked.")
    (work / "claude" / "shortlist.json").write_text(json.dumps({"selected": [ITEM["id"]]}))

    assert {row["show"] for row in lib.podcast_episodes()} == {"teen-taal", "example-show"}
    result = lib.podcast_stories("market", "example-show", "anecdote", "review_recorded", "Karnataka")
    assert result["total"] == 1 and result["results"][0]["episode"] == "local-markets"
    workflow.editorial_packet(work, ITEM["id"], "checkpoint")
    assert lib.podcast_stories(show="example-show", review="reviewed")["total"] == 1
    draft = folder / "story.en.md"
    draft.write_text(draft.read_text() + "\nChanged text.")
    assert lib.podcast_stories(show="example-show", review="reviewed")["total"] == 0
    assert lib.podcast_stories(show="example-show", review="changes_since_review")["total"] == 1
    assert workflow.bundle_gaps(work) == ["e7-01-market: changes since review"]
    workflow.editorial_packet(work, ITEM["id"], "checkpoint")
    assert lib.podcast_stories("market", offset=50)["results"] == []
    episode = lib.detail("local-markets", "example-show")
    assert episode["language"] == "en"
    stages = ["prepare", "extract", "repair", "slices", "check", "drafts", "review", "finish"]
    assert [s["id"] for s in episode["stages"]] == stages
    assert "Checked text" in lib.read_file("local-markets", "items/e7-01-market/story.en.md", "example-show")
    assert lib.audio.episode_language(work) == "en"
    workflow.editorial_packet(work, ITEM["id"], "review")
    assert "story.en.md" in capsys.readouterr().out
    assert workflow.bundle_gaps(work) == []
    assert "A local market" in workflow.output_index(work).read_text()
    assert "A local market" in workflow.output_catalog(work.parent).read_text()
    with pytest.raises(KeyError):
        lib.podcast_dir("..", "local-markets")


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
    lib.queued("abcdefghijk", "slices")
    with TestClient(create_app(pipeline=lambda *a, **k: [], start_worker=False)) as c:
        assert c.get("/api/teen-taal/episodes").json()["episodes"][0]["id"] == "abcdefghijk"
        assert lib.run_state(root / "abcdefghijk")["state"] == "interrupted"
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
    # A rewrite under the story rules is listed beside the reviewed draft (the Reader shows it first)
    folder = root / "abcdefghijk" / "claude" / "items" / item["folder"]
    (folder / "story.en.v2.md").write_text("# Rewrite\n", encoding="utf-8")
    [item] = lib.detail("abcdefghijk")["items"]
    assert any(f.endswith("/story.en.v2.md") for f in item["files"])
    assert lib.status({"id": "e7-02", "worth": 4}, None, {})["kind"] == "possible"
    assert lib.status({"id": "e7-03", "worth": 2}, None, {})["kind"] == "thin"
    assert lib.status({"id": "e7-04", "worth": 4}, None, {"e7-04": "Taau"}) == {"kind": "collection",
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


def test_collection_membership_comes_from_covered_ids(root):
    work = root / "abcdefghijk" / "claude"
    collection = work / "thoughts" / "Taau"
    collection.mkdir(parents=True)
    (collection / "story.en.md").write_text("A collection.")
    (collection / "additions.md").write_text("Covers: e7-01\n\nOmitted e7-02.")
    (work / "inventory.json").write_text(json.dumps({
        "items": [{**ITEM, "type": "thought"}, {**ITEM, "type": "thought", "id": "e7-02"}],
    }))
    for items in (lib.detail("abcdefghijk")["items"], lib.podcast_stories()["results"]):
        statuses = {item["id"]: item["status"]["kind"] for item in items}
        assert statuses == {"e7-01": "story", "e7-02": "possible"}
    (work / "items" / "e7-01-lost-buffalo" / "story.en.md").unlink()
    assert lib.podcast_stories()["results"][0]["status"]["kind"] == "collection"


def test_short_selection_caps_per_host_and_slices_late_items(root, monkeypatch):
    """E100: 29 anecdotes selected (the writer kept 19) and e100-63, added by the checker after slicing, had no
    folder. The selection keeps the best few per host, skips ones that do not land, and slices what it picks."""
    monkeypatch.setattr(workflow, "SHORT_PER_HOST", 2)
    work = root / "abcdefghijk"
    editorial = work / "claude"

    def item(n, teller, worth, completeness=4):
        start = n * 120
        return {**ITEM, "id": f"e7-{n:02d}", "teller": teller, "title_en": f"Story {n}", "worth": worth,
                "completeness": completeness,
                "spans": [[f"0:{start // 60:02d}:{start % 60:02d}", f"0:{start // 60:02d}:59"]]}

    items = [item(1, "Taau", 3), item(2, "Taau", 5), item(3, "Taau", 4), item(4, "Taau", 5, completeness=2),
             item(5, "Sardar", 4), item(6, "Sardar", 4), item(7, "Khancha", 4)]
    (editorial / "inventory.final.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    (work / "transcript.labeled.txt").write_text(
        "\n".join(f"[0:{n * 2:02d}:10] Taau: line {n}" for n in range(1, 8)) + "\n", encoding="utf-8")
    selection = json.loads(workflow.output_short_selection(work).read_text(encoding="utf-8"))
    # best two by worth, in time order; e7-04 does not land; one Khancha item is not a collection
    assert selection == {"Taau": ["e7-02", "e7-03"], "Sardar": ["e7-05", "e7-06"]}
    for ident in ("e7-02", "e7-03", "e7-05", "e7-06"):
        [raw] = (editorial / "items").glob(f"{ident}-*/raw.txt")
        assert ident in raw.read_text(encoding="utf-8")
    assert not list((editorial / "items").glob("e7-04-*"))


def test_any_show_code_and_one_catalog_over_every_show(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    assert workflow.ITEM_ID.fullmatch("e185-07") and workflow.ITEM_ID.fullmatch("zk-03")
    assert not workflow.ITEM_ID.fullmatch("z-k-03") and not workflow.ITEM_ID.fullmatch("ZK-03")
    with pytest.raises(ValueError):
        workflow.new_episode("teen-taal", "https://www.youtube.com/watch?v=abcdefghijk", title="x", code="e9")
    with pytest.raises(ValueError):
        workflow.new_episode("slow-interview", "https://youtu.be/abcdefghijk", title="x", code="z-k")
    work = workflow.new_episode("slow-interview", "https://youtu.be/abcdefghijk", title="Zakir Khan", code="zk",
                                guest="Zakir Khan", name="zakir-khan")
    meta = json.loads((work / "episode.info.json").read_text(encoding="utf-8"))
    assert meta["code"] == "zk" and meta["draft_languages"] == ["hi", "en"] and meta["guest"] == "Zakir Khan"
    assert "zk-NN" in (work.parent / "show.md").read_text(encoding="utf-8")  # the show brief template
    assert lib.info(work)["code"] == "zk"  # before any inventory exists
    with pytest.raises(ValueError):  # never overwrites an episode
        workflow.new_episode("slow-interview", "https://youtu.be/abcdefghijk", title="Zakir Khan", code="zk",
                             name="zakir-khan")
    item = {**ITEM, "id": "zk-01", "teller": "Zakir", "title_en": "The hotel job"}
    (work / "claude" / "inventory.final.json").write_text(json.dumps({"items": [item]}), encoding="utf-8")
    (work / "claude" / "items" / "zk-01-hotel-job").mkdir(parents=True)
    assert list(workflow.find_folders(work / "claude")) == ["zk-01"]
    other = tmp_path / "experiments" / "teen-taal" / "abcdefghijk" / "claude"
    other.mkdir(parents=True)
    (other / "inventory.final.json").write_text(json.dumps({"items": [ITEM]}), encoding="utf-8")
    catalog = workflow.output_catalog(workflow.podcast_root()).read_text(encoding="utf-8")
    assert "# Podcast Stories catalog" in catalog
    assert "| Slow Interview |" in catalog and "| zk-01 |" in catalog and "| e7-01 |" in catalog


def test_stage_prompts_name_the_show(root, tmp_path, monkeypatch):
    teen = lib.prompt("abcdefghijk", "extract")["text"]
    assert "Teen Taal Season 2 Episode 7" in teen and "Taau = Kamlesh" in teen and "brief/00-show.md" in teen
    assert "{" not in teen.split("\n", 1)[0]  # every placeholder filled
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    work = workflow.new_episode("slow-interview", "https://youtu.be/abcdefghijk", title="Zakir Khan", code="zk",
                                guest="Zakir Khan", name="zakir-khan")
    for stage in sorted(lib.AGENT):
        text = lib.prompt("zakir-khan", stage, show="slow-interview")["text"]
        assert "Teen Taal Season" not in text and "Taau" not in text and "Kamlesh" not in text, stage
    text = lib.prompt("zakir-khan", "drafts", show="slow-interview")["text"]
    assert "Slow Interview: Zakir Khan" in text and "Guest: Zakir Khan." in text
    assert str((work.parent / "show.md").resolve()) in text


def test_activity_tracks_podcast_gpu_wait(root, monkeypatch):
    from app.jobs import GPU_LOCK
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", root / "data")
    app = create_app(start_worker=False)
    key = "teen-taal:abcdefghijk:prepare"

    def work():
        with GPU_LOCK:
            return "done"

    with TestClient(app) as c:
        with GPU_LOCK:
            lib.queued("abcdefghijk", "prepare")
            future = app.state.services.background.submit(work, kind="teen-taal", ident=key)
            for _ in range(100):
                if GPU_LOCK.waiting("teen-taal", key):
                    break
                time.sleep(0.01)
            item, = c.get("/api/activity").json()["items"]
            assert item["waiting_for_gpu"] and item["kind_label"] == "Podcast Stories"
            assert item["open"] == {"screen": "teen-taal", "show": "teen-taal", "id": "abcdefghijk"}
            assert "transcribe" in item["label"]
        assert future.result(timeout=2) == "done"
        assert not GPU_LOCK.waiting("teen-taal", key)
