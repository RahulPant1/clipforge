"""Place a reaction insert into a copy of the 13-second Spare Key cut and check it.

The copy keeps the original two-voice mix and its pauses (the animatic's audio is stream-copied), cuts to the
speaking close-up whose lip sync was generated from that exact take, and holds the insert's last frame instead of
looping it when the insert is shorter than the line it covers. The check reports any scene change inside the
insert window (a loop restart or a jump) and how much the insert was enlarged.

    python scripts/spare_key/full_cut_test.py \\
      --insert backend/data/animation/the-spare-key/quality/wider-kitchen/take-B-frames-8-35.mp4 \\
      --out backend/data/animation/the-spare-key/quality/full-cut-wider-reaction.mp4
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "backend/data/animation/the-spare-key"
FPS = 24
SIZE = (1280, 720)


def probe(path):
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height,nb_frames:format=duration", "-of", "json", str(path)]))
    stream = data["streams"][0]
    return int(stream["width"]), int(stream["height"]), int(stream.get("nb_frames") or 0), float(
        data["format"]["duration"])


def fill(label, index, frames, *, start=0):
    """Scale/crop input `index` to the cut size, take `frames` from `start`, holding the last frame if short."""
    width, height = SIZE
    return (f"[{index}:v]fps={FPS},trim=start_frame={start},setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,crop={width}:{height},"
            f"setsar=1,tpad=stop_mode=clone:stop_duration={frames / FPS + 1:.3f},"
            f"trim=end_frame={frames},setpts=PTS-STARTPTS[{label}]")


def cuts(video, threshold):
    log = subprocess.run(["ffmpeg", "-v", "info", "-i", str(video), "-vf", f"scdet=threshold={threshold}",
                          "-an", "-f", "null", "-"], capture_output=True, text=True).stderr
    return [float(t) for t in re.findall(r"lavfi\.scd\.time:\s*([\d.]+)", log)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", type=Path, default=ROOT / "the-spare-key-motion.mp4",
                        help="13-second cut whose audio and remaining shots are kept")
    parser.add_argument("--close-up", type=Path, default=ROOT / "lip-sync/close-up-refined.mp4",
                        help="Speaking close-up generated from lip-sync/line.wav")
    parser.add_argument("--close-up-at", type=float, default=4.85,
                        help="Where lip-sync/line.wav sits in the base mix (measured: 4.850 s)")
    parser.add_argument("--insert", type=Path, required=True, help="Silent reaction insert")
    parser.add_argument("--at", type=float, default=9.2, help="Insert start (brother's line cue)")
    parser.add_argument("--until", type=float, default=11.0, help="Insert end (end of the brother's line cue)")
    parser.add_argument("--threshold", type=float, default=10.0, help="scdet threshold for a visible cut")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    base_frames = probe(args.base)[2]
    close_w, close_h, close_frames, _ = probe(args.close_up)
    insert_w, insert_h, insert_frames, _ = probe(args.insert)
    a = round(args.close_up_at * FPS)
    b = a + close_frames
    c, d = round(args.at * FPS), round(args.until * FPS)
    if not 0 < a < b <= c < d < base_frames:
        parser.error("Shots must be in order inside the base cut")
    graph = ";".join([
        fill("s0", 0, a),
        fill("s1", 1, b - a),
        fill("s2", 0, c - b, start=b),
        fill("s3", 2, d - c),
        fill("s4", 0, base_frames - d, start=d),
        "[s0][s1][s2][s3][s4]concat=n=5:v=1:a=0[v]",
    ])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(args.base), "-i", str(args.close_up),
                    "-i", str(args.insert), "-filter_complex", graph, "-map", "[v]", "-map", "0:a:0",
                    "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy",
                    "-movflags", "+faststart", str(args.out)], check=True)

    found = cuts(args.out, args.threshold)
    inside = [t for t in found if args.at + 1.5 / FPS < t < args.until - 1.5 / FPS]
    held = max(0, d - c - insert_frames)
    report = {
        "output": str(args.out),
        "shots_s": {"wide": [0, a / FPS], "close_up": [a / FPS, b / FPS], "two_shot": [b / FPS, c / FPS],
                    "reaction_insert": [c / FPS, d / FPS], "rest": [d / FPS, base_frames / FPS]},
        "close_up_lip_sync_offset_s": round(a / FPS - args.close_up_at, 3),
        "insert_frames": insert_frames, "insert_slot_frames": d - c, "held_last_frame_frames": held,
        "insert_enlargement": round(max(SIZE[0] / insert_w, SIZE[1] / insert_h), 2),
        "close_up_enlargement": round(max(SIZE[0] / close_w, SIZE[1] / close_h), 2),
        "scene_changes_s": [round(t, 3) for t in found],
        "scene_changes_inside_insert": [round(t, 3) for t in inside],
        "pass_no_restart_inside_insert": not inside,
    }
    report_path = args.out.with_suffix(".json")
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
