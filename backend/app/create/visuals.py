"""Generate images with an owned offline ComfyUI process and publish MP4 cutaways."""
import logging
import re
import secrets
import subprocess
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from ..config import settings
from ..files import atomic_output
from ..models import SceneMotion, StudioAspect, VisualPrompt
from ..pipeline import comfy
from . import broll

WIDTH, HEIGHT = 768, 1024
_ID = re.compile(r"[0-9a-f]{32}")


FACE_CROP = 1024  # each face is repainted at this size, then scaled back into the shot
FACE_SPAN = 2.4  # crop = this many face heights around the face centre (hair, jaw, some shoulder)
FACE_DENOISE = 0.7  # sweep on two real two-shots: 0.55 → min face 0.40-0.47, 0.7 → 0.49-0.56; 0.8 = 0.7 (4 steps)
FACE_WEIGHT = 1.0  # 0.8 scored one face 0.40; 1.0 kept both ≥ 0.49 at denoise 0.7


def _adapter(g: comfy.Graph, model, adapter: str, image, clip_vision, weight: float, start: float):
    """IP-Adapter on `model`: the face (plus-face) or the whole look (plus) of a reference image."""
    return g.add("IPAdapterAdvanced", model=model, ipadapter=g.add("IPAdapterModelLoader", ipadapter_file=adapter),
                 image=image, clip_vision=clip_vision, weight=weight, weight_type="linear", combine_embeds="concat",
                 start_at=start, end_at=1.0, embeds_scaling="V only")


def _face_graph(image: str, identity: str, prompt: str, seed: int) -> comfy.Graph:
    """Masked repaint of one face crop with the character's portrait through the face adapter."""
    g = comfy.Graph()
    checkpoint = g.add("CheckpointLoaderSimple", ckpt_name=settings.comfyui_checkpoint)
    positive = g.add("CLIPTextEncode", clip=checkpoint[1], text=prompt)
    negative = g.add("CLIPTextEncode", clip=checkpoint[1], text="")
    crop = g.add("LoadImage", image=image)  # MASK = 1 - alpha: the face is transparent
    latent = g.add("SetLatentNoiseMask", samples=g.add("VAEEncode", pixels=crop, vae=checkpoint[2]), mask=crop[1])
    vision = g.add("CLIPVisionLoader", clip_name=IDENTITY_ENCODER)
    model = _adapter(g, checkpoint, IDENTITY_ADAPTER, g.add("LoadImage", image=identity), vision, FACE_WEIGHT, 0.0)
    sampled = g.add("KSampler", model=model, positive=positive, negative=negative, latent_image=latent, seed=seed,
                    steps=4, cfg=1, sampler_name="euler", scheduler="sgm_uniform", denoise=FACE_DENOISE)
    g.save("SaveImage", images=g.add("VAEDecode", samples=sampled, vae=checkpoint[2]),
           filename_prefix="clipforge-face")
    return g


def _face_mask(size: int, face: tuple[float, float, float, float], scale: float):
    """Feathered ellipse over the face (with hair) inside a crop of `size` px; 255 = repaint."""
    from PIL import ImageDraw, ImageFilter

    x, y, w, h = (value * scale for value in face)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((x - w * 0.22, y - h * 0.38, x + w * 1.22, y + h * 1.12), fill=255)
    return mask.filter(ImageFilter.GaussianBlur(size * 0.025))


def _refine_faces(client: comfy.Comfy, data: bytes, faces, seed: int) -> bytes:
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
        uploads = [client.upload(f"face-{index}.png", _png(rgba)),
                   client.upload(f"identity-{index}.png", image_path(ref.portrait).read_bytes())]
        repainted = Image.open(BytesIO(client.run(_face_graph(*uploads, ref.prompt, seed + index)))).convert("RGB")
        size = (region[2] - region[0], region[3] - region[1])
        picture.paste(repainted.resize(size, Image.LANCZOS), region[:2], mask.resize(size, Image.LANCZOS))
    return _png(picture)


def _png(picture) -> bytes:
    buffer = BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()


IDENTITY_ADAPTER = "ip-adapter-plus-face_sdxl_vit-h.safetensors"
IDENTITY_ENCODER = "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
OUTFIT_ADAPTER = "ip-adapter-plus_sdxl_vit-h.safetensors"  # whole look: clothes, hair, palette
POSE_CONTROLNET = "xinsir-openpose-sdxl-1.0.safetensors"  # Apache-2.0; poses.py draws the skeletons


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


def pose_setup() -> str | None:
    """None when SDXL can follow an OpenPose skeleton, else what is missing."""
    path = settings.comfyui_dir.expanduser() / "ComfyUI/models/controlnet" / POSE_CONTROLNET
    return None if path.is_file() else f"Poses need {POSE_CONTROLNET} in ComfyUI/models/controlnet"


def upscale_setup() -> str | None:
    path = settings.comfyui_dir.expanduser() / "ComfyUI/models/upscale_models" / settings.upscale_model
    return None if path.is_file() else f"Upscaling needs {settings.upscale_model}"


def _upscaled(g: comfy.Graph, image) -> comfy.Node:
    """Real-ESRGAN x4, then lanczos down by half: a 2x still with restored detail."""
    model = g.add("UpscaleModelLoader", model_name=settings.upscale_model)
    return g.add("ImageScaleBy", image=g.add("ImageUpscaleWithModel", upscale_model=model, image=image),
                 upscale_method="lanczos", scale_by=0.5)


def _workflow(prompt: str, seed: int, *, landscape: bool = False, reference: str | None = None,
              identity: str | None = None, model: str = "sdxl", upscale: bool = False,
              outfit: str | None = None, denoise: float | None = None, pose: str | None = None,
              pose_strength: float = 0.9) -> comfy.Graph:
    """One still: SDXL Lightning (4 steps), or FLUX.1-schnell (GGUF UNet, T5 + CLIP-L, the FLUX VAE, a 16-channel
    latent, the simple scheduler) when asked and no face adapter is needed (it is SDXL-only). reference = img2img
    from that picture; identity/outfit = the face and whole-look adapters; upscale = a 2x still."""
    width, height = (HEIGHT, WIDTH) if landscape else (WIDTH, HEIGHT)
    flux = model == "flux" and not identity and not pose
    g = comfy.Graph()
    if flux:
        unet = g.add("UnetLoaderGGUF", unet_name=settings.flux_unet)
        text = g.add("DualCLIPLoader", clip_name1=settings.flux_t5, clip_name2="clip_l.safetensors", type="flux")
        vae = g.add("VAELoader", vae_name="ae.safetensors")
        diffusion, clip, vae = unet[0], text[0], vae[0]
    else:
        checkpoint = g.add("CheckpointLoaderSimple", ckpt_name=settings.comfyui_checkpoint)
        diffusion, clip, vae = checkpoint[0], checkpoint[1], checkpoint[2]
    positive = g.add("CLIPTextEncode", clip=clip, text=prompt)
    negative = g.add("CLIPTextEncode", clip=clip, text="")
    if pose:  # SDXL follows the skeleton (OpenPose ControlNet), the prompt + adapters give the character
        applied = g.add("ControlNetApplyAdvanced", positive=positive, negative=negative,
                        control_net=g.add("ControlNetLoader", control_net_name=POSE_CONTROLNET),
                        image=g.add("LoadImage", image=pose), strength=pose_strength, start_percent=0.0,
                        end_percent=1.0, vae=vae)
        positive, negative = applied[0], applied[1]
    if reference:
        latent = g.add("VAEEncode", pixels=g.add("LoadImage", image=reference), vae=vae)
    else:
        latent = g.add("EmptySD3LatentImage" if flux else "EmptyLatentImage", width=width, height=height,
                       batch_size=1)
    if identity:
        vision = g.add("CLIPVisionLoader", clip_name=IDENTITY_ENCODER)
        face = g.add("LoadImage", image=identity)
        diffusion = _adapter(g, diffusion, IDENTITY_ADAPTER, face, vision, settings.cast_identity_weight,
                             settings.cast_identity_start)
        outfit_model = settings.comfyui_dir.expanduser() / "ComfyUI/models/ipadapter" / OUTFIT_ADAPTER
        if settings.cast_outfit_weight > 0 and outfit_model.is_file():
            look = g.add("LoadImage", image=outfit) if outfit else face
            diffusion = _adapter(g, diffusion, OUTFIT_ADAPTER, look, vision, settings.cast_outfit_weight,
                                 settings.cast_outfit_start)
    sampled = g.add("KSampler", model=diffusion, positive=positive, negative=negative, latent_image=latent,
                    seed=seed, steps=4, cfg=1, sampler_name="euler", scheduler="simple" if flux else "sgm_uniform",
                    denoise=(denoise or 0.65) if reference else 1)
    image = g.add("VAEDecode", samples=sampled, vae=vae)
    g.save("SaveImage", images=_upscaled(g, image) if upscale else image, filename_prefix="clipforge")
    return g


def hires_graph(image: str) -> comfy.Graph:
    """An uploaded still at 2x (upscale_existing)."""
    g = comfy.Graph()
    g.save("SaveImage", images=_upscaled(g, g.add("LoadImage", image=image)), filename_prefix="clipforge-hires")
    return g


def _generate(client: comfy.Comfy, item: VisualPrompt) -> dict:
    seed = item.seed if item.seed is not None else secrets.randbits(32)
    prompt = item.prompt.strip()
    landscape = item.aspect == "landscape"
    dimensions = (HEIGHT, WIDTH) if landscape else (WIDTH, HEIGHT)
    reference = None
    if item.reference_image:
        with Image.open(image_path(item.reference_image)) as source:
            reference = client.upload_image(ImageOps.fit(source.convert("RGB"), dimensions), "reference.png")
    identity = None
    if item.identity_image:
        identity = client.upload("identity.png", image_path(item.identity_image).read_bytes())
    model = item.model or settings.image_model
    upscale = settings.image_upscale if item.upscale is None else item.upscale
    outfit = None
    if identity and item.outfit_image:
        outfit = client.upload("outfit.png", image_path(item.outfit_image).read_bytes())
    pose = None
    if item.pose_image:
        with Image.open(image_path(item.pose_image)) as skeleton:
            pose = client.upload_image(ImageOps.fit(skeleton.convert("RGB"), dimensions), "pose.png")
    graph = _workflow(prompt, seed, landscape=landscape, reference=reference, identity=identity,
                      model=model, upscale=upscale, outfit=outfit, denoise=item.denoise, pose=pose,
                      pose_strength=item.pose_strength)
    if upscale:
        dimensions = (dimensions[0] * 2, dimensions[1] * 2)
    data = client.run(graph)
    if item.faces:
        data = _refine_faces(client, data, item.faces, seed)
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
    with comfy.server() as client:
        for index, ident in enumerate(ids):
            name = client.upload(f"sheet-{index}.png", image_path(ident).read_bytes())
            data = client.run(hires_graph(name), timeout=300, limit=200 * 2**20)
            with Image.open(BytesIO(data)) as decoded, Image.open(image_path(ident)) as source:
                if decoded.size != (source.width * 2, source.height * 2):
                    raise RuntimeError("The upscaler returned an unexpected size")
            new = uuid.uuid4().hex
            with atomic_output(_root() / f"{new}.png") as staged:
                staged.write_bytes(data)
            made.append(new)
    return made


RETRY_SEED_STEP = 7919  # a prime: retries of neighbouring shots never share a seed


def _best_of(client: comfy.Comfy, item: VisualPrompt, index: int, judge, attempts: int) -> dict:
    """Generate up to `attempts` takes of one image, judging each (judge(index, result) → {"id", "passed",
    "score", ...}); stop at the first pass, else keep the best score. The result records every attempt."""
    seed = item.seed if item.seed is not None else secrets.randbits(32)
    best, tried, made = None, [], set()
    try:
        for attempt in range(max(1, attempts)):
            take = item.model_copy(update={"seed": (seed + attempt * RETRY_SEED_STEP) % 2**32})
            result = _generate(client, take)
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
    if any(item.pose_image for item in images) and pose_setup():
        raise RuntimeError(pose_setup())
    nodes = identity or any((item.model or settings.image_model) == "flux" for item in images)
    results = []
    def render_remaining(client):
        for index in range(len(results), len(images)):
            if progress:
                progress(index, None)
            if judge is not None:
                result = _best_of(client, images[index], index, judge, attempts)
            else:
                result = _generate(client, images[index])
            results.append(result)
            if progress:
                progress(index, result)

    try:
        with comfy.server(custom_nodes=nodes) as client:
            render_remaining(client)
    except comfy.OutOfMemory:
        logging.info("Retrying unfinished images with ComfyUI low-memory mode")
        try:
            with comfy.server(low_memory=True, custom_nodes=nodes) as client:
                render_remaining(client)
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
