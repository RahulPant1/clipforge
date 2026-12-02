"""Render a CC0 rigged character (Quaternius packs) as a B-roll shot over a background image.

The character is the same 3D model in every shot, so it cannot drift the way generated characters do (see
backend/benchmarks/ipadapter_trial.py). Blender renders the animated character on a transparent background
(blender_shot.py); FFmpeg composites it over a still background (a generated location image or any picture)
with a slow push-in and writes a 24 fps MP4 into the B-roll library, ready for Script → Short.

    python scripts/cast/render_3d_shot.py --character Wizard --action Spell1 --kind medium --seconds 4 \\
        --background backend/data/generated_images/<id>.png --out "backend/data/broll/Cast/Wizard spell.mp4"

--blender defaults to $CAST_BLENDER, `blender` on PATH, then C:\\Tools\\blender-4.5.3-windows-x64 (a Windows
blender.exe works from WSL; paths go through wslpath), then ~/.local/share/blender/blender-4.5.3-linux-x64.
Use a Blender unpacked by Windows: one unpacked from WSL has case-sensitive folders and its Python cannot start.
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "backend/data/cast_assets/quaternius"
CHARACTERS = {  # name → (blend file, textures folder), all CC0 (License.txt in each pack)
    **{name: (f"rpg/RPG Characters - Nov 2020/Blends/{name}.blend", "rpg/RPG Characters - Nov 2020/Textures")
       for name in ("Cleric", "Monk", "Ranger", "Rogue", "Warrior", "Wizard")},
    "Human": ("human/Animated Human by @Quaternius/Blend/Animated Human.blend",
              "human/Animated Human by @Quaternius/Blend/Textures"),
}


def host_path(path: Path, blender: str) -> str:
    if blender.lower().endswith(".exe") and shutil.which("wslpath"):
        return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()
    return str(path)


def render(args) -> dict:
    blend, textures = CHARACTERS[args.character]
    blender = args.blender
    # Windows Blender writes much faster to a Windows folder than to \\wsl.localhost.
    temp_root = Path("/mnt/c/Users") / os.environ.get("CAST_WINDOWS_USER", "Rahul") / "AppData/Local/Temp"
    base = temp_root if blender.lower().endswith(".exe") and temp_root.is_dir() else None
    with tempfile.TemporaryDirectory(prefix="cast-shot-", dir=base) as folder:
        frames = Path(folder)
        settings = {"textures": host_path(PACKS / textures, blender), "action": args.action, "kind": args.kind,
                    "seconds": args.seconds, "fps": 24, "width": args.width, "height": args.height,
                    "out": host_path(frames, blender), "turn": args.turn, "engine": args.engine}
        started = time.monotonic()
        result = subprocess.run([blender, "-b", host_path(PACKS / blend, blender), "--python",
                                 host_path(Path(__file__).with_name("blender_shot.py"), blender), "--",
                                 json.dumps(settings)], capture_output=True, text=True, timeout=1200, check=False)
        done = [line for line in result.stdout.splitlines() if line.startswith("SHOT_DONE")]
        if result.returncode or not done:
            raise SystemExit(f"Blender failed:\n{result.stdout[-2500:]}\n{result.stderr[-1500:]}")
        blender_seconds = round(time.monotonic() - started, 1)
        count = len(list(frames.glob("frame_*.png")))
        size = f"{args.width}:{args.height}"
        push = f"zoompan=z='1+0.04*on/{count}':d=1:s={args.width}x{args.height}:fps=24"
        if args.background:
            background = ["-loop", "1", "-framerate", "24", "-i", str(args.background)]
            graph = (f"[0:v]scale={size}:force_original_aspect_ratio=increase,crop={size},{push},"
                     f"setsar=1[bg];[1:v]format=rgba[fg];[bg][fg]overlay=shortest=1:format=auto,format=yuv420p[v]")
        else:
            background = ["-f", "lavfi", "-i", f"color=c=0xd8dbe2:s={args.width}x{args.height}:r=24"]
            graph = "[0:v][1:v]overlay=shortest=1:format=auto,format=yuv420p[v]"
        args.out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *background, "-framerate", "24",
                        "-start_number", "1", "-i", str(frames / "frame_%04d.png"), "-filter_complex", graph,
                        "-map", "[v]", "-frames:v", str(count), "-c:v", "libx264", "-crf", "18", "-pix_fmt",
                        "yuv420p", "-movflags", "+faststart", str(args.out)], check=True)
    report = {"output": str(args.out), "character": args.character, "action": args.action, "kind": args.kind,
              "frames": count, "blender_seconds_including_startup": blender_seconds,
              **json.loads(done[0].split(" ", 1)[1])}
    print(json.dumps(report))
    return report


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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--character", choices=sorted(CHARACTERS), required=True)
    parser.add_argument("--action", default="Idle")
    parser.add_argument("--kind", choices=("wide", "medium", "close_up", "side"), default="medium")
    parser.add_argument("--seconds", type=float, default=4.0)
    parser.add_argument("--turn", type=float, default=0.0, help="degrees; + turns the character toward image-left")
    parser.add_argument("--background", type=Path, help="location image (else a plain grey backdrop)")
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=1280)
    parser.add_argument("--engine", default="BLENDER_EEVEE_NEXT")
    parser.add_argument("--blender", default=default_blender("CAST_BLENDER"))
    parser.add_argument("--out", type=Path, required=True)
    render(parser.parse_args(argv))


if __name__ == "__main__":
    main()
