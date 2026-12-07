"""Story planner: Gemma's dialogue + shot list repaired by rule (fake model, no Ollama)."""
import pytest

from app.models import Shot
from app.pipeline import cast, story

RAW = {
    "title": "The sticky note",
    "lines": [
        {"speaker": "asha", "text": "Kabir, why is your password on a sticky note?"},
        {"speaker": "kabir", "text": "So I don't forget it. Obviously."},
        {"speaker": "asha", "text": "Anyone who walks past can read it."},
        {"speaker": "kabir", "text": "Okay, okay, password manager it is."},
    ],
    "shots": [
        {"first_line": 0, "kind": "two_shot", "cast": ["asha"], "location": "a sunny living room",
         "action": "pointing at a laptop"},
        {"first_line": 1, "kind": "close_up", "cast": ["kabir"], "speaker": "kabir", "location": "a sunny living room",
         "action": "shrugging"},
        {"first_line": 1, "kind": "wide", "cast": [], "location": "", "action": "duplicate start"},
        {"first_line": 2, "kind": "close_up", "cast": ["asha"], "speaker": "asha", "location": "a sunny living room",
         "action": "frowning"},
        {"first_line": 3, "kind": "reaction", "cast": [], "location": "a sunny living room", "action": "sighing"},
        {"first_line": 9, "kind": "insert", "cast": [], "location": "", "action": "out of range"},
    ],
}


class Gemma:
    def __init__(self, raw):
        self.raw, self.prompts = raw, []

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        self.prompts.append((prompt, schema))
        return self.raw


def test_story_lines_voices_and_scene_starts():
    result = story.build(RAW, ["asha", "kabir"])
    assert result["text"].splitlines() == [
        "Kabir, why is your password on a sticky note?", "So I don't forget it.", "Obviously.",
        "Anyone who walks past can read it.", "Okay, okay, password manager it is."]
    assert result["speakers"] == ["asha", "kabir", "kabir", "asha", "kabir"]  # a split line keeps its speaker
    assert result["line_voices"] == {0: cast.get("asha").voice, 1: cast.get("kabir").voice,
                                     2: cast.get("kabir").voice, 3: cast.get("asha").voice, 4: cast.get("kabir").voice}
    assert result["pauses"] == {1: story.TURN_PAUSE, 3: story.TURN_PAUSE, 4: story.TURN_PAUSE}
    assert result["scene_starts"] == [0, 1, 3, 4]  # Gemma's line 2 → split line 3; duplicate and out-of-range dropped


def test_story_shots_are_repaired_and_face_each_other():
    result = story.build(RAW, ["asha", "kabir"], two_shots=False)  # no face adapter: two-shots become singles
    plan = [Shot.model_validate(shot) for shot in result["shots"]]
    assert (plan[0].kind, plan[0].cast, plan[0].speaker) == ("over_shoulder", ["asha"], "asha")  # one face per shot
    assert "over the blurred shoulder of Kabir" in plan[0].action
    assert (plan[1].speaker, plan[1].look) == ("kabir", "screen_left")
    assert (plan[2].speaker, plan[2].look) == ("asha", "screen_right")  # opposite sides: the cut matches
    assert plan[3].kind == "reaction" and plan[3].cast == ["kabir"]  # empty reaction → the line's speaker
    assert result["problems"] == []


def test_write_calls_gemma_with_the_cast_and_rejects_bad_output():
    gemma = Gemma(RAW)
    assert story.write("password safety", ["asha", "kabir"], gemma)["title"] == "The sticky note"
    prompt, schema = gemma.prompts[0]
    assert cast.get("asha").description in prompt
    assert schema["properties"]["lines"]["items"]["properties"]["speaker"]["enum"] == ["asha", "kabir"]
    with pytest.raises(ValueError):
        story.write("x", ["asha", "asha"], gemma)
    with pytest.raises(RuntimeError, match="invalid story"):
        story.build({"title": "x", "lines": [], "shots": []}, ["asha"])
    long = {**RAW, "lines": [{"speaker": "asha", "text": "word " * 40 + "."}] * 4}
    with pytest.raises(RuntimeError, match="too long"):
        story.build(long, ["asha", "kabir"])


def test_story_endpoint_uses_the_story_model_and_falls_back(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from app.api import stories as api_stories
    from app.config import settings

    used, unloaded = [], []

    class Client(Gemma):
        model = "gemma"

        def __init__(self, url=None, model=None):
            super().__init__(RAW)
            self.model = model or "gemma"

        def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
            used.append(self.model)
            if self.model == "missing:1b":
                raise RuntimeError("Ollama 404: model 'missing:1b' not found")
            return self.raw

        def unload(self):
            unloaded.append(self.model)

    monkeypatch.setattr(api_stories, "OllamaClient", Client)
    client = TestClient(main.create_app(start_worker=False, llm_factory=Client))
    monkeypatch.setattr(settings, "story_model", "qwen3:8b")
    assert client.post("/api/script-shorts/story", json={"brief": "passwords", "cast": ["asha", "kabir"]}).json()[
        "title"] == "The sticky note"
    assert set(used) == {"qwen3:8b"} and "qwen3:8b" in unloaded  # (a short story is asked for once more)
    monkeypatch.setattr(settings, "story_model", "missing:1b")
    assert client.post("/api/script-shorts/story", json={"brief": "x", "cast": ["asha", "kabir"]}).status_code == 200
    assert "missing:1b" in used and used[-1] == "gemma"  # not installed: Gemma writes it


def test_a_short_story_is_asked_for_again():
    short = {**RAW, "lines": [{"speaker": "asha", "text": "Kabir, your password is weak."},
                              {"speaker": "kabir", "text": "Fine, I will change it."}]}

    class Twice(Gemma):
        def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
            self.prompts.append((prompt, schema))
            return short if len(self.prompts) == 1 else RAW

    gemma = Twice(None)
    assert story.write("passwords", ["asha", "kabir"], gemma)["words"] == story.build(RAW, ["asha", "kabir"])["words"]
    written = [prompt for prompt, schema in gemma.prompts if "lines" in schema["properties"]]
    assert len(written) == 3 and "add exactly 10 more (so 12 lines in total)" in written[1]  # asked twice more


def test_markdown_emphasis_is_stripped_from_lines():
    raw = {**RAW, "lines": [{"speaker": "asha", "text": "I waited *for* it, _Kabir_."},
                            {"speaker": "kabir", "text": "Then **take** it."}]}
    assert story.build(raw, ["asha", "kabir"])["text"] == "I waited for it, Kabir.\nThen take it."


def test_two_shots_keep_both_people_in_speaking_order():
    plan = [Shot.model_validate(shot) for shot in story.build(RAW, ["kabir", "asha"], two_shots=True)["shots"]]
    assert (plan[0].kind, plan[0].cast, plan[0].speaker) == ("two_shot", ["asha", "kabir"], None)  # Asha speaks first


def test_a_draft_that_misses_the_brief_or_repeats_itself_is_rewritten():
    """Rhyme Time: asked to end with Tiko rhyming and the dog flipping, the draft did neither and looped a line."""
    looping = {**RAW, "lines": RAW["lines"] + [{"speaker": "asha", "text": "Anyone who walks past can read it."}] * 2
               + [{"speaker": "kabir", "text": f"Line {i} keeps the scene going on."} for i in range(4)]}
    fixed = {**RAW, "lines": RAW["lines"] + [{"speaker": "kabir", "text": f"Then I change it now, take {i}."}
                                             for i in range(6)]}

    class Writer(Gemma):
        drafts = [looping, fixed]

        def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
            self.prompts.append((prompt, schema))
            if "beats" in schema["properties"]:  # the brief check
                ending = "take 5" in prompt
                return {"beats": [{"event": "Kabir spots the note", "happens": True},
                                  {"event": "Kabir changes his password", "happens": ending}]}
            return self.drafts.pop(0)

    writer = Writer(None)
    result = story.write("Kabir changes his password at the end", ["asha", "kabir"], writer)
    stories = [prompt for prompt, schema in writer.prompts if "lines" in schema["properties"]]
    assert len(stories) == 2 and "Follow the brief" in stories[0]
    assert "Kabir changes his password" in stories[1] and "repeated lines" in stories[1]  # told what went wrong
    assert result["missing"] == [] and result["repeats"] == [] and "take 5" in result["text"]


def test_repeats_and_a_broken_check_never_block_a_story():
    assert story.repeats("You are not the one.\nWhy?\nyou are NOT the one!") == ["you are NOT the one!"]
    assert story.repeats("Yes.\nNo.\nYes.") == []  # one-word answers may come back

    class Broken:
        def chat_json(self, *args, **kwargs):
            raise RuntimeError("Ollama is down")

    assert story.missing_beats("brief", "a line", Broken()) == []


def test_a_reversed_ending_is_caught_even_when_every_event_happens():
    """Cake Chaos: every event was in the dialogue, but it ended on cleaning up instead of Tiko holding the cake."""
    class Checker:
        def chat_json(self, prompt, schema, **kwargs):
            assert "LAST two lines" not in prompt and "last two lines" in prompt
            return {"beats": [{"event": "flour everywhere", "happens": True},
                              {"event": "they clean up", "happens": True}],
                    "ending": {"event": "Tiko holds the lopsided cake", "in_last_lines": False}, "in_order": False}

    missing = story.missing_beats("brief", "A.\nB.\nC.", Checker())
    assert any("Tiko holds the lopsided cake" in item and "LAST two lines" in item for item in missing)
    assert any("order" in item for item in missing)



def test_the_brief_ending_object_is_shown_and_held_in_the_last_shot():
    """Cake Chaos ended without the cake on screen: the ending's object goes into the last shot, held by the
    character the ending names."""
    class Checker:
        def chat_json(self, prompt, schema, **kwargs):
            assert schema["properties"]["ending"]["required"] == ["event", "object", "in_last_lines"]
            return {"beats": [], "ending": {"event": "Tiko holds the lopsided cake", "in_last_lines": True,
                                            "object": "**the lopsided cake**"}, "in_order": True}

    brief = "Zara and Tiko bake. It ends with Tiko proudly holding the lopsided cake."
    missing, ending = story.check_brief(brief, "A.\nB.", Checker())
    assert missing == [] and ending == {"object": "**the lopsided cake**", "event": "Tiko holds the lopsided cake"}
    result = {"shots": [{"kind": "wide", "cast": ["zara", "tiko"], "action": "they mix batter", "props": ["the cake"]},
                        {"kind": "two_shot", "cast": ["zara", "tiko"], "action": "Zara laughs", "props": []}]}
    story.ensure_ending(result, ending, brief, ["zara", "tiko"])
    last = result["shots"][-1]
    assert last["props"] == ["the cake"]  # the story's own phrase for it
    assert last["action"].endswith("Tiko holds the cake")
    from app.pipeline import looks

    assert looks.held(Shot.model_validate(last), {"zara": "Zara", "tiko": "Tiko"}) == {"tiko": "the cake"}
    again = story.ensure_ending(result, ending, brief, ["zara", "tiko"])  # already held: not said twice
    assert again["shots"][-1]["action"].count("holds") == 1
    unsaid = {"shots": [{"kind": "wide", "cast": ["zara"], "action": "Zara waves", "props": []}]}
    story.ensure_ending(unsaid, {"object": "a golden trophy", "event": ""}, brief, ["zara"])
    assert unsaid["shots"][0]["props"] == []  # an object the brief never mentions is not added


def test_moods_follow_the_split_lines_and_become_shot_faces():
    from app.pipeline import expressions

    raw = {**RAW, "lines": [{"speaker": "asha", "text": "Wait. Is that your password?", "mood": "surprised"},
                            {"speaker": "kabir", "text": "Obviously.", "mood": "wink"},
                            {"speaker": "asha", "text": "Anyone can read it."},
                            {"speaker": "kabir", "text": "Fine, a manager it is.", "mood": "grumpy"}]}
    result = story.build(raw, ["asha", "kabir"])
    assert result["moods"] == ["surprised", "surprised", "wink", "neutral", "neutral"]  # split line: both parts
    assert set(story.MOODS) - {"neutral"} <= set(expressions.PRESETS)
    plan = [Shot(kind="close_up", cast=["asha"], speaker="asha"), Shot(kind="reaction", cast=["asha"]),
            Shot(kind="two_shot", cast=["asha", "kabir"]), Shot(kind="close_up", cast=["kabir"], speaker="kabir",
                                                                 expressions={"kabir": "sad"})]
    faces = [s.expressions for s in story.assign_expressions(plan, [0, 2, 3, 2], result["speakers"],
                                                               ["surprised", "surprised", "wink", "neutral", "x"])]
    # speaker makes the line's face; the listener reacts to Kabir's wink (happy); a silent two-shot on a neutral
    # line stays; a face chosen by hand is kept
    assert faces == [{"asha": "surprised"}, {"asha": "happy"}, {}, {"kabir": "sad"}]
    with pytest.raises(ValueError):
        Shot(kind="close_up", cast=["asha"], expressions={"kabir": "happy"})


def test_the_length_comes_from_the_form_the_brief_or_the_default():
    assert story.target_seconds("anything", 30) == 30 and story.target_seconds("x", 90) == story.SECONDS_RANGE[1]
    assert story.target_seconds("Comedy, about 20 seconds, 10 short lines.") == 20
    assert story.target_seconds("a 15-second ad") == 15 and story.target_seconds("a 30 s scene") == 30
    assert story.target_seconds("10 short lines, 3 cats") == story.settings.story_seconds  # no length in it


def test_the_estimate_matches_the_measured_story():
    """"The Cake That Wasn't": 19 short lines, 61 words, 9 turn pauses + the lead-in → 29.2 s measured."""
    lines = ["I beat the eggs.", "They're slow.", "You don't beat eggs.", "You stir.", "They were tired.",
             "I gave them a race.", "You won?", "They're scrambled.", "Let it rest.", "I tucked it in.",
             "You gave it a blanket?", "It's baking.", "I whispered goodnight.", "It's asleep.", "It's a cake.",
             "It doesn't sleep.", "But it's soft.", "It's warm.", "It's the best cake I've ever had."]
    assert abs(story.estimate_seconds(lines, {i: 0.5 for i in range(9)}, 1.5) - 29.2) < 1.0
    lines_20, words_20 = story.budget(20, 2)
    assert 8 <= lines_20 <= 11 and words_20 == lines_20 * story.WORDS_PER_LINE


def test_a_draft_over_the_length_is_cut_with_a_line_count(monkeypatch):
    from app.pipeline import visuals

    # build() keeps two-shots (and their lead-in) only with the face adapter installed: pin it, as CI has none
    monkeypatch.setattr(visuals, "identity_setup", lambda: "not installed")
    rambling = {**RAW, "lines": [{"speaker": "asha" if i % 2 else "kabir", "text": f"Line {i} of the scene."}
                                 for i in range(24)]}
    # 10 lines x 5 words + turn pauses ≈ 19.4 s: inside the 15 % slack with or without a lead-in
    good = {**RAW, "lines": [{"speaker": "asha" if i % 2 else "kabir", "text": f"Line {i} of the scene."}
                             for i in range(10)]}

    class Long(Gemma):
        drafts = [rambling, good]

        def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
            self.prompts.append((prompt, schema))
            if "beats" in schema["properties"]:
                return {"beats": []}
            return self.drafts.pop(0)

    writer = Long(None)
    result = story.write("Kabir's password, about 20 seconds", ["asha", "kabir"], writer)
    stories = [prompt for prompt, schema in writer.prompts if "lines" in schema["properties"]]
    assert "Write a 20-second dialogue scene" in stories[0]
    assert len(stories) == 2 and "with 24 lines but must run about 20" in stories[1]
    assert result["target_seconds"] == 20 and abs(result["seconds"] - 20) <= 3


def test_props_are_kept_only_when_the_story_is_about_them():
    text = "Bolt beats the eggs. You stir them. The cake is lopsided."
    assert story.grounded(["a small mixing bowl of eggs", "a crystal vase", "a lopsided birthday cake"], text) == [
        "a small mixing bowl of eggs", "a lopsided birthday cake"]
    raw = {**RAW, "shots": [{**RAW["shots"][0], "props": ["a laptop with a sticky note", "a golden trophy"]}]}
    plan = story.build(raw, ["asha", "kabir"], two_shots=True)["shots"]
    assert plan[0]["props"] == ["a laptop with a sticky note"]  # the trophy is never mentioned


def test_a_shot_gets_the_story_props_its_action_names():
    plan = [Shot(kind="two_shot", cast=["asha", "kabir"], action="Bolt stands, holding a bowl of eggs"),
            Shot(kind="close_up", cast=["asha"], action="stirring", props=["a bowl of eggs"]),
            Shot(kind="close_up", cast=["kabir"], action="looks at the cake", props=["a tiny blanket"])]
    filled = story.fill_props(plan)
    assert filled[0].props == ["a bowl of eggs"]
    assert filled[1].props == ["a bowl of eggs"] and filled[2].props == ["a tiny blanket"]  # no cake: never drawn


def test_a_prop_on_a_character_is_a_state_not_an_object():
    text = "The pancake lands on Tiko's head. The robot arm flips it."
    assert story.grounded(["the robot arm", "a pancake on Tiko's head"], text, ("Tiko", "Zara")) == ["the robot arm"]


def test_one_object_is_one_prop_for_the_whole_story():
    """"Cake Surprise" (2026-12-06) drew two cakes: the writer spelled the same cake two ways."""
    plan = [Shot(kind="two_shot", cast=["tiko", "zara"], action="Tiko holds a cake",
                 props=["a lopsided birthday cake with pink frosting",
                        "a lopsided birthday and cake with pink frosting"]),
            Shot(kind="close_up", cast=["zara"], action="Zara looks at the cake",
                 props=["a lopsided birthday and cake with pink frosting"]),
            Shot(kind="close_up", cast=["zara"], action="Zara points", props=["the cake under a tiny blanket"])]
    out = story.same_props(plan)
    assert out[0].props == ["a lopsided birthday cake with pink frosting"]
    assert out[1].props == ["a lopsided birthday cake with pink frosting"]
    assert out[2].props == ["the cake under a tiny blanket"]  # a changed state stays its own prop


def test_the_ending_survives_coverage():
    """Coverage rebuilt Cake Surprise's last shots as "talking to / listening to" close-ups: Tiko never held up the
    cake. show_ending puts it in his hands in the last shots he is in."""
    cake = "a lopsided birthday cake with pink frosting"
    plan = [Shot(kind="close_up", cast=["zara"], speaker="zara", action="talking to Tiko", props=[cake]),
            Shot(kind="reaction", cast=["tiko"], action="listening to Zara, reacting", props=[cake]),
            Shot(kind="close_up", cast=["tiko"], speaker="tiko", action="listening to Zara, reacting", props=[cake])]
    brief = "Tiko secretly bakes a birthday cake. Zara laughs, and Tiko proudly holds up the lopsided cake."
    ending = {"object": "the lopsided cake", "event": "Tiko proudly holds up the lopsided cake"}
    names = {"zara": "Zara", "tiko": "Tiko"}
    out = story.show_ending(plan, ending, brief, names)
    from app.pipeline import looks

    assert out[0] is plan[0]  # outside the last two shots
    assert [looks.held(shot, names) for shot in out[1:]] == [{"tiko": cake}, {"tiko": cake}]
    assert story.show_ending(out, ending, brief, names) == out  # already held: unchanged
    # the holder is not in the last shots: the object is still on screen at the end
    alone = story.show_ending(plan[:1], ending, brief, names)
    assert alone[0].props == [cake] and "holds" not in alone[0].action
    assert story.show_ending(plan, {}, "Zara and Tiko laugh together.", names) is plan  # no object at the end


def test_a_field_name_echoed_back_is_no_ending():
    """With the object an optional top-level field, qwen3:8b left it out and answered ending.event = "ending_object"
    on every cake draft. The object now sits in the required ending; a field name given back counts as nothing."""
    class Checker:
        def __init__(self, ending):
            self.ending = ending

        def chat_json(self, prompt, schema, **kwargs):
            return {"beats": [], "ending": self.ending, "in_order": True}

    brief = "Tiko bakes a cake. Tiko proudly holds up the lopsided cake."
    _, ending = story.check_brief(brief, "A.\nB.", Checker({"event": "ending_object", "object": "object",
                                                              "in_last_lines": True}))
    assert ending == {"object": "", "event": ""}
    missing, ending = story.check_brief(brief, "A.\nB.", Checker({"event": " Ending Object. ", "object": "none",
                                                                    "in_last_lines": False}))
    assert ending == {"object": "", "event": ""} and missing == []  # no "the ending (ending_object)" rewrite note
    _, ending = story.check_brief(brief, "A.\nB.", Checker("the cake"))  # malformed ending: nothing, no crash
    assert ending == {"object": "", "event": ""}


def test_the_ending_comes_from_the_brief_when_the_checker_gives_no_object():
    """"The Cake Trap": check_brief returned {"object": "", "event": "ending_object"}."""
    cake = "a lopsided birthday cake with pink frosting"
    plan = [Shot(kind="close_up", cast=["zara"], speaker="zara", action="talking to Tiko", props=[cake]),
            Shot(kind="close_up", cast=["tiko"], speaker="tiko", action="talking to Zara", props=[cake])]
    brief = ("Tiko secretly bakes a birthday cake for Zara in the kitchen; flour gets everywhere. Zara walks in, "
             "laughs, and Tiko proudly holds up the lopsided cake.")
    names = {"zara": "Zara", "tiko": "Tiko"}  # Zara is named first: the holder is the one before the verb
    out = story.show_ending(plan, {"object": "", "event": "ending_object"}, brief, names)
    from app.pipeline import looks

    assert looks.held(out[1], names) == {"tiko": cake} and out[0] is plan[0]


def test_a_short_draft_with_enough_lines_is_asked_for_fuller_lines(monkeypatch):
    """The cake drafts (2026-12-07): 9-10 lines of 3-4 words, estimated 16.5-18 s for 20, kept inside a ±3 s window
    and ran 14.8-17.3 s. Under the target by more than SHORT_SLACK → written again with N more (and fuller) lines."""
    from app.pipeline import visuals

    monkeypatch.setattr(visuals, "identity_setup", lambda: "not installed")
    terse = {**RAW, "lines": [{"speaker": "asha" if i % 2 else "kabir", "text": "You did it?"} for i in range(10)]}
    good = {**RAW, "lines": [{"speaker": "asha" if i % 2 else "kabir", "text": f"Line {i} of the scene."}
                             for i in range(10)]}

    class Short(Gemma):
        drafts = [terse, good]

        def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
            self.prompts.append((prompt, schema))
            if "beats" in schema["properties"]:
                return {"beats": []}
            return self.drafts.pop(0)

    writer = Short(None)
    result = story.write("Kabir's password, about 20 seconds", ["asha", "kabir"], writer)
    stories = [prompt for prompt, schema in writer.prompts if "lines" in schema["properties"]]
    assert len(stories) == 2 and "add exactly" in stories[1] and "make them fuller" in stories[1]
    assert result["seconds"] >= 20 - story.SHORT_SLACK
