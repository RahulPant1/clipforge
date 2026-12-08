"""Voice conversion: a recording's own words, timing and intonation in another voice (ChatterboxVC, MIT, in the
Chatterbox env — workers/convert_worker.py; the weights are the ones Chatterbox TTS already caches, no download).

The text-based re-voice (revoice.generate) re-speaks each sentence: it keeps WHERE you said things, not HOW. This
converts the audio itself. Trial (2026-12-05, synthetic voices only: an expressive Chatterbox line as the recording,
two Kokoro voices as targets; app/voice/CLAUDE.md): Whisper read every converted line back word for word, lengths
identical, the pitch contour followed the recording (r 0.93-0.96 on 5 of 6 lines) but its range narrowed (~4.7 → 2-3.7
semitones: part of the target's own flatness comes along), speaker similarity to the target 0.83-0.92 vs the
recording's own 0.57-0.77; ~0.9 s per 3-4 s line, 3.2 GB VRAM, 3 s load. Output carries Chatterbox's PerTh watermark.

Long recordings go in chunks (≤ CHUNK_MAX s) cut in the pauses between Whisper's words, so the seams fall in
silence; each chunk comes back at its exact length, so the joined track keeps the picture's sync.
"""
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..files import atomic_output
from ..models import Word
from . import chatterbox

CHUNK_MAX = 20.0  # seconds per conversion call (the decoder's memory grows with length)
CHUNK_MIN = 4.0  # never a sliver: a cut is looked for after this
GOOD_GAP = 0.25  # a pause this long is a clean place to cut
RATE = 24000  # ChatterboxVC output
TIMEOUT = 900
_WORKER = Path(__file__).resolve().parents[2] / "workers" / "convert_worker.py"


def available() -> str | None:
    """None when conversion can run, else what is missing."""
    if not chatterbox.available():
        return "Voice conversion needs the Chatterbox setup: run scripts/setup_chatterbox.sh"
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "hub"
    if not any((hub / "models--ResembleAI--chatterbox" / "snapshots").glob("*/s3gen.safetensors")):
        return "The Chatterbox voice weights are not downloaded yet: make one Chatterbox narration first"
    return None


def chunks(words: list[Word], duration: float, longest: float | None = None) -> list[tuple[float, float]]:
    """Contiguous (start, end) spans covering 0 → duration, each ≤ longest, cut in the middle of a pause between
    words: the latest pause ≥ GOOD_GAP, else the longest pause, else (no words there) at `longest`."""
    gaps = [((a.end + b.start) / 2, b.start - a.end) for a, b in zip(words, words[1:], strict=False)
            if b.start > a.end]
    longest = CHUNK_MAX if longest is None else longest
    spans, start = [], 0.0
    while duration - start > longest:
        inside = [(at, gap) for at, gap in gaps if start + CHUNK_MIN < at <= start + longest]
        good = [at for at, gap in inside if gap >= GOOD_GAP]
        cut = max(good) if good else max(inside, key=lambda item: item[1])[0] if inside else start + longest
        spans.append((round(start, 3), round(cut, 3)))
        start = cut
    spans.append((round(start, 3), round(duration, 3)))
    return spans


def target_reference(voice: str, version: int | None = None) -> Path:
    """The recording to sound like: a Voice Library voice's delivery reference (the best take of that version),
    or the cached reading of a Kokoro preset ("kokoro:af_heart" / "chatterbox:af_heart")."""
    from . import tts

    if voice.startswith(("kokoro:", "chatterbox:")):
        key = voice.split(":", 1)[1]
        path = chatterbox.reference(key) if key not in ("natural", "lively") else None
        if path is None:
            raise ValueError("Choose a saved voice or a Kokoro voice to convert into")
        return path
    v = tts.load(voice)  # KeyError → unknown voice
    build = tts.build_for(v, version)
    files = ([build["best"]] if build and build.get("best") else []) + \
        [r["file"] for r in v.get("recordings", []) if r.get("use", True)]
    for name in files:
        path = tts.voice_dir(v["id"]) / "recordings" / name
        if path.is_file():
            return path
    raise ValueError("That voice has no recordings to convert into")


def _run(job: dict, work: Path) -> dict:
    job_path = work / "convert-job.json"
    job_path.write_text(json.dumps(job), encoding="utf-8")
    environment = {**os.environ, "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "HF_HUB_OFFLINE": "1"}
    environment.pop("LD_LIBRARY_PATH", None)  # ClipForge's CUDA 12 Whisper wheels must not leak in
    try:
        result = subprocess.run([str(chatterbox._python()), str(_WORKER), str(job_path)], capture_output=True,
                                text=True, env=environment, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("The voice conversion worker did not finish") from error
    if result.returncode or "CONVERT_DONE" not in result.stdout:
        detail = result.stderr.strip().splitlines()
        raise RuntimeError("Voice conversion failed" + (f": {detail[-1][:220]}" if detail else ""))
    return json.loads(result.stdout.split("CONVERT_DONE", 1)[1])


def _loudness(path: Path) -> float | None:
    from ..pipeline import shot_qa

    try:
        return shot_qa.loudness(path)[0]
    except Exception:  # a measurement problem only skips the level match
        return None


def convert(source: Path, words: list[Word], duration: float, voice: str, version: int | None, out: Path,
            progress=None) -> dict:
    """source (audio or video) → out (wav, 48 kHz mono): the recording in `voice`, at the recording's loudness.
    GPU: hold GPU_LOCK. Returns {"chunks", "seconds", "gain_db", ...worker summary}."""
    problem = available()
    if problem:
        raise RuntimeError(problem)
    target = target_reference(voice, version)
    spans = chunks(words, duration)
    with TemporaryDirectory(prefix=".convert-", dir=out.parent) as name:
        work = Path(name)
        items = []
        for k, (start, end) in enumerate(spans):
            src = work / f"src_{k}.wav"
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t",
                            f"{end - start:.3f}", "-i", str(source), "-map", "0:a:0", "-ac", "1", "-ar", str(RATE),
                            str(src)], check=True, capture_output=True)
            items.append({"src": str(src.resolve()), "out": str((work / f"out_{k}.wav").resolve())})
        if progress:
            progress(0.1, f"Converting {len(spans)} part(s)…")
        summary = _run({"target": str(target.resolve()), "items": items}, work)
        joined = work / "joined.wav"
        (work / "parts.txt").write_text("".join(f"file '{Path(item['out']).name}'\n" for item in items))
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i",
                        str(work / "parts.txt"), "-c", "copy", str(joined)], check=True, capture_output=True,
                       cwd=work)
        before, after = _loudness(source), _loudness(joined)
        gain = round(max(-20.0, min(12.0, before - after)), 2) if before is not None and after is not None \
            and before > -70 and after > -70 else 0.0
        with atomic_output(out) as staged:
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(joined), "-af",
                            f"volume={gain}dB,alimiter=limit=0.75:level=0,aresample=48000", "-ac", "1",
                            "-t", f"{duration:.3f}", str(staged)], check=True, capture_output=True)
    if progress:
        progress(1.0, "Converted")
    return {"chunks": len(spans), "gain_db": gain, "target": target.name, **summary}

