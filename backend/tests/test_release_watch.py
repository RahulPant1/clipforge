"""Release Watch: official sources only, numbers grounded in verbatim evidence, comic pages, caption, edits, API."""
import io
import json
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.social import release_watch, showcase

DOC = Path(__file__).resolve().parents[2] / "docs" / "release-watch-research.md"
SKILL = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "release-watch" / "SKILL.md"


def make_item(**changes) -> dict:
    item = {
        "id": "2026-12-07-example-model", "kind": "model", "title": "Example Model 2", "maker": "Qwen (Alibaba)",
        "released": "2026-12-05", "researched_at": "2026-12-07", "researched_by": "claude-code",
        "headline": "35 billion parameters. Only 3 billion working?",
        "reaction": "suspicious", "prop": "magnifier",
        "quote": "Only 3B awake at a time. Like me after lunch!",
        "stats": [
            {"icon": "size", "value": "3B", "label": "Active params", "source": 0,
             "evidence": "Number of Parameters: 35B with 3B activated"},
            {"icon": "context", "value": "1M", "label": "Token context", "source": 0,
             "evidence": "Context Length: 1,048,576 natively."},
            {"icon": "open", "value": "Open", "label": "Apache-2.0", "source": 1,
             "evidence": "is licensed under Apache-2.0"},
        ],
        "clever": {"diagram": "experts", "text": "Only 3B of 35B parameters work on each token.", "source": 0,
                   "evidence": "Number of Parameters: 35B with 3B activated"},
        "why": "An open model for agents and coding that you can download.",
        "hype_check": {"level": "mixed", "text": "The comparison is the maker's own chart."},
        "local": {"weights": "open", "params_b": 35, "bits": 4, "text": "All 35B must fit, not just 3B", "source": 0,
                  "evidence": "Number of Parameters: 35B with 3B activated"},
        "pages": [{"title": "What's new", "aside": "It naps more than me.", "points": [
            {"text": "35B parameters, 3B active per token.", "source": 0,
             "evidence": "Number of Parameters: 35B with 3B activated"},
            {"text": "Text, images and video in.", "source": 1, "evidence": "native text, image, and video inputs"},
            {"text": "Checkpoints in BF16, FP8 and GGUF.", "source": 1,
             "evidence": "Checkpoints: BF16, FP8, GGUF quantized versions"},
        ]}],
        "sources": [{"url": "https://huggingface.co/Qwen/Example-Model-2", "title": "Model card"},
                    {"url": "https://www.qwen.ai/blog/example-2", "title": "Blog"}],
        "caption": {"hook": "A 35B model that only wakes up 3B at a time.", "body": "Open weights.\nAgents and code.",
                    "hashtags": ["Qwen", "#OpenWeights", "#LocalAI", "#AIAgents", "#GPUUncle", "#Extra", "#More"]},
    }
    item.update(changes)
    return item


def errors(item, covered=None) -> dict[str, str]:
    return {p["field"]: p["message"] for p in release_watch.check(item, covered) if p["level"] == "error"}


def save(item) -> None:
    release_watch.inbox().mkdir(parents=True, exist_ok=True)
    (release_watch.inbox() / f"{item['id']}.json").write_text(json.dumps(item))


@pytest.fixture
def host(monkeypatch, tmp_path):
    """A drawn stand-in host (tests have no design sheets and never run LivePortrait); records the faces asked for."""
    figure = Image.new("RGBA", (400, 500), (0, 0, 0, 0))
    figure.paste((230, 120, 60, 255), (100, 100, 300, 500))
    asked = []

    def image(ident, mood, make=True, pose=None):
        asked.append((mood, make))
        return figure.copy(), mood

    monkeypatch.setattr(showcase, "host_member", lambda ident: SimpleNamespace(id=ident, name="GPU Uncle", design=True))
    monkeypatch.setattr(showcase, "host_image", image)
    monkeypatch.setattr(release_watch.poses, "path", lambda ident, name: tmp_path / f"{ident}-{name}.png")
    return asked


def test_detail_poses_use_saved_art_that_matches_each_page():
    pages = [{"title": "How it scores"}, {"title": "How you can use it"}, {"title": "The trade-off"}]
    assert release_watch._detail_poses(pages, {"pointing", "holding_card", "thinking"}, "thumbs_up") == [
        "pointing", "holding_card", "thinking",
    ]
    assert release_watch._detail_poses(pages, set(), "thumbs_up") == [None, None, None]


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    """Each test gets its own release_watch folder."""
    monkeypatch.setattr(release_watch, "folder", lambda: tmp_path / "release_watch")


def test_only_approved_official_pages_count_as_sources():
    assert release_watch.publisher_of("https://huggingface.co/Qwen/Qwen4") == "Qwen (Alibaba)"
    assert release_watch.publisher_of("https://www.anthropic.com/news/x") == "Anthropic"
    assert release_watch.publisher_of("https://huggingface.co/blog/qwen4") == "Hugging Face"
    assert release_watch.publisher_of("https://huggingface.co/someone/Qwen4-fake") is None  # a re-upload, not the maker
    assert release_watch.publisher_of("https://techcrunch.com/2026/12/qwen") is None
    assert release_watch.publisher_of("huggingface.co/Qwen/Qwen4") is None  # not a link
    assert release_watch.publisher_of("https://openai.com.evil.example/") is None
    assert not errors(make_item())


def test_rounded_numbers_count_only_when_the_quote_backs_them():
    assert not release_watch.unsupported("1M context", "Context Length: 1,048,576 natively.")
    assert not release_watch.unsupported("35 billion, 3 billion", "35B with 3B activated")
    assert not release_watch.unsupported("128K", "131,072 tokens")
    assert release_watch.unsupported("~3B active", "3.8B active") == {"3"}  # 3.8 is not 3
    assert release_watch.unsupported("2x faster, 4-bit", "BF16 4-bit") == {"2"}  # a bare 2x is no unit


def test_numbers_must_come_from_the_evidence_and_lengths_are_refused():
    item = make_item()
    item["sources"][1]["url"] = "https://www.reddit.com/r/LocalLLaMA/qwen"
    item["stats"][0]["value"] = "4B"  # not what the quote says
    item["stats"][1]["evidence"] = "short"
    item["quote"] = "It beats 9 rivals!"  # a number no page gave
    item["why"] = "x" * 161
    item["pages"][0]["aside"] = "Faster than my 2015 laptop"
    item["caption"]["body"] = "Costs $5 a month"
    item["headline"] = "100 experts inside!"
    item["clever"]["text"] = "Uses 8 experts per token."
    found = errors(item)
    assert "not an approved official source" in found["sources[1]"]
    assert found["stats[0]"] == "number(s) 4 not in the evidence quote"
    assert "word for word" in found["stats[1]"]
    assert "9" in found["quote"] and "161 characters" in found["why"]
    assert "2015" in found["pages[0].aside"] and "5" in found["caption.body"]
    assert "100" in found["headline"] and "8" in found["clever"]


def test_shape_rules_reaction_dates_and_duplicates():
    found = errors(make_item(kind="rumour", reaction="angry", prop="sword", stats=[], released="soon", id="Bad Id",
                             headline="", clever={"diagram": "sankey", "text": "x", "source": 0,
                                                  "evidence": "Number of Parameters: 35B"}))
    assert {"kind", "reaction", "prop", "stats", "released", "id", "headline", "clever.diagram"} <= set(found)
    no_clever = release_watch.check(make_item(clever=None))
    assert not [p for p in no_clever if p["level"] == "error"]
    assert any(p["field"] == "clever" and p["level"] == "warning" for p in no_clever)
    old = release_watch.check(make_item(released="2026-11-01"))
    assert any(p["level"] == "warning" and p["field"] == "released" for p in old)
    assert "already covered" in errors(make_item(), {"2026-12-01-other": "example model 2"})["title"]
    assert not errors(make_item(), {"2026-12-07-example-model": "Example Model 2"})  # itself


def test_inbox_lists_problems_and_a_misnamed_file():
    save(make_item())
    (release_watch.inbox() / "wrong-name.json").write_text(json.dumps(make_item(id="2026-12-07-other", title="Other")))
    listed = {e["id"]: e for e in release_watch.items()}
    assert listed["2026-12-07-example-model"]["ok"] and listed["2026-12-07-example-model"]["status"] == "queued"
    assert not listed["2026-12-07-other"]["ok"]
    assert "2026-12-07-example-model · Example Model 2 · queued" in release_watch.covered()


def test_render_draws_the_one_pager_and_detail_pages_with_the_reaction_face(host):
    save(make_item())
    entry = release_watch.render("2026-12-07-example-model")
    assert entry["status"] == "rendered" and entry["episode"] == 1 and entry["version"] == 1
    assert entry["files"] == ["page_1.png", "page_2.png"]
    folder = release_watch.post_dir("2026-12-07-example-model")
    for name in entry["files"]:
        assert Image.open(folder / name).size == (1080, 1350)
    assert host == [("suspicious", True)]  # the item's reaction → the host-only face
    save(make_item(id="2026-12-08-second", title="Second", reaction=None, kind="agents", pages=[],
                   local={"weights": "api", "text": "Only in their app", "source": 1, "evidence": "In the app today"}))
    second = release_watch.render("2026-12-08-second")
    assert second["episode"] == 2 and second["files"] == ["page_1.png"]
    assert host[-1] == ("laugh", True)  # agents news defaults to "excited"
    again = release_watch.render("2026-12-07-example-model")
    assert again["episode"] == 1 and again["version"] == 2  # a redraw keeps its episode


@pytest.mark.parametrize("diagram", release_watch.DIAGRAMS)
def test_every_clever_bit_diagram_draws(tmp_path, diagram):
    figure = Image.new("RGBA", (300, 400), (0, 0, 0, 0))
    figure.paste((230, 120, 60, 255), (60, 40, 240, 400))
    item = make_item(clever={**make_item()["clever"], "diagram": diagram}, prop="sleep", pages=[])
    names = release_watch.render_pages(item, figure, 3, release_watch.date(2026, 12, 7), tmp_path,
                                       release_watch.DEFAULT_SERIES)
    page = Image.open(tmp_path / names[0])
    assert page.size == (1080, 1350)
    assert page.getpixel((540, 1349)) == release_watch.CREAM  # nothing runs off the bottom


def test_caption_adds_verdict_and_sources_and_keeps_five_tags():
    words = release_watch.caption(make_item(), {"tagline": "Follow for daily AI bytes", "gpu_test": "GPU check"})
    assert words.startswith("A 35B model")
    assert "GPU check: Needs about 21 GB of GPU memory at 4-bit (estimate). Fits 24 GB and 48 GB cards." in words
    assert "Qwen (Alibaba): https://huggingface.co/Qwen/Example-Model-2" in words
    assert words.split(".\n.\n.\n")[1].count("#") == 5


def test_edits_are_checked_written_back_and_a_url_marks_it_posted(host):
    save(make_item())
    with pytest.raises(ValueError):
        release_watch.edit("2026-12-07-example-model", {"status": "published"})  # nothing drawn yet
    release_watch.render("2026-12-07-example-model")
    with pytest.raises(ValueError, match="quote"):
        release_watch.edit("2026-12-07-example-model", {"quote": "Now with 12 experts"})
    edited = release_watch.edit("2026-12-07-example-model", {"quote": "Small brain, big dreams.", "reaction": "happy"})
    saved = json.loads((release_watch.inbox() / "2026-12-07-example-model.json").read_text())
    assert saved["quote"] == "Small brain, big dreams." and saved["reaction"] == "happy"
    assert edited["version"] == 2 and host[-1] == ("happy", False)  # redrawn without running LivePortrait
    posted = release_watch.edit("2026-12-07-example-model", {"url": "https://instagram.com/p/abc"})
    assert posted["status"] == "published" and posted["published_at"]
    with pytest.raises(ValueError, match="Already posted"):
        release_watch.render("2026-12-07-example-model")


def test_api_lists_draws_under_the_gpu_lock_and_serves_the_pages(host):
    from app.jobs import GPU_LOCK
    from app.main import create_app

    save(make_item())
    app = create_app(pipeline=lambda *a, **k: [], start_worker=False)
    with TestClient(app) as c:
        listing = c.get("/api/release-watch").json()
        assert listing["items"][0]["id"] == "2026-12-07-example-model" and "suspicious" in listing["reactions"]
        assert listing["series"]["signature"] == "Less hype. More bytes."
        with GPU_LOCK:
            assert c.post("/api/release-watch/2026-12-07-example-model/render").status_code == 409
        made = c.post("/api/release-watch/2026-12-07-example-model/render").json()
        assert made["files"] == ["page_1.png", "page_2.png"]
        assert c.get("/api/release-watch/2026-12-07-example-model/files/page_1.png").status_code == 200
        assert c.get("/api/release-watch/2026-12-07-example-model/files/..%2Fstate.json").status_code == 404
        assert c.get("/api/release-watch/nope/files/page_1.png").status_code == 404
        pack = zipfile.ZipFile(io.BytesIO(c.get("/api/release-watch/2026-12-07-example-model/zip").content))
        assert sorted(pack.namelist()) == ["caption.txt", "page_1.png", "page_2.png"]
        assert c.patch("/api/release-watch/2026-12-07-example-model", json={"why": "y" * 200}).status_code == 400
        face = c.patch("/api/release-watch/2026-12-07-example-model", json={"reaction": "shocked"}).json()
        assert face["version"] == 3 and host[-1] == ("surprised", True)  # a new face is drawn with LivePortrait
        assert c.put("/api/release-watch/series", json={"signature": "Bytes, not hype."}).json()["signature"] \
            == "Bytes, not hype."


def test_cli_check_exit_codes(tmp_path, capsys):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(make_item()))
    bad.write_text(json.dumps(make_item(quote="Beats 7 models")))
    assert release_watch.main(["--check", str(good)]) == 0
    assert "ok: 2026-12-07-example-model" in capsys.readouterr().out
    assert release_watch.main(["--check", str(bad)]) == 1
    assert "quote" in capsys.readouterr().out


def test_the_research_procedure_matches_the_checker():
    doc = DOC.read_text(encoding="utf-8")
    for command in ("release_watch --status", "release_watch --covered", "release_watch --backlog",
                    "release_watch --sources", "release_watch --shortlist", "release_watch --check",
                    "release_watch --review", "AskUserQuestion"):
        assert command in doc
    for name in release_watch.ICONS:
        assert name in doc  # the icon list the researcher picks from
    for name in (*release_watch.REACTIONS, *release_watch.DIAGRAMS, *release_watch.PROPS):
        assert f"`{name}`" in doc
    assert "docs/release-watch-research.md" in SKILL.read_text(encoding="utf-8")


def post(item, url="https://instagram.com/p/x") -> None:
    """Save, draw and mark an item posted."""
    save(item)
    release_watch.render(item["id"], make_faces=False)
    release_watch.edit(item["id"], {"url": url})


def backdate(days: int) -> None:
    records = json.loads((release_watch.folder() / "history.json").read_text())
    for record in records:
        record["published_at"] = round(time.time()) - days * 86400
    (release_watch.folder() / "history.json").write_text(json.dumps(records))


def test_posted_items_go_into_the_history_and_are_never_repeated(host):
    post(make_item())
    record = release_watch.history()[0]
    assert record["title"] == "Example Model 2" and record["url"] == "https://instagram.com/p/x"
    assert record["url_source"] == "https://huggingface.co/Qwen/Example-Model-2" and record["episode"] == 1
    (release_watch.inbox() / "2026-12-07-example-model.json").unlink()  # the history outlives the inbox file
    again = make_item(id="2026-12-08-example-again", title="Example-Model 2")  # same name, other spelling
    assert errors_with_history(again)["title"].startswith("already posted: Example Model 2")
    same_page = make_item(id="2026-12-08-other", title="Something else")  # same main official page
    same_page["sources"][0]["url"] = "https://huggingface.co/Qwen/Example-Model-2/?tab=card"
    assert "sources[0]" in errors_with_history(same_page)
    other = make_item(id="2026-12-08-new", title="Brand new")
    other["sources"][0]["url"] = "https://huggingface.co/Qwen/Brand-New"
    problems = release_watch.check(other, None, release_watch.history())
    assert not [p for p in problems if p["level"] == "error"]
    assert any(p["field"] == "maker" for p in problems)  # same maker posted today: a warning only
    assert "Example Model 2" in "\n".join(release_watch.covered())


def errors_with_history(item) -> dict[str, str]:
    return {p["field"]: p["message"] for p in release_watch.check(item, None, release_watch.history())
            if p["level"] == "error"}


def test_not_posted_after_all_leaves_the_history_and_old_posts_are_backfilled(host):
    post(make_item())
    release_watch.edit("2026-12-07-example-model", {"status": "rendered", "url": ""})
    assert release_watch.history() == []
    release_watch._store("2026-12-07-example-model", status="published", published_at=round(time.time()))
    assert [r["id"] for r in release_watch.history()] == ["2026-12-07-example-model"]  # posted before history.json


def candidate(**changes) -> dict:
    c = {"title": "Tiny Voice 1", "maker": "Mistral AI", "kind": "model", "url": "https://mistral.ai/news/tiny-voice",
         "released": (date.today() - timedelta(days=2)).isoformat(), "pitch": "A 1B voice model that runs on a laptop.",
         "lane": "voice_music", "score": 10}
    c.update(changes)
    return c


def test_shortlist_goes_into_the_backlog_until_picked_posted_dropped_or_stale(host):
    added, refused = release_watch.add_shortlist([
        candidate(), candidate(title="Agent Kit", kind="agents", lane="agents", score=12,
                               url="https://openai.com/index/agent-kit"),
        candidate(title="No lane", lane="gossip", score=99),
        candidate(title="Rumour", url="https://news.example.com/rumour"),
        candidate(title="Old news", released=(date.today() - timedelta(days=30)).isoformat()),
    ], "claude-code")
    assert [c["cid"] for c in added] == ["tiny-voice-1", "agent-kit"]
    assert any("lane" in r and "score" in r for r in refused)
    assert [c["title"] for c in release_watch.candidates()] == ["Agent Kit", "Tiny Voice 1"]  # priority first
    assert any("Rumour" in r and "approved" in r for r in refused) and any("no longer news" in r for r in refused)
    assert {c["title"] for c in release_watch.candidates()} == {"Tiny Voice 1", "Agent Kit"}
    release_watch.set_candidate("agent-kit", "dropped")
    assert [c["title"] for c in release_watch.candidates()] == ["Tiny Voice 1"]
    assert "dropped it before" in release_watch.add_shortlist([candidate(title="Agent Kit")])[1][0]
    save(make_item(title="Tiny Voice 1"))  # you picked it: the agent wrote the item
    assert release_watch.candidates() == []
    assert {c["status"] for c in release_watch.candidates(include_closed=True)} == {"taken", "dropped"}
    with pytest.raises(KeyError):
        release_watch.set_candidate("nope", "dropped")
    assert release_watch.add_shortlist([candidate()] * 7)[1][0].startswith("at most")


def test_cadence_says_when_to_research_again(host):
    assert release_watch.cadence()["next"] == "research"
    save(make_item())
    status = release_watch.cadence()
    assert status["next"] == "post_waiting" and status["waiting"][0]["id"] == "2026-12-07-example-model"
    release_watch.edit("2026-12-07-example-model", {"status": "skipped"})
    assert release_watch.cadence()["next"] == "research"
    release_watch.edit("2026-12-07-example-model", {"status": "queued"})
    post(make_item())
    assert release_watch.cadence()["next"] == "done_today"
    backdate(5)
    status = release_watch.cadence()
    assert status["next"] == "research" and status["days_since"] == 5 and "Overdue" in status["message"]


def test_review_puts_each_fact_beside_its_quote_and_page():
    rows = release_watch.review(make_item())
    first = rows[0]
    assert first["shown"] == "3B Active params" and first["evidence"].startswith("Number of Parameters")
    assert first["url"] == "https://huggingface.co/Qwen/Example-Model-2"
    assert any(r["field"] == "His line" and not r["evidence"] for r in rows)
    text = release_watch.review_text(make_item())
    assert "| **Number 2**: 1M Token context |" in text and "Open weights. / Agents and code." in text


def test_cli_status_backlog_shortlist_and_review(tmp_path, capsys, host):
    shortlist = tmp_path / "shortlist.json"
    shortlist.write_text(json.dumps([candidate()]))
    assert release_watch.main(["--shortlist", str(shortlist), "--by", "codex"]) == 0
    assert release_watch.main(["--status", "--backlog"]) == 0
    out = capsys.readouterr().out
    assert "added: tiny-voice-1" in out and "next: research" in out and "tiny-voice-1 · Tiny Voice 1" in out
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([candidate(url="https://example.com/x")]))
    assert release_watch.main(["--shortlist", str(bad)]) == 1
    item = tmp_path / "item.json"
    item.write_text(json.dumps(make_item()))
    assert release_watch.main(["--review", str(item)]) == 0
    assert "Official quote" in capsys.readouterr().out


def test_api_backlog_history_and_cadence(host):
    from app.main import create_app

    release_watch.add_shortlist([candidate()])
    post(make_item())
    app = create_app(pipeline=lambda *a, **k: [], start_worker=False)
    with TestClient(app) as c:
        listing = c.get("/api/release-watch").json()
        assert listing["cadence"]["next"] == "done_today" and listing["history"][0]["id"] == "2026-12-07-example-model"
        assert listing["candidates"][0]["cid"] == "tiny-voice-1" and listing["items"][0]["review"]
        assert c.patch("/api/release-watch/candidates/tiny-voice-1", json={"status": "dropped"}).status_code == 200
        assert c.patch("/api/release-watch/candidates/tiny-voice-1", json={"status": "gone"}).status_code == 400
        assert c.patch("/api/release-watch/candidates/nope", json={"status": "open"}).status_code == 404
        assert c.get("/api/release-watch").json()["candidates"] == []


def test_gpu_check_gives_the_minimum_memory_and_the_cards_it_fits():
    local = make_item()["local"]
    assert release_watch.need_gb(local) == 21 and release_watch.fits(local) == [24, 48]  # 35B × 4/8 × 1.2
    small = {"weights": "open", "params_b": 3, "bits": 4}
    assert release_watch.need_gb(small) == 2 and release_watch.fits(small) == [8, 12, 16, 24, 48]
    assert "Fits 8 GB cards and up" in release_watch.gpu_summary(small)
    huge = {"weights": "open", "params_b": 400, "bits": 8}
    assert release_watch.fits(huge) == [] and "server job" in release_watch.gpu_summary(huge)
    stated = {"weights": "open", "vram_gb": 16, "params_b": 99, "bits": 16}
    assert release_watch.need_gb(stated) == 16 and "maker's figure" in release_watch.gpu_summary(stated)
    assert release_watch.need_gb({"weights": "api"}) is None
    assert release_watch.gpu_summary({"weights": "api"}).startswith("API only")


def test_gpu_check_numbers_are_grounded():
    assert not errors(make_item())
    wrong = make_item()
    wrong["local"]["params_b"] = 30  # the quote says 35B
    assert "30" in errors(wrong)["local"]
    no_quant = make_item()
    no_quant["pages"][0]["points"].pop()  # nothing quotes a GGUF / 4-bit version any more
    assert "4-bit" in errors(no_quant)["local.bits"]
    stated = make_item()
    stated["local"] = {"weights": "open", "vram_gb": 24, "text": "Needs a 24 GB card", "source": 0,
                       "evidence": "Number of Parameters: 35B with 3B activated"}
    assert "24" in errors(stated)["local"]  # a stated figure must be in the quote
    api = make_item()
    api["local"] = {"weights": "api", "text": "Only in their app", "source": 1, "evidence": "In the app today"}
    assert not errors(api)
    old = make_item()
    old["local"] = {"verdict": "no", "label": "Too big!", "text": "x", "source": 0, "evidence": "Number of Parameters"}
    assert "local.weights" in errors(old)
    # his lines may name the computed need and card sizes
    assert not errors(make_item(quote="Needs 21 GB. My 8 GB laptop cries."))


def test_exchange_needs_sidekicks_and_draws_a_last_page(tmp_path, monkeypatch):
    from datetime import date

    from PIL import Image

    from app.social import release_watch as rw

    item = make_item()
    item["exchange"] = [{"who": "zara", "line": "Everyone says it changes everything!"},
                        {"who": "host", "line": "Show me the benchmark first."}]
    assert any(p["field"].startswith("exchange[0].who") for p in rw.check(item))
    monkeypatch.setattr(rw, "series", lambda: {**rw.DEFAULT_SERIES, "sidekicks": ["zara"]})
    assert not [p for p in rw.check(item) if p["field"].startswith("exchange") and p["level"] == "error"]
    item["exchange"][0]["line"] = "Everyone says it is 99 times faster!"
    assert any(p["field"] == "exchange[0].line" for p in rw.check(item))
    item["exchange"] = [{"who": "host", "line": "Hmm."}, {"who": "host", "line": "Hmm again."}]
    assert any(p["field"] == "exchange" for p in rw.check(item))
    item["exchange"] = [{"who": "zara", "line": "Is it good?"}, {"who": "host", "line": "We will see."}]
    face = Image.new("RGBA", (200, 300), (200, 100, 50, 255))
    names = rw.render_pages(item, face, 3, date(2026, 12, 10), tmp_path, rw.series(), [face, face])
    assert names[-1] == f"page_{1 + len(item.get('pages') or []) + 1}.png"


def test_a_backlog_entry_is_found_by_id_model_name_or_maker(host, capsys):
    release_watch.add_shortlist([candidate(), candidate(title="Molmo 3", maker="Ai2", url="https://allenai.org/blog/m3",
                                                        lane="embedding_vision"),
                                 candidate(title="MolmoWeb 2", maker="Ai2", url="https://allenai.org/blog/mw2",
                                           lane="agents")])
    assert [c["cid"] for c in release_watch.find_candidates("molmo-3")] == ["molmo-3"]
    assert [c["title"] for c in release_watch.find_candidates("Molmo 3")] == ["Molmo 3"]
    assert {c["title"] for c in release_watch.find_candidates("ai2")} == {"Molmo 3", "MolmoWeb 2"}
    assert {c["title"] for c in release_watch.find_candidates("molmo")} == {"Molmo 3", "MolmoWeb 2"}
    assert [c["title"] for c in release_watch.find_candidates("tiny voice mistral")] == ["Tiny Voice 1"]
    assert release_watch.find_candidates("gpt-9 turbo") == [] and release_watch.find_candidates("") == []
    assert release_watch.main(["--find", "Molmo 3"]) == 0
    assert "match: 1" in capsys.readouterr().out


def test_poster_preview_and_selection_keep_review_and_caption(host):
    from app.social import poster_design

    item = make_item()
    save(item)
    ident = item["id"]
    initial = release_watch.get(ident)
    selection = {"layout": "diagram", "palette": "night"}
    pages = poster_design.preview(release_watch, ident, selection)
    assert len(pages) == 2
    assert release_watch.get(ident) == initial
    assert not release_watch.post_dir(ident).exists()

    poster_design.save(release_watch, initial, selection)
    entry = release_watch.render(ident, make_faces=False)
    assert entry["design"] == entry["rendered_design"] == selection
    assert entry["review"] == initial["review"]
    assert entry["caption"] == release_watch.caption(item)
    assert len(entry["files"]) == 2
    with pytest.raises(ValueError, match="different source material"):
        poster_design.resolve(release_watch, item, {"layout": "comparison"})


def test_poster_block_is_checked_and_unlocks_layouts():
    from app.social import poster_design

    quote = "Number of Parameters: 35B with 3B activated"
    item = make_item()
    item["poster"] = {"layout": "comparison", "hero": 0, "takeaway": "Only 3B of 35B work at once",
                      "compare": {"label": "Parameters",
                                  "before": {"label": "Total", "value": "35B", "source": 0, "evidence": quote},
                                  "after": {"label": "Working", "value": "3B", "source": 0, "evidence": quote}},
                      "timeline": [{"year": "2025", "text": "First version", "source": 0,
                                    "evidence": "released in 2025"},
                                   {"year": "2026", "text": "Second version", "source": 0, "evidence": "out in 2026"}]}
    assert not [p for p in release_watch.check(item) if p["field"].startswith("poster")]
    _, choices = release_watch.design_content(item)
    assert next(iter(choices)) == "comparison" and "timeline" in choices
    assert poster_design.options(choices, ["comparison"] * 3)[0]["id"] == "comparison"  # the writer's pick stays first

    item["poster"]["compare"]["after"]["value"] = "4B"
    item["poster"]["takeaway"] = "Runs 99x faster"
    item["poster"]["timeline"].reverse()
    item["poster"]["layout"] = "poster"
    fields = {p["field"] for p in release_watch.check(item) if p["level"] == "error"}
    assert {"poster.compare.after", "poster.takeaway", "poster.timeline", "poster.layout"} <= fields


def test_every_layout_draws_and_fits(host):
    from app.social import poster_design

    quote = "Number of Parameters: 35B with 3B activated"
    item = make_item()
    item["poster"] = {"compare": {"before": {"label": "Total", "value": "35B", "source": 0, "evidence": quote},
                                  "after": {"label": "Working", "value": "3B", "source": 0, "evidence": quote}},
                      "timeline": [{"year": "2025", "text": "First version", "source": 0, "evidence": "in 2025"},
                                   {"year": "2026", "text": "Second version", "source": 0, "evidence": "in 2026"}]}
    _, choices = release_watch.design_content(item)
    assert {"number", "comparison", "timeline", "diagram", "impact", "bulletin", "comic"} <= set(choices)
    figure = release_watch.showcase.host_image("gpu-uncle", "happy", make=False)[0]
    for layout in choices:
        for palette in poster_design.PALETTES:
            page = poster_design.render_cover(release_watch, release_watch.design_content, item,
                                              {"layout": layout, "palette": palette}, figure)
            assert page.size == (release_watch.W, release_watch.H)
    assert poster_design.hero_stat({**item, "poster": {"hero": 2}}) is item["stats"][2]


def test_comic_splash_moves_the_character_between_slides(host):
    from app.social import poster_design

    item = make_item()
    save(item)
    initial = release_watch.get(item["id"])
    choice = {"layout": "comic_splash", "palette": "original"}
    poster_design.save(release_watch, initial, choice)
    drawn = release_watch.render(item["id"], make_faces=False)
    assert drawn["design"] == drawn["rendered_design"] == choice
    assert drawn["review"] == initial["review"]
    assert drawn["files"] == ["page_1.png", "page_2.png"]
    folder = release_watch.post_dir(item["id"])
    with Image.open(folder / "page_1.png") as cover, Image.open(folder / "page_2.png") as facts:
        assert cover.getpixel((240, 420)) == (230, 120, 60)
        assert facts.getpixel((830, 270)) == (230, 120, 60)


def test_two_slides_keep_extra_sections_in_export_caption(host):
    from app.social import poster_design

    item = make_item()
    item["pages"].append({**item["pages"][0], "title": "Extra details", "aside": "More to explore."})
    save(item)
    poster_design.save(release_watch, release_watch.get(item["id"]), {"layout": "lab_bench", "palette": "original"})
    drawn = release_watch.render(item["id"], make_faces=False)
    assert drawn["files"] == ["page_1.png", "page_2.png"]
    assert "Extra details" in drawn["caption"] and "More to explore." in drawn["caption"]
    assert "Extra details" not in release_watch.caption(item)


def test_release_watch_is_written_in_english():
    from app.social import release_watch as rw

    item = {"headline": "DeepSeek ab mouse bhi chalayega?", "quote": "My GPU can finally breathe!",
            "pages": [{"aside": "Kursi abhi bhi meri hai."}], "sources": [{"evidence": "ab hai kya"}],
            "maker": "Ka Se Labs"}
    fields = {field for field, text in rw._written(item)
              if len(set(rw.re.findall(r"[a-z]+", text.casefold())) & rw.HINGLISH) >= 2}
    assert fields == {"headline", "pages[0].aside"}
