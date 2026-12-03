"""Design characters: colour-key cut-out, head crop, placement by shot kind, and the shot pipeline (faked GPU)."""
import uuid

import numpy as np
from PIL import Image, ImageDraw

from app.config import settings
from app.models import CastMember, Shot
from app.pipeline import cast, composite, visuals


def sheet(colour=(200, 80, 40)) -> Image.Image:
    picture = Image.new("RGB", (768, 1024), composite.SHEET)
    draw = ImageDraw.Draw(picture)
    draw.ellipse((300, 120, 470, 290), fill=colour)
    draw.rectangle((330, 290, 440, 760), fill=(40, 120, 60))
    draw.rectangle((440, 300, 470, 500), fill=(40, 120, 60))  # an arm on the right side: asymmetric
    return picture


def test_matte_keeps_only_the_character():
    cut = composite.matte(sheet())
    alpha = np.asarray(cut.getchannel("A"))
    assert cut.size[1] > 600 and alpha.mean() > 120  # cropped to the figure, mostly opaque
    assert composite.head_crop(cut).size == (1024, 1024)


def save(picture) -> str:
    visuals._root().mkdir(parents=True, exist_ok=True)
    ident = uuid.uuid4().hex
    picture.save(visuals._root() / f"{ident}.png")
    return ident


def test_compose_places_and_faces_characters(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    red, blue = save(sheet((220, 40, 40))), save(sheet((40, 40, 220)))
    members = {"a": CastMember(id="a", name="A", kind="animated", description="x", design=True, images=[red, red]),
               "b": CastMember(id="b", name="B", kind="animated", description="y", design=True, images=[blue, blue])}
    monkeypatch.setattr(cast, "get", lambda ident: members[ident])
    background = Image.new("RGB", (768, 1024), (90, 120, 160))
    two = np.asarray(composite.compose(background, Shot(kind="two_shot", cast=["a", "b"])))
    left, right = two[:, :384], two[:, 384:]
    assert (left[..., 0] > 200).sum() > 1000 and (right[..., 2] > 200).sum() > 1000  # A left, B right
    close = np.asarray(composite.compose(background, Shot(kind="close_up", cast=["a"], look="screen_left")))
    assert (close[..., 0] > 200).sum() > (left[..., 0] > 200).sum()  # a close-up is bigger
    assert composite.is_design_shot(Shot(kind="wide", cast=["a"]))


def test_shot_images_composites_then_blends_gently(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    red = save(sheet())
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True, images=[red, red])
    monkeypatch.setattr(cast, "get", lambda ident: member)
    calls = []

    def generate(items, **kwargs):
        calls.append(items)
        return [{"id": save(Image.new("RGB", (768, 1024), (90, 120, 160)))} for _ in items]

    monkeypatch.setattr(visuals, "generate", generate)
    result = composite.shot_images([Shot(kind="wide", cast=["a"], location="a forest")], ["A in a forest"], seed=5)
    assert len(result) == 1 and "nobody in it" in calls[0][0].prompt
    blend = calls[1][0]
    assert blend.reference_image and blend.denoise == composite.HARMONIZE and blend.model == "sdxl"
