"""Character Studio: consent, photo checks, colour correction, the likeness dial and the final design (GPU faked)."""
import io
import uuid

import numpy as np
import pytest
from PIL import Image

from app.config import settings
from app.models import CastMember
from app.pipeline import cast, characters, composite, visuals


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
    from app.pipeline import cutout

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
    from app.pipeline import chatterbox, kokoro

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

    from app.pipeline import broll, character_studio, composite, talking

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
