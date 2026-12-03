"""Voice-driven talking shots (Wan S2V): graph, voice gating, setup guard, and story routing (ComfyUI faked)."""
import subprocess

import numpy as np
import pytest

from app.config import settings
from app.models import Shot
from app.pipeline import story_job, talking


def test_graph_uses_the_distill_lora_at_cfg_1_and_the_voice():
    graph = talking.graph("still.png", "voice.wav", "Zara talks", seed=5, frames=29, size=(480, 832), steps=8)
    assert graph["12"]["inputs"]["steps"] == 8 and graph["12"]["inputs"]["cfg"] == 1.0
    assert graph["16"]["class_type"] == "LoraLoaderModelOnly" and graph["11"]["inputs"]["model"] == ["16", 0]
    assert graph["10"]["inputs"]["audio_encoder_output"] == ["6", 0] and graph["5"]["inputs"]["audio"] == "voice.wav"
    assert (graph["10"]["inputs"]["width"], graph["10"]["inputs"]["height"]) == (480, 832)


def test_without_a_lora_it_runs_the_full_20_step_recipe(monkeypatch):
    monkeypatch.setattr(settings, "s2v_lora", "")
    graph = talking.graph("s.png", "v.wav", "x", seed=1, frames=29, size=(480, 832), steps=20)
    assert "16" not in graph and graph["11"]["inputs"]["model"] == ["1", 0] and graph["12"]["inputs"]["cfg"] == 6.0


def test_frames_follow_the_scene_at_16_fps_and_are_capped():
    assert talking.frames_for(1.55) == 29 and (talking.frames_for(1.55) - 1) % 4 == 0
    assert talking.frames_for(30) == talking.MAX_FRAMES


def test_the_other_characters_lines_are_silenced(tmp_path):
    narration = tmp_path / "n.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=4", "-ar", "16000",
                    str(narration)], check=True)
    out = talking.voice_for(narration, 1.0, 3.0, [(0.5, 1.0)], tmp_path / "v.wav")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "f32le", "-"], capture_output=True,
                         check=True).stdout
    samples = np.frombuffer(raw, np.float32)
    assert abs(samples.size - 32000) < 400  # the scene's 2 s
    assert np.abs(samples[9000:15000]).max() > 0.1 and np.abs(samples[:7000]).max() == 0  # own line only
    assert np.abs(samples[17000:]).max() == 0


def test_setup_refuses_without_files_or_memory(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "comfyui_dir", tmp_path)
    assert "S2V needs" in talking.setup()
    for folder, name in (("unet", settings.s2v_unet), ("audio_encoders", talking.AUDIO_ENCODER),
                         ("vae", talking.VAE), ("text_encoders", "umt5-xxl-encoder-Q5_K_M.gguf"),
                         ("loras", settings.s2v_lora)):
        (tmp_path / "ComfyUI/models" / folder).mkdir(parents=True, exist_ok=True)
        (tmp_path / "ComfyUI/models" / folder / name).write_bytes(b"x")
    monkeypatch.setattr(talking, "ram_gb", lambda: 8.7)
    assert "WSL memory" in talking.setup()  # the 14B model would crash a 9 GB WSL
    monkeypatch.setattr(talking, "ram_gb", lambda: 11.7)
    assert talking.setup() is None
    monkeypatch.setattr(settings, "talk_engine", "mouth")
    assert talking.setup() is not None


def test_story_mode_falls_back_to_the_painted_mouth(monkeypatch):
    monkeypatch.setattr(talking, "setup", lambda: None)
    assert story_job.talking_mode(story_job.StoryOptions(motion="ltx")) == ("s2v", None)
    assert story_job.talking_mode(story_job.StoryOptions(motion="push"))[0] == "mouth"  # stills: nothing to drive
    assert story_job.talking_mode(story_job.StoryOptions(motion="ltx", talking="mouth")) == ("mouth", None)
    monkeypatch.setattr(talking, "setup", lambda: "needs memory")
    assert story_job.talking_mode(story_job.StoryOptions(motion="ltx")) == ("mouth", "needs memory")
    with pytest.raises(ValueError):
        story_job.talking_mode(story_job.StoryOptions(motion="ltx", talking="s2v"))


def test_speaking_shots_go_to_s2v_and_a_failed_one_falls_back(monkeypatch, tmp_path):
    from app.pipeline import animate, script_short

    plan = [Shot(kind="two_shot", cast=["zara", "tiko"]), Shot(kind="close_up", cast=["zara"], speaker="zara"),
            Shot(kind="close_up", cast=["tiko"], speaker="tiko")]
    planned = {"talking": "s2v", "scene_starts": [0, 1, 2], "speakers": ["zara", "zara", "tiko"], "seed": 1,
               "revisions": [0, 0, 0], "images": ["a", "b", "c"], "prompts": ["pa", "pb", "pc"],
               "motion": [None] * 3, "preview_id": "p"}
    meta = {"lines": [{"start": 0.0, "end": 1.0}, {"start": 1.5, "end": 2.5}, {"start": 3.0, "end": 4.0}],
            "duration": 4.2}
    monkeypatch.setattr(script_short, "preview_file", lambda ident: tmp_path / "n.wav")
    monkeypatch.setattr(talking, "voice_for", lambda n, a, b, keep, out: out)
    spoken, animated = [], []

    def speak_many(items, **kwargs):
        spoken.append([item[0] for item in items])
        return [{"asset": "s" * 24, "name": "Generated/AI motion b (s2v).mp4", "seconds": 300, "frames": 29},
                {"error": "out of memory"}]

    def animate_many(items, **kwargs):
        animated.append([item[0] for item in items])
        return [{"asset": f"{item[0]}" * 24, "name": f"Generated/{item[0]}.mp4"} for item in items]

    monkeypatch.setattr(talking, "speak_many", speak_many)
    monkeypatch.setattr(animate, "animate_many", animate_many)
    story_job._motion(planned, plan, [0, 1, 2], meta, story_job.StoryOptions(motion="ltx"), lambda *a: None)
    assert spoken == [["b", "c"]] and animated == [["a", "c"]]  # Tiko's failed S2V shot moves the ordinary way
    assert planned["motion"][1]["engine"] == "s2v" and "engine" not in planned["motion"][2]


def test_the_smaller_text_encoder_is_used_when_present(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "comfyui_dir", tmp_path)
    assert talking.text_encoder() == "umt5-xxl-encoder-Q5_K_M.gguf"  # not downloaded: Wan's own
    folder = tmp_path / "ComfyUI/models/text_encoders"
    folder.mkdir(parents=True)
    (folder / settings.s2v_text_encoder).write_bytes(b"x")
    assert talking.text_encoder() == settings.s2v_text_encoder
    graph = talking.graph("s.png", "v.wav", "x", 1, 29, (480, 832))
    assert graph["2"]["inputs"]["clip_name"] == settings.s2v_text_encoder


def test_a_take_with_invented_text_is_rendered_again(monkeypatch, tmp_path):
    """S2V drew fake subtitles under Tiko in Cake Chaos: a second take is made and the cleaner one kept."""
    from contextlib import contextmanager

    from app.pipeline import animate, visuals

    monkeypatch.setattr(talking, "setup", lambda: None)

    @contextmanager
    def server(**kwargs):
        yield None, "http://comfy"

    monkeypatch.setattr(visuals, "_server", server)
    monkeypatch.setattr(visuals, "image_path", lambda ident: tmp_path / "still.png")
    from PIL import Image

    Image.new("RGB", (64, 96)).save(tmp_path / "still.png")
    monkeypatch.setattr(animate, "_upload", lambda *a: "still.png")
    monkeypatch.setattr(talking, "_upload_audio", lambda *a: "voice.wav")
    seeds = []
    monkeypatch.setattr(visuals, "_run_graph", lambda s, b, graph, **k: seeds.append(graph["12"]["inputs"]["seed"])
                        or b"video")
    monkeypatch.setattr(animate, "_save", lambda video, image_id, engine, size, variant=0, take=0: {
        "asset": f"{take:024d}", "name": f"Generated/take{take}.mp4"})
    texts = {"Generated/take0.mp4": 0.005, "Generated/take1.mp4": 0.0}
    monkeypatch.setattr(talking, "_invented_text", lambda name, image_id: texts[name])
    result = talking.speak_many([("a" * 32, "Tiko talks", tmp_path / "v.wav", 1.5)], seed=10)[0]
    assert result["name"] == "Generated/take1.mp4" and result["text"] == 0.0 and len(seeds) == 2
    assert seeds[1] - seeds[0] == visuals.RETRY_SEED_STEP
    texts["Generated/take1.mp4"] = 0.009  # both takes have text: the one with less is kept
    seeds.clear()
    assert talking.speak_many([("a" * 32, "x", tmp_path / "v.wav", 1.5)], seed=10)[0]["name"] == "Generated/take0.mp4"
