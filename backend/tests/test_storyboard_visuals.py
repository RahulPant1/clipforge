"""Scene alignment, sequential image batches, and generated assets entering the B-roll library."""
import shutil
import subprocess
import uuid

import pytest
from PIL import Image

from app.config import settings
from app.models import VisualPrompt
from app.pipeline import broll, storyboard, visuals


@pytest.mark.parametrize("starts", [[0, 2], [1, 2], [0, 0], [0, 3]])
def test_storyboard_uses_narration_line_boundaries(starts):
    class Gemma:
        def chat_json(self, _prompt, _schema, **_options):
            return {"scenes": [{"line": index, "prompt": "Plant by a window"} for index in starts]}

    script = "Look at the soil. Water near the roots. Let it drain."
    if starts == [0, 2]:
        scenes = storyboard.plan(script, 2, Gemma())
        assert [scene["text"] for scene in scenes] == ["Look at the soil.", "Let it drain."]
    else:
        with pytest.raises(RuntimeError, match="invalid scene timing"):
            storyboard.plan(script, 2, Gemma())


def test_failed_image_stops_batch_and_preserves_prior_result(monkeypatch, tmp_path):
    from contextlib import nullcontext

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(visuals, "_server", lambda **_: nullcontext((None, "")))
    calls = []

    def generate(_session, _base, item):
        calls.append(item.prompt)
        if item.prompt == "second":
            raise TimeoutError("Image generation timed out")
        return {"id": "first-id"}

    monkeypatch.setattr(visuals, "_generate", generate)
    results = visuals.generate([VisualPrompt(prompt=name) for name in ("first", "second", "third")])
    assert calls == ["first", "second"]
    assert results == [{"id": "first-id"}, {"error": "Image generation timed out"}]


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="requires FFmpeg")
def test_save_generated_visual_as_broll(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "broll_dir", None)
    folder = tmp_path / "generated_images"
    folder.mkdir()
    ident = "a" * 32
    Image.new("RGB", (visuals.WIDTH, visuals.HEIGHT), "blue").save(folder / f"{ident}.png")

    motion, still = visuals.save(ident, True), visuals.save(ident, False)
    assert visuals.save(ident, True) == motion
    assert motion["id"] != still["id"]
    push, pan = visuals.save(ident, "push"), visuals.save(ident, "pan")
    assert len({asset["id"] for asset in (motion, still, push, pan)}) == 4
    for asset in (motion, still, push, pan):
        path, name = broll.library_assets()[asset["id"]]
        assert name.as_posix() == asset["name"]
        info = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height,nb_frames",
            "-of", "csv=p=0", str(path),
        ], text=True)
        assert info.strip() == "720,1280,192"


def test_gpu_memory_retry_resumes_after_saved_images(monkeypatch, tmp_path):
    from contextlib import nullcontext

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    attempts = []

    def server(low_memory=False, custom_nodes=False):
        return nullcontext((low_memory, ""))

    def generate(low_memory, _base, item):
        attempts.append((item.prompt, low_memory))
        if item.prompt == "second" and not low_memory:
            raise visuals.ImageMemoryError("GPU memory is full")
        return {"id": item.prompt}

    monkeypatch.setattr(visuals, "_server", server)
    monkeypatch.setattr(visuals, "_generate", generate)
    assert visuals.generate([VisualPrompt(prompt=name) for name in ("first", "second", "third")]) == [
        {"id": "first"}, {"id": "second"}, {"id": "third"},
    ]
    assert attempts == [("first", False), ("second", False), ("second", True), ("third", True)]


def test_background_storyboard_persists_progress_and_retries_only_failures(monkeypatch, tmp_path):
    import time
    from threading import Event

    from app.models import ScriptShortDraft
    from app.pipeline import script_short
    from app.pipeline.storyboard_jobs import StoryboardJobs

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    draft = script_short.save_draft(ScriptShortDraft(
        reference_image="a" * 32, visual_reference="Muted daylight",
        storyboard=[{"line": 0, "prompt": "First scene"}, {"line": 1, "prompt": "Second scene"}],
    ))
    ref = draft["id"]
    jobs = StoryboardJobs()
    started, unblock = Event(), Event()
    attempted = []

    def generate(items, *, progress):
        attempted.append([item.prompt for item in items])
        for index, item in enumerate(items):
            progress(index, None)
            if item.prompt.endswith("Second scene") and len(attempted) == 1:
                started.set()
                assert unblock.wait(3)
                progress(index, {"error": "Out of memory"})
            else:
                progress(index, {"id": f"{len(attempted)}-{index}"})

    def await_status(expected):
        for _ in range(150):
            record = jobs.get(ref)
            if record["status"] == expected:
                return record
            time.sleep(0.01)
        pytest.fail(f"Expected {expected}: {record}")

    monkeypatch.setattr(visuals, "generate", generate)
    jobs.submit(ref, [0, 1], lambda fn: fn())
    try:
        assert started.wait(3)
        assert [scene["status"] for scene in jobs.get(ref)["scenes"]] == ["ready", "running"]
    finally:
        unblock.set()
    failed = await_status("failed")
    assert failed["scenes"][0]["image_id"] == "1-0"
    assert failed["scenes"][1]["error"] == "Out of memory"
    jobs.submit(ref, [1], lambda fn: fn())
    ready = await_status("ready")
    assert ready["scenes"][0]["index"] == 1
    first = "Visual continuity: Muted daylight. Scene: First scene"
    second = "Visual continuity: Muted daylight. Scene: Second scene"
    assert attempted == [[first, second], [second]]


def test_theme_matching_reuses_assets_and_leaves_misses(monkeypatch, tmp_path):
    from app.models import ThemeAsset, ThemeMatchRequest
    from app.pipeline import themes

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "broll_dir", None)
    images = tmp_path / "generated_images"
    images.mkdir()
    image = "a" * 32
    Image.new("RGB", (12, 12)).save(images / f"{image}.png")
    track = tmp_path / "sounds" / "music" / "Piano.wav"
    track.parent.mkdir(parents=True)
    track.touch()
    themes.save(ThemeAsset(theme="Tutorial", kind="music", asset=track.name, description="Sparse piano"))
    themes.save(ThemeAsset(theme="Tutorial", kind="image", asset=image, description="Terracotta plant pot"))

    class Gemma:
        def chat_json(self, prompt, schema, **kwargs):
            if kwargs.get("images"):
                return {"reference": "Green plant in a terracotta pot"}
            assert "Terracotta plant pot" in prompt and "Sparse piano" in prompt
            return {
                "scenes": [{"candidate": 0, "reason": "Matches the pot"}, {"candidate": 0, "reason": "Duplicate"}],
                "music": {"candidate": 1, "reason": "Leaves room for speech"},
                "music_prompt": "Soft piano, instrumental.",
            }

    model = Gemma()
    assert themes.describe_reference(image, model) == "Green plant in a terracotta pot"
    matched = themes.match(ThemeMatchRequest(
        theme="tutorial", text="Look at the pot. Then water it.",
        scenes=[{"line": 0, "prompt": "Show the pot"}, {"line": 1, "prompt": "Show pouring water"}],
    ), model)
    assert matched["scenes"][0]["asset"]["asset"] == image
    assert matched["scenes"][1]["asset"] is None
    assert matched["music"]["asset"]["asset"] == "Piano.wav"


def test_reference_workflow_conditions_landscape_pixels():
    plain = visuals._workflow("A plant", 42, landscape=True)
    assert plain["4"]["inputs"]["width"] == visuals.HEIGHT
    anchored = visuals._workflow("Water the plant", 42, reference="reference.png")
    assert anchored["4"]["inputs"]["image"] == "reference.png"
    assert anchored["5"]["inputs"]["latent_image"] == ["8", 0]
    assert anchored["5"]["inputs"]["denoise"] < 1


def test_cast_identity_adds_the_face_adapter_or_falls_back(monkeypatch, tmp_path):
    from contextlib import nullcontext

    monkeypatch.setattr(settings, "cast_outfit_weight", 0.0)  # face adapter alone (the outfit chain has its own test)
    graph = visuals._workflow("a woman in a kitchen", 7, identity="asha.png")
    assert graph["13"]["class_type"] == "IPAdapterAdvanced" and graph["5"]["inputs"]["model"] == ["13", 0]
    assert graph["13"]["inputs"]["start_at"] == settings.cast_identity_start and graph["12"]["inputs"]["image"] == \
        "asha.png"
    assert "13" not in visuals._workflow("a street", 7)

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    servers, seen = [], []

    def server(low_memory=False, custom_nodes=False):
        servers.append(custom_nodes)
        return nullcontext((None, ""))

    def generate(_session, _base, item):
        seen.append(item.identity_image)
        return {"id": item.prompt}

    monkeypatch.setattr(visuals, "_server", server)
    monkeypatch.setattr(visuals, "_generate", generate)
    portrait = "a" * 32
    monkeypatch.setattr(visuals, "identity_setup", lambda: None)
    visuals.generate([VisualPrompt(prompt="one", identity_image=portrait), VisualPrompt(prompt="two")])
    assert servers == [True] and seen == [portrait, None]  # custom nodes only load when a shot needs them
    monkeypatch.setattr(visuals, "identity_setup", lambda: "Cast identity needs the IPAdapter nodes")
    visuals.generate([VisualPrompt(prompt="one", identity_image=portrait)])
    assert servers == [True, False] and seen[-1] is None  # missing setup: prompt only, never a failed shot
    visuals.generate([VisualPrompt(prompt="plain")])
    assert servers[-1] is False


def test_best_of_n_retries_with_new_seeds_and_keeps_the_best(monkeypatch, tmp_path):
    from contextlib import nullcontext

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(visuals, "_server", lambda **_: nullcontext((None, "")))
    seeds = []

    def generate(_session, _base, item):
        seeds.append(item.seed)
        return {"id": f"{item.prompt}-{len(seeds)}", "seed": item.seed}

    scores = {"a-1": (False, 0.2), "a-2": (True, 0.6), "b-3": (False, 0.4), "b-4": (False, 0.1), "b-5": (False, 0.3)}
    discarded = []
    monkeypatch.setattr(visuals, "discard", discarded.append)
    monkeypatch.setattr(visuals, "_generate", generate)
    results = visuals.generate(
        [VisualPrompt(prompt="a", seed=10), VisualPrompt(prompt="b", seed=20)], attempts=3,
        judge=lambda index, result: {"passed": scores[result["id"]][0], "score": scores[result["id"]][1]})
    step = visuals.RETRY_SEED_STEP
    assert seeds == [10, 10 + step, 20, 20 + step, 20 + 2 * step]  # "a" stops at its first pass
    assert results[0]["id"] == "a-2" and results[0]["passed"] and len(results[0]["attempts"]) == 2
    assert results[1]["id"] == "b-3" and not results[1]["passed"] and len(results[1]["attempts"]) == 3
    assert sorted(discarded) == ["a-1", "b-4", "b-5"]  # only the chosen takes stay on disk


def test_flux_and_upscale_workflows_and_fallbacks(monkeypatch, tmp_path):
    from contextlib import nullcontext

    flux = visuals._workflow("a lighthouse", 3, model="flux", upscale=True)
    assert flux["1"]["class_type"] == "UnetLoaderGGUF" and flux["1c"]["inputs"]["type"] == "flux"
    assert flux["4"]["class_type"] == "EmptySD3LatentImage" and flux["6"]["inputs"]["vae"] == ["1v", 0]
    assert flux["5"]["inputs"]["scheduler"] == "simple" and flux["7"]["inputs"]["images"] == ["22", 0]
    assert flux["22"]["inputs"]["scale_by"] == 0.5
    with_face = visuals._workflow("Asha", 3, model="flux", identity="asha.png")
    assert with_face["1"]["class_type"] == "CheckpointLoaderSimple"  # the face adapter is SDXL-only
    img2img = visuals._workflow("x", 3, model="flux", reference="ref.png")
    assert img2img["4"]["class_type"] == "LoadImage" and img2img["8"]["inputs"]["vae"] == ["1v", 0]

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    servers, seen = [], []
    monkeypatch.setattr(visuals, "_server", lambda **kw: servers.append(kw) or nullcontext((None, "")))
    monkeypatch.setattr(visuals, "_generate", lambda s, b, item: seen.append((item.model, item.upscale)) or {"id": "x"})
    monkeypatch.setattr(visuals, "flux_setup", lambda: "FLUX needs ae.safetensors")
    monkeypatch.setattr(visuals, "upscale_setup", lambda: "Upscaling needs RealESRGAN_x4plus.pth")
    visuals.generate([VisualPrompt(prompt="a", model="flux", upscale=True)])
    assert seen[-1] == ("sdxl", False) and servers[-1]["custom_nodes"] is False  # missing files: plain SDXL
    monkeypatch.setattr(visuals, "flux_setup", lambda: None)
    visuals.generate([VisualPrompt(prompt="a", model="flux")])
    assert seen[-1][0] == "flux" and servers[-1]["custom_nodes"] is True  # GGUF nodes load only for FLUX


def test_discard_removes_only_generated_stills(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    visuals._root().mkdir(parents=True)
    ident = "d" * 32
    for name in (f"{ident}.png", f"{ident}.depth.png"):
        (visuals._root() / name).write_bytes(b"x")
    visuals.discard(ident)
    visuals.discard("../../etc")  # not an id: ignored
    assert not any(visuals._root().iterdir())


def test_face_pass_repaints_each_face_from_its_own_portrait(monkeypatch, tmp_path):
    from io import BytesIO

    from PIL import Image

    from app.models import FaceRef
    from app.pipeline import face_id

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    visuals._root().mkdir(parents=True)
    portraits = []
    for colour in ("red", "blue"):
        ident = uuid.uuid4().hex
        Image.new("RGB", (64, 64), colour).save(visuals._root() / f"{ident}.png")
        portraits.append(ident)
    shot = Image.new("RGB", (768, 1024), "grey")
    monkeypatch.setattr(face_id, "boxes", lambda picture: [(520, 300, 120, 150), (130, 320, 110, 140)])
    monkeypatch.setattr(face_id, "assign", lambda picture, found, portraits: [1, 0])  # first portrait = left face
    uploaded = []

    class Session:
        def post(self, url, files=None, **kwargs):
            name, data, _ = files["image"]
            uploaded.append((name, data))

            class Response:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {"name": name}
            return Response()

    def run_graph(session, base, graph, output="7"):  # "repaint" the crop in its identity's colour
        identity = next(data for name, data in uploaded if name == graph["12"]["inputs"]["image"])
        colour = Image.open(BytesIO(identity)).getpixel((0, 0))
        return visuals._png(Image.new("RGB", (visuals.FACE_CROP, visuals.FACE_CROP), colour))

    monkeypatch.setattr(visuals, "_run_graph", run_graph)
    refs = [FaceRef(portrait=portraits[0], prompt="a"), FaceRef(portrait=portraits[1], prompt="b")]
    result = Image.open(BytesIO(visuals._refine_faces(Session(), "", visuals._png(shot), refs, 7)))
    assert result.getpixel((185, 390))[0] > 200  # left face (x 130-240) → the first portrait (red)
    assert result.getpixel((580, 375))[2] > 200  # right face → the second (blue)
    assert result.getpixel((10, 10)) == (128, 128, 128) and result.getpixel((384, 900)) == (128, 128, 128)
    monkeypatch.setattr(face_id, "boxes", lambda picture: [(520, 300, 120, 150)])
    assert visuals._refine_faces(Session(), "", visuals._png(shot), refs, 7) == visuals._png(shot)  # one face


def test_faces_are_matched_to_characters_by_clothing_not_screen_side(tmp_path):
    from PIL import Image, ImageDraw

    from app.pipeline import face_id

    scene = Image.new("RGB", (768, 1024), (200, 200, 200))
    draw = ImageDraw.Draw(scene)
    draw.rectangle((40, 420, 330, 900), fill=(40, 140, 50))  # green hoodie on the LEFT person
    draw.rectangle((420, 420, 720, 900), fill=(230, 190, 30))  # yellow kurta on the RIGHT person
    found = [(140, 250, 100, 120), (520, 250, 100, 120)]
    portraits = []
    for name, colour in (("asha", (230, 190, 30)), ("kabir", (40, 140, 50))):
        portrait = Image.new("RGB", (768, 1024), (200, 200, 200))
        ImageDraw.Draw(portrait).rectangle((0, 760, 768, 1024), fill=colour)
        portrait.save(tmp_path / f"{name}.png")
        portraits.append(tmp_path / f"{name}.png")
    assert face_id.assign(scene, found, portraits) == [1, 0]  # Asha (yellow) is the right-hand face


def test_outfit_adapter_chains_after_the_face_adapter(monkeypatch, tmp_path):
    folder = tmp_path / "ComfyUI/models/ipadapter"
    folder.mkdir(parents=True)
    monkeypatch.setattr(settings, "comfyui_dir", tmp_path)
    monkeypatch.setattr(settings, "cast_outfit_weight", 0.8)
    assert "15" not in visuals._workflow("Asha", 1, identity="asha.png")  # no outfit model: face adapter only
    (folder / visuals.OUTFIT_ADAPTER).write_bytes(b"x")
    graph = visuals._workflow("Asha", 1, identity="asha.png")
    assert graph["15"]["inputs"]["model"] == ["13", 0] and graph["5"]["inputs"]["model"] == ["15", 0]
    assert graph["15"]["inputs"]["weight"] == 0.8 and graph["15"]["inputs"]["image"] == ["12", 0]
    cut = visuals._workflow("Asha", 1, identity="asha.png", outfit="asha-outfit.png")
    assert cut["15"]["inputs"]["image"] == ["16", 0] and cut["16"]["inputs"]["image"] == "asha-outfit.png"
    monkeypatch.setattr(settings, "cast_outfit_weight", 0.0)
    assert "15" not in visuals._workflow("Asha", 1, identity="asha.png")
