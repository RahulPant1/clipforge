"""Whiteboard explainer: plan repair, beat drawing over time, and a rendered clip on the narration spans."""
import shutil
import subprocess

import numpy as np
import pytest

from app.pipeline import explainer


class Planner:
    def __init__(self, raw):
        self.raw = raw

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        if isinstance(self.raw, Exception):
            raise self.raw
        return self.raw


def test_plan_validates_and_falls_back_per_line():
    lines = ["Databases keep records in tables.", "You ask questions with SQL.", "That is all."]
    raw = {"beats": [{"line": 0, "heading": "Inside a table", "icons": ["🗄️", "not an emoji", "📋📋"]},
                     {"line": 1, "heading": "Asking with SQL", "icons": ["🔍"],
                      "code": "SELECT name\nFROM customers;\nWHERE x\nextra line"}]}
    beats = explainer.plan(lines, Planner(raw))
    assert beats[0]["icons"] == ["🗄️", "📋", "📋"] and beats[1]["code"].count("\n") == 2  # ≤ 3 icons, ≤ 3 lines
    assert beats[2]["heading"] == "That is all" and beats[2]["icons"] == []  # missing beat → heading from the line
    failed = explainer.plan(lines, Planner(RuntimeError("Ollama down")))
    assert failed[0]["heading"] == "Databases keep records in tables"


def test_beat_draws_progressively():
    board = explainer.Board((640, 360))
    beat = {"heading": "Asking with SQL", "icons": [], "code": "SELECT name"}
    ink = [np.asarray(board.frame(beat, t).convert("L")).astype(int) for t in (0.1, 0.6, 4.0, 6.0)]
    drawn = [(frame < 200).sum() for frame in ink]
    assert drawn[0] < drawn[1]  # the heading writes on (the pen is in both frames)
    assert drawn[2] == drawn[3] and (ink[2] < 200)[: 360 // 3].sum() > 0  # finished: still, no pen moving


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_render_covers_the_narration(tmp_path):
    beats = [{"heading": "One", "icons": [], "code": ""}, {"heading": "Two", "icons": [], "code": ""}]
    out = tmp_path / "board.mp4"
    explainer.render(beats, [(0.0, 0.5), (0.5, 1.0)], out, size=(320, 180))
    frames = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                             "stream=nb_read_frames", "-of", "csv=p=0", str(out)], capture_output=True, text=True)
    assert frames.stdout.strip() == "24"
