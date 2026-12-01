"""Build The Spare Key, a two-shot dialogue animatic, from approved keyframes."""

import argparse
import json
import runpy
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keyframes", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--motion-opener", type=Path, help="Optional LTX video opening")
    args = parser.parse_args()
    scene = json.loads((HERE / "scene.json").read_text())
    audio = runpy.run_path(str(HERE.parent / "walkies/render.py"))["audio"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory, Image.open(args.keyframes) as sheet:
        work = Path(directory)
        for i in range(2):
            y = sheet.height * i // 2
            sheet.crop((0, y, sheet.width, y + sheet.height // 2)).save(
                work / f"shot{i}.png"
            )
        audio(scene, work)
        filters = (
            "[0:v]scale=2200:-2,zoompan=z='1+on*0.00023':"
            "x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=120:s=1280x720:fps=24[a];"
            "[1:v]scale=2200:-2,zoompan=z='1+on*0.00018':"
            "x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=192:s=1280x720:fps=24[b];"
            "[a][b]concat=n=2:v=1:a=0[v]"
        )
        cut = work / "animatic.mp4" if args.motion_opener else args.out
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-v",
                "error",
                "-i",
                str(work / "shot0.png"),
                "-i",
                str(work / "shot1.png"),
                "-i",
                str(work / "mix.wav"),
                "-filter_complex_threads",
                "1",
                "-filter_complex",
                filters,
                "-map",
                "[v]",
                "-map",
                "2:a:0",
                "-c:v",
                "libx264",
                "-threads",
                "4",
                "-pix_fmt",
                "yuv420p",
                "-crf",
                "17",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(cut),
            ],
            check=True,
        )

        if args.motion_opener:
            filters = (
                "[0:v]scale=1280:720:force_original_aspect_ratio=increase,"
                "crop=1280:720,setsar=1,fps=24,trim=end_frame=49,setpts=PTS-STARTPTS[a];"
                "[1:v]trim=start_frame=49,setpts=PTS-STARTPTS[b];"
                "[a][b]concat=n=2:v=1:a=0[v]"
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(args.motion_opener),
                    "-i",
                    str(cut),
                    "-filter_complex_threads",
                    "1",
                    "-filter_complex",
                    filters,
                    "-map",
                    "[v]",
                    "-map",
                    "1:a:0",
                    "-c:a",
                    "copy",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "4",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "17",
                    "-movflags",
                    "+faststart",
                    str(args.out),
                ],
                check=True,
            )


if __name__ == "__main__":
    main()
