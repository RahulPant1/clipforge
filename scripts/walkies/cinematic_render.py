"""Render the optional 3D Walkies showcase with Blender and FFmpeg."""

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from render import HERE, audio, run

PROOF_START, PROOF_END = 371, 467


def shot_ranges(scene):
    expected = 0
    shots = scene["cinematic_shots"]
    for shot in shots:
        if shot["first"] != expected or shot["end"] <= expected:
            raise ValueError(
                "Cinematic shots must cover a contiguous sequence of frames"
            )
        expected = shot["end"]
    if expected != scene["duration"] * scene["fps"]:
        raise ValueError("Cinematic shots must cover the full scene")
    return shots


def memory_sample():
    available = None
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        available = (
            int(
                next(
                    line.split()[1]
                    for line in meminfo.read_text().splitlines()
                    if line.startswith("MemAvailable:")
                )
            )
            // 1024
        )
    gpu = None
    if shutil.which("nvidia-smi"):
        try:
            result = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=memory.used",
                    "--format=csv,noheader,nounits",
                ],
                timeout=4,
                text=True,
                stderr=subprocess.DEVNULL,
            )
            gpu = int(result.splitlines()[0])
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            pass
    return available, gpu


def capture(command, env, log, samples, start):
    with log.open("a", encoding="utf-8") as stream:
        process = subprocess.Popen(
            command,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        low = 0
        try:
            while process.poll() is None:
                ram, gpu = memory_sample()
                samples.write(
                    f"{time.monotonic() - start:.2f},{ram or ''},{gpu or ''}\n"
                )
                samples.flush()
                low = low + 1 if ram is not None and ram < 900 else 0
                if low >= 2:
                    raise RuntimeError(
                        "Blender stopped after WSL memory fell below 900 MiB"
                    )
                time.sleep(1)
            if process.returncode:
                raise RuntimeError(
                    f"Blender exited with code {process.returncode}. See {log}."
                )
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


def missing_runs(folder, first, end):
    start = None
    for number in range(first, end):
        frame = folder / f"{number:04d}.png"
        # Blender may leave a partial PNG if rendering is interrupted.
        ready = False
        if frame.is_file() and frame.stat().st_size > 12:
            with frame.open("rb") as fp:
                fp.seek(-12, os.SEEK_END)
                ready = fp.read() == b"\x00\x00\x00\x00IEND\xaeB\x60\x82"
        if not ready and start is None:
            start = number
        if ready and start is not None:
            yield start, number
            start = None
    if start is not None:
        yield start, end


def validate(video, width, height, count, fps):
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,width,height,nb_frames,duration,channels,r_frame_rate",
                "-of",
                "json",
                str(video),
            ]
        )
    )
    picture, sound = (
        next(stream for stream in probe["streams"] if stream["codec_type"] == kind)
        for kind in ("video", "audio")
    )
    if (
        picture["width"],
        picture["height"],
        int(picture["nb_frames"]),
        picture["r_frame_rate"],
        sound["channels"],
    ) != (width, height, count, f"{fps}/1", 2) or any(
        abs(float(track["duration"]) - count / fps) > 1 / fps
        for track in (picture, sound)
    ):
        raise RuntimeError(f"Unexpected output format: {probe}")


def blender_path(path, executable):
    if shutil.which("wslpath") and Path(executable).suffix.lower() == ".exe":
        return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()
    return str(path)


def default_blender(variable: str) -> str:
    """$<variable>, else blender on PATH, else the stable install locations (C:\\Tools via WSL, then Linux)."""
    import shutil

    if os.getenv(variable):
        return os.environ[variable]
    if shutil.which("blender"):
        return "blender"
    for candidate in (Path("/mnt/c/Tools/blender-4.5.3-windows-x64/blender.exe"),
                      Path.home() / ".local/share/blender/blender-4.5.3-linux-x64/blender"):
        if candidate.is_file():
            return str(candidate)
    return "blender"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blender", default=default_blender("WALKIES_BLENDER"))
    parser.add_argument("--engine", choices=("eevee", "cycles"), default="eevee")
    parser.add_argument("--proof", action="store_true")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument(
        "--reuse-audio",
        type=Path,
        help="An existing Walkies export with sibling timed-scene.json",
    )
    config = parser.parse_args()
    out = config.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    blender = shutil.which(config.blender)
    if not blender:
        raise SystemExit("Install Blender or pass the path to Blender with --blender.")
    version = subprocess.check_output([blender, "--version"], text=True).splitlines()[0]
    scene = json.loads((HERE / "scene.json").read_text(encoding="utf-8"))
    shots = shot_ranges(scene)
    fps = scene["fps"]
    width, height = (960, 540) if config.proof or config.preview else (1920, 1080)
    first, end = (
        (PROOF_START, PROOF_END) if config.proof else (0, scene["duration"] * fps)
    )
    tag = "proof" if config.proof else "preview" if config.preview else "final"
    cache = out / ".shot-cache"
    cache.mkdir(exist_ok=True)
    source = HERE / "cinematic.py"
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    start = time.monotonic()
    frames = {}
    env = os.environ.copy()
    if config.engine == "cycles" and Path("/usr/lib/wsl/lib/libcuda.so.1").is_file():
        env["LD_LIBRARY_PATH"] = ":".join(
            filter(None, ("/usr/lib/wsl/lib", env.get("LD_LIBRARY_PATH")))
        )
    with (
        TemporaryDirectory(prefix="walkies-3d-") as directory,
        (out / f"{tag}-usage.csv").open("w") as samples,
    ):
        work = Path(directory)
        samples.write("elapsed_s,available_ram_mib,gpu_used_mib\n")
        if config.reuse_audio:
            mix = config.reuse_audio.resolve()
            timed = json.loads(
                mix.with_name("timed-scene.json").read_text(encoding="utf-8")
            )
            if scene["dialogue"] != [
                {key: value for key, value in cue.items() if key != "mouth"}
                for cue in timed["dialogue"]
            ]:
                raise ValueError("Existing audio cues differ from scene.json")
            scene["dialogue"] = timed["dialogue"]
        else:
            audio(scene, work)
            mix = work / "mix.wav"
        visemes = scene.pop("visemes", {})
        for cue in scene["dialogue"]:
            cue["visemes"] = visemes.get(cue["text"], "").split()
            active = [i for i, level in enumerate(cue["mouth"]) if level > 0.06]
            cue["viseme_range"] = [active[0], active[-1]] if active else [0, 0]
        for shot in shots:
            begin, finish = max(first, shot["first"]), min(end, shot["end"])
            if begin >= finish:
                continue
            base_cues = {
                key: value for key, value in scene.items() if key != "cinematic_shots"
            }
            cues = {
                **base_cues,
                "shot": shot,
                "dialogue": [
                    cue
                    for cue in scene["dialogue"]
                    if cue["end"] > shot["first"] / fps
                    and cue["start"] < shot["end"] / fps
                ],
            }
            payload = json.dumps(cues, sort_keys=True)
            key_data = [version, config.engine, source_hash, width, height, payload]
            key = hashlib.sha256(json.dumps(key_data).encode()).hexdigest()[:24]
            folder = cache / key
            folder.mkdir(exist_ok=True)
            cue_path = work / "shot.json"
            cue_path.write_text(payload, encoding="utf-8")
            for a, b in missing_runs(folder, begin, finish):
                print(f"Rendering {shot['id']} frames {a}–{b - 1}", flush=True)
                capture(
                    [
                        blender,
                        "-b",
                        "-t",
                        "4",
                        "--python-exit-code",
                        "1",
                        "--python",
                        blender_path(source, blender),
                        "--",
                        blender_path(cue_path, blender),
                        blender_path(folder, blender),
                        shot["id"],
                        str(a),
                        str(b - 1),
                        str(width),
                        str(height),
                        "--engine",
                        config.engine,
                    ],
                    env,
                    out / f"{tag}-blender.log",
                    samples,
                    start,
                )
            if list(missing_runs(folder, begin, finish)):
                raise RuntimeError(f"Incomplete frames for {shot['id']}")
            for number in range(begin, finish):
                frame = folder / f"{number:04d}.png"
                frames[number] = frame
                (work / frame.name).symlink_to(frame)
        target = out / (
            "walkies-cinematic.mp4"
            if tag == "final"
            else f"walkies-cinematic-{tag}.mp4"
        )
        staged = out / f".{target.name}"
        run(
            [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-v",
                "error",
                "-framerate",
                str(fps),
                "-start_number",
                str(first),
                "-i",
                str(work / "%04d.png"),
                "-ss",
                str(first / fps),
                "-i",
                str(mix),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-t",
                str((end - first) / fps),
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "16",
                "-threads",
                "4",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(staged),
            ]
        )
        validate(staged, width, height, end - first, fps)
        staged.replace(target)
        contact = Image.new("RGB", (960, 540))
        for i, frame in enumerate(first + (end - first - 1) * j // 3 for j in range(4)):
            with Image.open(frames[frame]) as picture:
                contact.paste(
                    picture.resize((480, 270), Image.Resampling.LANCZOS),
                    (480 * (i % 2), 270 * (i // 2)),
                )
        contact.save(out / f"{tag}-contact-sheet.jpg", quality=95)
        if tag == "final":
            comparison_frame = 428
            shutil.copy2(frames[comparison_frame], out / "ltx-keyframe.png")
            run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-y",
                    "-v",
                    "error",
                    "-ss",
                    str(comparison_frame / fps),
                    "-i",
                    str(target),
                    "-t",
                    str(49 / fps),
                    "-an",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "17",
                    "-pix_fmt",
                    "yuv420p",
                    str(out / "blender-motion-reference.mp4"),
                ]
            )
    print(f"{target} in {time.monotonic() - start:.1f} seconds")


if __name__ == "__main__":
    main()
