"""Code-drawn host faces (screen robot, sticker GPU) and the per-host settings file."""
import json
from types import SimpleNamespace

from PIL import Image, ImageChops, ImageDraw

from app.pipeline import drawn_faces, showcase


def plate(colour=(235, 225, 205)) -> Image.Image:
    image = Image.new("RGBA", (300, 260), (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle([0, 0, 299, 259], radius=20, fill=(*colour, 255))
    return image


def test_every_mood_draws_a_different_face_on_screens_and_stickers():
    for kind in ("screen", "sticker"):
        face = {"kind": kind, "box": [0.1, 0.1, 0.9, 0.9]}
        neutral = drawn_faces.draw(plate(), face, "neutral")
        assert neutral.size == (300, 260)
        assert neutral.getpixel((5, 130)) == plate().getpixel((5, 130))  # outside the box untouched
        for mood in drawn_faces.MOODS:
            if mood == "neutral":
                continue
            drawn = drawn_faces.draw(plate(), face, mood)
            changed = ImageChops.difference(drawn.convert("RGB"), neutral.convert("RGB")).getbbox()
            assert changed, f"{kind} {mood} looks like neutral"
        assert drawn_faces.draw(plate(), face, "no-such-mood").tobytes() == neutral.tobytes()


def test_host_image_uses_the_drawn_face_and_the_body_share(monkeypatch, tmp_path):
    monkeypatch.setattr(showcase, "folder", lambda: tmp_path)
    figure = Image.new("RGBA", (200, 400), (0, 0, 0, 0))
    figure.paste((240, 230, 210, 255), (20, 0, 180, 400))
    monkeypatch.setattr(showcase, "host_member", lambda ident: SimpleNamespace(id=ident, name="Token", mouth=None))
    monkeypatch.setattr(showcase.composite, "_matte_of", lambda sheet: figure)
    monkeypatch.setattr(showcase.composite, "sheet_id", lambda member: "sheet")
    (tmp_path / "hosts.json").write_text(json.dumps({"token": {"body": 1.0, "face": {
        "kind": "screen", "box": [0.1, 0.05, 0.9, 0.3]}}}))
    picture, mood = showcase.host_image("token", "suspicious")
    assert mood == "suspicious" and picture.size == (160, 400)  # the whole figure, not the upper 55 %
    assert picture.getpixel((80, 60))[:3] != (240, 230, 210)  # the screen is painted
    other, _ = showcase.host_image("token", "happy")
    assert ImageChops.difference(picture.convert("RGB"), other.convert("RGB")).getbbox()
    assert not list((tmp_path / "hosts").glob("token_suspicious*"))  # drawn every time, never cached


def test_a_mouth_mark_places_the_face_when_yunet_finds_none(monkeypatch):
    figure = Image.new("RGBA", (400, 800), (0, 0, 0, 0))
    figure.paste((120, 120, 120, 255), (100, 0, 300, 800))
    member = SimpleNamespace(id="rocco", name="Rocco", mouth=[0.5, 0.7, 0.12])
    monkeypatch.setattr(showcase.composite, "_matte_of", lambda sheet: figure)
    monkeypatch.setattr(showcase.composite, "sheet_id", lambda m: "sheet")
    monkeypatch.setattr(showcase, "host_config", lambda ident: {"body": 1.0})
    monkeypatch.setattr(showcase.face_id, "boxes", lambda image: [])
    upper = showcase._upper_body(member)
    x0, y0, side = showcase._marked_face(member, upper.size)
    head = showcase.composite._head_box(figure)
    assert head[0] - 100 <= x0 + side / 2 <= head[0] - 100 + head[2]  # inside the head square, shifted by the crop
    assert y0 < head[2]
