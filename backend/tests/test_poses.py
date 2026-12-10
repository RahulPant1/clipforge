"""Pose library: skeletons by code, SDXL + ControlNet graph, cut-outs saved per character, posters pick a pose."""
import pytest
from PIL import Image

from app.config import settings
from app.create import cast, composite, poses, visuals
from app.models import CastMember, VisualPrompt
from app.social import release_watch


def test_every_pose_draws_an_openpose_skeleton():
    for name in poses.POSES:
        picture = poses.skeleton(name, (384, 512))
        assert picture.size == (384, 512) and picture.getbbox()  # something drawn on black
    raised = poses.keypoints("celebrating")
    assert raised[4][1] < raised[0][1] and raised[7][1] < raised[0][1]  # both wrists above the head


def test_pose_graph_uses_the_controlnet_on_sdxl():
    graph = visuals._workflow("x", 1, pose="pose.png", identity="face.png", model="flux")
    assert graph.of("ControlNetLoader")[0]["inputs"]["control_net_name"] == visuals.POSE_CONTROLNET
    assert graph.of("CheckpointLoaderSimple") and not graph.of("UnetLoaderGGUF")  # SDXL only


def test_make_saves_cut_outs_and_the_sheet(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    member = CastMember(id="mira", name="Mira", kind="animated", description="a round robot", design=True, seed=3,
                        style="comic", images=["a" * 32, "b" * 32])
    monkeypatch.setattr(cast, "get", lambda ident: member)
    monkeypatch.setattr(visuals, "pose_setup", lambda: None)
    asked = []

    def generate(prompts):
        asked.extend(prompts)
        out = []
        for k, _ in enumerate(prompts):
            ident = f"{k + 1:032x}"
            (tmp_path / "x").mkdir(exist_ok=True)
            Image.new("RGB", (64, 96), composite.SHEET).save(tmp_path / "x" / f"{ident}.png")
            out.append({"id": ident})
        return out

    monkeypatch.setattr(visuals, "generate", generate)
    monkeypatch.setattr(visuals, "image_path", lambda ident: tmp_path / "x" / f"{ident}.png")
    monkeypatch.setattr(visuals, "discard", lambda ident: None)
    monkeypatch.setattr(composite, "matte", lambda picture: picture.convert("RGBA"))
    monkeypatch.setattr(composite, "_save_png", lambda picture: "f" * 32)
    saved = poses.make("mira", ["pointing", "shrug", "nope"])
    assert set(saved) == {"pointing", "shrug"} and poses.made("mira") == ["pointing", "shrug"]
    assert all(isinstance(p, VisualPrompt) and p.pose_image and p.identity_image == "b" * 32 for p in asked)
    assert "pointing to the side" in asked[0].prompt and poses.cutout("mira", "shrug").mode == "RGBA"
    poses.forget("mira")
    assert poses.made("mira") == []


def test_posters_pick_a_pose_from_the_news():
    item = {"kind": "model", "reaction": "suspicious", "headline": "Big claims", "why": "x"}
    assert release_watch.pose(item) == "arms_crossed"
    assert release_watch.pose({**item, "why": "It is now 40% cheaper"}) == "pointing"
    assert release_watch.pose({**item, "pose": "none"}) == "none"
    assert release_watch.pose({"kind": "agents"}) == "celebrating"  # excited by default for agents


def test_new_styles_exist():
    for key in ("flat2d", "clay", "comic", "anime", "pixel", "papercut"):
        assert key in cast.styles()


def test_unknown_pose_is_refused():
    with pytest.raises(KeyError):
        poses.path("tiko", "moonwalk")
