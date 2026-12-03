"""Cast bible: starter cast, your edits, reference builds (ComfyUI faked) and shot prompts."""
import uuid

import pytest
from PIL import Image

from app.models import CastMember
from app.pipeline import cast, visuals


@pytest.fixture
def fake_images(monkeypatch):
    calls = []

    def generate(prompts, *, progress=None):
        calls.append(prompts)
        results = []
        for index, prompt in enumerate(prompts):
            ident = uuid.uuid4().hex
            visuals._root().mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (48, 64), "grey").save(visuals._root() / f"{ident}.png")
            results.append({"id": ident, "seed": prompt.seed})
            if progress:
                progress(index, results[-1])
        return results

    monkeypatch.setattr(visuals, "generate", generate)
    return calls


def test_starter_cast_is_original_and_valid():
    members = cast.members()
    kinds = [member.kind for member in members]
    assert kinds.count("human") >= 6 and kinds.count("animated") >= 6
    assert len({member.id for member in members}) == len(members) and all(m.starter for m in members)
    assert len({member.seed for member in members}) == len(members)  # each character has its own face
    assert all(member.style in cast.styles() for member in members)


def test_build_saves_reference_images_in_one_session(fake_images):
    built = cast.build(["asha", "vikram"])  # people: portrait + full body in one session (design characters differ)
    assert [member.id for member in built] == ["asha", "vikram"] and len(fake_images) == 1
    prompts = fake_images[0]
    assert [prompt.seed for prompt in prompts] == [3101, 4101, 3102, 4102]
    assert "mustard-yellow cotton kurta" in prompts[0].prompt and "full body" in prompts[1].prompt
    assert cast.get("asha").images == built[0].images and len(built[0].images) == 2


def test_shot_prompt_repeats_fixed_traits_and_uses_the_portrait(fake_images):
    cast.build(["nori"])
    prompt = cast.shot_prompt(["nori", "ott"], "she hands him a paper boat by a puddle.")
    assert prompt.startswith(cast.style_prompt(cast.get("nori")))
    assert "paper boat by a puddle. Featuring Nori:" in prompt
    assert cast.get("ott").description in prompt
    assert cast.reference(["ott", "nori"]) == cast.get("nori").images[0]  # Ott has no images yet
    assert cast.shot_prompt([], "an empty street") == "an empty street"


def test_your_characters_and_edits_survive(fake_images, tmp_path):
    own = cast.save(CastMember(id="ravi", name="Ravi", kind="human",
                               description="Indian man in his 30s, curly hair, denim shirt", seed=77))
    assert not own.starter and cast.get("ravi").description.endswith("denim shirt")
    edited = cast.save(cast.get("asha").model_copy(update={"voice": "kokoro:bf_emma"}))
    assert edited.starter and cast.get("asha").voice == "kokoro:bf_emma"
    with pytest.raises(KeyError):
        cast.get("nobody")
    assert cast.contact_sheet(tmp_path / "sheet.jpg", ids=None) if cast.build(["ravi"]) else False


def test_outfit_reference_is_a_cached_cutout_on_grey(fake_images, monkeypatch):
    from app.pipeline import cutout

    cast.build(["asha"])
    calls = []

    def cut(frame, face_x=None, key=None):
        calls.append(face_x)
        return Image.new("RGBA", (40, 60), (200, 150, 20, 255))

    monkeypatch.setattr(cutout, "cutout", cut)
    first = cast.outfit_reference(cast.get("asha"))
    assert first and cast.outfit_reference(cast.get("asha")) == first and len(calls) == 1  # cached
    board = Image.open(visuals.image_path(first)).convert("RGB")
    assert board.getpixel((0, 0)) == (128, 128, 128) and board.getpixel((board.width // 2, board.height - 5)) == (
        200, 150, 20)  # the person on neutral grey: no background for the adapter to copy
    cast.build(["asha"], rebuild=True)  # a new portrait → a new cut-out
    assert cast.outfit_reference(cast.get("asha")) != first and len(calls) == 2
