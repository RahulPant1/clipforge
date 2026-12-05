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



def test_matte_handles_a_pale_character_and_a_floor_band():
    """Momo (pastel pink, ~20 Lab from the sheet) vanished with a fixed key; a lighter floor band under the feet
    must stay background."""
    picture = Image.new("RGB", (768, 1024), composite.SHEET)
    draw = ImageDraw.Draw(picture)
    draw.rectangle((0, 820, 767, 1023), fill=(222, 222, 222))  # the floor the generator adds anyway
    draw.ellipse((260, 300, 510, 840), fill=(226, 190, 196))  # pale pink body standing on it
    cut = composite.matte(picture)
    assert 520 <= cut.height <= 560 and 240 <= cut.width <= 260  # the body, not the floor or nothing
    face = composite.head_crop(cut)
    assert face.getpixel((512, 600))[0] > face.getpixel((512, 600))[1] + 20  # pink in the middle


def save(picture) -> str:
    visuals._root().mkdir(parents=True, exist_ok=True)
    ident = uuid.uuid4().hex
    picture.save(visuals._root() / f"{ident}.png")
    return ident


def test_compose_places_and_faces_characters(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    def design(colour):  # [sheet, portrait] the way build_designs makes them (the portrait = the head crop)
        body = sheet(colour)
        return [save(body), save(composite.head_crop(composite.matte(body)))]

    members = {"a": CastMember(id="a", name="A", kind="animated", description="x", design=True,
                               images=design((220, 40, 40))),
               "b": CastMember(id="b", name="B", kind="animated", description="y", design=True,
                               images=design((40, 40, 220)))}
    monkeypatch.setattr(cast, "get", lambda ident: members[ident])
    background = Image.new("RGB", (768, 1024), (90, 120, 160))
    two = np.asarray(composite.compose(background, Shot(kind="two_shot", cast=["a", "b"]), blend=False))
    left, right = two[:, :384], two[:, 384:]
    assert (left[..., 0] > 200).sum() > 1000 and (right[..., 2] > 200).sum() > 1000  # A left, B right
    close = np.asarray(composite.compose(background, Shot(kind="close_up", cast=["a"], look="screen_left"),
                                         blend=False))
    assert (close[..., 0] > 200).sum() > (left[..., 0] > 200).sum()  # a close-up is bigger
    assert composite.is_design_shot(Shot(kind="wide", cast=["a"]))


def test_shot_images_keep_the_design_pixels_unless_a_redraw_is_asked_for(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    red = save(sheet())
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True, images=[red, red])
    monkeypatch.setattr(cast, "get", lambda ident: member)
    calls = []

    def generate(items, **kwargs):
        calls.append(items)
        if len(calls) == 1:
            assert kwargs["judge"] is not None and kwargs["attempts"] > 1
        return [{"id": save(Image.new("RGB", (768, 1024), (90, 120, 160)))} for _ in items]

    monkeypatch.setattr(visuals, "generate", generate)
    plan = [Shot(kind="wide", cast=["a"], location="a forest")]
    result = composite.shot_images(plan, ["A in a forest"], seed=5)
    assert len(result) == 1 and "forest, exterior" in calls[0][0].prompt
    assert len(calls) == 1 and visuals.image_path(result[0]["id"]).is_file()  # the composite IS the still: no redraw
    monkeypatch.setattr(composite, "HARMONIZE", 0.15)  # the optional SDXL pass still works
    composite.shot_images(plan, ["A in a forest"], seed=5)
    blend = calls[-1][0]
    assert blend.reference_image and blend.denoise == 0.15 and blend.model == "sdxl"


def test_close_up_cuts_the_portrait_out_with_the_sheet_matte(monkeypatch, tmp_path):
    """The portrait touches its own edges, so keying it left a grey sheet panel behind every close-up."""
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    body = sheet()
    portrait = composite.head_crop(composite.matte(body))  # what build_designs redetails: the crop on the sheet
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True,
                        images=[save(body), save(portrait)])
    monkeypatch.setattr(cast, "get", lambda ident: member)
    frame = np.asarray(composite.compose(Image.new("RGB", (720, 1280), (20, 40, 160)),
                                         Shot(kind="close_up", cast=["a"]), blend=False))
    sheet_grey = (np.abs(frame.astype(int) - composite.SHEET).sum(axis=2) < 12).mean()
    assert sheet_grey < 0.01  # background or character, no grey panel
    assert (np.abs(frame.astype(int) - (200, 80, 40)).sum(axis=2) < 30).mean() > 0.1  # the head fills the shot


def test_backgrounds_with_people_are_rejected(monkeypatch, tmp_path):
    from app.pipeline import cutout

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    empty = save(Image.new("RGB", (768, 1024), (90, 120, 160)))
    monkeypatch.setattr(cutout, "_mask", lambda rgb: np.zeros(rgb.shape[:2], np.uint8))
    assert composite._empty_location(0, {"id": empty})["passed"]
    busy = np.zeros((512, 384), np.uint8)
    busy[200:300, 100:140] = 255  # a stranger walking through
    monkeypatch.setattr(cutout, "_mask", lambda rgb: busy)
    verdict = composite._empty_location(0, {"id": empty})
    assert not verdict["passed"] and verdict["score"] < 1


def test_one_set_per_location_shared_by_its_shots(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    body = sheet()
    member = CastMember(id="zara", name="Zara", kind="animated", description="x", design=True,
                        images=[save(body), save(composite.head_crop(composite.matte(body)))])
    monkeypatch.setattr(cast, "get", lambda ident: member)
    calls = []

    def generate(items, **kwargs):
        calls.append(items)
        return [{"id": save(Image.new("RGB", (720, 1280), (90, 120, 160)))} for _ in items]

    monkeypatch.setattr(visuals, "generate", generate)
    plan = [Shot(kind="wide", cast=["zara"], location="Zara’s workshop"),
            Shot(kind="close_up", cast=["zara"], location="zara's Workshop", look="screen_left"),
            Shot(kind="wide", cast=["zara"], location="the rooftop")]
    result = composite.shot_images(plan, ["a", "b", "c"])
    assert len(result) == 3 and len(calls[0]) == 2  # two places, not three backgrounds
    assert "workshop, interior" in calls[0][0].prompt and "Zara" not in calls[0][0].prompt
    assert "the rooftop, exterior" in calls[0][1].prompt and "no people" not in calls[0][1].prompt
    assert composite.place("Zara’s workshop", ["Zara"]) == "workshop" and composite.place(None, []) == "a cozy room"


def test_compose_reports_where_a_marked_mouth_lands(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    body = sheet()
    portrait = composite.head_crop(composite.matte(body))
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True,
                        images=[save(body), save(portrait)], mouth=[0.3, 0.6, 0.2])
    monkeypatch.setattr(cast, "get", lambda ident: member)
    background = Image.new("RGB", (720, 1280), (20, 40, 160))
    right, left = {}, {}
    composite.compose(background, Shot(kind="close_up", cast=["a"], look="screen_right"), right, blend=False)
    composite.compose(background, Shot(kind="close_up", cast=["a"], look="screen_left"), left, blend=False)
    assert 0 < right["a"][0] < 1 and 0 < right["a"][1] < 1
    assert abs(left["a"][1] - right["a"][1]) < 1e-3 and left["a"][0] != right["a"][0]  # mirrored: other side
    plain = member.model_copy(update={"mouth": None})
    monkeypatch.setattr(cast, "get", lambda ident: plain)
    none = {}
    composite.compose(background, Shot(kind="close_up", cast=["a"]), none, blend=False)
    assert none == {}


def test_close_ups_and_wides_crop_the_same_2x_sheet(monkeypatch, tmp_path):
    """A close-up is the sheet's own pixels (a redrawn portrait made the close-ups a different, less cute character)."""
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    composite._mattes.clear()
    body = sheet((200, 80, 40))
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True,
                        images=[save(body), save(Image.new("RGB", (1024, 1024), (0, 255, 0)))])  # portrait: unused
    saved = {}
    monkeypatch.setattr(cast, "save", lambda m: saved.setdefault(m.id, m))
    monkeypatch.setattr(visuals, "upscale_existing",
                        lambda ids: [save(Image.open(visuals.image_path(i)).resize((1536, 2048))) for i in ids])
    hires = composite.build_hires([member])[0]
    assert len(hires.images) == 3 and composite.sheet_id(hires) == hires.images[2]
    assert composite.build_hires([hires]) == []  # once
    monkeypatch.setattr(cast, "get", lambda ident: hires)
    frame = np.asarray(composite.compose(Image.new("RGB", (720, 1280), (20, 40, 160)),
                                         Shot(kind="close_up", cast=["a"]), blend=False))
    assert (np.abs(frame.astype(int) - (0, 255, 0)).sum(axis=2) < 30).mean() == 0  # no portrait pixels
    assert (np.abs(frame.astype(int) - (200, 80, 40)).sum(axis=2) < 30).mean() > 0.05  # the sheet's head


def test_a_pale_patch_above_the_feet_is_not_a_gap_between_the_legs():
    picture = Image.new("RGB", (768, 1024), composite.SHEET)
    draw = ImageDraw.Draw(picture)
    draw.rectangle((300, 150, 470, 900), fill=(230, 160, 40))  # dress
    draw.rectangle((350, 600, 420, 760), fill=(196, 198, 204))  # Ines' pale apron patch, sheet-like
    draw.rectangle((300, 820, 370, 960), fill=(90, 60, 40))  # left leg
    draw.rectangle((400, 820, 470, 960), fill=(90, 60, 40))  # right leg; the sheet shows between them
    cut = np.asarray(composite.matte(picture).getchannel("A"))
    top = 150 - 1
    assert cut[680 - top, 385 - 300] > 200  # the apron stays
    assert cut[930 - top, 385 - 300] < 50  # the gap between the legs opens


def test_light_match_tints_toward_the_set_without_redrawing():
    piece = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    ImageDraw.Draw(piece).ellipse((20, 20, 180, 280), fill=(200, 80, 40, 255))
    warm, cool = Image.new("RGB", (200, 300), (250, 200, 120)), Image.new("RGB", (200, 300), (40, 60, 140))
    a, b = (np.asarray(composite.match_light(piece, s)).astype(int) for s in (warm, cool))
    centre = (150, 100)
    assert np.abs(a[centre][:3] - (200, 80, 40)).max() < 40  # a tint: the design colour stays recognisable
    assert a[centre][0] > b[centre][0] + 10  # a warm set warms the character, a cool one cools it
    assert (a[..., 3] == np.asarray(piece)[..., 3]).all()  # the silhouette is untouched
    edge, middle = a[150, 22, :3], a[centre][:3]
    assert np.abs(edge - (250, 200, 120)).sum() < np.abs(middle - (250, 200, 120)).sum()  # set light wraps the edge


def test_portrait_is_cut_from_the_sheet_without_a_redraw(monkeypatch, tmp_path):
    """Photo characters came out aged/rough from the old img2img portrait: the portrait is now the sheet's head."""
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    composite._mattes.clear()
    member = CastMember(id="b", name="B", kind="animated", description="x", design=True)
    monkeypatch.setattr(cast, "save", lambda m: m)
    monkeypatch.setattr(visuals, "generate", lambda prompts, **kw: (_ for _ in ()).throw(AssertionError("redraw")))
    monkeypatch.setattr(visuals, "upscale_setup", lambda: None)
    monkeypatch.setattr(visuals, "upscale_existing",
                        lambda ids: [save(Image.open(visuals.image_path(i)).resize((1536, 2048))) for i in ids])
    monkeypatch.setattr(composite, "find_mouth", lambda portrait: [0.5, 0.6, 0.1])
    built = composite.finish_designs([(member, save(sheet((200, 80, 40))))])[0]
    assert len(built.images) == 3 and built.mouth == [0.5, 0.6, 0.1]
    with Image.open(visuals.image_path(built.images[1])) as portrait:
        pixels = np.asarray(portrait.convert("RGB")).astype(int)
    assert portrait.size == (1024, 1024)
    assert (np.abs(pixels - (200, 80, 40)).sum(axis=2) < 30).mean() > 0.1  # the sheet's own head colour


def test_a_wide_head_without_a_mouth_mark_fits_the_9_16_cut(monkeypatch, tmp_path):
    """Bolt: a short robot whose round head is wider than his head square; his close-ups showed one eye."""
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    body = Image.new("RGB", (768, 1024), composite.SHEET)
    draw = ImageDraw.Draw(body)
    draw.ellipse((120, 200, 640, 520), fill=(200, 80, 40))  # the wide round head...
    draw.rectangle((320, 520, 450, 700), fill=(40, 120, 60))  # ...on a short body
    member = CastMember(id="bolt", name="Bolt", kind="animated", description="x", design=True,
                        images=[save(body), save(composite.head_crop(composite.matte(body)))])
    monkeypatch.setattr(cast, "get", lambda ident: member)

    def head_columns(who):
        monkeypatch.setattr(cast, "get", lambda ident: who)
        frame = np.asarray(composite.compose(Image.new("RGB", (768, 1024), (20, 40, 160)),
                                             Shot(kind="close_up", cast=["bolt"]), blend=False)).astype(int)
        columns = np.where((np.abs(frame - (200, 80, 40)).sum(axis=2) < 30).any(axis=0))[0]
        return columns[0], columns[-1]

    seen = composite.visible_width(768, 1024)
    left, right = head_columns(member)
    assert seen == 576 and (768 - seen) / 2 <= left and right <= (768 + seen) / 2  # the whole head in the 9:16 cut
    left, right = head_columns(member.model_copy(update={"mouth": [0.5, 0.6, 0.2]}))
    assert right - left > seen  # a marked face keeps the framing its close-ups were checked with


def green_prop() -> Image.Image:
    """A white bowl on chroma green with the darker green floor shadow FLUX draws anyway."""
    picture = Image.new("RGB", (512, 512), (60, 200, 70))
    draw = ImageDraw.Draw(picture)
    draw.ellipse((120, 330, 400, 400), fill=(30, 110, 35))  # the shadow
    draw.ellipse((150, 200, 360, 370), fill=(245, 245, 240))  # the bowl: white, would key out on the grey sheet
    return picture


def test_a_prop_is_cut_out_of_its_green_screen_without_the_shadow():
    cut = composite.prop_matte(green_prop())
    alpha = np.asarray(cut.getchannel("A"))
    assert 200 <= cut.width <= 224 and 165 <= cut.height <= 184  # the bowl only: the wider shadow is gone
    assert alpha[cut.height // 2, cut.width // 2] == 255
    rgb = np.asarray(cut.convert("RGB")).astype(int)
    assert (rgb[..., 1][alpha > 200] <= np.maximum(rgb[..., 0], rgb[..., 2])[alpha > 200] + 6).all()  # no spill
    assert composite.prop_screen("a green frog") == "blue" and composite.prop_key("A big cake.") == "big cake"


def test_props_stand_at_the_feet_in_wides_and_in_the_foreground_of_close_ups(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True, images=[save(sheet())] * 2)
    monkeypatch.setattr(cast, "get", lambda ident: member)
    background = Image.new("RGB", (768, 1024), (90, 120, 160))
    bowl = composite.prop_matte(green_prop())
    for kind, look, rows, cols in (("wide", "screen_right", (700, 930), (520, 768)),
                                   ("close_up", "screen_left", (780, 1024), (0, 384))):
        shot = Shot(kind=kind, cast=["a"], look=look)
        plain = np.asarray(composite.compose(background, shot, blend=False)).astype(int)
        with_prop = np.asarray(composite.compose(background, shot, blend=False, props=[bowl])).astype(int)
        changed = np.abs(with_prop - plain).sum(axis=2) > 60
        ys, xs = np.where(changed)
        assert changed.sum() > 2000 and rows[0] <= ys.mean() <= rows[1] and cols[0] <= xs.mean() <= cols[1], kind


def test_a_story_draws_each_prop_once_in_the_set_session(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True, images=[save(sheet())] * 2)
    monkeypatch.setattr(cast, "get", lambda ident: member)
    calls = []

    def generate(items, **kwargs):
        calls.append([item.prompt for item in items])
        return [{"id": save(green_prop() if "prop design" in item.prompt else Image.new("RGB", (768, 1024),
                                                                                      (90, 120, 160)))}
                for item in items]

    monkeypatch.setattr(visuals, "generate", generate)
    plan = [Shot(kind="wide", cast=["a"], location="a kitchen", props=["a white bowl of eggs"]),
            Shot(kind="close_up", cast=["a"], location="a kitchen", props=["A white bowl of eggs."])]
    sets, props = {}, {}
    composite.shot_images(plan, ["x", "y"], seed=1, sets=sets, props=props)
    assert len(calls) == 1 and len(calls[0]) == 2 and "chroma green" in calls[0][1]  # set + ONE prop, one session
    assert list(props) == ["white bowl of eggs"]
    composite.shot_images(plan[1:], ["y"], seed=1, sets=sets, props=props)
    assert len(calls) == 1  # a re-made shot reuses the story's set and prop


def test_a_held_prop_sits_in_front_of_its_holder_at_hand_height(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True, images=[save(sheet())] * 2)
    monkeypatch.setattr(cast, "get", lambda ident: member)
    background = Image.new("RGB", (768, 1024), (90, 120, 160))
    bowl = composite.prop_matte(green_prop())
    loose = Shot(kind="wide", cast=["a"], props=["a bowl"], action="A looks at a bowl")
    holding = Shot(kind="wide", cast=["a"], props=["a bowl"], held={"a": "a bowl"}, action="A holds a bowl")
    plain = np.asarray(composite.compose(background, loose, blend=False)).astype(int)
    body = np.argwhere(np.abs(plain - np.asarray(background)).sum(axis=2) > 60)
    (top, left), (bottom, right) = body.min(0), body.max(0)

    def where(shot):
        frame = np.asarray(composite.compose(background, shot, blend=False, props=[bowl])).astype(int)
        return np.argwhere(np.abs(frame - plain).sum(axis=2) > 60).mean(0)

    on_floor, in_hands = where(loose), where(holding)
    assert in_hands[0] < on_floor[0] - 50  # lifted off the floor
    assert top + 0.4 * (bottom - top) < in_hands[0] < bottom  # at hand height on the body
    assert left - 60 < in_hands[1] < right + 60  # with its holder, not beside them


def test_states_are_painted_on_and_face_boxes_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    body = sheet((150, 100, 60))
    member = CastMember(id="a", name="A", kind="animated", description="x", design=True,
                        images=[save(body), save(composite.head_crop(composite.matte(body)))], mouth=[0.5, 0.7, 0.3])
    monkeypatch.setattr(cast, "get", lambda ident: member)
    background = Image.new("RGB", (768, 1024), (90, 120, 160))
    faces, mouths = {}, {}
    clean = np.asarray(composite.compose(background, Shot(kind="close_up", cast=["a"]), mouths, blend=False,
                                         faces=faces)).astype(int)
    x0, y0, x1, y1 = faces["a"]
    assert 0 <= x0 < mouths["a"][0] < x1 <= 1 and y0 < mouths["a"][1] < y1  # the face box holds the mouth
    floury = np.asarray(composite.compose(background, Shot(kind="close_up", cast=["a"],
                                                          states={"a": "flour:face"}), blend=False)).astype(int)
    changed = np.argwhere(np.abs(floury - clean).sum(axis=2) > 30)
    assert len(changed) > 500
    ys, xs = changed[:, 0] / 1024, changed[:, 1] / 768
    assert ((xs > x0 - 0.02) & (xs < x1 + 0.02) & (ys > y0 - 0.02) & (ys < y1 + 0.02)).mean() > 0.95
