"""Appearance similarity for design characters (DINOv2 faked: no model download in tests)."""
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from app.pipeline import identity


def fake_embed(monkeypatch):
    """Embedding = normalised mean colour + a little texture: enough to tell crops apart without the model."""
    class Session:
        def run(self, names, feeds):
            batch = feeds["pixel_values"]
            mean = batch.mean(axis=(2, 3))
            texture = np.abs(np.diff(batch, axis=3)).mean(axis=(2, 3))
            features = np.concatenate([mean, texture], axis=1)
            return [np.repeat(features[:, None, :], 2, axis=1)]

    monkeypatch.setattr(identity, "_load", lambda: Session())


def test_boxes_follow_the_cover_crop_from_still_to_clip():
    box = identity.to_cover([0.4, 0.5, 0.6, 0.9], still=(768, 1024), clip=(720, 1280))
    assert abs((box[0] + box[2]) / 2 - 0.5) < 1e-6 and box[2] - box[0] > 0.2  # centred, wider: the sides are cropped
    assert identity.to_cover([0.0, 0.0, 0.1, 0.1], (768, 1024), (720, 1280))[2] == 0  # outside the clip


def test_drift_scores_each_character_against_the_still(monkeypatch, tmp_path):
    fake_embed(monkeypatch)
    still = Image.new("RGB", (720, 1280), (90, 90, 90))
    draw = ImageDraw.Draw(still)
    draw.rectangle((100, 600, 300, 1100), fill=(230, 110, 30))  # orange overalls
    draw.rectangle((420, 700, 620, 1100), fill=(200, 60, 20))  # red panda
    changed = still.copy()
    ImageDraw.Draw(changed).rectangle((420, 700, 620, 1100), fill=(60, 120, 220))  # a different character
    frames = tmp_path / "f"
    frames.mkdir()
    for index in range(6):
        (still if index < 3 else changed).save(frames / f"{index:02d}.png")
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-framerate", "6", "-i", str(frames / "%02d.png"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    boxes = {"zara": [100 / 720, 600 / 1280, 300 / 720, 1100 / 1280], "tiko": [420 / 720, 700 / 1280, 620 / 720,
                                                                              1100 / 1280]}
    scores = identity.drift(clip, still, boxes)
    assert scores["zara"] > 0.98 and scores["tiko"] < scores["zara"] - 0.05  # the lowest frame counts
