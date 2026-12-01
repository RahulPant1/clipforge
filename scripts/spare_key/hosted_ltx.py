"""Run the optional hosted Spare Key audio-to-video comparison."""

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
import wave
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests

ENDPOINT = "https://api.ltx.io/v2/audio-to-video"
PROMPT = (
    "Locked cinematic close-up of the same woman in the kitchen at night. "
    "Her shoulders remain still. She holds her gaze just off camera and speaks "
    "the supplied line softly, then closes her lips. Keep her face, tear, warm light and wardrobe consistent."
)


def inputs(folder):
    portrait = (folder / "close-up.png").read_bytes()
    audio = (folder / "line.wav").read_bytes()
    with wave.open(str(folder / "line.wav")) as stream:
        duration = stream.getnframes() / stream.getframerate()
    if not 2 <= duration <= 10 or len(portrait) > 5_000_000 or len(audio) > 11_000_000:
        raise ValueError("The hosted trial needs a 2–10 second WAV and a small PNG")

    def uri(mime, data):
        return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")

    return duration, {
        "audio_uri": uri("audio/wav", audio),
        "image_uri": uri("image/png", portrait),
        "model": "ltx-2-5-pro",
        "resolution": "1280x720",
        "fps": 24,
        "prompt": PROMPT,
    }


def checked(response):
    if not response.ok:
        raise RuntimeError(f"LTX returned HTTP {response.status_code}")
    return response


def generate(session, payload, key, identity, out):
    headers = {"Authorization": f"Bearer {key}"}
    record = checked(
        session.post(
            ENDPOINT,
            json=payload,
            headers={
                **headers,
                "Idempotency-Key": identity,
            },
            timeout=45,
        )
    ).json()
    job = quote(record["id"], safe="")
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        result = checked(
            session.get(f"{ENDPOINT}/{job}", headers=headers, timeout=25)
        ).json()
        if result["status"] == "completed":
            url = result["result"]["video_url"]
            if urlsplit(url).scheme != "https":
                raise RuntimeError("Expected an HTTPS result URL")
            staged = out.with_suffix(".part")
            with (
                checked(session.get(url, stream=True, timeout=60)) as response,
                staged.open("wb") as stream,
            ):
                shutil.copyfileobj(response.raw, stream)
            staged.replace(out)
            return
        if result["status"] in {"failed", "cancelled", "canceled"}:
            raise RuntimeError(f"LTX job {job} ended with status {result['status']}")
        time.sleep(3)
    raise TimeoutError(
        f"LTX job {job} is still pending. Rerun to resume the same request."
    )


def inspect_video(path):
    result = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,duration",
            "-of",
            "json",
            str(path),
        ]
    )
    streams = json.loads(result)["streams"]
    if not streams or "duration" not in streams[0]:
        raise ValueError(f"No timed video stream in {path.name}")
    return streams[0]


def compare(folder, local, candidate, duration, label):
    for path in (local, candidate):
        picture = inspect_video(path)
        if float(picture["duration"]) < duration - 2 / 24:
            raise ValueError(f"{path.name} ends before the dialogue")
    audio = folder / "line.wav"
    output = folder / f"{label.lower().replace(' ', '-')}-comparison.mp4"
    # Match aspect, clock and timestamps while keeping one reference soundtrack.
    normalize = (
        "fps=24,scale=640:360:force_original_aspect_ratio=decrease,"
        "pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
        "setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=0.09"
    )
    filters = (
        f"[0:v]{normalize},drawtext=text='Local moving dub':x=14:y=h-th-14:"
        "fontsize=19:fontcolor=white:box=1:boxcolor=black@0.7[a];"
        f"[1:v]{normalize},drawtext=text='{label}':x=14:y=h-th-14:"
        "fontsize=19:fontcolor=white:box=1:boxcolor=black@0.7[b];"
        "[a][b]hstack=shortest=1[v]"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-i",
            str(local),
            "-i",
            str(candidate),
            "-i",
            str(audio),
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            filters,
            "-map",
            "[v]",
            "-map",
            "2:a:0",
            "-t",
            f"{duration:.6f}",
            "-c:v",
            "libx264",
            "-crf",
            "17",
            "-threads",
            "2",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(output),
        ],
        check=True,
    )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Folder containing the Spare Key lip-sync proof"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--submit",
        action="store_true",
        help="Send the portrait and audio to hosted LTX",
    )
    mode.add_argument("--compare", type=Path, help="Review an existing take locally")
    args = parser.parse_args()

    duration, payload = inputs(args.folder)
    identity = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    print(f"{payload['model']} · {payload['resolution']} · {duration:.2f} seconds")
    local = args.folder / "moving" / "moving-close-up.mp4"
    baseline = inspect_video(local)
    print(
        f"Local baseline {baseline['width']}×{baseline['height']} · {float(baseline['duration']):.2f} seconds"
    )
    if args.compare:
        print(compare(args.folder, local, args.compare, duration, "Reference take"))
        return
    if not args.submit:
        return
    key = os.environ.get("LTX_API_KEY")
    if not key:
        parser.error("Set LTX_API_KEY in the environment before submitting")
    hosted = args.folder / f"hosted-ltx-{identity[:12]}.mp4"
    if not hosted.is_file():
        with requests.Session() as session:
            generate(session, payload, key, identity, hosted)
    print(compare(args.folder, local, hosted, duration, "Hosted LTX"))


if __name__ == "__main__":
    main()
