"""Invented-text check (detector faked): long thin text lines count; blobs and the still's own text do not."""
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from app.pipeline import textcheck


def fake_detector(monkeypatch):
    """Probability = how white a pixel is: white bars stand in for text the detector is sure about."""
    class Session:
        def run(self, names, feeds):
            image = (feeds["x"][0].transpose(1, 2, 0) * 0.5 + 0.5)
            return [image.min(axis=2)[None, None] ** 4]

    monkeypatch.setattr(textcheck, "_load", lambda: Session())


def test_only_long_thin_lines_count_as_text(monkeypatch):
    fake_detector(monkeypatch)
    image = Image.new("RGB", (480, 832), (60, 40, 30))
    draw = ImageDraw.Draw(image)
    draw.rectangle((150, 780, 330, 795), fill=(255, 255, 255))  # a subtitle line
    draw.ellipse((200, 300, 260, 330), fill=(255, 255, 255))  # an eye highlight: not a line
    found = textcheck.boxes(image)
    assert len(found) == 1 and found[0][1] > 0.9


def test_new_text_ignores_what_the_still_already_has(monkeypatch, tmp_path):
    fake_detector(monkeypatch)
    still = Image.new("RGB", (480, 832), (60, 40, 30))
    ImageDraw.Draw(still).rectangle((40, 100, 240, 114), fill=(255, 255, 255))  # a sign on the set
    invented = still.copy()
    ImageDraw.Draw(invented).rectangle((150, 780, 330, 795), fill=(255, 255, 255))  # fake subtitles
    folder = tmp_path / "f"
    folder.mkdir()
    for index in range(4):
        (still if index < 2 else invented).save(folder / f"{index:02d}.png")
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-framerate", "4", "-i", str(folder / "%02d.png"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    assert textcheck.new_text(clip, still) > 0.001
    assert textcheck.new_text(clip, invented) == 0  # everything in the clip is already in that still
    assert np.isclose(textcheck.new_text(clip.with_suffix(".missing.mp4"), still), 0)
