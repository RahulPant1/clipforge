"""Render the Walkies animation locally with software Chromium and FFmpeg."""
import argparse
import json
import math
import os
import subprocess
import sys
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RATE = 48000


def run(args):
    subprocess.run(args, check=True)


def audio(scene, work):
    sys.path.insert(0, str(ROOT / "backend"))
    # Resolve the existing ClipForge model configuration as the app does.
    previous = Path.cwd()
    os.chdir(ROOT / "backend")
    try:
        from app.pipeline import kokoro
        for voice in dict.fromkeys(cue["voice"] for cue in scene["dialogue"]):
            indexed = [(i, cue) for i, cue in enumerate(scene["dialogue"]) if cue["voice"] == voice]
            kokoro.speak(voice, [cue["text"] for _, cue in indexed], work, [f"take-{i}.wav" for i, _ in indexed])
    finally:
        os.chdir(previous)
    duration = scene["duration"]
    t = np.arange(duration * RATE) / RATE
    rng = np.random.default_rng(2026)
    texture = np.convolve(rng.normal(0, 1, len(t)), np.ones(13) / 13, mode="same")
    bed = np.column_stack((texture, np.roll(texture, 137))) * 0.013
    # A short room-tone transition and a treadmill motor under the cutaway.
    cut = scene["cutaway"]
    motor = np.clip((t - cut["start"]) * 6, 0, 1) * np.clip((cut["end"] - t) * 6, 0, 1)
    bed += (motor * (0.007 * np.sin(2 * np.pi * 57 * t) + 0.014 * texture))[:, None]
    for step in np.arange(9.03, 13.85, 0.43):
        u = t - step
        bed += (np.where(u >= 0, np.exp(-np.maximum(0, u) * 47) * texture, 0) * 0.064)[:, None]
    for index, cue in enumerate(scene["dialogue"]):
        source = work / f"take-{index}.wav"
        with wave.open(str(source), "rb") as speech:
            length = speech.getnframes() / speech.getframerate()
        window = cue["end"] - cue["start"]
        tempo = max(1, length / window)
        decoded = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(source), "-af", f"atempo={tempo:.6f}",
            "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-",
        ])
        samples = np.frombuffer(decoded, dtype="<f4")[:round(window * RATE)].copy()
        fade = min(len(samples) // 2, 240)
        if fade:
            samples[-fade:] *= np.linspace(1, 0, fade)
        offset = round(cue["start"] * RATE)
        pan = (0.95, 0.80) if cue["character"] == "pip" else (0.80, 0.95)
        bed[offset:offset + len(samples)] += 1.7 * samples[:, None] * np.asarray(pan)
        stride = RATE // scene["fps"]
        cue["mouth"] = [
            round(min(1, math.sqrt(float(np.mean(chunk ** 2))) * 20), 3)
            for i in range(0, len(samples), stride) if len(chunk := samples[i:i + stride])
        ]
    pcm = (np.clip(bed, -0.97, 0.97) * 32767).astype("<i2")
    with wave.open(str(work / "mix.wav"), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(pcm.tobytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--preview", action="store_true")
    opts = parser.parse_args()
    out = opts.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene = json.loads((HERE / "scene.json").read_text())
    fps = scene["fps"]
    count = scene["duration"] * fps
    width, height = (960, 540) if opts.preview else (1920, 1080)
    with TemporaryDirectory(prefix="walkies-") as tmp:
        work = Path(tmp)
        audio(scene, work)
        (work / "timed.json").write_text(json.dumps(scene))
        run(["node", str(HERE / "capture.cjs"), str(work / "timed.json"), tmp, str(width), str(height),
             ",".join(map(str, range(count)))])
        video = out / ("walkies-preview.mp4" if opts.preview else "walkies.mp4")
        run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-framerate", str(fps), "-start_number", "0",
             "-i", str(work / "%04d.png"), "-i", str(work / "mix.wav"),
             "-t", str(scene["duration"]), "-c:v", "libx264", "-preset", "fast", "-crf", "17",
             "-threads", "4", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
             str(video)])
        tracks = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,nb_frames,duration,channels",
            "-of", "json", str(video),
        ]))["streams"]
        picture = next(track for track in tracks if track["codec_type"] == "video")
        sound = next(track for track in tracks if track["codec_type"] == "audio")
        if (int(picture["nb_frames"]) != count or sound["channels"] != 2
                or any(abs(float(track["duration"]) - scene["duration"]) > 1 / fps for track in (picture, sound))):
            raise RuntimeError("The finished animation has an incorrect frame count, duration or audio layout.")
        from PIL import Image
        contact = Image.new("RGB", (960, 540))
        for i, second in enumerate((1.5, 7.5, 11, 17.8)):
            with Image.open(work / f"{round(second * fps):04d}.png") as frame:
                contact.paste(frame.resize((480, 270), Image.Resampling.LANCZOS), (480 * (i % 2), 270 * (i // 2)))
        contact.save(out / "contact-sheet.jpg", quality=94)
        (out / "timed-scene.json").write_text(json.dumps(scene, indent=2))
    print(out)


if __name__ == "__main__":
    main()
