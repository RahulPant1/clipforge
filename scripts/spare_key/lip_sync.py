"""Run a noncommercial Wav2Lip close-up proof using a local checkout."""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-dir", required=True, type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--face", required=True, type=Path)
    parser.add_argument("--audio", required=True, type=Path)
    parser.add_argument(
        "--box",
        nargs=4,
        type=int,
        required=True,
        metavar=("TOP", "BOTTOM", "LEFT", "RIGHT"),
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="clipforge-lip-") as directory:
        work = Path(directory)
        (work / "temp").mkdir()
        suffix = args.face.suffix.lower()
        if (
            suffix not in {".jpg", ".jpeg", ".png", ".mp4"}
            or args.audio.suffix != ".wav"
        ):
            parser.error("Pass a PNG, JPEG or MP4 face and WAV audio")
        shutil.copyfile(args.face, work / f"face{suffix}")
        shutil.copyfile(args.audio, work / "line.wav")
        subprocess.run(
            [
                sys.executable,
                str((args.engine_dir / "inference.py").resolve()),
                "--checkpoint_path",
                str(args.checkpoint.resolve()),
                "--face",
                f"face{suffix}",
                "--audio",
                "line.wav",
                "--box",
                *map(str, args.box),
                "--wav2lip_batch_size",
                "4",
                "--fps",
                "24",
                "--outfile",
                "proof.mp4",
            ],
            cwd=work,
            check=True,
        )
        shutil.copyfile(work / "proof.mp4", args.out)


if __name__ == "__main__":
    main()
