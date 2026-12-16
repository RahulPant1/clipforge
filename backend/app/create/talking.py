"""Talking shots driven by the voice: Wan 2.2 S2V (speech-to-video, 14B GGUF) through ComfyUI.

A painted mouth on silent image-to-video looked pasted on (two mouths, no acting): the trial on "The Invisible
Umbrella" put the painted mouth 0-42 ms from the voice, yet it read as out of sync. S2V generates the whole frame
from the still AND the voice — lips, jaw, head, blinks, paws — and was the only option that made Tiko's muzzle talk.

Measured on the RTX 4060 (8 GB VRAM, WSL 12 GB), Q3_K_S + 4-step lightx2v LoRA, cfg 1:
  20 steps (no LoRA, cfg 6): 986 s for 1.55 s — best mouth shapes
   8 steps: 341 s for 1.55 s — clear shapes, a bit subtler
   6 steps (the default, S2V_STEPS): 31 % faster than 8 on a 3 s line, same look
   4 steps: 210 s for 1.55 s — Zara's mouth barely moved
Peak 5.4 GB GPU, 10.6 GB RAM (the 14B model lives mostly in RAM): setup() refuses below S2V_MIN_RAM_GB.

speak_many(items): one ComfyUI session, one model load; each item = (still id, prompt, audio wav, seconds). The
audio is the scene's slice of the narration with OTHER characters' lines silenced (voice_for()), so a character
only moves its lips on its own lines. Clips are saved like animate.py's (scaled to the short's frame, 24 fps) as
B-roll "Generated/AI motion … (s2v …).mp4" — video only; the short mixes the narration itself.
"""
import logging
import math
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image

from ..config import settings
from ..pipeline import comfy
from . import animate, visuals

log = logging.getLogger(__name__)

FPS = 16  # S2V is trained at 16 fps; animate._save converts to the short's 24
MAX_FRAMES = 81  # ~5 s per shot: memory and time grow with length (coverage keeps shots ~3 s)
AUDIO_ENCODER = "wav2vec2_large_english_fp16.safetensors"
VAE = "wan_2.1_vae.safetensors"
NEGATIVE = ("static, frozen, blurry details, subtitles, text, watermark, worst quality, low quality, jpeg artifacts, "
            "deformed, disfigured, extra fingers, bad hands, bad face, morphing, flicker")
STYLE = ("talks to the other character with natural expressive speech, mouth moving with the words, lively head "
         "movement, blinking, small natural gestures; keep the exact same character, clothes and place")
# animated cast: S2V drifted toward realistic skin (freckles, pores) on Zara. At 8 steps + the distill LoRA the
# sampler runs at cfg 1, where the NEGATIVE prompt has no effect, so the look is held by positive words only
CARTOON = ("smooth stylised 3D cartoon look, soft clean shading, big glossy cute eyes, simple smooth skin and "
           "soft fur, the same cute character design in every frame")


def ram_gb() -> float:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 2**20
    except OSError:
        pass
    return 0.0


def text_encoder() -> str:
    """S2V_TEXT_ENCODER when it is in ComfyUI's models (the smaller one, less RAM), else Wan's own encoder."""
    root = settings.comfyui_dir.expanduser() / "ComfyUI/models/text_encoders"
    if settings.s2v_text_encoder and (root / settings.s2v_text_encoder).exists():
        return settings.s2v_text_encoder
    return animate.WAN_FILES["text_encoders"]


def setup() -> str | None:
    """None when S2V can run here, else why not (story_job then falls back to LTX + painted mouth)."""
    if settings.talk_engine != "s2v":
        return "Talking shots are set to the painted mouth (TALK_ENGINE)"
    root = settings.comfyui_dir.expanduser() / "ComfyUI/models"
    needed = {"unet": settings.s2v_unet, "audio_encoders": AUDIO_ENCODER, "vae": VAE,
              "text_encoders": text_encoder()}
    if settings.s2v_lora:
        needed["loras"] = settings.s2v_lora
    missing = [name for folder, name in needed.items() if not (root / folder / name).exists()]
    if missing:
        return f"S2V needs {', '.join(missing)} in ComfyUI's models"
    if ram_gb() < settings.s2v_min_ram_gb:
        return (f"S2V needs about {settings.s2v_min_ram_gb:.0f} GB of WSL memory (this machine has {ram_gb():.1f} GB): "
                f"raise memory= in .wslconfig")
    return None


def frames_for(seconds: float) -> int:
    """4k+1 frames covering `seconds` at 16 fps, at most MAX_FRAMES (a longer scene holds its last frame)."""
    return min(MAX_FRAMES, (math.ceil(max(seconds, 0.5) * FPS) + 3) // 4 * 4 + 1)


def graph(image: str, audio: str, prompt: str, seed: int, frames: int, size: tuple[int, int],
          steps: int | None = None) -> comfy.Graph:
    width, height = size
    steps = steps or settings.s2v_steps
    lora = settings.s2v_lora or None
    g = comfy.Graph()
    unet = g.add("UnetLoaderGGUF", unet_name=settings.s2v_unet)
    text = g.add("CLIPLoaderGGUF", clip_name=text_encoder(), type="wan")
    vae = g.add("VAELoader", vae_name=VAE)
    voice = g.add("AudioEncoderEncode", audio_encoder=g.add("AudioEncoderLoader", audio_encoder_name=AUDIO_ENCODER),
                  audio=g.add("LoadAudio", audio=audio))
    still = g.add("LoadImage", image=image)
    video = g.add("WanSoundImageToVideo", positive=g.add("CLIPTextEncode", clip=text, text=prompt),
                  negative=g.add("CLIPTextEncode", clip=text, text=NEGATIVE), vae=vae, width=width, height=height,
                  length=frames, batch_size=1, audio_encoder_output=voice, ref_image=still)
    model = g.add("LoraLoaderModelOnly", model=unet, lora_name=lora, strength_model=1.0) if lora else unet
    sampled = g.add("KSampler", model=g.add("ModelSamplingSD3", model=model, shift=8.0), positive=video[0],
                    negative=video[1], latent_image=video[2], seed=seed, steps=steps, cfg=1.0 if lora else 6.0,
                    sampler_name="uni_pc", scheduler="simple", denoise=1.0)
    g.save("SaveVideo", video=g.add("CreateVideo", images=g.add("VAEDecode", samples=sampled, vae=vae), fps=FPS),
           filename_prefix="clipforge-s2v", format="mp4", codec="h264")
    return g


def voice_for(narration: Path, start: float, end: float, keep: list[tuple[float, float]], out: Path,
              rate: int = 16000) -> Path:
    """The scene's slice of the narration with everything outside `keep` (this character's own lines, seconds from
    the scene start) silenced, so S2V moves only the speaker's lips. Mono 16 kHz WAV."""
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(narration), "-af",
                          f"atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS", "-ac", "1", "-ar", str(rate),
                          "-f", "f32le", "-"], check=True, capture_output=True, timeout=120).stdout
    samples = np.frombuffer(raw, np.float32).copy()
    mask = np.zeros(samples.size, bool)
    for a, b in keep:
        mask[max(0, int(a * rate)):min(samples.size, int(b * rate))] = True
    samples[~mask] = 0.0
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-",
                    str(out)], input=samples.tobytes(), check=True, capture_output=True, timeout=120)
    return out


TEXT_MAX = 0.001  # invented text share of a frame (textcheck): Cake Chaos' fake subtitle 0.0049, clean shots 0
TEXT_RETRIES = 1


def _invented_text(name: str, image_id: str) -> float:
    """textcheck.new_text() of a saved clip vs its still; 0 when the detector is missing or fails (never blocks)."""
    from . import broll, textcheck

    if not textcheck.available():
        return 0.0
    try:
        with Image.open(visuals.image_path(image_id)) as still:
            return textcheck.new_text(broll.library_root() / name, still)
    except Exception as error:
        log.warning("Text check failed on %s: %s", name, error)
        return 0.0


def speak_many(items: list[tuple[str, str, Path, float]], *, aspect: str = "portrait", seed: int = 0,
               variant: int = 0, progress=None, step=None) -> list[dict]:
    """items = [(still image id, shot prompt, voice wav, seconds)] → [{"asset", "name", "seconds", "frames"} or
    {"error"}] in one ComfyUI session (one model load). progress(index, result) after each shot; step(index,
    fraction of that shot, text) while it renders (an S2V shot takes minutes)."""
    problem = setup()
    if problem:
        raise ValueError(problem)
    size = (480, 832) if aspect == "portrait" else (832, 480)
    out_size = (720, 1280) if aspect == "portrait" else (1280, 720)
    results = []
    with comfy.server(custom_nodes=True, video=True, reserve_vram=settings.s2v_reserve_vram) as client:
        for index, (image_id, prompt, wav, seconds) in enumerate(items):
            began = time.monotonic()
            try:
                with Image.open(visuals.image_path(image_id)) as still:
                    upload = client.upload_image(animate._fit(still, size), f"s2v-{index}.png")
                sound = client.upload_file(wav)
                frames = frames_for(seconds)
                best = None
                for take in range(1 + TEXT_RETRIES):  # S2V can draw fake subtitles: a new take when it does
                    video = client.run(
                        graph(upload, sound, f"{prompt.rstrip('. ')}. {STYLE}",
                              seed + index + take * visuals.RETRY_SEED_STEP, frames, size),
                        timeout=5400, limit=300 * 2**20, progress=animate._step(step, index, take, 1 + TEXT_RETRIES))
                    saved = animate._save(video, image_id, "s2v", out_size, variant=variant, take=take)
                    text = _invented_text(saved["name"], image_id)
                    if best is None or text < best["text"]:
                        best = {**saved, "text": text}
                    if text <= TEXT_MAX:
                        break
                    log.warning("S2V shot %s take %s drew text (%.4f of the frame): another take", index + 1,
                                take + 1, text)
                results.append({**best, "seconds": round(time.monotonic() - began, 1), "frames": frames})
            except Exception as error:  # one failed shot must not stop the others
                log.exception("S2V shot %s failed", index + 1)
                results.append({"error": str(error)[:300]})
            if progress:
                progress(index, results[-1])
    return results
