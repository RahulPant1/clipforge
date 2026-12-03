"""Animate a checked still into a short video shot (image-to-video), so characters move instead of the camera.

The WhatsApp reference cuts are generated video: people shift, turn and react. Our story shots were stills with a
push or parallax. animate() starts FROM the approved still (cast face and eyeline already passed shots.judge), so
identity holds at frame 0, and asks for small, natural motion. Two local engines, both run through the app's own
ComfyUI (visuals._server(video=True)):
  ltx  LTX-Video 2B 0.9.8 distilled FP8 (already installed for the LTX trials): 8-step distilled sampling at
       PORTRAIT_LTX, the spatial upscaler, then the official refine pass; an end-frame guide (END_GUIDE, measured:
       0.3 holds the face without freezing motion) brings the last frame back to the still.
  wan  Wan 2.2 TI2V 5B (Apache-2.0) as GGUF Q5_K_M + UMT5 GGUF + Wan 2.2 VAE, native Wan22ImageToVideoLatent
       with the still as the start image, at PORTRAIT_WAN.
Measured on two run-5 stills (2.7-2.9 s each): LTX ~20 s per shot, 7.3 GB peak, faces 0.58 / 0.54, a head turn
with a blurred moving hand; Wan ~225 s per shot (11x), 6.7 GB peak but WSL MemAvailable down to 131 MiB, faces
0.62 / 0.58 and natural speaking gestures with sharp hands. LTX is the default; Wan is for final renders once
WSL has more memory (.wslconfig).
The clip is scaled to the short's frame (720x1280 / 1280x720) and saved as B-roll "Generated/AI motion …". Cast
identity through the clip is checked afterwards by Check shots (face_id.cast_match on the cut), like any shot.
"""
import logging
import secrets
import subprocess
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from ..config import settings
from ..files import atomic_output
from . import broll, visuals

log = logging.getLogger(__name__)

FPS = 24
PORTRAIT_LTX = (384, 672)  # x2 by the spatial upscaler → 768x1344. Was 256x448: a character in a wide had a ~30 px
# face and the upscaler + refine re-drew it (Zara's goggles, shirt). benchmarks/wide_motion_trial.py on one two-shot:
# 256 → identity 0.885/0.831, motion 1.55, 34 s; 384 → 0.958/0.923, motion 0.86 (smaller gestures), 31 s
PORTRAIT_WAN = (480, 832)
END_GUIDE = 0.3
REFINE_SIGMAS = "0.9094, 0.7250, 0.4219, 0.0"
NEGATIVE = ("face warping, morphing, distorted face, extra limbs, extra fingers, flicker, jump cut, scene change, "
            "text, watermark, camera shake")
MOTION = ("subtle natural motion: blinking, breathing, small head and hand movements, hair moving slightly; "
          "the camera stays almost still; keep the exact same person, face, clothes and room")
ENGINES = ("ltx", "wan")
WAN_FILES = {"unet": "Wan2.2-TI2V-5B-Q5_K_M.gguf", "text_encoders": "umt5-xxl-encoder-Q5_K_M.gguf",
             "vae": "wan2.2_vae.safetensors"}
LTX_FILES = {"checkpoints": "ltxv-2b-0.9.8-distilled-fp8.safetensors",
             "latent_upscale_models": "ltxv-spatial-upscaler-0.9.8.safetensors",
             "text_encoders": "t5xxl_fp8_e4m3fn.safetensors"}


def setup(engine: str) -> str | None:
    """None when the engine's files are in ComfyUI's model folders, else what is missing."""
    root = settings.comfyui_dir.expanduser() / "ComfyUI/models"
    files = WAN_FILES if engine == "wan" else LTX_FILES
    missing = [name for folder, name in files.items() if not (root / folder / name).exists()]
    if engine == "wan" and not (root.parent / "custom_nodes/ComfyUI-GGUF/__init__.py").is_file():
        missing.append("ComfyUI-GGUF nodes")
    if engine == "wan":  # the GGUF UMT5 tokenizer needs protobuf + sentencepiece in ComfyUI's venv
        python = settings.comfyui_dir.expanduser() / "venv/bin/python"
        found = python.is_file() and not subprocess.run(
            [str(python), "-c", "import google.protobuf, sentencepiece"], capture_output=True).returncode
        if not found:
            missing.append("protobuf + sentencepiece in ComfyUI's venv")
    return f"{engine.upper()} motion needs {', '.join(missing)}" if missing else None


def frames_for(seconds: float, engine: str) -> int:
    """Frame count for a shot: LTX wants 8k+1, Wan 4k+1; capped (memory) — a shorter clip holds its last frame."""
    cap = 73 if engine == "ltx" else 81
    step = 8 if engine == "ltx" else 4
    wanted = min(cap, max(25, round(seconds * FPS)))
    return (wanted - 1) // step * step + 1


def ltx_graph(image: str, prompt: str, seed: int, frames: int, size: tuple[int, int], *, upscale: bool = True,
              refine: bool = True) -> dict:
    """size = the first pass. upscale: LTX's latent upscaler (2x); refine: its second sampling pass, which sharpens
    but re-draws small faces (wide shots: Zara's goggles and shirt changed)."""
    width, height = size
    nodes = {
        "1": ("CheckpointLoaderSimple", {"ckpt_name": LTX_FILES["checkpoints"]}),
        "2": ("CLIPLoader", {"clip_name": LTX_FILES["text_encoders"], "type": "ltxv", "device": "default"}),
        "3": ("CLIPTextEncode", {"clip": ["2", 0], "text": prompt}),
        "4": ("CLIPTextEncode", {"clip": ["2", 0], "text": NEGATIVE}),
        "5": ("LTXVConditioning", {"positive": ["3", 0], "negative": ["4", 0], "frame_rate": FPS}),
        "6": ("LoadImage", {"image": image}),
        "7": ("LTXVImgToVideo", {"positive": ["5", 0], "negative": ["5", 1], "vae": ["1", 2], "image": ["6", 0],
                                 "width": width, "height": height, "length": frames, "batch_size": 1,
                                 "strength": 1.0}),
        "8": ("KSamplerSelect", {"sampler_name": "euler"}),
        "9": ("ManualSigmas", {"sigmas": "1.0, 0.9937, 0.9875, 0.9812, 0.9750, 0.9094, 0.7250, 0.0"}),
        "16": ("LTXVAddGuide", {"positive": ["7", 0], "negative": ["7", 1], "vae": ["1", 2], "latent": ["7", 2],
                                "image": ["6", 0], "frame_idx": -1, "strength": END_GUIDE}),
        "10": ("SamplerCustom", {"model": ["1", 0], "add_noise": True, "noise_seed": seed, "cfg": 1,
                                 "positive": ["16", 0], "negative": ["16", 1], "sampler": ["8", 0],
                                 "sigmas": ["9", 0], "latent_image": ["16", 2]}),
        "17": ("LTXVCropGuides", {"positive": ["16", 0], "negative": ["16", 1], "latent": ["10", 0]}),
        "14": ("LatentUpscaleModelLoader", {"model_name": LTX_FILES["latent_upscale_models"]}),
        "15": ("LTXVLatentUpsampler", {"samples": ["17", 2], "upscale_model": ["14", 0], "vae": ["1", 2]}),
        "18": ("LTXVImgToVideoInplace", {"vae": ["1", 2], "image": ["6", 0], "latent": ["15", 0], "strength": 1.0,
                                         "bypass": False}),
        "19": ("LTXVAddGuide", {"positive": ["17", 0], "negative": ["17", 1], "vae": ["1", 2], "latent": ["18", 0],
                                "image": ["6", 0], "frame_idx": -1, "strength": END_GUIDE}),
        "20": ("ManualSigmas", {"sigmas": REFINE_SIGMAS}),
        "21": ("SamplerCustom", {"model": ["1", 0], "add_noise": True, "noise_seed": seed + 1, "cfg": 1,
                                 "positive": ["19", 0], "negative": ["19", 1], "sampler": ["8", 0],
                                 "sigmas": ["20", 0], "latent_image": ["19", 2]}),
        "22": ("LTXVCropGuides", {"positive": ["19", 0], "negative": ["19", 1], "latent": ["21", 0]}),
        "11": ("VAEDecodeTiled", {"samples": ["22", 2], "vae": ["1", 2], "tile_size": 256, "overlap": 64,
                                  "temporal_size": 32, "temporal_overlap": 8}),
        "12": ("CreateVideo", {"images": ["11", 0], "fps": FPS}),
        "13": ("SaveVideo", {"video": ["12", 0], "filename_prefix": "clipforge-ltx", "format": "mp4",
                             "codec": "h264"}),
    }
    if not upscale:  # decode the first pass as it is
        for key in ("14", "15", "18", "19", "20", "21", "22"):
            nodes.pop(key)
        nodes["11"][1]["samples"] = ["17", 2]
    elif not refine:  # the upscaled latent with the still put back on frame 0, no second sampling pass
        for key in ("19", "20", "21", "22"):
            nodes.pop(key)
        nodes["11"][1]["samples"] = ["18", 0]
    return {key: {"class_type": node, "inputs": inputs} for key, (node, inputs) in nodes.items()}


def wan_graph(image: str, prompt: str, seed: int, frames: int, size: tuple[int, int], steps: int = 20) -> dict:
    width, height = size
    nodes = {
        "1": ("UnetLoaderGGUF", {"unet_name": WAN_FILES["unet"]}),
        "2": ("CLIPLoaderGGUF", {"clip_name": WAN_FILES["text_encoders"], "type": "wan"}),
        "3": ("VAELoader", {"vae_name": WAN_FILES["vae"]}),
        "4": ("CLIPTextEncode", {"clip": ["2", 0], "text": prompt}),
        "5": ("CLIPTextEncode", {"clip": ["2", 0], "text": NEGATIVE}),
        "6": ("LoadImage", {"image": image}),
        "7": ("Wan22ImageToVideoLatent", {"vae": ["3", 0], "width": width, "height": height, "length": frames,
                                          "batch_size": 1, "start_image": ["6", 0]}),
        "8": ("ModelSamplingSD3", {"model": ["1", 0], "shift": 8.0}),
        "9": ("KSampler", {"model": ["8", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["7", 0],
                           "seed": seed, "steps": steps, "cfg": 5.0, "sampler_name": "uni_pc",
                           "scheduler": "simple", "denoise": 1.0}),
        "10": ("VAEDecode", {"samples": ["9", 0], "vae": ["3", 0]}),
        "12": ("CreateVideo", {"images": ["10", 0], "fps": FPS}),
        "13": ("SaveVideo", {"video": ["12", 0], "filename_prefix": "clipforge-wan", "format": "mp4",
                             "codec": "h264"}),
    }
    return {key: {"class_type": node, "inputs": inputs} for key, (node, inputs) in nodes.items()}


def motion_prompt(shot_prompt: str) -> str:
    return f"{shot_prompt.strip().rstrip('.')}. {MOTION}"


def _upload(session, base, picture: Image.Image, name: str) -> str:
    buffer = BytesIO()
    picture.save(buffer, format="PNG")
    stored = session.post(base + "/upload/image", timeout=30, files={"image": (name, buffer.getvalue(), "image/png")})
    stored.raise_for_status()
    result = stored.json()
    return "/".join(part for part in (result.get("subfolder"), result["name"]) if part)


def _fit(picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    from PIL import ImageOps

    return ImageOps.fit(picture.convert("RGB"), size, Image.LANCZOS)


def animate_many(items: list[tuple[str, str, float]], *, engine: str = "ltx", aspect: str = "portrait",
                 seed: int | None = None, progress=None, portraits: list[dict | None] | None = None,
                 attempts: int = 1, variant: int = 0) -> list[dict]:
    """items = [(still image id, shot prompt, seconds)] → one ComfyUI session, one model load. Each result:
    {"asset": B-roll id, "name", "seconds" (generation), "frames", "cast", "tries"} or {"error"}.
    portraits[i] = {cast id: portrait path} (shots.portraits): the clip must keep every face (face_id.cast_match,
    measured: a two-shot drifted from 0.50 on the still to 0.48 in motion), else it is rendered again with a new
    seed, up to `attempts`; the best clip is kept and the others deleted."""
    missing = setup(engine)
    if missing:
        raise RuntimeError(missing)
    size = PORTRAIT_LTX if engine == "ltx" else PORTRAIT_WAN
    if aspect == "landscape":
        size = size[::-1]
    out_size = (1280, 720) if aspect == "landscape" else (720, 1280)
    results = []
    with visuals._server(custom_nodes=engine == "wan", video=True) as (session, base):
        for index, (image_id, prompt, seconds) in enumerate(items):
            began = time.monotonic()
            frames = frames_for(seconds, engine)
            try:
                with Image.open(visuals.image_path(image_id)) as still:
                    upload = _upload(session, base, _fit(still, size), f"still-{index}.png")
                expected = (portraits or [None] * len(items))[index]
                base_seed = (seed if seed is not None else secrets.randbits(31)) + index
                best = None
                for attempt in range(max(1, attempts)):
                    graph = (ltx_graph if engine == "ltx" else wan_graph)(
                        upload, motion_prompt(prompt), base_seed + attempt * visuals.RETRY_SEED_STEP, frames, size)
                    video = visuals._run_graph(session, base, graph, output="13", timeout=1800, limit=200 * 2**20)
                    saved = _save(video, image_id, engine, out_size, take=attempt, variant=variant)
                    scores, ok = _cast_check(saved["name"], frames, expected)
                    saved.update(cast=scores, passed=ok, tries=attempt + 1)
                    if best is None or _rank(saved) > _rank(best):
                        if best is not None:
                            (broll.library_root() / best["name"]).unlink(missing_ok=True)
                        best = saved
                    else:
                        (broll.library_root() / saved["name"]).unlink(missing_ok=True)
                    if ok is not False:
                        break
                results.append({**best, "seconds": round(time.monotonic() - began, 1), "frames": frames})
            except Exception as error:  # one failed shot must not lose the others
                log.warning("Animating %s with %s failed: %s", image_id, engine, error)
                results.append({"error": str(error)[:300], "seconds": round(time.monotonic() - began, 1)})
            if progress:
                progress(index, results[-1])
    return results


def _rank(result: dict) -> float:
    scores = result.get("cast") or {}
    return (result.get("passed") is not False, min(scores.values()) if scores else 0.0)


def _cast_check(name: str, frames: int, expected: dict | None) -> tuple[dict | None, bool | None]:
    if not expected:
        return None, None
    from . import face_id

    return face_id.cast_match(broll.library_root() / name, 0.0, frames / FPS, expected)


def _save(video: bytes, image_id: str, engine: str, size: tuple[int, int], take: int = 0, variant: int = 0) -> dict:
    """variant: a re-made shot's revision (story edits), so a new take never overwrites the clip a cut used."""
    suffix = (", landscape" if size[0] > size[1] else "") + (f", take {take + 1}" if take else "") + (
        f", v{variant}" if variant else "")
    relative = Path("Generated") / f"AI motion {image_id[:12]} ({engine}{suffix}).mp4"
    output = broll.library_root() / relative
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder, atomic_output(output) as staged:
        raw = Path(folder) / "raw.mp4"
        raw.write_bytes(video)
        width, height = size
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(raw), "-vf",
                        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
                        f"crop={width}:{height},setsar=1,fps={FPS}", "-an", "-c:v", "libx264", "-crf", "17",
                        "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(staged)],
                       check=True, capture_output=True, timeout=300)
    return {"asset": broll.asset_id(relative), "name": relative.as_posix()}
