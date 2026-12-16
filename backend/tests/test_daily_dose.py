"""Daily Dose: the checker (sources, numbers in the quotes, formats, off-limits topics, the cast), drawing every
format, the caption's AI label and the API."""
import json
from datetime import UTC
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.social import daily_dose as dd
from app.social import showcase

PIB = "https://www.pib.gov.in/PressReleasePage.aspx?PRID=1"
BCCI = "https://www.bcci.tv/news/2026/x"


def panel(**changes) -> dict:
    base = {"lane": "science", "title": "Chandrayaan lands softly", "fact": "The lander touched down at 6:04 pm.",
            "source": 0, "evidence": "The lander touched down at 6:04 pm IST on the lunar surface.",
            "lines": [{"who": "bunty", "line": "Chai garam, moon landing aur garam!", "reaction": "excited"}]}
    return {**base, **changes}


def make_item(fmt="scene", panels=None, **changes) -> dict:
    item = {"id": "2026-12-10-dose", "format": fmt, "heading": "Chand, chai aur cricket", "intro": "Aaj ka scene!",
            "researched_at": "2026-12-10", "researched_by": "claude-code",
            "panels": panels or [panel(), panel(lane="sports", title="India win by 6 wickets", source=1,
                                                fact="India won by 6 wickets in the final over.",
                                                evidence="India won by 6 wickets with two balls to spare.")],
            "sources": [{"url": PIB, "title": "PIB release"}, {"url": BCCI, "title": "BCCI match report"}],
            "caption": {"hook": "Aaj ki dose: chand aur cricket", "body": "Two stories from today.",
                        "hashtags": ["#India", "#DailyDose"]}}
    return {**item, **changes}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(dd, "folder", lambda: tmp_path / "daily_dose")
    figure = Image.new("RGBA", (300, 420), (0, 0, 0, 0))
    figure.paste((230, 120, 60, 255), (60, 60, 240, 420))
    asked = []

    def image(ident, mood, make=True, pose=None):
        asked.append((ident, mood, pose))
        return figure.copy(), mood

    monkeypatch.setattr(showcase, "host_member", lambda ident: SimpleNamespace(id=ident, name=ident, design=True))
    monkeypatch.setattr(showcase, "host_image", image)
    dd.save_series({"cast": ["bunty", "nani"], "anchor": "bunty"})
    return asked


def errors(item) -> dict:
    return {p["field"]: p["message"] for p in dd.check(item) if p["level"] == "error"}


def test_a_good_item_passes_and_sources_must_be_approved():
    assert errors(make_item()) == {}
    item = make_item()
    item["sources"][1]["url"] = "https://instagram.com/somepage/p/1"
    assert "sources[1]" in errors(item)
    assert dd.publisher("https://indianexpress.com/article/x")["kind"] == "news"


def test_numbers_must_be_in_the_panel_quote_and_lines_in_some_quote():
    item = make_item(panels=[panel(fact="The lander touched down at 7:15 pm."), panel(title="Another one")])
    assert "panels[0]" in errors(item)
    item = make_item()
    item["panels"][0]["lines"][0]["line"] = "Only 99 rupees ka moon trip!"
    assert "panels[0].lines[0].line" in errors(item)


def test_formats_need_their_own_fields():
    sj = make_item("sach_jhooth", [panel(claim="The lander touched down at night.", answer="yes")])
    assert "panels[0].answer" in errors(sj)
    sj["panels"][0]["answer"] = False
    assert errors(sj) == {}
    num = make_item("numbers", [panel(number="6:04", number_label="Touchdown time")])
    assert errors(num) == {}
    assert "panels[0].number" in errors(make_item("numbers", [panel()]))
    day = make_item("aaj_ke_din", [panel(lane="history", year=1983, evidence="India won the World Cup in 1983.",
                                         fact="India won the World Cup.")])
    assert errors(day) == {}
    day["panels"][0]["year"] = 1984
    assert "panels[0].year" in errors(day)
    explain = make_item("samjhao", [panel(lane="money", steps=["Open the app", "Pay at 6:04"])])
    assert errors(explain) == {}
    assert "panels" in errors(make_item("samjhao", [panel(steps=["a", "b"]), panel(steps=["a", "b"])]))


def test_off_limits_topics_unknown_cast_and_lengths_are_refused():
    item = make_item(heading="Communal conflict")
    assert "topic" in errors(item)
    item = make_item()
    item["panels"][0]["lines"][0]["who"] = "stranger"
    assert "panels[0].lines[0].who" in errors(item)
    assert "heading" in errors(make_item(heading="x" * 60))
    careful = make_item(intro="The Prime Minister cut the ribbon")
    assert any(p["field"] == "topic" and p["level"] == "warning" for p in dd.check(careful))


def test_politics_is_allowed_and_flagged_for_review():
    item = make_item(heading="Election results aur chai")
    item["panels"][0]["lane"] = "politics"
    assert errors(item) == {}
    assert any(p["level"] == "warning" and "Politics & policy" in p["message"] for p in dd.check(item))


def test_every_format_draws_and_the_caption_says_ai_generated(fresh):
    for fmt, panels in (("scene", None), ("sach_jhooth", [panel(claim="It landed at night.", answer=False)]),
                        ("numbers", [panel(number="6:04", number_label="Touchdown time")]),
                        ("samjhao", [panel(lane="money", steps=["Open the app", "Pay"])]),
                        ("trending", [panel(lane="trending")]), ("jugaad", [panel(lane="offbeat")]),
                        ("aaj_ke_din", [panel(lane="history", year=1983, evidence="Won in 1983.",
                                              fact="India won the World Cup.")])):
        item = make_item(fmt, panels, id=f"2026-12-10-{fmt}")
        assert errors(item) == {}, fmt
        dd.inbox().mkdir(parents=True, exist_ok=True)
        (dd.inbox() / f"{item['id']}.json").write_text(json.dumps(item))
        dd.set_status(item["id"], "approved")
        made = dd.render(item["id"])
        expected = 1 + (2 if fmt == "sach_jhooth" else 1) * len(item["panels"])
        assert made["files"] == [f"page_{k}.png" for k in range(1, expected + 1)], fmt
        assert dd.AI_LABEL in made["caption"] and "PIB: " + PIB in made["caption"]
    assert ("bunty", "happy", "pointing") in fresh  # the anchor on the cover


def test_posting_records_history_refuses_a_repeat_and_the_api_works():
    item = make_item()
    dd.inbox().mkdir(parents=True, exist_ok=True)
    (dd.inbox() / f"{item['id']}.json").write_text(json.dumps(item))
    from app.main import create_app

    with TestClient(create_app(pipeline=lambda *a, **k: [], start_worker=False)) as c:
        listing = c.get("/api/daily-dose").json()
        assert listing["items"][0]["ok"] and listing["cadence"]["next"] == "post_waiting"
        assert c.patch(f"/api/daily-dose/{item['id']}", json={"status": "published"}).status_code == 400
        assert c.post(f"/api/daily-dose/{item['id']}/render").status_code == 400  # not confirmed yet
        assert c.patch(f"/api/daily-dose/{item['id']}", json={"status": "approved"}).json()["status"] == "approved"
        assert c.post(f"/api/daily-dose/{item['id']}/render").json()["files"][0] == "page_1.png"
        assert c.get(f"/api/daily-dose/{item['id']}/files/page_1.png").status_code == 200
        posted = c.patch(f"/api/daily-dose/{item['id']}", json={"url": "https://instagram.com/p/x"}).json()
        assert posted["status"] == "published" and c.get("/api/daily-dose").json()["cadence"]["next"] == "done_today"
        assert c.get(f"/api/daily-dose/{item['id']}/review").json()["rows"][0]["evidence"]
        assert c.put("/api/daily-dose/series", json={"anchor": "someone"}).status_code == 400
    repeat = make_item(id="2026-12-11-dose")
    assert "panels[0].title" in {p["field"] for p in dd.check(repeat, "2026-12-11-dose") if p["level"] == "error"}


def test_editorial_review_uses_draft_and_requires_all_findings():
    from unittest.mock import Mock

    item = make_item()
    model = Mock()
    model.chat_json.return_value = {
        "verdict": "revise",
        "fun_fact": "The landing has a precise time.",
        "instagram_hook": "The cover gives away the reveal.",
        "payoff": "The last line could play off the time.",
        "cast": "Two speakers can carry the joke.",
        "revision": "Put the touchdown time on the last slide.",
    }
    assert dd.editorial_review(item, model) == {**model.chat_json.return_value, "by": "gemma"}
    prompt, schema = model.chat_json.call_args.args
    assert item["panels"][0]["evidence"] in prompt
    assert dd.prompt_text("appeal.md").strip()[:60] in prompt  # one rubric, in docs/daily-dose/prompts
    assert set(schema["required"]) == set(model.chat_json.return_value)
    model.chat_json.return_value["payoff"] = " "
    with pytest.raises(RuntimeError, match="incomplete result"):
        dd.editorial_review(item, model)


def test_the_research_procedure_matches_the_checker():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    doc = (root / "docs" / "daily-dose-research.md").read_text(encoding="utf-8")
    for name in (*dd.FORMATS, *dd.LANES, "--status", "--covered", "--sources", "--check", "--review",
                 "daily_sources.json", "AskUserQuestion"):
        assert f"{name}" in doc, name
    assert "docs/daily-dose-research.md" in (root / ".claude" / "skills" / "daily-dose" / "SKILL.md").read_text()


def test_satire_sites_are_never_sources_and_leads_are_listed():
    item = make_item()
    item["sources"][1]["url"] = "https://thefauxy.com/some-fake-story/"
    assert "satire" in errors(item)["sources[1]"]
    assert dd.publisher("https://www.news18.com/viral/x")["kind"] == "news"
    assert any("news18" in lead["url"] for lead in dd.leads())


def comic_page(**changes) -> dict:
    base = {"lane": "science", "title": "Chandrayaan lands softly", "source": 0,
            "evidence": "The lander touched down at 6:04 pm IST on the lunar surface.",
            "frames": [{"cast": [{"who": "bunty", "reaction": "excited", "pose": "pointing"}, {"who": "nani"}],
                        "narration": "Chai stall, shaam ko", "lines": [{"who": "bunty", "line": "Chand pe landing!"}]},
                       {"cast": [{"who": "nani", "reaction": "sly"}],
                        "lines": [{"who": "nani", "line": "Mere zamaane mein toh chand sirf dekhte the."}]}]}
    return {**base, **changes}


def test_a_dose_comic_is_checked_frame_by_frame_and_draws_one_image_per_page(fresh):
    item = make_item("comic", [comic_page(), comic_page(title="Touchdown time", stamp="Sach hai!",
                                                       fact="The lander touched down at 6:04 pm.")],
                     id="2026-12-10-comic")
    assert errors(item) == {}
    bad = json.loads(json.dumps(item))
    bad["panels"][1].pop("fact")
    assert "panels" in errors(bad)  # the checked fact shows on at least one page
    bad = json.loads(json.dumps(item))
    bad["panels"][0]["frames"][0]["narration"] = "Shaam 7 baje"
    assert "panels[0]" in errors(bad)  # narration numbers: this page's quote
    bad["panels"][0]["frames"][0]["narration"] = None
    bad["panels"][0]["frames"][1]["lines"][0]["who"] = "bunty"  # not in that frame
    bad["panels"][0]["frames"][0]["cast"][0]["pose"] = "moonwalk"
    found = errors(bad)
    assert "panels[0].frames[1].lines[0].who" in found and "panels[0].frames[0].cast[0].pose" in found
    bad["panels"][0]["frames"] = bad["panels"][0]["frames"][:1]
    assert "panels[0].frames" in errors(bad)
    assert any(r["field"] == "Page 1 frame 2 · nani" for r in dd.review(item))
    dd.inbox().mkdir(parents=True, exist_ok=True)
    (dd.inbox() / f"{item['id']}.json").write_text(json.dumps(item))
    fresh.clear()
    dd.set_status(item["id"], "approved")
    made = dd.render(item["id"])
    assert made["files"] == ["page_1.png", "page_2.png"]  # no cover
    faces = dd.rw.REACTIONS
    assert ("bunty", faces["excited"], "pointing") in fresh and ("nani", faces["sly"], None) in fresh
    with Image.open(dd.post_dir(item["id"]) / "page_1.png") as page:
        assert page.size == (1080, 1350)


def test_swapping_a_character_rewrites_the_story_and_asks_for_the_ok_again():
    second = comic_page(title="Touchdown time", fact="The lander touched down at 6:04 pm.")
    item = make_item("comic", [comic_page(), second], id="2026-12-10-swap")
    dd.save_series({"cast": ["bunty", "nani", "golu"], "anchor": "bunty"})
    dd.inbox().mkdir(parents=True, exist_ok=True)
    (dd.inbox() / f"{item['id']}.json").write_text(json.dumps(item))
    assert dd.speakers(item) == ["bunty", "nani"]
    dd.set_status(item["id"], "approved")
    swapped = dd.recast(item["id"], "nani", "golu")
    assert swapped["status"] == "queued" and swapped["ok"]
    assert dd.speakers(swapped["item"]) == ["bunty", "golu"]
    with pytest.raises(ValueError):
        dd.recast(item["id"], "bunty", "stranger")  # not in the cast
    with pytest.raises(ValueError):
        dd.render(item["id"])  # waiting for the OK again


def test_a_post_has_at_most_three_characters_one_page_is_enough_and_the_cast_rotates():
    dd.save_series({"cast": ["bunty", "nani", "golu", "pinky"], "anchor": "bunty"})
    four = make_item(panels=[panel(lines=[{"who": "bunty", "line": "Chand!"}, {"who": "nani", "line": "Arre!"}]),
                             panel(title="Another one", lines=[{"who": "golu", "line": "Wah!"},
                                                               {"who": "pinky", "line": "Sach?"}])])
    assert "cast" in errors(four)
    four["panels"][1]["lines"].pop()
    assert "cast" not in errors(four)  # three is the most
    warned = {p["field"] for p in dd.check(four) if p["level"] == "warning"}
    assert "panels" in warned  # two pages: would one carry it?
    one = make_item(panels=[panel()])
    assert errors(one) == {} and "panels" not in {p["field"] for p in dd.check(one) if p["level"] == "warning"}
    assert errors(make_item("comic", [comic_page(fact="The lander touched down at 6:04 pm.")])) == {}  # 1-page comic
    assert dd.cover_speaker(one) == "bunty" and dd.cover_speaker({**one, "anchor": "nani"}) == "nani"
    assert "anchor" in errors({**one, "anchor": "stranger"})
    dd.inbox().mkdir(parents=True, exist_ok=True)
    (dd.inbox() / "2026-12-09-old.json").write_text(json.dumps(one))
    posted = [{"id": "2026-12-09-old", "titles": [], "format": "scene", "day": "2026-12-09"}]
    assert dd.last_cast(None, posted) == ["bunty"]
    again = {p["field"] for p in dd.check(make_item(panels=[panel()]), "2026-12-12-new", posted)
             if p["level"] == "warning"}
    assert "cast" in again


def test_editing_lines_and_removing_a_character_keep_the_checks(fresh):
    dd.save_series({"cast": ["bunty", "nani", "golu"], "anchor": "bunty"})
    item = make_item("comic", [comic_page(fact="The lander touched down at 6:04 pm.")], id="2026-12-10-edit")
    dd.inbox().mkdir(parents=True, exist_ok=True)
    (dd.inbox() / f"{item['id']}.json").write_text(json.dumps(item))
    dd.set_status(item["id"], "approved")
    edited = dd.edit_line(item["id"], 0, 0, "Chand pe chai milegi?", frame=1, who="golu")
    assert edited["status"] == "queued" and edited["ok"]
    assert edited["item"]["panels"][0]["frames"][1]["lines"][0] == {"who": "golu", "line": "Chand pe chai milegi?"}
    with pytest.raises(ValueError, match="evidence"):
        dd.edit_line(item["id"], 0, 0, "Sirf 99 rupees!", frame=0)  # a number in no quote
    with pytest.raises(ValueError):
        dd.edit_line(item["id"], 5, 0, "x")
    with pytest.raises(ValueError, match="frame"):
        dd.drop_character(item["id"], "golu")  # frame 2 would say nothing, leaving one frame on the page
    dropped = dd.drop_character(item["id"], "nani")
    assert dd.speakers(dropped["item"]) == ["bunty", "golu"] and dropped["ok"]
    with pytest.raises(ValueError):
        dd.drop_character(item["id"], "stranger")


def test_the_writers_appeal_review_shows_and_the_refine_prompt_carries_it():
    item = make_item(editorial={"verdict": "revise", "fun_fact": "The touchdown time.", "instagram_hook": "Weak.",
                                "payoff": "Flat.", "cast": "Nani adds nothing.", "revision": "Cut nani.",
                                "by": "claude-code"})
    text = dd.review_text(item)
    assert "Instagram appeal (claude-code): **revise**" in text and "Characters: bunty" in text
    assert "not reviewed yet" in dd.review_text(make_item())
    dd.inbox().mkdir(parents=True, exist_ok=True)
    (dd.inbox() / f"{item['id']}.json").write_text(json.dumps(item))
    prompt = dd.refine_prompt(item["id"])
    assert f"inbox/{item['id']}.json" in prompt and "Cut nani." in prompt and "prompts/write.md" in prompt
    assert "Too long." in dd.refine_prompt(item["id"], {"verdict": "revise", "payoff": "Too long.", "by": "gemma"})
    assert dd.saved_editorial({"editorial": {"verdict": "maybe"}}) is None  # older or bad files: ignored


def test_the_prompts_api_reads_and_saves_only_the_two_prompts(tmp_path, monkeypatch):
    for name in dd.PROMPT_NAMES:
        (tmp_path / name).write_text(dd.prompt_text(name))
    monkeypatch.setattr(dd, "PROMPTS", tmp_path)
    item = make_item()
    dd.inbox().mkdir(parents=True, exist_ok=True)
    (dd.inbox() / f"{item['id']}.json").write_text(json.dumps(item))
    from app.main import create_app

    with TestClient(create_app(pipeline=lambda *a, **k: [], start_worker=False)) as c:
        assert "skeptical editor" in c.get("/api/daily-dose/prompts/appeal.md").json()["text"]
        assert c.get("/api/daily-dose/prompts/secrets.md").status_code == 404
        assert c.get("/api/daily-dose/prompts/..%2F..%2FCLAUDE.md").status_code == 404
        text = "You are an editor. " * 5
        assert c.put("/api/daily-dose/prompts/appeal.md", json={"text": text}).status_code == 200
        assert (tmp_path / "appeal.md").read_text().startswith("You are an editor.")
        assert c.put("/api/daily-dose/prompts/appeal.md", json={"text": "short"}).status_code == 400
        assert c.put("/api/daily-dose/prompts/other.md", json={"text": text}).status_code == 404
        line = c.post(f"/api/daily-dose/{item['id']}/line", json={"panel": 0, "index": 0, "line": "Wah chand!"})
        assert line.json()["item"]["panels"][0]["lines"][0]["line"] == "Wah chand!"
        assert c.post(f"/api/daily-dose/{item['id']}/drop", json={"who": "bunty"}).status_code == 400  # the only one
        assert "inbox/" in c.post(f"/api/daily-dose/{item['id']}/refine-prompt", json={}).json()["text"]


def test_focus_keywords_are_saved_cleaned_and_listed(capsys):
    saved = dd.save_series({"focus": ["  ISRO ", "Virat Kohli", "isro", "", "x" * 60, "a", "b", "c", "d"]})
    assert saved["focus"][:2] == ["ISRO", "Virat Kohli"] and len(saved["focus"]) == dd.MAX_FOCUS
    assert len(saved["focus"][3]) == dd.FOCUS_LEN
    assert dd.save_series({"focus": "UPI, monsoon"})["focus"] == ["UPI", "monsoon"]
    dd.main(["--status"])
    assert "focus keywords: UPI, monsoon" in capsys.readouterr().out
    assert dd.save_series({"focus": []})["focus"] == []


def test_a_hindi_punchline_is_drawn_in_a_devanagari_font_and_checked_like_any_line(monkeypatch):
    from PIL import ImageDraw, ImageFont

    from app.pipeline import fonts

    devanagari = ImageFont.load_default(30)
    asked = []
    monkeypatch.setattr(fonts, "font_for", lambda text, family: "Nirmala UI" if fonts.script_of(text) else family)
    monkeypatch.setattr(fonts, "pil_font", lambda family, size: asked.append((family, size)) or devanagari)
    draw = ImageDraw.Draw(Image.new("RGB", (400, 200)))
    font, _ = dd.rw._fitted(draw, "मेरे ज़माने में चाँद सिर्फ़ देखते थे", 380, (32, 28), 3, "black")
    assert font is devanagari and asked[0][0] == "Nirmala UI"
    asked.clear()
    assert dd.rw._fitted(draw, "Chand pe chai!", 380, (32,), 2, "black")[0] is not devanagari and not asked
    item = make_item()
    item["panels"][0]["lines"][0]["line"] = "अरे वाह, चाँद पर चाय!"
    assert errors(item) == {}
    item["panels"][0]["lines"][0]["line"] = "यह तो हत्या का मामला है"
    assert "topic" in errors(item)  # off-limits in Hindi too


def test_quiz_cover_asks_the_question_so_no_question_page_repeats_it(tmp_path):
    from PIL import Image

    item = make_item("sach_jhooth")
    item["panels"] = [item["panels"][0]]
    item["panels"][0].update(claim="Did the lander touch down?", answer=True)
    title, choices = dd.design_content(item)
    assert title == item["heading"]
    assert choices == {"quiz": ("Sach ya jhooth?", ["Did the lander touch down?"])}
    face = Image.new("RGBA", (280, 360), "#CC8844")
    pages = dd.render_pages(item, face, [[face]], dd.date(2026, 12, 10), tmp_path,
                            design={"layout": "quiz", "palette": "paper"})
    assert pages == ["page_1.png", "page_2.png"]  # quiz cover (claim + "Sach ya jhooth?") → the reveal
    with Image.open(tmp_path / pages[0]) as cover:
        assert cover.size == (1080, 1350)
    # Another cover keeps the separate question page before the reveal.
    for stale in tmp_path.glob("page_*.png"):
        stale.unlink()
    assert len(dd.render_pages(item, face, [[face]], dd.date(2026, 12, 10), tmp_path)) == 3  # Classic


def test_guess_line_is_the_items_own_and_checked():
    item = make_item("sach_jhooth", [panel(claim="The lander touched down at night.", answer=True)])
    item["guess"] = "Ajgar ka alarm kitne baje bajta hai?"
    assert not errors(item)
    item["guess"] = "x" * 91
    assert "guess" in errors(item)


@pytest.mark.parametrize("layout", ["comic_splash", "whiteboard"])
def test_illustrated_steps_and_two_speakers(tmp_path, layout):
    story = panel(steps=["Read the time on the screen."] * 4)
    story["lines"].append({"who": "nani", "line": "Chai bhi ready hai!"})
    item = make_item("samjhao", [story])
    first = Image.new("RGBA", (280, 360), "#CC8844")
    second = Image.new("RGBA", (280, 360), "#442288")
    pages = dd.render_pages(item, first, [[first, second]], dd.date(2026, 12, 10), tmp_path,
                            design={"layout": layout, "palette": "original"})
    with Image.open(tmp_path / pages[1]) as slide:
        assert slide.getpixel((830, 420)) == (204, 136, 68)
        assert slide.getpixel((240, 1100)) == (68, 34, 136)


def test_channel_themes_and_discovery_sources():
    names = {theme["name"] for theme in dd.cadence()["themes"]}
    assert names == {"India Ka Jugaad", "Yeh Bhi Hota Hai?", "Sarkari Twist",
                     "Mohalle Ki Breaking News", "Desi Logic"}
    desks = {lead["name"]: lead for lead in dd.leads()}
    for theme in dd.themes():
        assert theme["search"] and theme["leads"]
        for name in theme["leads"]:
            lead = desks[name]
            assert dd.publisher(lead.get("page", lead["url"]))
        item = make_item(theme=theme["name"])
        assert not errors(item)
        assert theme["name"] in dd.review_text(item)
    assert "theme" in errors(make_item(theme="Birthdays"))
    assert not errors(make_item())


@pytest.mark.parametrize("design", [None, {"layout": "bulletin", "palette": "paper"},
                                    {"layout": "marquee", "palette": "original"}])
def test_single_image_post(tmp_path, design):
    """poster.single on a one-page news post: one image with the heading, no cover, whatever the layout."""
    item = make_item("trending", [panel()])
    item["poster"] = {"single": True}
    assert errors(item) == {}
    face = Image.new("RGBA", (280, 360), "#CC8844")
    pages = dd.render_pages(item, face, [[face]], dd.date(2026, 12, 10), tmp_path, design=design)
    assert pages == ["page_1.png"]
    with Image.open(tmp_path / pages[0]) as page:
        assert page.size == (1080, 1350)
    quiz = make_item("sach_jhooth")
    quiz["poster"] = {"single": True}
    assert not dd.single_image(quiz)


def test_layout_picked_while_writing_is_used_on_first_draw():
    from app.social import poster_design

    item = make_item("trending", [panel()])
    item["poster"] = {"layout": "marquee"}
    module = dd.daily_dose_module()
    assert poster_design.selected(module, {"item": item}, None)["layout"] == "marquee"
    assert poster_design.selected(module, {"item": item, "rendered_design": {"layout": "classic"}}, None) is None
    item["poster"] = {"layout": "classic"}
    assert poster_design.selected(module, {"item": item}, None) is None
    item["poster"] = {"layout": "nope"}
    assert "poster.layout" in errors(item)


# ------------------------------------------------------------------ leads fetched from this machine (daily_leads)

RSS = b"""<?xml version="1.0"?><rss><channel><title>Ajab</title>
<item><title><![CDATA[Cow walks into a bank]]></title><link>https://hindi.news18.com/news/ajab-gajab/cow-1.html</link>
<pubDate>Wed, 16 Dec 2026 10:00:00 +0530</pubDate></item>
<item><title>Old story</title><link>https://hindi.news18.com/news/old.html</link>
<pubDate>Mon, 01 Dec 2026 10:00:00 +0530</pubDate></item>
<item><title>Cow walks into a bank</title><link>https://hindi.news18.com/news/dup.html</link></item>
<item><title>Joke of the day</title><link>https://www.fakingnews.com/x</link><pubDate>2026-12-16T09:00:00</pubDate></item>
<item><title>Via Google</title><link>https://news.google.com/rss/articles/abc</link>
<pubDate>Wed, 16 Dec 2026 08:00:00 GMT</pubDate><source url="https://www.ndtv.com">NDTV</source></item>
</channel></rss>"""
ATOM_FEED = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom one</title>
<link href="https://indianexpress.com/article/a/"/><updated>2026-12-16T06:00:00Z</updated></entry></feed>"""


def test_feed_items_read_rss_atom_and_broken_xml():
    from app.social import daily_leads
    items = daily_leads.feed_items(RSS)
    assert [i["title"] for i in items][:2] == ["Cow walks into a bank", "Old story"]
    assert items[0]["published"].utcoffset().total_seconds() == 5.5 * 3600
    assert items[3]["published"].utcoffset().total_seconds() == 5.5 * 3600  # no zone → IST
    assert items[4]["source_url"] == "https://www.ndtv.com"
    atom = daily_leads.feed_items(ATOM_FEED)
    assert atom[0]["link"] == "https://indianexpress.com/article/a/" and atom[0]["published"]
    loose = daily_leads.feed_items(b"<rss><item><title>A & B</title><link>https://ndtv.com/x</link></item></rss>")
    assert loose and loose[0]["title"] == "A & B"


def test_scan_keeps_fresh_items_marks_sources_and_survives_a_dead_feed():
    from datetime import datetime

    from app.social import daily_leads
    leads = [{"name": "Ajab", "lane": "offbeat", "rss": True, "url": "https://feed/ok"},
             {"name": "Dead", "lane": "news", "rss": True, "url": "https://feed/dead"},
             {"name": "A page", "lane": "local", "url": "https://indianexpress.com/section/cities/"}]

    def fetch(url):
        if url.endswith("dead"):
            raise OSError("403 Forbidden")
        return RSS
    report = daily_leads.scan(leads, dd.publisher, dd.satire, hours=36,
                              now=datetime(2026, 12, 16, 12, tzinfo=UTC), fetch=fetch)
    assert [row["name"] for row in report] == ["Ajab", "Dead"]  # pages are not fetched
    ok, dead = report
    titles = [i["title"] for i in ok["items"]]
    assert "Old story" not in titles and titles.count("Cow walks into a bank") == 1
    marks = {i["title"]: (i["approved"], i["satire"]) for i in ok["items"]}
    assert marks["Cow walks into a bank"] == ("News18", False)
    assert marks["Joke of the day"] == (None, True)
    assert marks["Via Google"] == ("NDTV", False)  # Google News: judged by the outlet it names
    assert "403" in dead["error"]
    text = daily_leads.scan_text(report)
    assert "FAILED" in text and "SATIRE" in text and "news.google" not in text


def test_read_prefers_json_ld_body_then_paragraphs():
    from app.social import daily_leads
    body = "A man in Hisar grew saffron in an empty rooftop room and now earns lakhs. " * 4
    page = ('<html><head><title>T</title><meta property="og:title" content="Saffron on the roof">'
            '<script type="application/ld+json">{"@graph":[{"@type":"NewsArticle","articleBody":"'
            + body + '"}]}</script></head><body><nav><p>Menu menu menu menu menu menu menu menu menu</p></nav>'
            '<p>A paragraph that is long enough to be kept as article text, yes.</p></body></html>').encode()
    article = daily_leads.read("https://hindi.news18.com/news/x.html", dd.publisher, dd.satire, fetch=lambda u: page)
    assert article["title"] == "Saffron on the roof" and article["text"].startswith("A man in Hisar")
    assert article["publisher"] == "News18"
    plain = b"<html><body><nav><p>Menu menu menu menu menu menu menu menu menu menu</p></nav><p>First real " \
            b"paragraph of the story, long enough.</p><script>var x=1</script></body></html>"
    article = daily_leads.read("https://example.com/x", dd.publisher, dd.satire, fetch=lambda u: plain)
    assert article["text"] == "First real paragraph of the story, long enough." and article["publisher"] is None
    assert "NOT an approved publisher" in daily_leads.read_text(article, "https://example.com/x")


def test_every_lead_is_https_and_rss_leads_are_marked():
    for lead in dd.leads():
        assert lead["url"].startswith("https://") and lead["lane"] in dd.LANES, lead["name"]
        assert isinstance(lead.get("rss", False), bool)
        if "news.google." in lead["url"]:
            assert "lead only" in lead["name"]  # never a source: the agent opens the outlet's own article
    assert sum(1 for lead in dd.leads() if lead.get("rss")) >= 15
