"""Character Studio: consent, photo checks, colour correction, the likeness dial and the final design (GPU faked)."""
import io
import uuid

import numpy as np
import pytest
from PIL import Image

from app.config import settings
from app.create import cast, character_studio, characters, composite, visuals
from app.models import CastMember


def photo_bytes(colour=(200, 160, 120), size=(600, 800)) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", size, colour).save(data, format="JPEG")
    return data.getvalue()


def fake_face(monkeypatch, share=0.3, turn=0.0, faces=1, sharp=200.0):
    """YuNet stand-in: `faces` faces, the first `share` of the photo height, head turn `turn`."""
    def detect(image):
        width, height = image.size
        h = share * height
        out = []
        for index in range(faces):
            x, y = width * (0.3 + 0.3 * index), height * 0.1
            eye_l, eye_r = x + h * 0.3, x + h * 0.7
            nose = (eye_l + eye_r) / 2 + turn * (eye_r - eye_l)
            out.append(np.array([x, y, h, h, eye_l, y + h * 0.4, eye_r, y + h * 0.4, nose, y + h * 0.6,
                                 eye_l, y + h * 0.8, eye_r, y + h * 0.8, 0.95], np.float32))
        return out

    monkeypatch.setattr(characters, "_faces", detect)
    import cv2

    monkeypatch.setattr(cv2, "Laplacian", lambda crop, depth: np.full(crop.shape, sharp ** 0.5) *
                        np.where(np.indices(crop.shape).sum(axis=0) % 2, 1, -1))


def test_white_balance_pulls_a_warm_cast_toward_neutral():
    warm = Image.new("RGB", (40, 40), (220, 170, 110))
    r, g, b = np.asarray(characters.white_balance(warm), float).reshape(-1, 3).mean(axis=0)
    assert r - b < (220 - 110) * 0.5  # most of the cast removed, not all (strength 0.7)


def test_photo_checks_flag_what_would_hurt_the_likeness(monkeypatch):
    fake_face(monkeypatch, share=0.3)
    good = characters.check_photo(Image.new("RGB", (600, 800)))
    assert good["usable"] and good["kind"] == "face" and not good["warnings"]
    fake_face(monkeypatch, share=0.05, turn=0.5)
    joined = " ".join(characters.check_photo(Image.new("RGB", (600, 800)))["warnings"])
    assert "small" in joined and "turned" in joined and "More than one person" not in joined
    fake_face(monkeypatch, faces=2)  # two people of the same size
    assert "More than one person" in " ".join(characters.check_photo(Image.new("RGB", (600, 800)))["warnings"])
    monkeypatch.setattr(characters, "_faces", lambda image: [])
    assert not characters.check_photo(Image.new("RGB", (60, 80)))["usable"]


def test_a_person_needs_consent_and_deleting_removes_everything(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    fake_face(monkeypatch)
    with pytest.raises(ValueError, match="agreed"):
        characters.create_person("Rahul", [("a.jpg", photo_bytes())], consent=False)
    person = characters.create_person("Rahul", [("a.jpg", photo_bytes())], consent=True)
    assert person["consent_at"] and (tmp_path / "people" / person["id"] / "photos" / "photo_1.jpg").is_file()
    assert characters.people()[0]["id"] == person["id"]
    characters.delete_person(person["id"])
    assert not (tmp_path / "people" / person["id"]).exists()
    monkeypatch.setattr(characters, "_faces", lambda image: [])
    with pytest.raises(ValueError, match="clear face"):
        characters.create_person("Nobody", [("a.jpg", photo_bytes())], consent=True)


def test_two_passes_cartoon_draft_then_the_likeness_dial(monkeypatch):
    person = {"description": "man in his 30s, short dark hair, rectangular glasses, olive t-shirt"}
    draft = characters.design_draft(person, seed=5)
    assert "rectangular glasses" in draft.prompt and draft.reference_image is None and draft.identity_image is None
    dial = characters.variant_prompts(person, "d" * 32, "f" * 32, "e" * 32, seed=5)
    assert [p.denoise for p in dial] == list(characters.DIAL) and characters.DIAL == tuple(sorted(characters.DIAL))
    assert all(p.reference_image == "d" * 32 and p.identity_image == "f" * 32 and p.outfit_image == "e" * 32
               for p in dial)  # the cartoon draft is the source; the photo only steers face and outfit
    head_only = characters.variant_prompts(person, "d" * 32, "f" * 32, None, seed=5)
    assert all(p.outfit_image is None for p in head_only)


def test_choosing_a_take_builds_a_design_character(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    fake_face(monkeypatch)
    person = characters.create_person("Rahul", [("a.jpg", photo_bytes())], consent=True)
    ids = []
    for _ in range(3):
        visuals._root().mkdir(parents=True, exist_ok=True)
        ident = uuid.uuid4().hex
        Image.new("RGB", (64, 64)).save(visuals._root() / f"{ident}.png")
        ids.append(ident)
    person.update(description="man, glasses", variants=[{"id": i, "label": "x", "seed": 7 + n} for n, i in
                                                         enumerate(ids)])
    characters._write(person)
    from app.clips import cutout

    def blob(rgb):
        mask = np.zeros(rgb.shape[:2], np.uint8)
        mask[8:56, 16:48] = 255
        return mask

    monkeypatch.setattr(cutout, "_mask", blob)
    built = []
    monkeypatch.setattr(composite, "finish_designs", lambda pairs: built.extend(pairs) or [
        member.model_copy(update={"images": [sheet, "p" * 32]}) for member, sheet in pairs])
    member = characters.choose(person["id"], 1, name="Rahul", voice="kokoro:am_michael", height=0.9)
    assert member.design and member.style == "animated3d" and member.voice == "kokoro:am_michael"
    assert member.id == "rahul" and built[0][1] not in ids  # the take repainted on a flat sheet (clean_sheet)
    assert not any((visuals._root() / f"{i}.png").exists() for i in ids)  # takes discarded; the character owns it
    assert characters.get(person["id"])["variants"] == []
    assert characters.get(person["id"])["character"] == "rahul"


def test_only_your_own_characters_can_be_removed(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with pytest.raises(ValueError):
        cast.remove("tiko")
    cast.save(CastMember(id="mine", name="Mine", kind="animated", description="a small blue robot", design=True))
    cast.remove("mine")
    with pytest.raises(KeyError):
        cast.get("mine")


def wait_task(client, tid):
    import time

    for _ in range(300):
        record = client.get(f"/api/characters/tasks/{tid}").json()
        if record["status"] in ("done", "failed"):
            return record
        time.sleep(0.01)
    raise AssertionError("task did not finish")


def test_character_studio_api_photo_flow(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    fake_face(monkeypatch)
    calls = []
    monkeypatch.setattr(characters, "variants", lambda pid: calls.append(("variants", pid)) or characters.get(pid))
    monkeypatch.setattr(characters, "choose", lambda pid, variant, name, voice, height: CastMember(
        id="rahul", name=name or "Rahul", kind="animated", description="man, glasses", design=True, voice=voice))
    from app.voice import chatterbox, kokoro

    # the voice list comes from installed TTS models: fixed here so CI (no Kokoro/Chatterbox) sees the same
    monkeypatch.setattr(kokoro, "voices", lambda: [{"id": "kokoro:am_michael", "name": "Michael"}])
    monkeypatch.setattr(chatterbox, "voices", lambda: [])
    client = TestClient(create_app(start_worker=False))
    photo = [("files", ("me.jpg", photo_bytes(), "image/jpeg"))]
    refused = client.post("/api/people", data={"name": "Rahul", "consent": "false"}, files=photo)
    assert refused.status_code == 400 and "agreed" in refused.json()["detail"]
    made = client.post("/api/people", data={"name": "Rahul", "consent": "true"}, files=photo)
    assert made.status_code == 201
    pid = made.json()["id"]
    assert client.get(f"/api/people/{pid}/photos/photo_1.jpg").status_code == 200
    assert client.get(f"/api/people/{pid}/photos/..%2Fperson.json").status_code == 404
    edited = client.put(f"/api/people/{pid}/description", json={"description": "man in his 30s, glasses"})
    assert edited.json()["description"] == "man in his 30s, glasses"
    task = client.post(f"/api/people/{pid}/variants")
    assert task.status_code == 202 and wait_task(client, task.json()["id"])["status"] == "done"
    assert calls == [("variants", pid)]
    pick = {"variant": 1, "name": "Ravi", "voice": "kokoro:am_michael"}
    chosen = wait_task(client, client.post(f"/api/people/{pid}/choose", json=pick).json()["id"])
    assert chosen["status"] == "done" and chosen["result"]["name"] == "Ravi"
    listing = client.get("/api/characters").json()
    assert listing["people"][0]["id"] == pid and listing["voices"]
    assert client.delete(f"/api/people/{pid}").status_code == 200
    assert client.get(f"/api/people/{pid}").status_code == 404


def test_studio_tasks_fail_cleanly_and_starters_stay(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    client = TestClient(create_app(start_worker=False))
    failed = wait_task(client, client.post("/api/characters/asha/test-clip").json()["id"])
    assert failed["status"] == "failed" and "no design" in failed["error"]  # asha is a photo-style human
    assert client.delete("/api/characters/tiko").status_code == 400
    assert client.post("/api/characters/nobody/test-clip").status_code == 404
    assert client.get("/api/characters/tiko/test-clip").status_code == 404


def test_talking_test_clip_carries_the_spoken_line(monkeypatch, tmp_path):
    """S2V clips are video only: the studio's test clip gets the line muxed in, so it can be judged by ear too."""
    import subprocess

    from app.create import broll, character_studio, composite, talking

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    member = CastMember(id="zed", name="Zed", kind="animated", description="x", design=True, voice="kokoro:af_heart",
                        images=["a" * 32, "b" * 32])
    monkeypatch.setattr(character_studio, "_design", lambda ident: member)
    monkeypatch.setattr(talking, "setup", lambda: None)
    monkeypatch.setattr(composite, "shot_images", lambda shots, sets, seed: [{"id": "c" * 32}])
    monkeypatch.setattr(character_studio, "speak_line", lambda voice, text, out: subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", str(out)], check=True))
    root = broll.library_root()
    root.mkdir(parents=True, exist_ok=True)

    def speak_many(items, seed):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:d=2", "-pix_fmt", "yuv420p",
                        str(root / "clip.mp4")], check=True)
        return [{"name": "clip.mp4", "asset": "x" * 24}]

    monkeypatch.setattr(talking, "speak_many", speak_many)
    character_studio.test_clip("zed")
    streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                              str(character_studio.test_file("zed"))], capture_output=True, text=True).stdout.split()
    assert streams == ["video", "audio"]
    character_studio.forget("zed")
    assert not character_studio.test_file("zed").exists()


SKIN, HAIR, TOP = (205, 160, 125), (70, 45, 30), (40, 90, 200)


def toon(top):
    sheet = Image.new("RGB", (768, 1024), composite.SHEET)
    from PIL import ImageDraw

    draw = ImageDraw.Draw(sheet)
    draw.rectangle((300, 90, 468, 150), fill=HAIR)
    draw.rectangle((300, 150, 468, 330), fill=SKIN)
    draw.rectangle((250, 330, 518, 950), fill=top)
    return sheet


def test_likeness_reads_skin_hair_and_top_colours(monkeypatch):
    from PIL import ImageDraw

    from app.create import identity

    monkeypatch.setattr(characters, "_faces", lambda image: [])  # cartoon face not found: the head square is used
    monkeypatch.setattr(identity, "similarity", lambda a, b: 0.5)
    photo = Image.new("RGB", (600, 800), (230, 230, 225))
    draw = ImageDraw.Draw(photo)
    draw.rectangle((190, 130, 410, 205), fill=HAIR)
    draw.rectangle((200, 200, 400, 440), fill=SKIN)
    draw.rectangle((150, 440, 450, 800), fill=TOP)
    same = characters.likeness(photo, (200, 200, 200, 240), toon(TOP))
    other = characters.likeness(photo, (200, 200, 200, 240), toon((60, 160, 70)))
    assert same["look"] == 0.5 and same["face"] is None  # no SFace on faces it cannot find
    assert set(same["colours"]) == {"skin", "hair", "top"} and max(same["colours"].values()) < 5
    assert other["colours"]["top"] > 40 and other["colours"]["skin"] < 5
    blank = characters.likeness(photo, (200, 200, 200, 240), Image.new("RGB", (768, 1024), composite.SHEET))
    assert blank == {"look": None, "face": None, "colours": {}}


def test_describe_records_what_the_person_holds(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    fake_face(monkeypatch, share=0.3)
    person = characters.create_person("P", [("a.jpg", photo_bytes())], consent=True)

    class Vision:
        def __init__(self, holding):
            self.holding = holding

        def chat_json(self, prompt, schema, **kwargs):
            assert "holding" in schema["properties"] and kwargs["images"]
            return {"description": "woman in her 30s, slim build, light tan skin, a red jacket",
                    "holding": self.holding}

    characters.describe(person, Vision("a wine glass."))
    assert characters.get(person["id"])["holding"] == "a wine glass"
    characters.describe(characters.get(person["id"]), Vision("none"))
    assert characters.get(person["id"])["holding"] == ""


def test_takes_get_a_likeness_and_a_failed_measure_never_fails_them(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    fake_face(monkeypatch, share=0.3)
    person = characters.create_person("P", [("a.jpg", photo_bytes())], consent=True)
    person = characters._write({**person, "description": "a man in his 40s, short black hair, a blue shirt"})
    made = iter(range(100))

    def generate(prompts, **kwargs):
        out = []
        for _ in prompts:
            ident = uuid.uuid4().hex
            visuals._root().mkdir(parents=True, exist_ok=True)
            toon(TOP).save(visuals._root() / f"{ident}.png")
            out.append({"id": ident, "n": next(made)})
        return out

    monkeypatch.setattr(visuals, "generate", generate)
    monkeypatch.setattr(characters, "sheet_source", lambda person: None)
    monkeypatch.setattr(characters, "_face_crop", lambda person: "f" * 32)
    monkeypatch.setattr(characters, "likeness", lambda photo, box, take: {"look": 0.6, "face": None, "colours": {}})
    takes = characters.variants(person["id"], seed=1)["variants"]
    assert [take["likeness"]["look"] for take in takes] == [0.6, 0.6, 0.6]
    monkeypatch.setattr(characters, "likeness", lambda *args: (_ for _ in ()).throw(RuntimeError("no model")))
    assert all(take["likeness"] is None for take in characters.variants(person["id"], seed=2)["variants"])


def test_description_takes_then_pick_one_and_edit_in_place(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    made, discarded = [], []
    monkeypatch.setattr(visuals, "generate", lambda prompts: made.extend(prompts) or [
        {"id": f"{i + 1:032x}"} for i in range(len(prompts))])
    monkeypatch.setattr(visuals, "discard", discarded.append)
    monkeypatch.setattr(composite, "finish_designs", lambda pairs: [cast.save(member.model_copy(
        update={"images": [sheet]})) for member, sheet in pairs])
    client = TestClient(create_app(start_worker=False))
    body = {"name": "Mira Bot", "description": "a small round robot with big blue eyes and a red scarf"}
    task = wait_task(client, client.post("/api/characters/takes", json=body).json()["id"])
    assert task["status"] == "done" and len(task["result"]["takes"]) == character_studio.TAKES
    seeds = {take["seed"] for take in task["result"]["takes"]}
    assert len(seeds) == character_studio.TAKES  # different seeds, one description
    key = task["result"]["key"]
    assert client.get("/api/characters").json()["takes"][0]["key"] == key
    picked = wait_task(client, client.post(f"/api/characters/takes/{key}/choose", json={"take": 1}).json()["id"])
    assert picked["status"] == "done" and picked["result"]["seed"] == task["result"]["takes"][1]["seed"]
    assert len(discarded) == character_studio.TAKES - 1 and not character_studio.pending_takes()
    ident = picked["result"]["id"]
    edited = client.patch(f"/api/characters/{ident}", json={"name": "Mira", "height": 0.8}).json()
    assert edited["id"] == ident and edited["name"] == "Mira" and edited["height"] == 0.8
    assert client.patch("/api/characters/nobody", json={"name": "x"}).status_code == 404


def test_new_outfit_takes_replace_the_sheet_and_keep_the_id(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    member = cast.save(CastMember(id="mira", name="Mira", kind="animated", description="a round robot", design=True,
                                  seed=7, images=[]))
    member = member.model_copy(update={"images": ["a" * 32, "b" * 32]})
    monkeypatch.setattr(cast, "get", lambda ident: member)
    monkeypatch.setattr(character_studio, "_design", lambda ident: member)
    asked, discarded = [], []
    monkeypatch.setattr(visuals, "generate", lambda prompts: asked.extend(prompts) or [
        {"id": f"{i + 1:032x}"} for i in range(len(prompts))])
    monkeypatch.setattr(visuals, "discard", discarded.append)
    monkeypatch.setattr(characters, "clean_sheet", lambda image: image)
    monkeypatch.setattr(composite, "finish_designs", lambda pairs: [m.model_copy(update={"images": [s]})
                                                                      for m, s in pairs])
    record = character_studio.outfit_takes("mira", "a red scarf")
    assert [p.reference_image for p in asked] == ["a" * 32] * 3 and asked[0].identity_image == "b" * 32
    assert record["replace"] == "mira" and "wearing a red scarf" in record["description"]
    built = character_studio.choose_take(record["key"], 2)
    assert built.id == "mira" and built.images == [record["takes"][2]["id"]] and len(discarded) == 2


def test_make_a_cast_from_a_theme_suggests_then_draws_takes_for_each(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.create import cast_theme
    from app.main import create_app

    class CastLLM:
        def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
            assert "Indian office comedy" in prompt and schema["properties"]["cast"]["minItems"] == 3
            look = "a tall thin man in his fifties, grey moustache, white shirt, blue tie, round glasses"
            return {"cast": [
                {"name": "Bossji", "role": "boss", "look": look, "voice_type": "old man", "personality": "x"},
                {"name": "Bossji", "role": "a duplicate", "look": look, "voice_type": "man", "personality": "x"},
                {"name": "Pinky", "role": "the intern", "look": "short", "voice_type": "girl", "personality": "x"},
                {"name": "Chai Bot", "role": "the tea robot", "look": "a small round silver robot with a teapot "
                 "for a head and blue lights", "voice_type": "robot", "personality": "polite"}]}

        def unload(self):
            pass

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    people = cast_theme.suggest("Indian office comedy", 3, CastLLM())
    assert [p["name"] for p in people] == ["Bossji", "Chai Bot"]  # duplicate and undrawable dropped
    assert people[0]["voice"] == "kokoro:bm_george" and people[1]["height"] == 0.9
    assert cast_theme.suggest("Indian office comedy", 3, CastLLM(), hindi=True)[0]["voice"] == "kokoro:hm_omega"
    monkeypatch.setattr(visuals, "generate", lambda prompts: [{"id": f"{i + 1:032x}"} for i in range(len(prompts))])
    monkeypatch.setattr(visuals, "discard", lambda ident: None)
    client = TestClient(create_app(start_worker=False, llm_factory=CastLLM))
    ideas = wait_task(client, client.post("/api/characters/cast-ideas",
                                          json={"theme": "Indian office comedy", "count": 3}).json()["id"])
    assert ideas["status"] == "done" and len(ideas["result"]) == 2
    body = {"people": ideas["result"], "style": "comic"}
    task = wait_task(client, client.post("/api/characters/cast", json=body).json()["id"])
    assert task["status"] == "done" and len(task["result"]) == 2
    pending = client.get("/api/characters").json()["takes"]
    assert {p["name"] for p in pending} == {"Bossji", "Chai Bot"} and {p["style"] for p in pending} == {"comic"}
    assert client.post("/api/characters/cast", json={**body, "style": "oil"}).status_code == 400
