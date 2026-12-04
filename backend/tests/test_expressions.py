"""Character expressions (LivePortrait faked): face crop, change-gated paste-back, the studio task and the API."""
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.config import settings
from app.models import CastMember
from app.pipeline import character_studio, expressions, face_id, visuals

MEMBER = CastMember(id="zed", name="Zed", kind="animated", description="x", design=True, images=["a" * 32, "b" * 32],
                    mouth=[0.5, 0.6, 0.2])


def noise(size=256, seed=1) -> Image.Image:
    return Image.fromarray(np.random.default_rng(seed).integers(0, 255, (size, size, 3), dtype=np.uint8))


def test_presets_scale_with_strength_and_flag_the_subtle_ones():
    half = expressions.edit_for("laugh", 0.5)
    assert half["controls"]["mouth_open"] == expressions.PRESETS["laugh"]["controls"]["mouth_open"] * 0.5
    assert half["pose"][0] == expressions.PRESETS["laugh"]["pose"][0] * 0.5
    subtle = {p["name"] for p in expressions.presets() if p["subtle"]}
    assert subtle == {"sad", "angry"} and "happy" not in subtle


def test_face_box_uses_yunet_then_the_mouth_mark(monkeypatch):
    portrait = Image.new("RGB", (1000, 1000), "grey")
    monkeypatch.setattr(face_id, "boxes", lambda image: [(400, 300, 200, 220)])
    x0, y0, side = expressions.face_box(portrait, MEMBER)
    assert side == round(220 * expressions.CROP_SCALE) and abs(x0 + side / 2 - 500) <= 1
    assert y0 + side / 2 < 410  # lifted: forehead and hair in the crop
    monkeypatch.setattr(face_id, "boxes", lambda image: [])  # an animal: placed on the marked mouth
    x0, _, side = expressions.face_box(portrait, MEMBER)
    assert abs(x0 + side / 2 - 500) <= 1
    with pytest.raises(ValueError):
        expressions.face_box(portrait, MEMBER.model_copy(update={"mouth": None}))


def test_paste_changes_only_where_the_expression_moved(monkeypatch):
    monkeypatch.setattr(expressions, "_mask", lambda: np.ones((512, 512), np.float32))
    portrait = noise(400)
    box = (-50, -50, 500)  # reaches past the portrait's edges
    neutral = noise(512, seed=2)
    changed = np.asarray(neutral).copy()
    changed[300:380, 200:320] = 255  # the "mouth" opens
    out = np.asarray(expressions.paste(portrait, box, Image.fromarray(changed), neutral)).astype(int)
    original = np.asarray(portrait).astype(int)
    assert out.shape == original.shape
    assert np.abs(out[:80, :80] - original[:80, :80]).max() == 0  # untouched: the portrait's own sharp pixels
    mouth = out[int(-50 + 340 * 500 / 512), int(-50 + 260 * 500 / 512)]
    assert (mouth > 240).all()  # the changed area comes from the expression


def fake_worker(job_path: Path) -> dict:
    job = json.loads(Path(job_path).read_text())
    for item in job["items"]:
        out = Path(item["out_dir"])
        out.mkdir(parents=True, exist_ok=True)
        assert Image.open(item["crop"]).size == (256, 256)
        Image.new("RGB", (512, 512), "grey").save(out / "neutral.png")
        for name in item["edits"]:
            face = np.full((512, 512, 3), 128, np.uint8)
            face[300:360, 200:310] = 250
            Image.fromarray(face).save(out / f"{name}.png")
    return {"images": 1 + len(job["items"][0]["edits"])}


@pytest.fixture
def studio(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    still = tmp_path / "portrait.png"
    Image.new("RGB", (600, 600), "grey").save(still)
    monkeypatch.setattr(visuals, "image_path", lambda ident: still)
    monkeypatch.setattr(character_studio, "_design", lambda ident: MEMBER)
    monkeypatch.setattr(face_id, "boxes", lambda image: [(240, 200, 120, 130)])
    monkeypatch.setattr(expressions, "available", lambda: None)
    monkeypatch.setattr(expressions, "run_worker", fake_worker)
    return tmp_path


def test_make_saves_each_expression_and_records_it(studio):
    record = expressions.make("zed", ["happy", "laugh"], strength=1.2)
    assert set(record["expressions"]) == {"happy", "laugh"} and record["expressions"]["happy"]["strength"] == 1.2
    image = Image.open(expressions.path("zed", "happy"))
    assert image.size == (600, 600)
    record = expressions.make("zed", ["happy"])  # a re-make keeps the others
    assert set(record["expressions"]) == {"happy", "laugh"} and record["expressions"]["happy"]["strength"] == 1.0
    with pytest.raises(ValueError):
        expressions.make("zed", ["grumpy"])
    with pytest.raises(ValueError):
        expressions.make("zed", strength=3)
    character_studio.forget("zed")
    assert not expressions.folder("zed").exists()


def test_expressions_api(studio, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.pipeline import cast
    from tests.test_characters import wait_task

    monkeypatch.setattr(cast, "get", lambda ident: MEMBER if ident == "zed" else (_ for _ in ()).throw(KeyError(ident)))
    client = TestClient(create_app(start_worker=False))
    listing = client.get("/api/characters").json()
    assert [p["name"] for p in listing["expressions"]][:3] == ["happy", "laugh", "surprised"]
    assert client.post("/api/characters/zed/expressions", json={"names": ["grumpy"]}).status_code == 400
    assert client.post("/api/characters/nobody/expressions", json={}).status_code == 404
    assert client.get("/api/characters/zed/expressions/happy").status_code == 404  # not made yet
    task = client.post("/api/characters/zed/expressions", json={"names": ["happy", "surprised"]})
    assert task.status_code == 202 and wait_task(client, task.json()["id"])["status"] == "done"
    got = client.get("/api/characters/zed/expressions/happy")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert client.get("/api/characters/zed/expressions/..%2Fzed").status_code == 404
    monkeypatch.setattr(expressions, "available", lambda: "LivePortrait is not installed")
    refused = client.post("/api/characters/zed/expressions", json={})
    assert refused.status_code == 400 and "LivePortrait" in refused.json()["detail"]
