"""Image-to-video for story shots: frame counts, graphs, setup checks, saving and the API route (no GPU)."""
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import settings
from app.pipeline import animate, broll, visuals


def test_frame_counts_follow_each_engine():
    assert animate.frames_for(3.0, "ltx") == 65 and (65 - 1) % 8 == 0  # LTX: 8k+1
    assert animate.frames_for(10.0, "ltx") == 73  # capped; the short holds the last frame
    assert animate.frames_for(3.0, "wan") == 69 and (69 - 1) % 4 == 0  # Wan: 4k+1
    assert animate.frames_for(0.5, "wan") == 25


def test_graphs_start_from_the_still_and_save_video():
    ltx = animate.ltx_graph("still.png", "Asha speaking", 7, 65, (256, 448))
    assert ltx["7"]["inputs"]["image"] == ["6", 0] and ltx["6"]["inputs"]["image"] == "still.png"
    assert ltx["16"]["inputs"]["strength"] == animate.END_GUIDE and ltx["13"]["class_type"] == "SaveVideo"
    assert ltx["7"]["inputs"]["width"] == 256 and ltx["7"]["inputs"]["length"] == 65
    wan = animate.wan_graph("still.png", "Asha speaking", 7, 69, (480, 832))
    assert wan["7"]["class_type"] == "Wan22ImageToVideoLatent" and wan["7"]["inputs"]["start_image"] == ["6", 0]
    assert wan["1"]["inputs"]["unet_name"] == animate.WAN_FILES["unet"] and wan["13"]["class_type"] == "SaveVideo"
    assert "keep the exact same person" in animate.motion_prompt("Asha at a table.")


def test_setup_lists_missing_files(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "comfyui_dir", tmp_path)
    assert "LTX motion needs" in animate.setup("ltx") and "ComfyUI-GGUF" in animate.setup("wan")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_saved_clip_matches_the_short_frame(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "broll_dir", tmp_path / "broll")
    raw = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=512x896:r=24:d=1", "-pix_fmt",
                    "yuv420p", str(raw)], check=True)
    saved = animate._save(raw.read_bytes(), "a" * 32, "ltx", (720, 1280))
    path = broll.library_root() / saved["name"]
    size = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                           str(path)], capture_output=True, text=True).stdout.strip()
    assert size == "720,1280" and "AI motion aaaaaaaaaaaa (ltx)" in saved["name"]


def test_api_routes_ai_motion_to_animate(monkeypatch, tmp_path):
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    visuals._root().mkdir(parents=True)
    ident = uuid.uuid4().hex
    Image.new("RGB", (768, 1024), "teal").save(visuals._root() / f"{ident}.png")
    calls = []

    def animate_many(items, *, engine, aspect, **kwargs):
        calls.append((items, engine, aspect))
        return [{"asset": "b" * 24, "name": "Generated/AI motion x (ltx).mp4"}]

    monkeypatch.setattr(animate, "animate_many", animate_many)
    client = TestClient(create_app(start_worker=False))
    reply = client.post(f"/api/script-shorts/images/{ident}/broll",
                        json={"motion": "ai-motion", "prompt": "Asha at a table", "seconds": 4})
    assert reply.status_code == 200 and reply.json()["id"] == "b" * 24
    assert calls == [([(ident, "Asha at a table", 4.0)], settings.motion_engine, "portrait")]
    monkeypatch.setattr(animate, "animate_many", lambda items, **kw: [{"error": "LTX motion needs x"}])
    assert client.post(f"/api/script-shorts/images/{ident}/broll", json={"motion": "ai-motion"}).status_code == 502


def test_a_clip_that_loses_the_face_is_rendered_again(monkeypatch, tmp_path):
    from contextlib import nullcontext

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "broll_dir", tmp_path / "broll")
    visuals._root().mkdir(parents=True)
    ident = uuid.uuid4().hex
    Image.new("RGB", (768, 1024), "teal").save(visuals._root() / f"{ident}.png")
    monkeypatch.setattr(animate, "setup", lambda engine: None)
    monkeypatch.setattr(visuals, "_server", lambda **kw: nullcontext((None, "")))
    monkeypatch.setattr(animate, "_upload", lambda *a: "still.png")
    seeds = []

    def run_graph(session, base, graph, **kw):
        seeds.append(graph["10"]["inputs"]["noise_seed"])
        return b"video"

    def save(video, image_id, engine, size, take=0, variant=0):
        name = f"Generated/clip {take}.mp4"
        (broll.library_root() / name).parent.mkdir(parents=True, exist_ok=True)
        (broll.library_root() / name).write_bytes(video)
        return {"asset": f"{take:024d}", "name": name}

    verdicts = iter([({"asha": 0.46}, False), ({"asha": 0.61}, True)])
    monkeypatch.setattr(visuals, "_run_graph", run_graph)
    monkeypatch.setattr(animate, "_save", save)
    monkeypatch.setattr(animate, "_cast_check", lambda name, frames, expected: next(verdicts))
    result = animate.animate_many([(ident, "Asha", 3.0)], seed=10, attempts=3, portraits=[{"asha": tmp_path}])[0]
    assert result["tries"] == 2 and result["passed"] and result["cast"] == {"asha": 0.61}
    assert seeds == [10, 10 + visuals.RETRY_SEED_STEP]
    assert not (broll.library_root() / "Generated/clip 0.mp4").exists()  # the failed take is deleted


def test_a_remade_shot_gets_its_own_clip_name(monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd[-1])
        Path(cmd[-1]).write_bytes(b"clip")  # ffmpeg writes the staged file

    monkeypatch.setattr(animate.subprocess, "run", run)
    first = animate._save(b"v", "a" * 32, "ltx", (720, 1280))
    again = animate._save(b"v", "a" * 32, "ltx", (720, 1280), variant=2)
    assert first["name"].endswith("(ltx).mp4") and again["name"].endswith("(ltx, v2).mp4")
    assert first["asset"] != again["asset"]  # the cut cache and the previous take stay valid
