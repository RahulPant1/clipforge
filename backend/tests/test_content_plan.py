"""Whole-video content plan: which clips go to which platform in which angle, what to post first, what is left out,
and writing a post in the planned angle."""
import json

from fastapi.testclient import TestClient

from app.config import settings
from app.models import Clip, JobStatus, Post
from app.pipeline import audience, content_plan, fit

from .test_audiences import profiles
from .test_platform_fit import CAREER, FUNNY, FitLLM, seg

STEPS = seg(40, 80, "Here are three steps to get hired at a startup. First, build one real project and ship it. "
                    "Second, write to the founder directly about the job and your work. Third, follow up after "
                    "the interview with what you would do in your first month. Most people never do this.")


def clips():
    return [Clip(index=1, start=0, end=40, title="Negotiate", hook="Did you negotiate your salary?", score=8),
            Clip(index=2, start=40, end=80, title="Three steps", hook="3 steps to get hired", score=8),
            Clip(index=3, start=80, end=100, title="Dog", hook="Wait for it", score=4)]


def segs():
    return [CAREER, STEPS, FUNNY.model_copy(update={"start": 80, "end": 100, "words": [
        w.model_copy(update={"start": w.start + 80, "end": w.end + 80}) for w in FUNNY.words]})]


def test_plan_picks_platforms_angles_and_order(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    plan = content_plan.make(clips(), segs())
    by = {p["key"]: p for p in plan["platforms"]}
    assert [p["key"] for p in plan["platforms"]] == ["x", "instagram", "youtube", "linkedin"]

    linkedin = by["linkedin"]["items"]
    assert {item["clip"] for item in linkedin} == {1, 2} and linkedin[0]["first"] and not linkedin[1]["first"]
    assert linkedin[0]["score"] >= linkedin[1]["score"]
    angles = {item["clip"]: item["angle"] for item in linkedin}
    assert angles[2] == "framework" and angles[1] != "framework"  # the list → a framework; the other its own angle
    x = {item["clip"]: item for item in by["x"]["items"]}
    assert x[2]["angle"] == "thread" and "lists points" in x[2]["because"]
    assert all(item["post"] == "missing" and item["post_angle"] is None for p in by.values() for item in p["items"])

    # every platform's angles differ while there are options
    for platform in by.values():
        keys = [item["angle"] for item in platform["items"]]
        assert len(keys) == len(set(keys))
    assert 3 in {item["clip"] for item in plan["left_out"]} or any(
        item["clip"] == 3 for p in by.values() for item in p["items"])
    assert "LinkedIn post" in plan["summary"] and "thread" in plan["summary"]


def test_ordinals_need_two_different_ones():
    one = seg(0, 20, "My first job taught me everything about work and the first day was hard.")
    two = seg(0, 20, "First, write the plan. Second, ship it before Friday.")
    assert not fit.facts(Clip(index=1, start=0, end=20, title="t", hook="h", score=5), [one]).listing
    assert fit.facts(Clip(index=1, start=0, end=20, title="t", hook="h", score=5), [two]).listing


def test_inactive_platform_gets_nothing_and_existing_posts_are_compared(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    audience.save(profiles(x={"active": False}), list(fit.PLATFORMS))
    items = clips()
    items[1].content["linkedin"] = Post(platform="linkedin", angle="framework", text="t")
    items[0].content["linkedin"] = Post(platform="linkedin", angle="hot_take_unknown", text="t")
    plan = content_plan.make(items, segs())
    by = {p["key"]: p for p in plan["platforms"]}
    assert by["x"]["active"] is False and by["x"]["items"] == [] and "X post" not in plan["summary"]
    posts = {item["clip"]: item for item in by["linkedin"]["items"]}
    assert posts[2]["post"] == "planned" and posts[1]["post"] == "other_angle"
    assert posts[1]["post_angle"] == "hot_take_unknown"  # unknown keys shown as they are


def test_a_platform_you_post_on_gets_its_best_okay_clip():
    weak = Clip(index=1, start=0, end=20, title="t", hook="Wait for it", score=6)
    plan = content_plan.make([weak], [FUNNY])
    by = {p["key"]: p for p in plan["platforms"]}
    for platform in by.values():
        score = fit.score(weak, [FUNNY])["platforms"][platform["key"]]["score"]
        assert len(platform["items"]) == (1 if score >= content_plan.OKAY else 0)
    assert content_plan.make([], [])["summary"].startswith("No clip fits")


def test_plan_api_and_writing_in_the_planned_angle(tmp_path, monkeypatch):
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    reply = {"posts": ["Three steps to get hired:", "1. Ship a project", "2. Write to the founder"],
             "hashtags": ["jobs"]}
    llm = FitLLM(reply)
    app = create_app(start_worker=False, llm_factory=lambda: llm)
    with TestClient(app) as c:
        store = app.state.store
        job = c.post("/api/jobs", json={"url": "https://youtu.be/abc", "num_clips": 2}).json()
        assert c.get(f"/api/jobs/{job['id']}/plan").status_code == 400  # no transcript yet
        (tmp_path / "jobs" / job["id"] / "transcript.json").write_text(json.dumps([s.model_dump() for s in segs()]))
        items = clips()
        items[2].approved = False
        store.update(job["id"], status=JobStatus.done, clips=items)
        plan = c.get(f"/api/jobs/{job['id']}/plan").json()
        listed = {item["clip"] for p in plan["platforms"] for item in p["items"]} | {
            item["clip"] for item in plan["left_out"]}
        assert listed == {1, 2}  # approved clips only
        assert c.get("/api/jobs/nope/plan").status_code == 404

        r = c.post(f"/api/jobs/{job['id']}/clips/2/content/x", json={"angle": "thread"})
        assert r.status_code == 200 and r.json()["angle"] == "thread" and "thread" in llm.prompts[-1].lower()
        planned = c.get(f"/api/jobs/{job['id']}/plan").json()
        x = {item["clip"]: item for p in planned["platforms"] if p["key"] == "x" for item in p["items"]}
        assert x[2]["post"] == "planned"
        bogus = c.post(f"/api/jobs/{job['id']}/clips/2/content/x", json={"angle": "nope"})
        assert bogus.status_code == 200 and bogus.json()["angle"] in content_plan.ANGLES["x"]  # history picks
        assert c.post(f"/api/jobs/{job['id']}/clips/2/content/x").status_code == 200  # no body still works
