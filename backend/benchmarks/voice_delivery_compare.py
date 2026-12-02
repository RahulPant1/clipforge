"""Kokoro vs Chatterbox on emotional dialogue lines: does Chatterbox's delivery vary more, and is it still clear?

    cd backend && python benchmarks/voice_delivery_compare.py --out data/voice-tests/delivery

Conditions: Kokoro af_heart (the app's preset), Chatterbox default voice at exaggeration 0.5 (neutral) and 0.9.
Per file: generation seconds, audio seconds, pitch variation (std of voiced F0 in semitones, librosa pyin run in
the Chatterbox env), loudness dynamics (std of 50 ms RMS in dB over speech), and a Whisper read-back word error
rate against the script (tts.transcribe_many). Writes ab-<line>.wav pairs for listening and results.json.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from app.pipeline import kokoro, tts  # noqa: E402

LINES = [
    ("leave", "I didn't come back to stay, Dad."),
    ("key", "Then why did you bring the key?"),
    ("waiting", "It's always been here, waiting for you."),
    ("serious", "Are you seriously using the same password for everything?"),
    ("pizza", "You're not even a real guard, you're just a snack!"),
    ("relief", "Okay, okay, I get it. Password manager it is."),
]
CHATTERBOX = Path.home() / ".local/share/clipforge-chatterbox/venv/bin/python"
WORKER = Path(__file__).resolve().parents[1] / "workers/chatterbox_worker.py"
ANALYSE = r"""
import json, sys, numpy as np, librosa
out = {}
for path in sys.argv[1:]:
    y, sr = librosa.load(path, sr=16000)
    f0, voiced, _ = librosa.pyin(y, fmin=65, fmax=500, sr=sr, frame_length=1024)
    f0 = f0[voiced & ~np.isnan(f0)]
    semis = 12 * np.log2(f0 / np.median(f0)) if len(f0) else np.array([])
    rms = librosa.feature.rms(y=y, frame_length=800, hop_length=800)[0]
    db = 20 * np.log10(rms + 1e-9); db = db[db > db.max() - 35]
    out[path] = {"pitch_std_semitones": round(float(np.std(semis)), 2) if len(semis) else None,
                 "pitch_range_semitones": round(float(np.ptp(semis)), 2) if len(semis) else None,
                 "loudness_std_db": round(float(np.std(db)), 2)}
print(json.dumps(out))
"""


def words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower().replace("’", "'"))


def wer(reference: str, heard: str) -> float:
    ref, hyp = words(reference), words(heard)
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return round(row[-1] / max(1, len(ref)), 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--kokoro", default="kokoro:af_heart")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    rows = []

    began = time.monotonic()
    kokoro.speak(args.kokoro, [text for _, text in LINES], out, [f"kokoro-{name}.wav" for name, _ in LINES])
    kokoro_seconds = round(time.monotonic() - began, 1)

    job = {"out_dir": str(out), "lines": [
        {"text": text, "name": f"chatterbox-{level}-{name}", "exaggeration": value, "cfg_weight": weight}
        for level, value, weight in (("0.5", 0.5, 0.5), ("0.9", 0.9, 0.3)) for name, text in LINES]}
    (out / "job.json").write_text(json.dumps(job))
    environment = {**os.environ, "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1"}  # the cached HF token is expired
    environment.pop("LD_LIBRARY_PATH", None)  # ClipForge's CUDA 12 Whisper wheels must not leak in
    began = time.monotonic()
    result = subprocess.run([str(CHATTERBOX), str(WORKER), str(out / "job.json")], capture_output=True, text=True,
                            env=environment, timeout=1800)
    chatterbox_seconds = round(time.monotonic() - began, 1)
    if result.returncode:
        raise SystemExit(f"Chatterbox failed:\n{result.stderr[-3000:]}")
    timing = {json.loads(line)["file"]: json.loads(line) for line in result.stdout.splitlines()
              if line.startswith("{")}
    summary = json.loads(next(line for line in result.stdout.splitlines()
                              if line.startswith("CHATTERBOX_DONE")).split(" ", 1)[1])

    files = [out / f"{prefix}-{name}.wav" for prefix in ("kokoro", "chatterbox-0.5", "chatterbox-0.9")
             for name, _ in LINES]
    measured = json.loads(subprocess.run([str(CHATTERBOX), "-c", ANALYSE, *map(str, files)], capture_output=True,
                                         text=True, check=True).stdout)
    heard = tts.transcribe_many(files, continue_on_error=True)
    for path, transcript in zip(files, heard, strict=True):
        prefix, name = path.stem.rsplit("-", 1)
        text = dict(LINES)[name]
        said = transcript.get("text") or transcript.get("error", "")
        rows.append({"condition": prefix, "line": name, "wer": wer(text, said), "heard": said.strip(),
                     **measured[str(path)], **{k: v for k, v in timing.get(str(path), {}).items() if k != "file"}})
    report = {"kokoro_seconds_total": kokoro_seconds, "chatterbox_seconds_total_including_load": chatterbox_seconds,
              "chatterbox": summary, "means": {}, "rows": rows}
    for condition in ("kokoro", "chatterbox-0.5", "chatterbox-0.9"):
        mine = [row for row in rows if row["condition"] == condition]
        report["means"][condition] = {key: round(sum(row[key] or 0 for row in mine) / len(mine), 3)
                                      for key in ("pitch_std_semitones", "pitch_range_semitones", "loudness_std_db",
                                                  "wer")}
    (out / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))
    for row in rows:
        print(row["condition"], row["line"], row["wer"], row["pitch_std_semitones"], "|", row["heard"])


if __name__ == "__main__":
    main()
