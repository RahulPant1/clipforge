"""Audience profiles per platform: they lift the fit where the clip talks about what that audience wants, reach the
post and fit prompts, and a platform you don't post on gets no post and is never "best"."""
from fastapi.testclient import TestClient

from app.config import settings
from app.models import Audiences, Clip, PlatformAudience
from app.pipeline import audience, content, fit

from .test_platform_fit import CAREER, FUNNY, FitLLM


def profiles(**items):
    return Audiences(platforms={key: PlatformAudience(**value) for key, value in items.items()})


def test_no_profile_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    clip = Clip(index=1, start=0, end=40, title="t", hook="Did you negotiate your salary?", score=8)
    plain = fit.score(clip, [CAREER])
    assert all(item["active"] for item in plain["platforms"].values()) and audience.block("x") == ""
    assert not any("audience" in r for item in plain["platforms"].values() for r in item["reasons"])


def test_matching_words_lift_the_fit_and_reach_the_prompts(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    clip = Clip(index=1, start=0, end=40, title="t", hook="Did you negotiate your salary?", score=8)
    before = fit.score(clip, [CAREER])["platforms"]
    audience.save(profiles(
        youtube={"who": "students preparing for salary negotiation", "wants": "career advice they can use"},
        x={"active": False}, instagram={"who": "pet lovers", "notes": "Hinglish ok"}), list(fit.PLATFORMS))
    after = fit.score(clip, [CAREER])
    youtube = after["platforms"]["youtube"]
    assert youtube["rule"] == min(10, before["youtube"]["rule"] + 2)  # salary, negotiating, career: 3 words
    assert any(r.startswith("matches your audience: ") and "salary" in r for r in youtube["reasons"])
    assert after["platforms"]["x"]["active"] is False and "x" not in after["best"]
    assert after["platforms"]["instagram"]["rule"] == before["instagram"]["rule"]  # pets: nothing in common
    assert "reader on this platform: who: students preparing for salary negotiation" in audience.block("youtube")

    llm = FitLLM({p: {"fit": 6, "why": "ok"} for p in fit.PLATFORMS})
    fit.explain(clip, [CAREER], llm)
    assert "YOUR audience there: who: pet lovers; notes: Hinglish ok" in llm.prompts[0]

    seen = []
    monkeypatch.setattr(content, "generate_post", lambda p, *a, **k: seen.append(p) or p)
    out = content.generate_all(content.context_for(clip, [CAREER], {}), None, None, None)
    assert "x" not in out and set(seen) == {"youtube", "instagram", "linkedin"}
    prompt = content.build_prompt("youtube", next(iter(content.ANGLES["youtube"])),
                                  content.context_for(clip, [CAREER], {}), [])
    assert "Your reader on this platform: who: students preparing" in prompt
    assert "never claim to be one of them" in prompt and "facts still come only from the clip" in prompt


def test_stems_and_stop_words():
    found = profiles(linkedin={"who": "people hiring engineers", "wants": "interviews"})
    words = " The team was hired after three interview rounds with people who want more".split()
    assert audience.matches("linkedin", words, found) == ["hired", "interview"]  # "people"/"want" are not topics
    assert audience.matches("linkedin", FUNNY.text.split(), found) == []


def test_audiences_api(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    from app.main import create_app

    with TestClient(create_app(start_worker=False)) as c:
        first = c.get("/api/audiences").json()["platforms"]
        assert [p["key"] for p in first] == list(content.ANGLES) and all(p["active"] for p in first)
        body = {"platforms": {"linkedin": {"who": "  hiring   managers ", "wants": "", "notes": ""},
                              "bogus": {"who": "x"}}}
        saved = {p["key"]: p for p in c.put("/api/audiences", json=body).json()["platforms"]}
        assert saved["linkedin"]["who"] == "hiring managers" and "bogus" not in saved
        none = {"platforms": {key: {"active": False} for key in content.ANGLES}}
        assert c.put("/api/audiences", json=none).status_code == 400
        assert c.put("/api/audiences", json={"platforms": {"x": {"who": "y" * 301}}}).status_code == 422
