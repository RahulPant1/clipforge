"""Trial: Wan 2.2 S2V (speech-to-video, 14B GGUF) on a story still + its voice line.

The voice drives the whole frame (lips, head, expressions, gestures) instead of a painted mouth on silent motion.
Runs through ClipForge's ComfyUI session (visuals._server), one shot per audio file:

    python benchmarks/s2v_trial.py --still zara.png --audio zara.wav --prompt "..." --out zara-s2v.mp4

Measures wall time and peak GPU memory; the 14B model does not fit 8 GB VRAM, so ComfyUI offloads to RAM
(raise WSL memory first: .wslconfig memory=12GB).
"""
import argparse
import math
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from app.pipeline import animate, visuals  # noqa: E402

UNET = "Wan2.2-S2V-14B-Q3_K_S.gguf"
AUDIO_ENCODER = "wav2vec2_large_english_fp16.safetensors"
VAE = "wan_2.1_vae.safetensors"
FPS = 16  # S2V is trained at 16 fps
NEGATIVE = ("static, frozen, blurry details, subtitles, text, watermark, worst quality, low quality, jpeg artifacts, "
            "deformed, disfigured, extra fingers, bad hands, bad face, morphing, flicker")


def graph(image: str, audio: str, prompt: str, seed: int, frames: int, size: tuple[int, int], steps: int,
          cfg: float = 6.0, lora: str | None = None) -> dict:
    width, height = size
    nodes = {
        "1": ("UnetLoaderGGUF", {"unet_name": UNET}),
        "2": ("CLIPLoaderGGUF", {"clip_name": animate.WAN_FILES["text_encoders"], "type": "wan"}),
        "3": ("VAELoader", {"vae_name": VAE}),
        "4": ("AudioEncoderLoader", {"audio_encoder_name": AUDIO_ENCODER}),
        "5": ("LoadAudio", {"audio": audio}),
        "6": ("AudioEncoderEncode", {"audio_encoder": ["4", 0], "audio": ["5", 0]}),
        "7": ("LoadImage", {"image": image}),
        "8": ("CLIPTextEncode", {"clip": ["2", 0], "text": prompt}),
        "9": ("CLIPTextEncode", {"clip": ["2", 0], "text": NEGATIVE}),
        "10": ("WanSoundImageToVideo", {"positive": ["8", 0], "negative": ["9", 0], "vae": ["3", 0], "width": width,
                                        "height": height, "length": frames, "batch_size": 1,
                                        "audio_encoder_output": ["6", 0], "ref_image": ["7", 0]}),
        "11": ("ModelSamplingSD3", {"model": ["16", 0] if lora else ["1", 0], "shift": 8.0}),
        "12": ("KSampler", {"model": ["11", 0], "positive": ["10", 0], "negative": ["10", 1],
                            "latent_image": ["10", 2], "seed": seed, "steps": steps, "cfg": cfg,
                            "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1.0}),
        "13": ("VAEDecode", {"samples": ["12", 0], "vae": ["3", 0]}),
        "14": ("CreateVideo", {"images": ["13", 0], "fps": FPS, "audio": ["5", 0]}),
        "15": ("SaveVideo", {"video": ["14", 0], "filename_prefix": "clipforge-s2v", "format": "mp4",
                             "codec": "h264"}),
    }
    if lora:  # a 4-step distill LoRA (ComfyUI's S2V template: lightx2v, steps 4, cfg 1)
        nodes["16"] = ("LoraLoaderModelOnly", {"model": ["1", 0], "lora_name": lora, "strength_model": 1.0})
    return {key: {"class_type": node, "inputs": inputs} for key, (node, inputs) in nodes.items()}


def _upload_file(session, base, path: Path) -> str:
    with path.open("rb") as handle:
        stored = session.post(base + "/upload/image", timeout=60,
                              files={"image": (path.name, handle.read(), "application/octet-stream")})
    stored.raise_for_status()
    result = stored.json()
    return "/".join(part for part in (result.get("subfolder"), result["name"]) if part)


def _peak_gpu(stop: threading.Event, peak: list) -> None:
    while not stop.is_set():
        used = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True).stdout.strip()
        if used.isdigit():
            peak[0] = max(peak[0], int(used))
        stop.wait(2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--still", type=Path, action="append", required=True)
    parser.add_argument("--audio", type=Path, action="append", required=True)
    parser.add_argument("--prompt", action="append", required=True)
    parser.add_argument("--out", type=Path, action="append", required=True)
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--cfg", type=float, default=6.0)
    parser.add_argument("--lora", help="a LoRA file in ComfyUI's models/loras (e.g. the 4-step lightx2v one)")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--size", default="480x832")
    args = parser.parse_args()
    size = tuple(int(v) for v in args.size.split("x"))
    stop, peak = threading.Event(), [0]
    threading.Thread(target=_peak_gpu, args=(stop, peak), daemon=True).start()
    began = time.monotonic()
    with visuals._server(custom_nodes=True, video=True) as (session, base):
        print(f"ComfyUI up in {time.monotonic() - began:.0f} s", flush=True)
        for still, audio, prompt, out in zip(args.still, args.audio, args.prompt, args.out, strict=True):
            seconds = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                            "csv=p=0", str(audio)], capture_output=True, text=True).stdout)
            frames = (math.ceil(seconds * FPS) + 3) // 4 * 4 + 1
            image = animate._upload(session, base, animate._fit(Image.open(still), size), f"s2v-{still.stem}.png")
            sound = _upload_file(session, base, audio)
            shot = time.monotonic()
            video = visuals._run_graph(session, base, graph(image, sound, prompt, args.seed, frames, size,
                                                            args.steps, args.cfg, args.lora), output="15",
                                       timeout=5400,
                                       limit=300 * 2**20)
            out.write_bytes(video)
            print(f"{out.name}: {frames} frames ({seconds:.2f} s audio) in {time.monotonic() - shot:.0f} s, "
                  f"peak GPU {peak[0]} MiB", flush=True)
    stop.set()
    print(f"total {time.monotonic() - began:.0f} s, peak GPU {peak[0]} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
