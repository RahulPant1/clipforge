"""Shot spec: validation, prompts, plan checks, QA inputs, older drafts, API and storyboard jobs."""
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from app.models import Shot, StoryboardScene
from app.pipeline import cast, shots, visuals


def image() -> str:
    ident = uuid.uuid4().hex
    visuals._root().mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (48, 64), "grey").save(visuals._root() / f"{ident}.png")
    return ident


def test_shot_validation():
    with pytest.raises(ValidationError, match="speaker must be one of"):
        Shot(kind="close_up", cast=["asha"], speaker="vikram")
    with pytest.raises(ValidationError, match="once per shot"):
        Shot(kind="two_shot", cast=["asha", "asha"])


def test_prompt_puts_framing_look_and_fixed_traits_together():
    shot = Shot(kind="close_up", cast=["asha"], speaker="asha", look="screen_left",
                location="a small kitchen at night", action="holding a brass key")
    text = shots.prompt(shot)
    assert text.startswith(cast.styles()["photo"])
    assert "close-up shot, head and shoulders, Asha speaking, looking toward screen left, holding a brass key, " \
           "in a small kitchen at night. Featuring Asha: " + cast.get("asha").description in text
    reaction = shots.action_text(Shot(kind="reaction", cast=["vikram"], speaker="vikram"))
    assert "Vikram listening" in reaction


def test_visual_prompt_sends_the_human_portrait_to_the_face_adapter(monkeypatch):
    portrait = image()
    monkeypatch.setattr(cast, "reference", lambda ids: portrait if ids else None)
    human = shots.visual_prompt(Shot(kind="close_up", cast=["asha"], action="crossing a road"), seed=5)
    assert human.identity_image == portrait and human.reference_image is None  # never img2img from the portrait
    pair = shots.visual_prompt(Shot(kind="two_shot", cast=["asha", "kabir"]))
    assert pair.identity_image is None  # one identity per image: it put Asha's face on both people
    animated = shots.visual_prompt(Shot(kind="wide", cast=["nori", "ott"], action="splashing in puddles"))
    assert animated.identity_image is None and animated.reference_image is None
    own = image()
    assert shots.visual_prompt(Shot(kind="close_up", cast=["mei"]), reference_image=own).reference_image == own
    assert shots.visual_prompt(Shot(kind="insert", action="a key on a table")).identity_image is None


def test_plan_checks():
    plan = [Shot(kind="close_up", cast=["asha"], speaker="asha", look="screen_left"),
            Shot(kind="close_up", cast=["vikram"], speaker="vikram", look="screen_left"),
            Shot(kind="reaction"), Shot(kind="two_shot", cast=["mei"]), Shot(cast=["ghost"]), None]
    problems = shots.check(plan)
    assert any("Shots 1 and 2" in p and "face each other" in p for p in problems)
    assert any("Shot 3: a reaction needs a character" in p for p in problems)
    assert any("Shot 4: a two-shot needs two characters" in p for p in problems)
    assert any("Shot 5: unknown character ghost" in p for p in problems)
    fixed = [plan[0], plan[1].model_copy(update={"look": "screen_right"})]
    assert shots.check(fixed) == []


def test_qa_inputs_map_kinds_looks_and_keyframes():
    keyframe = image()
    plan = [Shot(kind="establishing", render="ltx"), Shot(kind="close_up", cast=["asha"], speaker="asha",
                                                         look="screen_right", render="lip_sync"),
            Shot(kind="reaction", cast=["vikram"], look="camera", render="ltx", reference_image=keyframe),
            Shot(kind="insert", render="still"), None]
    kinds, looks, references = shots.qa_inputs(plan)
    assert kinds == ["ai", "speaking", "ai_reaction", "still", "any"]  # LTX shots use the AI motion bands
    assert looks == [None, "screen_right", None, None, None]  # "camera" has no side to check
    assert references[2] == visuals.image_path(keyframe) and references.count(None) == 4


def test_older_scenes_read_as_untyped_inserts():
    old = StoryboardScene(line=0, prompt="a lighthouse at dusk", motion="still")
    assert shots.from_scene(old) == Shot(kind="insert", action="a lighthouse at dusk", render="still")
    typed = StoryboardScene(line=1, prompt="", shot=Shot(kind="wide", cast=["pip"]))
    assert shots.from_scene(typed).cast == ["pip"]


def test_api_lists_cast_and_checks_a_plan(monkeypatch):
    from app.main import create_app

    client = TestClient(create_app(start_worker=False))
    listed = client.get("/api/cast").json()
    assert {"asha", "bolt"} <= {item["id"] for item in listed["items"]} and "photo" in listed["styles"]
    saved = client.put("/api/cast/ravi", json={"id": "ravi", "name": "Ravi", "description": "curly hair"})
    assert saved.status_code == 200 and not saved.json()["starter"]
    assert client.put("/api/cast/ravi", json={"id": "other", "name": "X", "description": "y"}).status_code == 400
    checked = client.post("/api/script-shorts/shots/check", json=[
        {"kind": "close_up", "cast": ["ravi"], "speaker": "ravi"}, None]).json()
    assert checked["problems"] == [] and "Featuring Ravi: curly hair" in checked["prompts"][0]
    assert checked["prompts"][1] is None
    assert client.post("/api/cast/build", json=["nobody"]).status_code == 400


def test_storyboard_job_uses_the_shot_and_the_cast_portrait(monkeypatch):
    import time

    from app.models import ScriptShortDraft
    from app.pipeline import script_short
    from app.pipeline.storyboard_jobs import StoryboardJobs

    portrait = image()
    monkeypatch.setattr(cast, "reference", lambda ids: portrait if ids else None)
    draft = script_short.save_draft(ScriptShortDraft(storyboard=[
        {"line": 0, "prompt": "old prompt", "shot": {"kind": "close_up", "cast": ["mei"], "speaker": "mei"}},
        {"line": 1, "prompt": "A rainy street"},
    ]))
    seen = []

    def generate(items, *, progress, judge=None, attempts=1):
        seen.extend(items)
        for index in range(len(items)):
            result = {"id": image()}
            progress(index, {**result, **judge(index, result)} if judge else result)

    monkeypatch.setattr(visuals, "generate", generate)
    jobs = StoryboardJobs()
    jobs.submit(draft["id"], [0, 1], lambda fn: fn())
    for _ in range(200):
        if jobs.get(draft["id"])["status"] == "ready":
            break
        time.sleep(0.01)
    assert "Mei speaking" in seen[0].prompt and cast.get("mei").description in seen[0].prompt
    assert seen[0].identity_image == portrait and seen[0].reference_image is None
    assert seen[1].prompt == "A rainy street" and seen[1].reference_image is None


def test_match_eyeline_mirrors_a_still_turned_the_wrong_way(monkeypatch):
    still = image()
    left = Shot(kind="close_up", cast=["asha"], speaker="asha", look="screen_left")
    monkeypatch.setattr(shots, "head_turn", lambda path: 0.2)  # turned toward image-right
    mirrored, turn, flipped = shots.match_eyeline(still, left)
    assert flipped and turn == 0.2 and mirrored != still and visuals.image_path(mirrored).is_file()
    assert shots.match_eyeline(still, left.model_copy(update={"look": "screen_right"}))[0] == still
    monkeypatch.setattr(shots, "head_turn", lambda path: 0.01)  # facing the camera: a mirror would not help
    assert shots.match_eyeline(still, left) == (still, 0.01, False)
    assert shots.match_eyeline(still, Shot(kind="wide")) == (still, None, False)


def test_portraits_cover_human_cast_with_references(monkeypatch):
    portrait = image()
    monkeypatch.setattr(cast, "get", lambda ident: cast.CastMember(
        id=ident, name=ident, kind="animated" if ident == "bolt" else "human", description="x",
        images=[portrait] if ident != "mei" else []))
    found = shots.portraits(Shot(kind="two_shot", cast=["asha", "bolt", "mei"]))
    assert found == {"asha": visuals.image_path(portrait)}  # animated and reference-less cast are skipped
    assert shots.portraits(Shot(kind="insert")) is None and shots.portraits(None) is None


def test_judge_combines_cast_face_and_eyeline(monkeypatch):
    from app.pipeline import face_id

    still = image()
    portrait = image()
    monkeypatch.setattr(shots, "portraits", lambda shot: {"asha": visuals.image_path(portrait)} if shot.cast else None)
    monkeypatch.setattr(face_id, "available", lambda: True)
    shot = Shot(kind="close_up", cast=["asha"], speaker="asha", look="screen_right")
    monkeypatch.setattr(face_id, "image_match", lambda path, expected, size=None: ({"asha": 0.62}, True))
    monkeypatch.setattr(shots, "head_turn", lambda path: 0.2)
    verdict = shots.judge(still, shot)
    assert verdict["passed"] and verdict["id"] == still and verdict["score"] == pytest.approx(0.82)
    monkeypatch.setattr(shots, "head_turn", lambda path: -0.2)  # wrong way: mirrored, then it passes
    mirrored = shots.judge(still, shot)
    assert mirrored["passed"] and mirrored["id"] != still and mirrored["checks"]["turn"] == 0.2
    monkeypatch.setattr(shots, "head_turn", lambda path: 0.01)  # facing the camera: retry
    assert not shots.judge(still, shot)["passed"]
    monkeypatch.setattr(face_id, "image_match", lambda path, expected, size=None: ({"asha": 0.41}, False))
    monkeypatch.setattr(shots, "head_turn", lambda path: 0.2)
    assert not shots.judge(still, shot)["passed"]  # someone else's face
    monkeypatch.setattr(shots, "head_turn", lambda path: None)  # no face at all in a close-up
    monkeypatch.setattr(face_id, "image_match", lambda path, expected, size=None: ({"asha": 0.0}, False))
    assert not shots.judge(still, shot)["passed"]
    assert shots.judge(still, Shot(kind="wide", action="a street"))["passed"]  # nothing to check


def test_two_shot_sends_one_face_reference_per_person_in_screen_order(monkeypatch):
    portraits = {"asha": image(), "kabir": image()}
    monkeypatch.setattr(cast, "reference", lambda ids: portraits.get(ids[0]) if ids else None)
    shot = Shot(kind="two_shot", cast=["asha", "kabir"], location="a kitchen")
    request = shots.visual_prompt(shot)
    assert request.identity_image is None and [f.portrait for f in request.faces] == [portraits["asha"],
                                                                                    portraits["kabir"]]
    assert "Asha on the left, Kabir on the right" in request.prompt
    assert cast.get("kabir").description in request.faces[1].prompt
    assert shots.visual_prompt(Shot(kind="two_shot", cast=["asha", "bolt"])).faces == []  # animated: no face pass


def test_ai_motion_shots_get_their_own_motion_bands():
    from app.pipeline import shot_qa

    talking = Shot(kind="close_up", cast=["asha"], speaker="asha", render="ltx")
    assert shots.qa_kind(talking) == "ai_speaking"
    assert shots.qa_kind(Shot(kind="reaction", cast=["asha"], render="ltx")) == "ai_reaction"
    assert shots.qa_kind(Shot(kind="wide", cast=["asha"], render="ltx")) == "ai"
    assert shots.qa_kind(talking.model_copy(update={"render": "pan_zoom"})) == "speaking"  # unchanged elsewhere
    low, high = shot_qa.MOTION["ai_speaking"]
    assert low <= 8.3 <= high and low > 0  # a measured head turn passes; a frozen clip still fails


def test_design_characters_have_no_eyeline_check():
    _, looks, _ = shots.qa_inputs([Shot(kind="close_up", cast=["zara"], speaker="zara", look="screen_right"),
                                   Shot(kind="close_up", cast=["asha"], speaker="asha", look="screen_right")])
    assert looks == [None, "screen_right"]  # composed designs: set by mirroring, not measured


def test_storyboard_scenes_with_design_characters_are_composed_on_a_shared_set(monkeypatch):
    """Content Studio uses the same character pipeline as Stories: design scenes composed, the set kept for later
    generations of the same draft; other scenes keep text-to-image."""
    import time

    from app.models import ScriptShortDraft
    from app.pipeline import composite, script_short
    from app.pipeline.storyboard_jobs import StoryboardJobs

    draft = script_short.save_draft(ScriptShortDraft(storyboard=[
        {"line": 0, "prompt": "Zara in her workshop",
         "shot": {"kind": "close_up", "cast": ["zara"], "location": "workshop"}},
        {"line": 1, "prompt": "A rainy street"},
    ]))
    monkeypatch.setattr(composite, "is_design_shot", lambda shot: shot.cast == ["zara"])
    composed, drawn = [], []

    def shot_images(plan, prompts, *, aspect, seed, sets):
        composed.append([shot.cast for shot in plan])
        sets.setdefault("workshop", "f" * 32)
        return [{"id": image(), "mouths": {}, "boxes": {}} for _ in plan]

    def generate(items, *, progress, judge=None, attempts=1):
        drawn.extend(item.prompt for item in items)
        out = []
        for index in range(len(items)):
            out.append({"id": image()})
            progress(index, out[-1])
        return out

    monkeypatch.setattr(composite, "shot_images", shot_images)
    monkeypatch.setattr(visuals, "generate", generate)
    jobs = StoryboardJobs()
    for _ in range(2):
        jobs.submit(draft["id"], [0, 1], lambda fn: fn())
        for _ in range(200):
            if jobs.get(draft["id"])["status"] == "ready":
                break
            time.sleep(0.01)
    record = jobs.get(draft["id"])
    assert composed == [[["zara"]], [["zara"]]] and drawn == ["A rainy street", "A rainy street"]
    assert all(scene["status"] == "ready" and scene["image_id"] for scene in record["scenes"])
    assert record["sets"] == {"workshop": "f" * 32}  # kept across generations of this draft
