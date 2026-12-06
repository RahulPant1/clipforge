"""Post language: auto follows what Whisper heard (Hindi speech → Hinglish, or Hindi when the captions stay
Devanagari), a choice overrides it, Hinglish posts never keep Devanagari, Hindi hashtags keep their vowel signs."""
import json

from fastapi.testclient import TestClient

from app.config import settings
from app.models import Clip, JobStatus, Segment, Word
from app.pipeline import content, post_language

from .test_platform_fit import CAREER, FitLLM


def folder(tmp_path, spoken=None, choice=None, text="The lesson is simple."):
    d = tmp_path / f"job{len(list(tmp_path.iterdir()))}"
    d.mkdir()
    if spoken:
        (d / "transcript_info.json").write_text(json.dumps({"language": spoken}))
    (d / "job.json").write_text(json.dumps({"post_language": choice} if choice else {}))
    (d / "transcript.json").write_text(json.dumps([Segment(start=0, end=2, text=text, words=[
        Word(word=" " + text, start=0, end=2)]).model_dump()], ensure_ascii=False))
    return d


def test_auto_follows_the_spoken_language(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "content_language", "English")
    assert post_language.for_job(folder(tmp_path, "en"))["name"] == "English"
    assert post_language.for_job(folder(tmp_path, "hi", text="naukri ke liye"))["name"] == "Hinglish"
    assert post_language.for_job(folder(tmp_path, "ur", text="naukri ke liye"))["name"] == "Hinglish"  # Whisper's ur
    native = post_language.for_job(folder(tmp_path, "hi", text="नौकरी के लिए"))
    assert native["name"] == "Hindi" and "Devanagari" in native["why"]
    assert post_language.for_job(folder(tmp_path, "es"))["name"] == "Spanish"
    assert post_language.for_job(folder(tmp_path))["why"] == "your default"  # older job: no transcript_info
    monkeypatch.setattr(settings, "content_language", "hinglish")
    assert post_language.for_job(folder(tmp_path, "en"))["name"] == "Hinglish"  # CONTENT_LANGUAGE still counts


def test_a_choice_wins(tmp_path):
    chosen = post_language.for_job(folder(tmp_path, "hi", "english"))
    assert chosen == {"choice": "english", "name": "English", "why": "you chose it", "spoken": "hi"}
    assert post_language.for_job(folder(tmp_path, "en", "bogus"))["choice"] == "auto"


def test_hinglish_prompt_and_romanised_output(tmp_path):
    clip = Clip(index=1, start=0, end=40, title="t", hook="Salary?", score=8)
    ctx = content.context_for(clip, [CAREER], {}, "Hinglish")
    prompt = content.build_prompt("x", "question", ctx, [])
    assert "ONLY in Latin letters" in prompt and "never in Devanagari" in prompt
    llm = FitLLM({"posts": ["Salary पर बात करो, interview में!"], "hashtags": ["नौकरी", "career"]})
    post = content.generate_post("x", ctx, llm, content.ContentHistory(tmp_path / "h.json"), tmp_path, angle="question")
    assert post.language == "Hinglish" and "पर" not in post.text and "Salary par baat karo" in post.text
    assert post.hashtags == ["#naukri", "#career"]

    hindi = content.context_for(clip, [CAREER], {}, "Hindi")
    assert "Devanagari script" in content.build_prompt("x", "question", hindi, [])
    llm = FitLLM({"posts": ["नौकरी की बात"], "hashtags": ["नौकरी"]})
    post = content.generate_post("x", hindi, llm, content.ContentHistory(tmp_path / "h.json"), tmp_path,
                                 angle="question")
    assert "नौकरी" in post.text and post.hashtags == ["#नौकरी"]  # vowel signs kept


def test_post_language_api(tmp_path, monkeypatch):
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "content_language", "English")
    app = create_app(start_worker=False, llm_factory=lambda: FitLLM({"posts": ["Interview में मत डरो"],
                                                                      "hashtags": []}))
    with TestClient(app) as c:
        store = app.state.store
        job = c.post("/api/jobs", json={"url": "https://youtu.be/abc", "post_language": "hindi"}).json()
        assert job["post_language"] == "hindi"
        assert c.put(f"/api/jobs/{job['id']}/post-language", json={"language": "auto"}).status_code == 409  # busy
        d = tmp_path / "jobs" / job["id"]
        (d / "transcript.json").write_text(json.dumps([CAREER.model_dump()]))
        (d / "transcript_info.json").write_text(json.dumps({"language": "hi"}))
        store.update(job["id"], status=JobStatus.done,
                     clips=[Clip(index=1, start=0, end=40, title="t", hook="Salary?", score=8)])
        assert c.get(f"/api/jobs/{job['id']}/post-language").json()["name"] == "Hindi"
        r = c.put(f"/api/jobs/{job['id']}/post-language", json={"language": "auto"})
        assert r.status_code == 200 and r.json() == {"choice": "auto", "name": "Hinglish", "why": "Hindi speech",
                                                     "spoken": "hi"}
        assert c.put(f"/api/jobs/{job['id']}/post-language", json={"language": "klingon"}).status_code == 422
        post = c.post(f"/api/jobs/{job['id']}/clips/1/content/x").json()
        assert post["language"] == "Hinglish" and "mein" in post["text"]


class Drafts:
    model = "fake"

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def test_an_english_hinglish_post_is_written_once_more(tmp_path):
    clip = Clip(index=1, start=0, end=40, title="t", hook="Salary?", score=8)
    ctx = content.context_for(clip, [CAREER], {}, "Hinglish")
    history = content.ContentHistory(tmp_path / "h.json")
    english = {"posts": ["School dropout at 14, then built the biggest brokerage. Start somewhere."], "hashtags": []}
    hinglish = {"posts": ["14 saal ki age mein school chhod diya, aur phir sabse badi brokerage banayi."],
                "hashtags": []}
    llm = Drafts(english, hinglish)
    post = content.generate_post("x", ctx, llm, history, tmp_path, angle="question")
    assert len(llm.prompts) == 2 and "mostly English" in llm.prompts[1] and "saal ki age" in post.text
    llm = Drafts(english, english)  # still English: the first draft stays (nothing better), no third call
    assert "dropout" in content.generate_post("x", ctx, llm, history, tmp_path, angle="question").text
    assert len(llm.prompts) == 2
    llm = Drafts(hinglish)
    content.generate_post("x", ctx, llm, history, tmp_path, angle="question")
    assert len(llm.prompts) == 1  # Hinglish already: one call
    english_ctx = content.context_for(clip, [CAREER], {}, "English")
    llm = Drafts(english)
    content.generate_post("x", english_ctx, llm, history, tmp_path, angle="question")
    assert len(llm.prompts) == 1  # only Hinglish posts are checked
    assert post_language.hindi_share("Yeh story aapko kuch sikhayegi") > 0.3 > post_language.hindi_share(
        "This story will teach you something")
