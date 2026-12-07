"""Story looks: states on characters (flour on a face) and props held in hands, by rule from actions and lines."""
import numpy as np
from PIL import Image, ImageDraw

from app.models import Shot
from app.pipeline import looks

NAMES = {"zara": "Zara", "tiko": "Tiko"}


def test_state_in_reads_what_lands_on_a_character_not_in_a_bowl():
    assert looks.state_in("Tiko is covered in flour") == ("flour", "body")
    assert looks.state_in("Tiko holds the bag, face covered in flour") == ("flour", "face")  # qwen3:8b's wording
    assert looks.state_in("flour all over his face and fur") == ("flour", "body")
    assert looks.state_in("flour on Tiko's nose") == ("flour", "face")
    assert looks.state_in("Zara is splattered with red paint on her apron") == ("paint_red", "body")
    assert looks.state_in("Zara pours flour into the bowl") is None
    assert looks.state_in("Tiko eats ice cream with his paws") is None  # not frosting


def test_held_finds_who_holds_which_prop():
    shot = Shot(kind="two_shot", cast=["zara", "tiko"], action="Zara watches while Tiko holds the cake up high",
                props=["the birthday cake", "a whisk"])
    assert looks.held(shot, NAMES) == {"tiko": "the birthday cake"}
    alone = Shot(kind="close_up", cast=["zara"], action="She lifts the whisk", props=["a whisk"])
    assert looks.held(alone, NAMES) == {"zara": "a whisk"}  # one character: the clause is about her
    nothing = Shot(kind="wide", cast=["zara"], action="Zara looks at the whisk", props=["a whisk"])
    assert looks.held(nothing, NAMES) == {}


def test_states_carry_forward_until_cleaned_and_lines_point_at_the_other_character():
    plan = [Shot(kind="wide", cast=["zara", "tiko"], action="Tiko knocks the flour bag over"),
            Shot(kind="close_up", cast=["zara"], action="Zara laughs"),
            Shot(kind="close_up", cast=["tiko"], action="Tiko blinks"),
            Shot(kind="close_up", cast=["tiko"], action="Tiko wipes his face with a towel"),
            Shot(kind="wide", cast=["zara", "tiko"], action="They both laugh")]
    lines = ["Oops.", "Why is your face white with flour?", "I like it."]
    out = looks.assign(plan, [0, 1, 2, 3, 3], lines, ["tiko", "zara", "tiko"], NAMES)
    assert out[0].states == {}
    assert out[1].states == {}  # Zara's line puts it on TIKO; he is not in this shot
    assert out[2].states == {"tiko": "flour:face"}
    assert out[3].states == {"tiko": "flour:face"}  # still floury while he wipes it off
    assert out[4].states == {}  # clean from the next shot


def test_hand_picked_looks_are_kept():
    plan = [Shot(kind="close_up", cast=["tiko"], action="Tiko is covered in mud", states={"tiko": "paint_blue:face"})]
    assert looks.assign(plan, [0], ["Hi."], ["tiko"], NAMES)[0].states == {"tiko": "paint_blue:face"}


def test_shot_drops_looks_for_characters_or_props_not_in_it():
    shot = Shot(kind="close_up", cast=["tiko"], props=["a cake"], held={"tiko": "a cake", "zara": "a cake"},
                states={"tiko": "flour:face", "zara": "mud"})
    assert shot.held == {"tiko": "a cake"} and shot.states == {"tiko": "flour:face"}
    assert Shot(kind="close_up", cast=["tiko"], held={"tiko": "a pie"}).held == {}  # not one of its props


def head(colour=(60, 60, 200)) -> Image.Image:
    piece = Image.new("RGBA", (400, 600), (0, 0, 0, 0))
    ImageDraw.Draw(piece).ellipse((50, 50, 350, 350), fill=(*colour, 255))
    ImageDraw.Draw(piece).rectangle((120, 340, 280, 590), fill=(*colour, 255))
    return piece


def test_paint_marks_only_the_face_inside_the_cut_out_and_keeps_the_eyes():
    piece, square, mouth = head(), (50.0, 50.0, 300.0), [0.5, 0.7, 0.3]
    eyes = [(140.0, 160.0, 30.0), (260.0, 160.0, 30.0)]
    before = np.asarray(piece).astype(int)
    after = np.asarray(looks.paint(piece, "flour:face", square, seed="tiko", mouth=mouth, eyes=eyes)).astype(int)
    changed = np.abs(after[..., :3] - before[..., :3]).sum(axis=2) > 30
    assert changed.sum() > 500  # visible
    assert not changed[before[..., 3] == 0].any() and (after[..., 3] == before[..., 3]).all()  # inside the alpha
    assert not changed[400:].any()  # the face, not the body
    for ex, ey, _ in eyes:
        assert not changed[int(ey) - 8:int(ey) + 8, int(ex) - 8:int(ex) + 8].any()
    again = np.asarray(looks.paint(piece, "flour:face", square, seed="tiko", mouth=mouth, eyes=eyes)).astype(int)
    assert (again == after).all()  # the same marks in every shot


def test_paint_on_the_body_and_flour_where_it_shows():
    piece = head((240, 240, 240))
    body = np.asarray(looks.paint(piece, "mud:body", None, seed="a", eyes=[])).astype(int)
    assert (np.abs(body[..., :3] - np.asarray(piece).astype(int)[..., :3]).sum(axis=2) > 30)[400:].sum() > 500
    # Tiko: flour on his white muzzle was invisible → marks go where the substance contrasts with the face
    piece = head((150, 100, 60))
    ImageDraw.Draw(piece).ellipse((130, 230, 270, 330), fill=(245, 245, 245, 255))
    flour = np.asarray(looks.paint(piece, "flour:face", (50.0, 50.0, 300.0), seed="t", mouth=[0.5, 0.7, 0.3],
                                   eyes=[])).astype(int)
    changed = np.abs(flour[..., :3] - np.asarray(piece).astype(int)[..., :3]).sum(axis=2) > 30
    yy, xx = np.mgrid[0:600, 0:400]
    muzzle = ((xx - 200) / 70) ** 2 + ((yy - 280) / 50) ** 2 < 1
    assert changed[~muzzle].sum() > 2000 and changed[muzzle].sum() < 0.05 * changed.sum()


def test_face_box_follows_the_mouth_mark():
    x0, y0, x1, y1 = looks.face_box((100.0, 200.0, 400.0), [0.5, 0.7, 0.3])
    assert x0 < 300 < x1 and y0 < 200 + 0.7 * 400 < y1 and y1 <= 600
    assert np.allclose(looks.face_box((0.0, 0.0, 100.0), None), (14, 18, 86, 80))


def test_a_state_first_named_where_it_is_wiped_off_was_there_before():
    """"Cake Surprise" (2026-12-06): flour showed only in the shot where Tiko wipes it from his face."""
    plan = [Shot(kind="two_shot", cast=["tiko", "zara"], action="Tiko holds a cake; Zara stands near the doorway"),
            Shot(kind="close_up", cast=["tiko"], action="talking to Zara"),
            Shot(kind="close_up", cast=["zara"], action="talking to Tiko"),
            Shot(kind="close_up", cast=["tiko"], action="Tiko wipes flour from his face"),
            Shot(kind="close_up", cast=["tiko"], action="talking to Zara")]
    out = looks.assign(plan, [0, 0, 1, 2, 3], ["A.", "B.", "C.", "D."], ["tiko", "zara", "tiko", "tiko"], NAMES)
    assert [shot.states for shot in out] == [{"tiko": "flour:face"}, {"tiko": "flour:face"}, {},
                                             {"tiko": "flour:face"}, {}]
    # cleaned once already: back only to the shot after that clean
    again = [Shot(kind="close_up", cast=["tiko"], action="Tiko, face covered in flour, sneezes"),
             Shot(kind="close_up", cast=["tiko"], action="Tiko washes his face"),
             Shot(kind="close_up", cast=["tiko"], action="Tiko grins"),
             Shot(kind="close_up", cast=["tiko"], action="Tiko wipes mud off his nose")]
    states = [shot.states for shot in looks.assign(again, [0, 1, 2, 3], ["A.", "B.", "C.", "D."], ["tiko"] * 4, NAMES)]
    assert states == [{"tiko": "flour:face"}, {"tiko": "flour:face"}, {"tiko": "mud:face"}, {"tiko": "mud:face"}]


def test_possessives_and_absent_holders_point_at_the_right_character():
    """"The Cake Trap" (2026-12-07): "Zara laughs at Tiko's face, flour-covered" put flour on ZARA, and "Tiko holds
    the cake" in a shot of Zara alone put the cake in her hands."""
    plan = [Shot(kind="close_up", cast=["zara"], action="Zara laughs at Tiko’s face, flour-covered"),
            Shot(kind="over_shoulder", cast=["zara"], action="Zara looks at Tiko’s face; Tiko holds the cake",
                 props=["the cake"]),
            Shot(kind="close_up", cast=["tiko"], action="talking to Zara")]
    out = looks.assign(plan, [0, 1, 2], ["A.", "B.", "C."], ["zara", "zara", "tiko"], NAMES)
    assert [shot.states for shot in out] == [{}, {}, {"tiko": "flour:face"}]
    assert out[1].held == {}


def test_the_brief_puts_a_state_on_when_the_story_never_says_it():
    """"Cake Surprise" (2026-12-07): no line or action said flour; the brief did."""
    brief = ("Tiko secretly bakes a birthday cake for Zara in the kitchen; flour gets everywhere, including all over "
             "his face. Zara walks in, laughs, and Tiko proudly holds up the lopsided cake.")
    assert looks.brief_states(brief, NAMES) == {"tiko": "flour:face"}
    plan = [Shot(kind="two_shot", cast=["tiko", "zara"], action="Tiko holds a cake"),
            Shot(kind="close_up", cast=["zara"], action="talking to Tiko"),
            Shot(kind="close_up", cast=["tiko"], action="Tiko wipes his face with a towel"),
            Shot(kind="close_up", cast=["tiko"], action="talking to Zara")]
    out = looks.assign(plan, [0, 1, 2, 3], ["A.", "B.", "C.", "D."], ["tiko", "zara", "tiko", "tiko"], NAMES,
                       brief=brief)
    assert [shot.states for shot in out] == [{"tiko": "flour:face"}, {}, {"tiko": "flour:face"}, {}]
    # the story's own state wins over the brief's
    own = [Shot(kind="close_up", cast=["tiko"], action="Tiko is splattered with blue paint")]
    assert looks.assign(own, [0], ["A."], ["tiko"], NAMES, brief=brief)[0].states == {"tiko": "paint_blue:face"}
