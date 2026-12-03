"""Generate images with an owned offline ComfyUI process and publish MP4 cutaways."""
import logging
import os
import re
import secrets
import socket
import subprocess
import time
import uuid
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from PIL import Image, ImageOps

from ..config import settings
from ..files import atomic_output
from ..models import SceneMotion, StudioAspect, VisualPrompt
from . import broll

WIDTH, HEIGHT = 768, 1024
_ID = re.compile(r"[0-9a-f]{32}")
_POLL_SECONDS = 0.25
_MAX_PNG_BYTES = 24 * 2**20  # a 2x Real-ESRGAN still is ~6-9 MB


def _run_graph(session: requests.Session, base: str, graph: dict, output: str = "7", *, timeout: float = 180,
               limit: int | None = None) -> bytes:
    """Queue a ComfyUI graph and return the file its Save node `output` wrote (PNG, or MP4 for SaveVideo)."""
    response = session.post(base + "/prompt", json={"prompt": graph}, timeout=15)
    if not response.ok:
        raise RuntimeError(f"ComfyUI refused the workflow: {response.text[:300]}")
    job_id = response.json()["prompt_id"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            response = session.get(base + f"/history/{job_id}", timeout=5)
        except requests.Timeout:
            # ComfyUI can be briefly unresponsive while paging model weights.
            continue
        response.raise_for_status()
        record = response.json().get(job_id)
        if record:
            if not record["status"]["completed"]:
                raise _execution_error(record["status"])
            image = record["outputs"][output]["images"][0]
            break
        time.sleep(_POLL_SECONDS)
    else:
        raise TimeoutError("Image generation timed out")
    with session.get(base + "/view", params=image, timeout=15, stream=True) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_content(64 * 1024):
            data.extend(chunk)
            if len(data) > (limit or _MAX_PNG_BYTES):
                raise RuntimeError("ComfyUI returned an oversized file")
    return bytes(data)


FACE_CROP = 1024  # each face is repainted at this size, then scaled back into the shot
FACE_SPAN = 2.4  # crop = this many face heights around the face centre (hair, jaw, some shoulder)
FACE_DENOISE = 0.7  # sweep on two real two-shots: 0.55 → min face 0.40-0.47, 0.7 → 0.49-0.56; 0.8 = 0.7 (4 steps)
FACE_WEIGHT = 1.0  # 0.8 scored one face 0.40; 1.0 kept both ≥ 0.49 at denoise 0.7


def _face_graph(image: str, identity: str, prompt: str, seed: int) -> dict:
    """Masked repaint of one face crop with the character's portrait through the face adapter."""
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": settings.comfyui_checkpoint}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "4": {"class_type": "LoadImage", "inputs": {"image": image}},  # MASK = 1 - alpha: the face is transparent
        "9": {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["1", 2]}},
        "5": {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["9", 0], "mask": ["4", 1]}},
        "10": {"class_type": "IPAdapterModelLoader", "inputs": {"ipadapter_file": IDENTITY_ADAPTER}},
        "11": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": IDENTITY_ENCODER}},
        "12": {"class_type": "LoadImage", "inputs": {"image": identity}},
        "13": {"class_type": "IPAdapterAdvanced", "inputs": {
            "model": ["1", 0], "ipadapter": ["10", 0], "image": ["12", 0], "clip_vision": ["11", 0],
            "weight": FACE_WEIGHT, "weight_type": "linear", "combine_embeds": "concat", "start_at": 0.0, "end_at": 1.0,
            "embeds_scaling": "V only"}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["13", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["5", 0],
            "seed": seed, "steps": 4, "cfg": 1, "sampler_name": "euler", "scheduler": "sgm_uniform",
            "denoise": FACE_DENOISE}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "clipforge-face"}},
    }


def _face_mask(size: int, face: tuple[float, float, float, float], scale: float):
    """Feathered ellipse over the face (with hair) inside a crop of `size` px; 255 = repaint."""
    from PIL import ImageDraw, ImageFilter

    x, y, w, h = (value * scale for value in face)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((x - w * 0.22, y - h * 0.38, x + w * 1.22, y + h * 1.12), fill=255)
    return mask.filter(ImageFilter.GaussianBlur(size * 0.025))


def _refine_faces(session: requests.Session, base: str, data: bytes, faces, seed: int) -> bytes:
    """Give each face in a multi-person shot its own character: face_id.assign() decides which face is whom
    (face + clothing colour, not screen side — SDXL ignores "on the left"), then each is repainted from its
    portrait and blended back. Fewer faces found than asked → unchanged (best-of-N's judge rejects it)."""
    from . import face_id

    picture = Image.open(BytesIO(data)).convert("RGB")
    found = face_id.boxes(picture)
    if len(found) < len(faces):
        return data
    largest = sorted(found, key=lambda box: box[2] * box[3], reverse=True)[:len(faces) + 1]
    order = face_id.assign(picture, largest, [image_path(ref.portrait) for ref in faces])
    for index, ref in enumerate(faces):
        box = largest[order[index]]
        x, y, w, h = box
        side = min(max(w, h) * FACE_SPAN, min(picture.size))
        left = min(max(x + w / 2 - side / 2, 0), picture.width - side)
        top = min(max(y + h / 2 - side * 0.42, 0), picture.height - side)
        region = (round(left), round(top), round(left + side), round(top + side))
        scale = FACE_CROP / (region[2] - region[0])
        crop = picture.crop(region).resize((FACE_CROP, FACE_CROP), Image.LANCZOS)
        mask = _face_mask(FACE_CROP, (x - region[0], y - region[1], w, h), scale)
        rgba = crop.copy()
        rgba.putalpha(Image.eval(mask, lambda value: 255 - value))
        uploads = []
        for name, picture_bytes in ((f"face-{index}.png", _png(rgba)),
                                    (f"identity-{index}.png", image_path(ref.portrait).read_bytes())):
            stored = session.post(base + "/upload/image", timeout=15,
                                  files={"image": (name, picture_bytes, "image/png")})
            stored.raise_for_status()
            result = stored.json()
            uploads.append("/".join(part for part in (result.get("subfolder"), result["name"]) if part))
        repainted = Image.open(BytesIO(_run_graph(session, base, _face_graph(*uploads, ref.prompt, seed + index),
                                                  output="8"))).convert("RGB")
        size = (region[2] - region[0], region[3] - region[1])
        picture.paste(repainted.resize(size, Image.LANCZOS), region[:2], mask.resize(size, Image.LANCZOS))
    return _png(picture)


def _png(picture) -> bytes:
    buffer = BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()


def status() -> dict:
    root = settings.comfyui_dir.expanduser()
    ready = all(path.is_file() for path in (
        root / "venv/bin/python", root / "ComfyUI/main.py",
        root / "ComfyUI/models/checkpoints" / settings.comfyui_checkpoint,
    ))
    return {"available": ready, "setup": None if ready else
            "Local images need ComfyUI, CUDA PyTorch and the SDXL Lightning four-step checkpoint. See README."}


@contextmanager
def _server(low_memory: bool = False, custom_nodes: bool = False, video: bool = False):
    setup = status()["setup"]
    if setup:
        raise ValueError(setup)
    directory = settings.comfyui_dir.expanduser().resolve()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(prefix="clipforge-comfy-") as temporary, requests.Session() as session:
        session.trust_env = False
        work = Path(temporary)
        for name in ("output", "temp", "user", "input"):
            (work / name).mkdir()
        log_path = work / "server.log"
        environment = os.environ.copy()
        # The ClipForge launcher exports Whisper's CUDA wheel libraries. ComfyUI uses its own PyTorch CUDA stack.
        if "LD_LIBRARY_PATH" in environment:
            environment["LD_LIBRARY_PATH"] = ":".join(
                path for path in environment["LD_LIBRARY_PATH"].split(":")
                if path and not any(f"/nvidia/{library}/lib" in path for library in ("cublas", "cudnn"))
            )
        flags = ["--disable-dynamic-vram", "--lowvram", "--reserve-vram", "1.5"] if low_memory else []
        if video and not low_memory:  # the LTX trials: dynamic VRAM, 1.5 GB headroom, nothing cached in RAM
            flags = ["--enable-dynamic-vram", "--reserve-vram", "1.5", "--cache-none"]
        with log_path.open("wb") as log:
            try:
                server = subprocess.Popen([
                    str(directory / "venv/bin/python"), "main.py", "--listen", "127.0.0.1",
                    "--port", str(port), "--offline",
                    *([] if custom_nodes else ["--disable-all-custom-nodes"]),
                    "--output-directory", str(work / "output"), "--temp-directory", str(work / "temp"),
                    "--user-directory", str(work / "user"), "--input-directory", str(work / "input"),
                    *flags,
                ], cwd=directory / "ComfyUI", env=environment, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            except OSError as error:
                raise RuntimeError("Could not launch local ComfyUI") from error
            try:
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    if server.poll() is not None:
                        raise RuntimeError("ComfyUI exited during startup")
                    try:
                        response = session.get(base + "/system_stats", timeout=1)
                        response.raise_for_status()
                        if not any(device.get("type") == "cuda" for device in response.json().get("devices", [])):
                            raise RuntimeError("ComfyUI did not detect a CUDA GPU")
                        break
                    except requests.RequestException:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("Local ComfyUI did not start within 60 seconds")
                yield session, base
            except (RuntimeError, requests.RequestException, ValueError):
                logging.warning("Local ComfyUI diagnostic: %s", log_path.read_text(errors="replace")[-3000:])
                raise
            finally:
                # Exit the owned process before returning the GPU reservation, including after a timeout.
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait()


IDENTITY_ADAPTER = "ip-adapter-plus-face_sdxl_vit-h.safetensors"
IDENTITY_ENCODER = "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
OUTFIT_ADAPTER = "ip-adapter-plus_sdxl_vit-h.safetensors"  # whole look: clothes, hair, palette


def identity_setup() -> str | None:
    """None when the face adapter can run, else what is missing (run scripts/setup_cast_identity.sh)."""
    root = settings.comfyui_dir.expanduser() / "ComfyUI"
    needed = {
        "ComfyUI_IPAdapter_plus nodes": root / "custom_nodes/ComfyUI_IPAdapter_plus/__init__.py",
        IDENTITY_ADAPTER: root / "models/ipadapter" / IDENTITY_ADAPTER,
        IDENTITY_ENCODER: root / "models/clip_vision" / IDENTITY_ENCODER,
    }
    missing = [name for name, path in needed.items() if not path.is_file()]
    return f"Cast identity needs {', '.join(missing)}" if missing else None


def flux_setup() -> str | None:
    """None when FLUX.1-schnell can run, else what is missing."""
    root = settings.comfyui_dir.expanduser() / "ComfyUI"
    needed = {
        "ComfyUI-GGUF nodes": root / "custom_nodes/ComfyUI-GGUF/__init__.py",
        settings.flux_unet: root / "models/unet" / settings.flux_unet,
        settings.flux_t5: root / "models/text_encoders" / settings.flux_t5,
        "clip_l.safetensors": root / "models/clip/clip_l.safetensors",
        "ae.safetensors": root / "models/vae/ae.safetensors",
    }
    missing = [name for name, path in needed.items() if not path.exists()]
    return f"FLUX needs {', '.join(missing)}" if missing else None


def upscale_setup() -> str | None:
    path = settings.comfyui_dir.expanduser() / "ComfyUI/models/upscale_models" / settings.upscale_model
    return None if path.is_file() else f"Upscaling needs {settings.upscale_model}"


def _flux(graph: dict, prompt: str) -> None:
    """Swap the SDXL loader for FLUX.1-schnell: GGUF UNet, T5 + CLIP-L, the FLUX VAE, a 16-channel latent and
    the simple scheduler (schnell is distilled for 1-4 steps at cfg 1)."""
    graph["1"] = {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": settings.flux_unet}}
    graph["1c"] = {"class_type": "DualCLIPLoader", "inputs": {
        "clip_name1": settings.flux_t5, "clip_name2": "clip_l.safetensors", "type": "flux"}}
    graph["1v"] = {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}}
    graph["2"]["inputs"]["clip"] = ["1c", 0]
    graph["3"]["inputs"]["clip"] = ["1c", 0]
    if graph["4"]["class_type"] == "EmptyLatentImage":
        graph["4"]["class_type"] = "EmptySD3LatentImage"
    graph["5"]["inputs"]["scheduler"] = "simple"
    graph["6"]["inputs"]["vae"] = ["1v", 0]
    if "8" in graph:
        graph["8"]["inputs"]["vae"] = ["1v", 0]


def _upscale(graph: dict) -> None:
    """Real-ESRGAN x4, then lanczos down by half: a 2x still with restored detail."""
    graph["20"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": settings.upscale_model}}
    graph["21"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["20", 0], "image": ["6", 0]}}
    graph["22"] = {"class_type": "ImageScaleBy", "inputs": {"image": ["21", 0], "upscale_method": "lanczos",
                                                            "scale_by": 0.5}}
    graph["7"]["inputs"]["images"] = ["22", 0]


def _workflow(prompt: str, seed: int, *, landscape: bool = False, reference: str | None = None,
              identity: str | None = None, model: str = "sdxl", upscale: bool = False,
              outfit: str | None = None, denoise: float | None = None) -> dict:
    width, height = (HEIGHT, WIDTH) if landscape else (WIDTH, HEIGHT)
    graph = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": settings.comfyui_checkpoint}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
            "seed": seed, "steps": 4, "cfg": 1, "sampler_name": "euler", "scheduler": "sgm_uniform", "denoise": 1,
        }},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "clipforge"}},
    }

    if reference:
        graph["4"] = {"class_type": "LoadImage", "inputs": {"image": reference}}
        graph["8"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["1", 2]}}
        graph["5"]["inputs"].update(latent_image=["8", 0], denoise=denoise or 0.65)
    if identity:
        graph["10"] = {"class_type": "IPAdapterModelLoader", "inputs": {"ipadapter_file": IDENTITY_ADAPTER}}
        graph["11"] = {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": IDENTITY_ENCODER}}
        graph["12"] = {"class_type": "LoadImage", "inputs": {"image": identity}}
        graph["13"] = {"class_type": "IPAdapterAdvanced", "inputs": {
            "model": ["1", 0], "ipadapter": ["10", 0], "image": ["12", 0], "clip_vision": ["11", 0],
            "weight": settings.cast_identity_weight, "weight_type": "linear", "combine_embeds": "concat",
            "start_at": settings.cast_identity_start, "end_at": 1.0, "embeds_scaling": "V only"}}
        graph["5"]["inputs"]["model"] = ["13", 0]
        outfit_model = settings.comfyui_dir.expanduser() / "ComfyUI/models/ipadapter" / OUTFIT_ADAPTER
        if settings.cast_outfit_weight > 0 and outfit_model.is_file():
            graph["14"] = {"class_type": "IPAdapterModelLoader", "inputs": {"ipadapter_file": OUTFIT_ADAPTER}}
            graph["15"] = {"class_type": "IPAdapterAdvanced", "inputs": {
                "model": ["13", 0], "ipadapter": ["14", 0], "image": ["16", 0] if outfit else ["12", 0],
                "clip_vision": ["11", 0],
                "weight": settings.cast_outfit_weight, "weight_type": "linear", "combine_embeds": "concat",
                "start_at": settings.cast_outfit_start, "end_at": 1.0, "embeds_scaling": "V only"}}
            graph["5"]["inputs"]["model"] = ["15", 0]
            if outfit:
                graph["16"] = {"class_type": "LoadImage", "inputs": {"image": outfit}}
    if model == "flux" and not identity:  # the face adapter is SDXL-only
        _flux(graph, prompt)
    if upscale:
        _upscale(graph)
    return graph


class ImageMemoryError(RuntimeError):
    pass


def _execution_error(status: dict) -> RuntimeError:
    for kind, detail in status.get("messages", []):
        if kind == "execution_error":
            message = " ".join(str(detail.get("exception_message") or "Unknown error").split())[:260]
            error_type = str(detail.get("exception_type", ""))
            if "out of memory" in message.lower() or "outofmemory" in error_type.lower():
                return ImageMemoryError("GPU memory is full. Close GPU-heavy apps and retry the remaining images.")
            return RuntimeError(f"ComfyUI failed at {detail.get('node_type') or 'a workflow node'}: {message}")
    return RuntimeError("ComfyUI stopped before it finished the image.")


def _generate(session: requests.Session, base: str, item: VisualPrompt) -> dict:
    seed = item.seed if item.seed is not None else secrets.randbits(32)
    prompt = item.prompt.strip()
    landscape = item.aspect == "landscape"
    dimensions = (HEIGHT, WIDTH) if landscape else (WIDTH, HEIGHT)
    reference = None
    if item.reference_image:
        with Image.open(image_path(item.reference_image)) as source:
            resized = BytesIO()
            ImageOps.fit(source.convert("RGB"), dimensions).save(resized, format="PNG")
        upload = session.post(base + "/upload/image", timeout=15,
                              files={"image": ("reference.png", resized.getvalue(), "image/png")})
        upload.raise_for_status()
        result = upload.json()
        reference = "/".join(part for part in (result.get("subfolder"), result["name"]) if part)
    identity = None
    if item.identity_image:
        upload = session.post(base + "/upload/image", timeout=15, files={
            "image": ("identity.png", image_path(item.identity_image).read_bytes(), "image/png")})
        upload.raise_for_status()
        result = upload.json()
        identity = "/".join(part for part in (result.get("subfolder"), result["name"]) if part)
    model = item.model or settings.image_model
    upscale = settings.image_upscale if item.upscale is None else item.upscale
    outfit = None
    if identity and item.outfit_image:
        upload = session.post(base + "/upload/image", timeout=15, files={
            "image": ("outfit.png", image_path(item.outfit_image).read_bytes(), "image/png")})
        upload.raise_for_status()
        result = upload.json()
        outfit = "/".join(part for part in (result.get("subfolder"), result["name"]) if part)
    graph = _workflow(prompt, seed, landscape=landscape, reference=reference, identity=identity,
                      model=model, upscale=upscale, outfit=outfit, denoise=item.denoise)
    if upscale:
        dimensions = (dimensions[0] * 2, dimensions[1] * 2)
    data = _run_graph(session, base, graph)
    if item.faces:
        data = _refine_faces(session, base, data, item.faces, seed)
    with Image.open(BytesIO(data)) as decoded:
        if decoded.format != "PNG" or decoded.size != dimensions:
            raise RuntimeError("ComfyUI returned an unexpected image")
        decoded.verify()
    ident = uuid.uuid4().hex
    target = _root() / f"{ident}.png"
    with atomic_output(target) as staged:
        staged.write_bytes(data)
    return {"id": ident, "seed": seed}


def upscale_existing(ids: list[str]) -> list[str]:
    """Stored stills → new stills at 2x (Real-ESRGAN x4, then lanczos down by half), same pixels otherwise: one
    ComfyUI session. Design characters use this so a close-up is a crop of the SAME sheet the wide shots use
    (a redrawn portrait made the close-ups a different, less cute character)."""
    problem = upscale_setup()
    if problem:
        raise ValueError(problem)
    made = []
    with _server() as (session, base):
        for index, ident in enumerate(ids):
            upload = session.post(base + "/upload/image", timeout=30, files={
                "image": (f"sheet-{index}.png", image_path(ident).read_bytes(), "image/png")})
            upload.raise_for_status()
            result = upload.json()
            name = "/".join(part for part in (result.get("subfolder"), result["name"]) if part)
            graph = {
                "1": {"class_type": "LoadImage", "inputs": {"image": name}},
                "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": settings.upscale_model}},
                "3": {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}},
                "4": {"class_type": "ImageScaleBy", "inputs": {"image": ["3", 0], "upscale_method": "lanczos",
                                                               "scale_by": 0.5}},
                "5": {"class_type": "SaveImage", "inputs": {"images": ["4", 0], "filename_prefix": "clipforge-hires"}},
            }
            data = _run_graph(session, base, graph, output="5", timeout=300, limit=200 * 2**20)
            with Image.open(BytesIO(data)) as decoded, Image.open(image_path(ident)) as source:
                if decoded.size != (source.width * 2, source.height * 2):
                    raise RuntimeError("The upscaler returned an unexpected size")
            new = uuid.uuid4().hex
            with atomic_output(_root() / f"{new}.png") as staged:
                staged.write_bytes(data)
            made.append(new)
    return made


RETRY_SEED_STEP = 7919  # a prime: retries of neighbouring shots never share a seed


def _best_of(session, base, item: VisualPrompt, index: int, judge, attempts: int) -> dict:
    """Generate up to `attempts` takes of one image, judging each (judge(index, result) → {"id", "passed",
    "score", ...}); stop at the first pass, else keep the best score. The result records every attempt."""
    seed = item.seed if item.seed is not None else secrets.randbits(32)
    best, tried, made = None, [], set()
    try:
        for attempt in range(max(1, attempts)):
            take = item.model_copy(update={"seed": (seed + attempt * RETRY_SEED_STEP) % 2**32})
            result = _generate(session, base, take)
            made.add(result["id"])
            verdict = {**result, **judge(index, result)}
            made.add(verdict["id"])  # a mirrored take is a new file; its unmirrored original is in `made` too
            tried.append({key: verdict.get(key) for key in ("id", "seed", "passed", "score", "checks")})
            if best is None or verdict.get("score", 0) > best.get("score", 0):
                best = verdict
            if verdict.get("passed"):
                break
    finally:
        # Only the chosen take is kept: rejected takes and pre-mirror originals are referenced by nothing.
        for ident in made - ({best["id"]} if best else set()):
            discard(ident)
    return {**best, "attempts": tried}


def discard(ident: str) -> None:
    """Delete a generated still and its cached depth map (never a file outside generated_images)."""
    if _ID.fullmatch(ident):
        for path in (_root() / f"{ident}.png", _root() / f"{ident}.depth.png"):
            path.unlink(missing_ok=True)


def generate(images: list[VisualPrompt], *, progress=None, judge=None, attempts: int = 1) -> list[dict]:
    """judge + attempts > 1 = best-of-N per image (shots.judge: cast face + eyeline), same ComfyUI session."""
    if any(not item.prompt.strip() for item in images):
        raise ValueError("Enter an image prompt for every selected scene")
    _root().mkdir(parents=True, exist_ok=True)
    identity = any(item.identity_image or item.faces for item in images)
    if identity and (not settings.cast_identity or identity_setup()):
        logging.info("Cast identity off (%s): generating from the prompt only",
                     identity_setup() or "CAST_IDENTITY=false")
        images = [item.model_copy(update={"identity_image": None, "faces": []}) for item in images]
        identity = False
    if any((item.model or settings.image_model) == "flux" for item in images) and flux_setup():
        logging.info("FLUX unavailable (%s): using SDXL", flux_setup())
        images = [item.model_copy(update={"model": "sdxl"}) for item in images]
    if any(settings.image_upscale if item.upscale is None else item.upscale for item in images) and upscale_setup():
        logging.info("%s: stills stay at 1x", upscale_setup())
        images = [item.model_copy(update={"upscale": False}) for item in images]
    nodes = identity or any((item.model or settings.image_model) == "flux" for item in images)
    results = []
    def render_remaining(session, base):
        for index in range(len(results), len(images)):
            if progress:
                progress(index, None)
            if judge is not None:
                result = _best_of(session, base, images[index], index, judge, attempts)
            else:
                result = _generate(session, base, images[index])
            results.append(result)
            if progress:
                progress(index, result)

    try:
        with _server(custom_nodes=nodes) as (session, base):
            render_remaining(session, base)
    except ImageMemoryError:
        logging.info("Retrying unfinished images with ComfyUI low-memory mode")
        try:
            with _server(low_memory=True, custom_nodes=nodes) as (session, base):
                render_remaining(session, base)
        except (RuntimeError, OSError, ValueError, KeyError, IndexError) as error:
            results.append({"error": _failure_message(error)})
    except (RuntimeError, OSError, ValueError, KeyError, IndexError) as error:
        results.append({"error": _failure_message(error)})
    if progress and len(results) and "error" in results[-1]:
        progress(len(results) - 1, results[-1])
    return results


def _failure_message(error: Exception) -> str:
    logging.warning("Local image generation failed", exc_info=True)
    if isinstance(error, (RuntimeError, TimeoutError, ValueError)):
        return str(error)
    return "ComfyUI could not return the image. Check the ClipForge terminal for details."


def _root() -> Path:
    return settings.data_dir / "generated_images"


def image_path(ident: str) -> Path:
    if not _ID.fullmatch(ident):
        raise KeyError(ident)
    path = _root() / f"{ident}.png"
    if not path.is_file():
        raise KeyError(ident)
    return path


def save(ident: str, motion: bool | SceneMotion, aspect: StudioAspect = "portrait") -> dict:
    image = image_path(ident).resolve()
    selected = "pan-zoom" if motion is True else "still" if motion is False else motion
    if selected == "ai-motion":  # image-to-video needs the GPU: main.py routes it to animate.py
        raise ValueError("AI motion is rendered by animate.animate_many, not visuals.save")
    if selected == "parallax":
        from . import parallax

        try:
            depth = parallax.depth_map(image)
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            logging.warning("Depth parallax unavailable (%s): using a slow push", error)
            selected, depth = "push", None
    label = {"pan-zoom": "pan and zoom", "still": "still", "push": "slow push", "pan": "side pan",
             "parallax": "depth parallax"}[selected]
    suffix = ", landscape" if aspect == "landscape" else ""
    relative = Path("Generated") / f"AI image {ident[:12]} ({label}{suffix}).mp4"
    output = broll.library_root() / relative
    if not output.is_file() and selected == "parallax":
        output.parent.mkdir(parents=True, exist_ok=True)
        width, height = (1280, 720) if aspect == "landscape" else (720, 1280)
        with atomic_output(output) as staged:
            try:
                parallax.render(image, depth, staged, frames=192, size=(width, height))
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                raise RuntimeError("Could not turn the generated image into parallax B-roll") from error
    if not output.is_file():
        output.parent.mkdir(parents=True, exist_ok=True)
        frames = 192
        width, height = (1280, 720) if aspect == "landscape" else (720, 1280)
        crop = f"crop='min(iw,ih*{width}/{height})':'min(ih,iw*{height}/{width})'"
        moving = selected != "still"
        if moving:
            # Complete a gentle cycle so looping a short asset has no jump at the seam.
            angle = f"2*PI*on/{frames}"
            zoom = "1.10" if selected == "pan" else f"1.06-0.06*cos({angle})"
            horizontal = "0.5" if selected == "push" else f"0.5+0.45*sin({angle})"
            crop += (f",scale={width * 2}:{height * 2},zoompan="
                     f"z='{zoom}':x='(iw-iw/zoom)*({horizontal})':"
                     f"y='(ih-ih/zoom)/2':d={frames}:s={width}x{height}:fps=24")
        else:
            crop += f",scale={width}:{height},fps=24"
        with atomic_output(output) as staged:
            try:
                subprocess.run([
                    "ffmpeg", "-nostdin", "-v", "error", "-y", "-filter_threads", "1",
                    *([] if moving else ["-loop", "1", "-framerate", "24"]),
                    "-i", str(image), "-vf", f"{crop},setsar=1", "-frames:v", str(frames),
                    "-an", "-c:v", "libx264", "-preset", "veryfast", "-threads:v", "2", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(staged),
                ], capture_output=True, check=True, timeout=90)
            except (OSError, subprocess.SubprocessError) as error:
                raise RuntimeError("Could not turn the generated image into MP4 B-roll") from error
    return {"id": broll.asset_id(relative), "name": relative.as_posix()}
