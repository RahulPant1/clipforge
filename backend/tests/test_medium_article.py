"""Medium article from a Release Watch item: facts are the makers' verbatim quotes, the take is the user's own, the
AI help and the AI picture are disclosed, copied research text and near-duplicate takes are flagged."""
from fastapi.testclient import TestClient

from app.pipeline import medium_article, release_watch
from tests.test_release_watch import fresh, host, make_item, save  # noqa: F401  (fixtures)

IDENT = "2026-12-07-example-model"
TAKE = ("I have been waiting for a model like this since the summer. My readers mostly run a single gaming card, "
        "and for them the interesting part is not the headline number but whether the whole thing loads at all. "
        "I tried the earlier version on a borrowed workstation and the speed surprised me, though the answers in "
        "Hindi were shaky. If this one holds up on longer coding sessions, I would switch my own small scripts to "
        "it. I would still wait for people outside the lab to test it before trusting the charts. For a creator "
        "who edits videos at night, a local model that answers quickly means no waiting on a paid service, no "
        "upload of private footage and no surprise bill at the end of the month. That alone makes it worth an "
        "evening of tinkering, even on a slower machine with patience and a big swap file.")


def test_facts_are_verbatim_quotes_with_links_and_no_research_sentences():
    save(make_item())
    article = medium_article.get(IDENT)
    md = article["markdown"]
    assert "> **3b active params, 1m token context**" not in md  # labels keep the maker's case for values
    assert "**3B active params**: “Number of Parameters: 35B with 3B activated” ([Model card]" in md
    assert md.count("Number of Parameters: 35B with 3B activated") == 1  # one quote shown once, leads merged
    assert "“Checkpoints: BF16, FP8, GGUF quantized versions”" in md
    for written_by_ai in ("Only 3B of 35B parameters work on each token.", "It naps more than me.",
                          "Text, images and video in.", "An open model for agents and coding"):
        assert written_by_ai not in md
    assert "Needs about 21 GB of GPU memory at 4-bit (estimate)." in md  # the rule-made GPU line
    assert md.index("A note on how this was made") < md.index("## My take")  # disclosure opens the story
    assert "- [Model card](https://huggingface.co/Qwen/Example-Model-2) (Qwen (Alibaba))" in md
    assert article["image"] is None and "AI-generated artwork" not in md  # nothing drawn yet → no picture
    assert article["tags"] == ["Qwen", "Open Weights", "Local AI", "AI Agents", "GPU Uncle"]
    assert not article["ready"] and len(article["missing"]) == 2


def test_the_take_makes_it_ready_and_counts_as_your_words(host):  # noqa: F811
    save(make_item())
    release_watch.render(IDENT, make_faces=False)
    article = medium_article.save(IDENT, {"title": "The 35B model I can't load, and why I still care",
                                          "take": TAKE, "doubts": "The charts are the lab's own.", "bogus": "x"})
    assert article["ready"] and not article["missing"] and article["warnings"] == []
    assert article["words"]["yours"] > 150 and article["words"]["share"] > 0.7
    assert article["image"] == "page_1.png" and "AI image program" in article["markdown"]
    assert "<h3>What I&#x27;m not sure about</h3>" in article["html"] and "<blockquote>" in article["html"]
    assert medium_article.load(IDENT)["take"] == TAKE and "bogus" not in medium_article.load(IDENT)
    assert release_watch.get(IDENT)["status"] == "rendered"  # the Instagram post is untouched


def test_copied_research_text_and_repeated_takes_are_flagged():
    save(make_item())
    pasted = "I agree. " + "An open model for agents and coding that you can download, says the page. " * 3
    article = medium_article.save(IDENT, {"title": "35 billion parameters. Only 3 billion working?", "take": pasted})
    assert any(w.startswith("The title copies") for w in article["warnings"])
    assert any(w.startswith("Your take copies") for w in article["warnings"])
    medium_article.save(IDENT, {"take": TAKE})
    second = make_item(id="2026-12-08-other-model", title="Other Model")
    save(second)
    again = medium_article.save("2026-12-08-other-model", {"title": "Mine", "take": TAKE + " Same again."})
    assert any(IDENT in w for w in again["warnings"])
    short = medium_article.save("2026-12-08-other-model", {"take": "Too short to judge."})
    assert any("your take: 4 of at least" in m for m in short["missing"])


def test_api_saves_copies_and_downloads():
    from app.main import create_app

    save(make_item())
    app = create_app(pipeline=lambda *a, **k: [], start_worker=False)
    with TestClient(app) as c:
        assert c.get(f"/api/release-watch/{IDENT}/medium").json()["ready"] is False
        made = c.put(f"/api/release-watch/{IDENT}/medium",
                     json={"title": "My title", "take": TAKE, "try_first": "A long refactor.", "url": "https://m.x"})
        assert made.status_code == 200 and made.json()["answers"]["try"] == "A long refactor."
        md = c.get(f"/api/release-watch/{IDENT}/medium.md")
        assert md.status_code == 200 and md.text.startswith("# My title") and "## What I'd try first" in md.text
        assert c.get("/api/release-watch/nope/medium").status_code == 404
        assert c.put("/api/release-watch/nope/medium", json={"take": "x"}).status_code == 404
