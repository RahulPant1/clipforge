"""Generate and compare two local LTX takes, then optionally enhance a selected take."""

import argparse
import fcntl
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "walkies" / "ltx_compare.py"
TAKES = ("A", "B")


def ffmpeg(*args):
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-v", "error", *map(str, args)], check=True
    )


def render(args, take, upscale=False):
    folder = args.out / (f"take-{take}-enhanced" if upscale else f"take-{take}")
    folder.mkdir(exist_ok=True)
    ready = folder / "blender-vs-ltx.mp4"
    if not ready.is_file() or not (folder / "walkies-ltx.mp4").is_file():
        shutil.copyfile(args.image, folder / "ltx-keyframe.png")
        ffmpeg(
            "-loop",
            1,
            "-framerate",
            24,
            "-i",
            args.image,
            "-vf",
            "scale=448:256:force_original_aspect_ratio=increase,crop=448:256,setsar=1",
            "-frames:v",
            49,
            "-an",
            "-threads",
            2,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            folder / "blender-motion-reference.mp4",
        )
        command = [
            sys.executable,
            str(ENGINE),
            "--out",
            str(folder),
            "--prompt",
            args.prompt,
            "--seed",
            str(args.seeds[TAKES.index(take)]),
        ]
        if upscale:
            command.append("--upscale")
        if args.end_guide:
            command += ["--end-guide", str(args.end_guide)]
        subprocess.run(command, check=True)
    return folder / "walkies-ltx.mp4"


def compare(left, right, labels, output, width, height):
    def panel(index, tag):
        return (
            f"[{index}:v]scale={width}:{height}:flags=lanczos,setsar=1,"
            f"drawtext=text='{labels[index]}':x=12:y=h-th-12:fontsize=18:"
            f"fontcolor=white:box=1:boxcolor=black@0.75[{tag}];"
        )

    stage = output.with_name(f".{output.name}")
    ffmpeg(
        "-i",
        left,
        "-i",
        right,
        "-filter_complex_threads",
        1,
        "-filter_complex",
        panel(0, "a") + panel(1, "b") + "[a][b]hstack=shortest=1[v]",
        "-map",
        "[v]",
        "-an",
        "-threads",
        2,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        16,
        stage,
    )
    stage.replace(output)


def trim(source, start, end, output):
    frames = int(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=nb_frames",
                "-of",
                "csv=p=0",
                str(source),
            ],
            text=True,
        )
    )
    if not 0 <= start < end <= frames:
        raise ValueError(
            f"Choose an in/out range within frames 0–{frames} (out is exclusive)."
        )
    stage = output.with_name(f".{output.name}")
    ffmpeg(
        "-i",
        source,
        "-vf",
        f"trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS",
        "-an",
        "-threads",
        2,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        16,
        stage,
    )
    stage.replace(output)


SHOT_INPUTS = ("image_sha256", "prompt", "seeds", "end_guide")


def same_shot(saved, current):
    """Takes stay reusable across engine edits (the recorded workflow hash is informational); a different
    image, prompt, seed pair or end-guide strength needs a new folder."""
    def inputs(plan):
        return {key: plan.get(key, 0.0 if key == "end_guide" else None) for key in SHOT_INPUTS}

    return inputs(saved) == {**inputs(current), "seeds": list(current["seeds"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Approved PNG reference")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--seeds", type=int, nargs=2, default=(171200, 171201))
    parser.add_argument(
        "--end-guide",
        type=float,
        default=0.0,
        metavar="STRENGTH",
        help="Condition each take's last frame on the reference too (0 = off, try 0.5-1.0)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--enhance", choices=TAKES, help="Enhance only this reviewed take"
    )
    mode.add_argument(
        "--trim",
        nargs=3,
        metavar=("TAKE", "IN", "OUT"),
        help="Export an existing take's frame range with an exclusive out frame",
    )
    args = parser.parse_args()
    if len(set(args.seeds)) != 2 or not all(0 <= seed < 2**64 for seed in args.seeds):
        parser.error("Provide two different unsigned 64-bit seeds.")
    if not 0 <= args.end_guide <= 1:
        parser.error("--end-guide takes a strength between 0 and 1.")
    args.out.mkdir(parents=True, exist_ok=True)
    plan = (
        json.dumps(
            {
                "image_sha256": hashlib.sha256(args.image.read_bytes()).hexdigest(),
                "workflow_sha256": hashlib.sha256(ENGINE.read_bytes()).hexdigest(),
                "prompt": args.prompt,
                "seeds": args.seeds,
                **({"end_guide": args.end_guide} if args.end_guide else {}),
            },
            indent=2,
        )
        + "\n"
    )
    with (args.out / ".shot.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("A render is already using this shot folder.")
        manifest = args.out / "shot.json"
        if manifest.exists() and not same_shot(json.loads(manifest.read_text()), json.loads(plan)):
            parser.error("Use a new output folder when changing the shot inputs.")
        if not manifest.exists():
            staged = manifest.with_suffix(".tmp")
            staged.write_text(plan)
            staged.replace(manifest)
        if args.trim:
            take, *bounds = args.trim
            try:
                if take not in (*TAKES, "A-enhanced", "B-enhanced"):
                    raise ValueError("Choose take A, B, A-enhanced or B-enhanced.")
                start, end = map(int, bounds)
                source = args.out / f"take-{take}" / "walkies-ltx.mp4"
                if not source.is_file():
                    raise ValueError("Generate this take before trimming it.")
                output = args.out / f"take-{take}-frames-{start}-{end}.mp4"
                trim(source, start, end, output)
            except ValueError as error:
                parser.error(str(error))
        elif args.enhance:
            source = args.out / f"take-{args.enhance}" / "walkies-ltx.mp4"
            if not source.is_file():
                parser.error("Generate and review the draft takes before enhancement.")
            enhanced = render(args, args.enhance, upscale=True)
            output = args.out / f"take-{args.enhance}-finish-comparison.mp4"
            compare(source, enhanced, ("Draft scaled", "LTX spatial"), output, 896, 512)
        else:
            left, right = (render(args, take) for take in TAKES)
            output = args.out / "compare-takes.mp4"
            compare(left, right, ("Take A", "Take B"), output, 448, 256)
    print(output)


if __name__ == "__main__":
    main()
