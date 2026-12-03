"""Lip-sync wrapper: setup check, the scene's audio slice, video-only B-roll output, worker errors (no GPU)."""
import json
import shutil
import subprocess

import pytest

from app.config import settings
from app.pipeline import broll, lipsync

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def test_setup_lists_missing_pieces(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "musetalk_dir", tmp_path / "none")
    assert "unet.pth" in lipsync.setup()


def test_scene_slice_and_saved_clip(monkeypatch, tmp_path):
    monkeypatch.setattr(lipsync, "setup", lambda: None)
    monkeypatch.setattr(settings, "broll_dir", tmp_path / "broll")
    narration, clip = tmp_path / "voice.wav", tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=4", str(narration)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=72x128:r=24:d=1", "-pix_fmt", "yuv420p",
                    str(clip)], check=True)
    seen = {}
    real_run = subprocess.run

    def run(command, **kwargs):
        if str(lipsync.WORKER) not in command:
            return real_run(command, **kwargs)
        job = json.loads(open(command[-1]).read())
        seen["seconds"] = float(real_run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                          "csv=p=0", job["audio"]], capture_output=True, text=True).stdout)
        shutil.copyfile(job["video"], job["out"])
        return subprocess.CompletedProcess(command, 0, 'LIPSYNC_DONE {"frames": 36}\n', "")

    monkeypatch.setattr(lipsync.subprocess, "run", run)
    result = lipsync.sync_scene(clip, narration, 1.0, 2.5, "abc-1")
    assert seen["seconds"] == pytest.approx(1.5, abs=0.05)  # only this scene's part of the narration
    saved = broll.library_root() / result["name"]
    streams = real_run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(saved)],
                       capture_output=True, text=True).stdout.split()
    assert streams == ["video"] and result["frames"] == 36 and "(lip-sync)" in result["name"]
    monkeypatch.setattr(lipsync.subprocess, "run", lambda command, **kw: real_run(command, **kw)
                        if str(lipsync.WORKER) not in command else subprocess.CompletedProcess(command, 1, "", "OOM"))
    with pytest.raises(RuntimeError, match="OOM"):
        lipsync.sync_scene(clip, narration, 0, 1, "x")
