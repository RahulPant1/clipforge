"""Depth parallax: near pixels move more than far ones, the clip loops, missing depth falls back to a push."""
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from app.config import settings
from app.pipeline import parallax, visuals

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def frames(video, size=(72, 128)):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, size[1], size[0]).astype(float)


def test_near_and_far_planes_slide_apart_and_the_clip_loops(tmp_path):
    rng = np.random.default_rng(1)
    texture = np.kron(rng.integers(0, 255, (32, 24, 3)), np.ones((8, 8, 1))).astype(np.uint8)  # 8 px blocks
    Image.fromarray(texture).save(tmp_path / "still.png")
    depth = np.zeros((256, 192), np.uint16)
    depth[:, 96:] = 65535  # right half near, left half far
    Image.fromarray(depth).save(tmp_path / "depth.png")
    out = tmp_path / "clip.mp4"
    parallax.render(tmp_path / "still.png", tmp_path / "depth.png", out, frames=48, size=(72, 128))
    import cv2

    video = frames(out)
    assert len(video) == 48

    def shift(frame, columns):  # horizontal motion of one half against the first frame
        return cv2.phaseCorrelate(np.float32(video[0][32:96, columns]), np.float32(video[frame][32:96, columns]))[0][0]

    far, near = shift(12, slice(4, 28)), shift(12, slice(44, 68))
    assert far * near < 0 and abs(far) > 0.3 and abs(near) > 0.3  # the planes slide past each other (orbit)
    assert np.abs(video[-1] - video[0]).mean() < np.abs(video[24] - video[0]).mean() / 2  # ends where it began


def test_save_falls_back_to_a_push_without_depth(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "broll_dir", tmp_path / "broll")
    visuals._root().mkdir(parents=True)
    ident = "c" * 32
    Image.new("RGB", (768, 1024), "teal").save(visuals._root() / f"{ident}.png")
    monkeypatch.setattr(parallax, "depth_map", lambda image: (_ for _ in ()).throw(RuntimeError("no model")))
    saved = visuals.save(ident, "parallax")
    assert "slow push" in saved["name"]
    monkeypatch.setattr(parallax, "depth_map", lambda image: tmp_path / "flat.png")
    Image.fromarray(np.full((1024, 768), 30000, np.uint16)).save(tmp_path / "flat.png")
    assert "depth parallax" in visuals.save(ident, "parallax")["name"]
