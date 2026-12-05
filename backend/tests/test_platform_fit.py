"""Where a clip fits: rule scores per platform from the clip itself, the model's fit + why (validated, span-stamped),
POST_FIT_MIN leaving out posts for poor fits, and the API."""
import json

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models import Clip, ClipReview, RenderOptions, Segment, Word
from app.pipeline import content, fit


def seg(start, end, text):
    words, t = [], start
    step = (end - start) / max(1, len(text.split()))
    for token in text.split():
        words.append(Word(word=" " + token, start=t, end=t + step))
        t += step
    return Segment(start=start, end=end, text=text, words=words)


CAREER = seg(0, 40, "The biggest mistake I made in my career was never negotiating salary. My manager told me later "
                    "that everyone in the team asked for more. The lesson is simple: ask, because companies expect "
                    "it. Most people never do.")
FUNNY = seg(0, 20, "Look at this dog trying to catch the frisbee in the pool. Oh no he jumped right in.")


def by(result):
    return {platform: item["score"] for platform, item in result["platforms"].items()}


def test_a_career_lesson_fits_linkedin_and_x_better_than_a_dog_video():
    lesson = Clip(index=1, start=0, end=40, title="t", hook="Did you negotiate your salary?", score=8)
    dog = Clip(index=2, start=0, end=20, title="t", hook="Wait for it", score=8)
    career, pet = by(fit.score(lesson, [CAREER])), by(fit.score(dog, [FUNNY]))
    assert career["linkedin"] >= 8 and pet["linkedin"] <= 4
    assert career["x"] > pet["x"]
    assert pet["instagram"] >= career["instagram"]  # 20 s suits Reels better than 40 s
    reasons = fit.score(lesson, [CAREER])["platforms"]["linkedin"]["reasons"]
    assert "about work, career or business" in reasons and "a lesson or mistake to share" in reasons


def test_judge_verdict_swearing_and_no_speech_move_the_scores():
    clip = Clip(index=1, start=0, end=40, title="t", hook="Did you negotiate your salary?", score=8)
    before = by(fit.score(clip, [CAREER]))
    clip.review = ClipReview(verdict="reject", start=0, end=40)
    rejected = by(fit.score(clip, [CAREER]))
    assert all(rejected[p] < before[p] for p in fit.PLATFORMS)
    clip.end = 39  # trimmed since: the verdict is about another span
    assert by(fit.score(clip, [CAREER]))["youtube"] >= rejected["youtube"]
    rude = seg(0, 30, "Your boss does not care about your career, this shit is business and work is work.")
    assert "swearing" in fit.score(Clip(index=2, start=0, end=30, title="t", hook="h", score=5), [rude])[
        "platforms"]["linkedin"]["reasons"]
    silent = Clip(index=3, start=0, end=20, title="t", hook="h", score=5, visual="A skateboard trick",
                  options=RenderOptions(jumpcut=False, caption_style="none"))
    quiet = by(fit.score(silent, []))
    assert quiet["instagram"] > quiet["linkedin"] and quiet["x"] <= 3


class FitLLM:
    model = "fake"

    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        self.prompts.append(prompt)
        return self.reply

    def unload(self):
        pass


def test_the_model_fit_is_validated_blended_and_goes_out_of_date_on_a_trim():
    clip = Clip(index=1, start=0, end=40, title="t", hook="Did you negotiate your salary?", score=8)
    llm = FitLLM({"linkedin": {"fit": 10, "why": "A **career lesson** about salary that managers share."},
                  "x": {"fit": "high", "why": "?"}, "youtube": {"fit": 42, "why": "x " * 200},
                  "instagram": "nope"})
    result = fit.explain(clip, [CAREER], llm)
    assert "salary" in llm.prompts[0] and "LinkedIn" in llm.prompts[0] and "rule score" in llm.prompts[0]
    assert set(result.scores) == {"linkedin", "youtube"}  # x: not a number, instagram: not an object
    assert result.scores["linkedin"].why == "A career lesson about salary that managers share."
    assert result.scores["youtube"].model == 10 and len(result.scores["youtube"].why) <= fit.WHY_MAX + 1
    clip.fit = result
    shown = fit.score(clip, [CAREER])
    rule = shown["platforms"]["x"]["rule"]
    assert shown["explained"] and shown["platforms"]["x"]["score"] == rule  # no model answer: rules only
    linkedin = shown["platforms"]["linkedin"]
    assert linkedin["score"] == fit._clamp((linkedin["rule"] + 10) / 2) and linkedin["why"]
    clip.start = 2
    assert fit.score(clip, [CAREER])["outdated"] and not fit.score(clip, [CAREER])["platforms"]["linkedin"]["why"]
    with pytest.raises(ValueError):
        fit.explain(clip, [CAREER], FitLLM({}))


def test_post_fit_min_leaves_out_poor_fits(monkeypatch):
    dog = Clip(index=2, start=0, end=20, title="t", hook="Wait for it", score=8)
    assert fit.skip(dog, [FUNNY], minimum=0) == set()
    assert "linkedin" in fit.skip(dog, [FUNNY], minimum=5)
    written = []
    monkeypatch.setattr(content, "generate_post", lambda p, *a, **k: written.append(p) or p)
    out = content.generate_all(content.context_for(dog, [FUNNY], {}), None, None, None, skip={"linkedin", "x"})
    assert set(out) == {"youtube", "instagram"} == set(written)


def test_fit_api(tmp_path, monkeypatch):
    from app.main import create_app
    from app.models import JobStatus

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    reply = {p: {"fit": 7, "why": f"why {p}"} for p in fit.PLATFORMS}
    app = create_app(start_worker=False, llm_factory=lambda: FitLLM(reply))
    with TestClient(app) as c:
        store = app.state.store
        job = c.post("/api/jobs", json={"url": "https://youtu.be/abc", "num_clips": 1}).json()
        folder = tmp_path / "jobs" / job["id"]
        (folder / "transcript.json").write_text(json.dumps([CAREER.model_dump()]))
        store.update(job["id"], status=JobStatus.review,
                     clips=[Clip(index=1, start=0, end=40, title="t", hook="Salary?", score=8, approved=True),
                            Clip(index=2, start=0, end=20, title="t", hook="h", score=5, approved=False)])
        live = c.get(f"/api/jobs/{job['id']}/fit").json()
        assert set(live["clips"]) == {"1", "2"} and not live["clips"]["1"]["explained"]
        r = c.post(f"/api/jobs/{job['id']}/fit", json={})
        assert r.status_code == 200 and r.json()["explained"] == [1]  # the approved one
        assert r.json()["clips"]["1"]["platforms"]["x"]["why"] == "why x"
        assert c.get(f"/api/jobs/{job['id']}").json()["clips"][0]["fit"]["scores"]["x"]["model"] == 7
