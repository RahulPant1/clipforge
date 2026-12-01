"""Generate the optional local LTX comparison for the silent Walkies reaction."""

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from cinematic_render import memory_sample
from render import run

WIDTH = 448
HEIGHT = 256
FRAMES = 49
FPS = 24


# Second pass of the official LTX 2B 0.9.8 distilled multi-scale config: the spatially upsampled latent is
# re-noised and denoised over these timesteps before decoding (configs/ltxv-2b-0.9.8-distilled.yaml).
REFINE_SIGMAS = "0.9094, 0.7250, 0.4219, 0.0"


def workflow(prompt=None, *, upscale=False, seed=171198, refine=True, end_guide=0.0):
    """ComfyUI graph. `upscale` adds the spatial upsampler, followed by the refine pass unless `refine` is
    False (the earlier pilot decoded the upsampled latent directly). `end_guide` > 0 also conditions the last
    frame on the same reference image, so the shot has to return to the approved face and set."""
    nodes = {
        "1": (
            "CheckpointLoaderSimple",
            {"ckpt_name": "ltxv-2b-0.9.8-distilled-fp8.safetensors"},
        ),
        "2": (
            "CLIPLoader",
            {
                "clip_name": "t5xxl_fp8_e4m3fn.safetensors",
                "type": "ltxv",
                "device": "default",
            },
        ),
        "3": (
            "CLIPTextEncode",
            {
                "clip": ["2", 0],
                "text": prompt
                or (
                    "Quiet close-up of the same caramel terrier and orange tabby on a rainy windowsill, "
                    "warm lamp at night. The dog glances sideways, the cat slowly blinks, subtle breathing, "
                    "keep the exact same faces, colors, paws and set. Camera stays almost still."
                ),
            },
        ),
        "4": (
            "CLIPTextEncode",
            {
                "clip": ["2", 0],
                "text": "face warping, extra limbs, morphing, cuts, text",
            },
        ),
        "5": (
            "LTXVConditioning",
            {"positive": ["3", 0], "negative": ["4", 0], "frame_rate": FPS},
        ),
        "6": ("LoadImage", {"image": "reaction.png"}),
        "7": (
            "LTXVImgToVideo",
            {
                "positive": ["5", 0],
                "negative": ["5", 1],
                "vae": ["1", 2],
                "image": ["6", 0],
                "width": WIDTH,
                "height": HEIGHT,
                "length": FRAMES,
                "batch_size": 1,
                "strength": 1.0,
            },
        ),
        "8": ("KSamplerSelect", {"sampler_name": "euler"}),
        "9": (
            "ManualSigmas",
            {"sigmas": "1.0, 0.9937, 0.9875, 0.9812, 0.9750, 0.9094, 0.7250, 0.0"},
        ),
        "10": (
            "SamplerCustom",
            {
                "model": ["1", 0],
                "add_noise": True,
                "noise_seed": seed,
                "cfg": 1,
                "positive": ["7", 0],
                "negative": ["7", 1],
                "sampler": ["8", 0],
                "sigmas": ["9", 0],
                "latent_image": ["7", 2],
            },
        ),
        "11": (
            "VAEDecodeTiled",
            {
                "samples": ["10", 0],
                "vae": ["1", 2],
                "tile_size": 256,
                "overlap": 64,
                "temporal_size": 32,
                "temporal_overlap": 8,
            },
        ),
        "12": ("CreateVideo", {"images": ["11", 0], "fps": FPS}),
        "13": (
            "SaveVideo",
            {
                "video": ["12", 0],
                "filename_prefix": "walkies-ltx",
                "format": "mp4",
                "codec": "h264",
            },
        ),
    }
    if upscale:
        nodes["14"] = (
            "LatentUpscaleModelLoader",
            {"model_name": "ltxv-spatial-upscaler-0.9.8.safetensors"},
        )
        nodes["15"] = (
            "LTXVLatentUpsampler",
            {"samples": ["10", 0], "upscale_model": ["14", 0], "vae": ["1", 2]},
        )
        nodes["11"][1]["samples"] = ["15", 0]
    if end_guide:
        # Guide frames are appended to the latent and must be cropped again after each sampling pass.
        nodes["16"] = ("LTXVAddGuide", {"positive": ["7", 0], "negative": ["7", 1], "vae": ["1", 2],
                                        "latent": ["7", 2], "image": ["6", 0], "frame_idx": -1,
                                        "strength": end_guide})
        nodes["10"][1].update(positive=["16", 0], negative=["16", 1], latent_image=["16", 2])
        nodes["17"] = ("LTXVCropGuides", {"positive": ["16", 0], "negative": ["16", 1], "latent": ["10", 0]})
        nodes["15" if upscale else "11"][1]["samples"] = ["17", 2]
    if upscale and refine:
        positive, negative = (["17", 0], ["17", 1]) if end_guide else (["7", 0], ["7", 1])
        # Re-apply the first-frame reference at the new size; the upsampler output carries no conditioning mask.
        nodes["18"] = ("LTXVImgToVideoInplace", {"vae": ["1", 2], "image": ["6", 0], "latent": ["15", 0],
                                                 "strength": 1.0, "bypass": False})
        latent = ["18", 0]
        if end_guide:
            nodes["19"] = ("LTXVAddGuide", {"positive": positive, "negative": negative, "vae": ["1", 2],
                                            "latent": latent, "image": ["6", 0], "frame_idx": -1,
                                            "strength": end_guide})
            positive, negative, latent = ["19", 0], ["19", 1], ["19", 2]
        nodes["20"] = ("ManualSigmas", {"sigmas": REFINE_SIGMAS})
        nodes["21"] = ("SamplerCustom", {"model": ["1", 0], "add_noise": True, "noise_seed": seed + 1, "cfg": 1,
                                         "positive": positive, "negative": negative, "sampler": ["8", 0],
                                         "sigmas": ["20", 0], "latent_image": latent})
        decoded = ["21", 0]
        if end_guide:
            nodes["22"] = ("LTXVCropGuides", {"positive": positive, "negative": negative, "latent": ["21", 0]})
            decoded = ["22", 2]
        nodes["11"][1]["samples"] = decoded
    return {
        key: {"class_type": node, "inputs": inputs}
        for key, (node, inputs) in nodes.items()
    }


def watch(server, target, started, stop):
    low = 0
    with target.open("w", buffering=1) as samples:
        samples.write("elapsed_s,available_ram_mib,gpu_used_mib\n")
        while not stop.wait(1):
            ram, gpu = memory_sample()
            samples.write(f"{time.monotonic() - started:.2f},{ram or ''},{gpu or ''}\n")
            low = low + 1 if ram is not None and ram < 900 else 0
            if low >= 2:
                print(
                    "Stopped temporary ComfyUI after WSL memory fell below 900 MiB",
                    flush=True,
                )
                server.terminate()
                return


def serve(session, base, server, graph):
    for _ in range(90):
        if server.poll() is not None:
            raise RuntimeError("ComfyUI exited during startup")
        try:
            if session.get(base + "/system_stats", timeout=2).ok:
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    else:
        raise TimeoutError("ComfyUI startup exceeded 90 seconds")
    response = session.post(base + "/prompt", json={"prompt": graph}, timeout=30)
    if not response.ok:
        raise RuntimeError(response.text)
    ident = response.json()["prompt_id"]
    for _ in range(300):
        if server.poll() is not None:
            raise RuntimeError("ComfyUI stopped before rendering completed")
        try:
            record = (
                session.get(base + f"/history/{ident}", timeout=10).json().get(ident)
            )
        except requests.Timeout:
            continue
        if record:
            if record["status"]["status_str"] != "success":
                raise RuntimeError(f"ComfyUI render failed: {record['status']}")
            return
        time.sleep(2)
    raise TimeoutError("The comparison exceeded ten minutes")


def validate_silent_video(video, width, height=HEIGHT):
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,width,height,nb_frames,r_frame_rate",
                "-of",
                "json",
                str(video),
            ]
        )
    )
    expected = {
        "codec_type": "video",
        "width": width,
        "height": height,
        "nb_frames": str(FRAMES),
        "r_frame_rate": f"{FPS}/1",
    }
    if probe["streams"] != [expected]:
        raise RuntimeError(f"Unexpected comparison format: {probe}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, required=True, help="Folder from cinematic_render.py"
    )
    parser.add_argument(
        "--comfy-root",
        type=Path,
        default=Path.home() / ".local/share/clipforge-comfy-benchmark",
    )
    parser.add_argument(
        "--model-paths",
        type=Path,
        default=Path.home()
        / ".local/share/ai-models/ltx-video-2b/extra_model_paths.yaml",
    )
    parser.add_argument("--prompt", help="Motion direction for the supplied keyframe")
    parser.add_argument("--seed", type=int, default=171198)
    parser.add_argument(
        "--upscale",
        action="store_true",
        help="Apply the matching LTX 2B spatial model and its refine pass before decoding",
    )
    parser.add_argument(
        "--no-refine",
        action="store_true",
        help="With --upscale, decode the upsampled latent directly (the earlier pilot's graph)",
    )
    parser.add_argument(
        "--end-guide",
        type=float,
        default=0.0,
        metavar="STRENGTH",
        help="Also condition the last frame on the reference image (0 = off, try 0.5-1.0)",
    )
    args = parser.parse_args()
    out = args.out.resolve()
    root = args.comfy_root.expanduser().resolve()
    paths = args.model_paths.expanduser().resolve()
    reference = out / "ltx-keyframe.png"
    for file in (
        root / "ComfyUI/main.py",
        root / "venv/bin/python",
        paths,
        reference,
        out / "blender-motion-reference.mp4",
    ):
        if not file.is_file():
            raise FileNotFoundError(file)
    ram, gpu = memory_sample()
    if (ram is not None and ram < 4000) or (gpu is not None and gpu > 1600):
        raise RuntimeError("Free the GPU and WSL RAM before running the LTX comparison")
    if not 0 <= args.end_guide <= 1:
        parser.error("--end-guide takes a strength between 0 and 1")
    graph = workflow(args.prompt, upscale=args.upscale, seed=args.seed, refine=not args.no_refine,
                     end_guide=args.end_guide)
    multiplier = 2 if args.upscale else 1
    (out / "ltx-workflow.json").write_text(json.dumps(graph, indent=2))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    start = time.monotonic()
    done = threading.Event()
    with (
        TemporaryDirectory(prefix="walkies-ltx-") as directory,
        requests.Session() as session,
    ):
        session.trust_env = False
        work = Path(directory)
        command = [
            str(root / "venv/bin/python"),
            "main.py",
            "--listen",
            "127.0.0.1",
            "--port",
            str(port),
            "--offline",
            "--disable-all-custom-nodes",
            "--enable-dynamic-vram",
            "--reserve-vram",
            "1.5",
            "--cache-none",
            "--extra-model-paths-config",
            str(paths),
        ]
        for name in ("input", "output", "temp", "user"):
            (work / name).mkdir()
            command += [f"--{name}-directory", str(work / name)]
        shutil.copy2(reference, work / "input/reaction.png")
        with (out / "ltx-comfy.log").open("w") as log:
            server = subprocess.Popen(
                command,
                cwd=root / "ComfyUI",
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                env={**os.environ, "HF_HUB_OFFLINE": "1"},
            )
            monitor = threading.Thread(
                target=watch,
                args=(server, out / "ltx-usage.csv", start, done),
                daemon=True,
            )
            monitor.start()
            try:
                serve(session, f"http://127.0.0.1:{port}", server, graph)
                (source,) = (work / "output").glob("*.mp4")
                validate_silent_video(source, WIDTH * multiplier, HEIGHT * multiplier)
                shutil.copy2(source, out / "walkies-ltx.mp4")
            finally:
                done.set()
                if server.poll() is None:
                    os.killpg(server.pid, signal.SIGTERM)
                    try:
                        server.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        os.killpg(server.pid, signal.SIGKILL)
                        server.wait()
                monitor.join(timeout=5)
    comparison = out / "blender-vs-ltx.mp4"
    staged = comparison.with_name("." + comparison.name)
    run(
        [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-i",
            str(out / "blender-motion-reference.mp4"),
            "-i",
            str(out / "walkies-ltx.mp4"),
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            (
                f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={WIDTH}:{HEIGHT},setsar=1[a];[1:v]scale={WIDTH}:{HEIGHT},setsar=1[b];"
                "[a][b]hstack=inputs=2:shortest=1"
            ),
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "16",
            str(staged),
        ]
    )
    validate_silent_video(staged, WIDTH * 2)
    staged.replace(comparison)
    print(f"Comparison finished in {time.monotonic() - start:.2f} seconds")


if __name__ == "__main__":
    main()
