"""Kokoro presets: the Hindi voices read Devanagari lines with Hindi phonemes and Latin-letter lines as English
(Hindi phonemes on Latin letters were garbled in a Whisper read-back); the worker gets a language per line."""
import json
import subprocess

from app.config import settings
from app.pipeline import kokoro
from tests.test_story_job import story_folder  # noqa: F401  (fixture)


def test_hindi_voices_pick_the_language_per_line():
    assert kokoro.language_for("hf_beta", "अरे बेटा, फ़ोन रखो।") == "hi"
    assert kokoro.language_for("hf_beta", "Arre beta, phone rakho.") == "en-us"
    assert kokoro.language_for("bf_emma", "अरे बेटा") == "en-gb"  # an English voice keeps its own


def test_speak_sends_each_lines_language(tmp_path, monkeypatch):
    for name in ("venv/bin/python", "kokoro-v1.0.onnx", "voices-v1.0.bin"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    monkeypatch.setattr(settings, "kokoro_dir", tmp_path)
    sent = {}

    def run(command, input, **kw):
        sent.update(json.loads(input))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(kokoro.subprocess, "run", run)
    assert any(v["id"] == "kokoro:hm_omega" for v in kokoro.voices())
    kokoro.speak("kokoro:hm_omega", ["नमस्ते दोस्तों।", "Startup ka idea hai."], tmp_path, ["a.wav", "b.wav"])
    assert [item["language"] for item in sent["items"]] == ["hi", "en-us"] and sent["voice"] == "hm_omega"


def _member(ident, voice):
    from app.models import CastMember

    return CastMember(id=ident, name=ident.title(), kind="animated", description="d", voice=voice)


class Translator:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        self.prompts.append(prompt)
        return self.reply

    def unload(self):
        pass


def test_only_hindi_voiced_lines_are_put_into_hindi_one_sentence_each():
    from app.pipeline import story

    members = [_member("dadi", "kokoro:hf_beta"), _member("zara", "kokoro:af_heart")]
    result = {"text": "I never forget a pill.\nThen who reminds you?\nMy son.", "speakers": ["dadi", "zara", "dadi"],
              "pauses": {1: 0.5, 2: 0.5}, "seconds": 0.0, "words": 9}
    result["seconds"] = story.estimate_seconds(result["text"].split("\n"), result["pauses"]) + 1.5  # a lead-in
    llm = Translator({"lines": [{"n": 1, "hindi": "मैं कभी गोली नहीं भूलती। कभी नहीं!"}, {"n": 2, "hindi": "किसने?"},
                                {"n": 3, "hindi": "My son."}],
                      "english_words": [{"hindi": "गोली", "english": "pill"}, {"hindi": "ऐप", "english": "app"},
                                        {"hindi": "कभी नहीं", "english": "never"}]})
    out = story.to_hindi(result, members, llm)
    lines = out["text"].split("\n")
    assert lines == ["मैं कभी गोली नहीं भूलती, कभी नहीं!", "Then who reminds you?", "My son."]
    assert story.script_lines(out["text"]) == lines  # the line indices (voices, pauses, shots) still match
    assert out["hindi_lines"] == 1 and out["hindi_failed"] == 1  # line 3 came back in Latin letters: kept English
    assert "1. Dadi (to Zara): I never forget a pill." in llm.prompts[0]
    assert "(Zara to Dadi: Then who reminds you?)" in llm.prompts[0]
    assert out["seconds"] == story.estimate_seconds(lines, result["pauses"], 1.5)
    assert out["caption_spellings"] == {"गोली": "pill"}  # only single words the lines really say


def test_hinglish_captions_spell_english_words_the_english_way():
    from app.pipeline import hinglish

    assert [hinglish.caption_word(w) for w in [" फ़ोन", " ऐप,", " बेटा।", ' "कस्टमर?"', " OK"]] == [
        " phone", " app,", " beta.", ' "customer?"', " OK"]
    assert hinglish.caption_word(" डाडीकेयर!", {"डाडीकेयर": "DadiCare"}) == " DadiCare!"
    assert hinglish.caption_word(" पास") == " paas"  # also a Hindi word ("near"): never turned into "pass"
    from app.pipeline import story

    assert story._one_sentence("मुन्ना (दादी से): आप कभी नहीं भूलतीं।") == "आप कभी नहीं भूलतीं।"


def test_no_hindi_voice_means_no_translation_call():
    from app.pipeline import story

    llm = Translator({"lines": []})
    result = {"text": "Hi.", "speakers": ["zara"], "pauses": {}, "seconds": 1.0, "words": 1}
    assert story.to_hindi(result, [_member("zara", "kokoro:af_heart"), _member("tiko", "chatterbox:hf_beta")],
                          llm) is result and llm.prompts == []


def test_story_captions_hindi_lines_in_hinglish_unless_asked(story_folder):  # noqa: F811
    import json

    import pytest

    from app.pipeline import story_job

    assert story_job.caption_script({"text": "Hi."}) == "as_written"  # nothing Hindi: the cut key is unchanged
    assert story_job.caption_script({"text": "अरे बेटा।"}) == "latin"
    assert story_job.caption_script({"text": "अरे बेटा।", "caption_script": "as_written"}) == "as_written"
    folder, calls = story_folder
    story_job.edit(folder, {"op": "captions", "script": "as_written"})
    assert json.loads((folder / "story.json").read_text())["caption_script"] == "as_written"
    assert calls["stills"] == calls["motion"] == calls["narrate"] == []  # a re-cut only
    with pytest.raises(ValueError):
        story_job.edit(folder, {"op": "captions", "script": "klingon"})


def test_a_shot_written_as_the_same_place_stays_on_the_set_before():
    from app.models import Shot
    from app.pipeline import story

    plan = [Shot(kind="wide", location="a kitchen"), Shot(kind="close_up", location="same"),
            Shot(kind="close_up", location="Same as before."), Shot(kind="close_up", location=""),
            Shot(kind="wide", location="the garden"), Shot(kind="wide", location="the same place")]
    assert [s.location for s in story.same_place(plan)] == ["a kitchen"] * 4 + ["the garden"] * 2
