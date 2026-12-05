"""Who said each line, from the VOICE: speaker embeddings (workers/speaker_worker.py — Chatterbox's VoiceEncoder,
MIT, CPU, weights already cached) → clustered → "Speaker 1", "Speaker 2"… For off-camera dialogue and edits that cut
between people, where the face-based turns (reframe.visible_speaker_turns) find nothing; when they do, the face labels
name the voice clusters ("Left speaker").

Calibrated (2026-12-05) on 5 Kokoro voices + Chatterbox's own voice × 6 lines (0.5-5.3 s): cosine similarity same voice
median 0.88 / different 0.61; for lines ≥ 1 s a cut at SAME 0.81 separates them 96.5 % (balanced), all lengths 84 %
— lines under a second ("Yes.") are unreliable, so they join a voice only when clearly close to it (SHORT_SAME).
Synthetic voices are cleaner than real rooms: these are SUGGESTIONS the user reviews before they are applied.
"""
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import chatterbox

SAME = 0.81  # average similarity at which two groups of lines are one voice
SHORT_SAME = 0.86  # a line under MIN_SECONDS joins a voice only above this
MIN_SECONDS = 1.0
TIMEOUT = 300
_WORKER = Path(__file__).resolve().parents[2] / "workers" / "speaker_worker.py"


def available() -> bool:
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "hub"
    return chatterbox.available() and any(
        (hub / "models--ResembleAI--chatterbox" / "snapshots").glob("*/ve.safetensors"))


def embed(source: Path, spans: list[tuple[float, float]]) -> list[np.ndarray | None]:
    """One speaker embedding per (start, end) SOURCE span of `source` (None: too short / silent). CPU."""
    if not spans:
        return []
    lo, hi = min(a for a, _ in spans), max(b for _, b in spans)
    with TemporaryDirectory(prefix="speakers-") as name:
        work = Path(name)
        wav = work / "audio.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", f"{lo:.3f}", "-t", f"{hi - lo:.3f}", "-i",
                        str(source), "-map", "0:a:0", "-ac", "1", "-ar", "16000", str(wav)], check=True,
                       capture_output=True, timeout=120)
        job = work / "job.json"
        job.write_text(json.dumps({"audio": str(wav), "spans": [[a - lo, b - lo] for a, b in spans]}))
        environment = {**os.environ, "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "HF_HUB_OFFLINE": "1",
                       "CUDA_VISIBLE_DEVICES": ""}
        environment.pop("LD_LIBRARY_PATH", None)
        try:
            result = subprocess.run([str(chatterbox._python()), str(_WORKER), str(job)], capture_output=True,
                                    text=True, env=environment, timeout=TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError("The speaker analysis did not finish") from error
    if result.returncode or "SPEAKER_DONE" not in result.stdout:
        detail = result.stderr.strip().splitlines()
        raise RuntimeError("Speaker analysis failed" + (f": {detail[-1][:200]}" if detail else ""))
    found = json.loads(result.stdout.split("SPEAKER_DONE", 1)[1])["embeddings"]
    return [np.asarray(item, np.float32) if item else None for item in found]


def _unit(vector: np.ndarray) -> np.ndarray:
    return vector / max(float(np.linalg.norm(vector)), 1e-9)


def cluster(embeddings: list[np.ndarray | None], seconds: list[float]) -> list[int | None]:
    """Voice number per line (0 = the first voice heard, 1 = the next…), None = not sure. Lines ≥ MIN_SECONDS are
    grouped by average-linkage similarity (merge while the closest two groups average ≥ SAME); shorter ones join
    the nearest group above SHORT_SAME."""
    reliable = [i for i, (e, s) in enumerate(zip(embeddings, seconds, strict=True)) if e is not None
                and s >= MIN_SECONDS]
    if not reliable:
        return [None] * len(embeddings)
    units = {i: _unit(embeddings[i]) for i, e in enumerate(embeddings) if e is not None}
    similarity = {(i, j): float(units[i] @ units[j]) for i in reliable for j in reliable}
    groups = [[i] for i in reliable]
    while len(groups) > 1:
        best, pair = -1.0, None
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                mean = float(np.mean([similarity[i, j] for i in groups[a] for j in groups[b]]))
                if mean > best:
                    best, pair = mean, (a, b)
        if best < SAME:
            break
        a, b = pair
        groups[a] += groups.pop(b)
    groups.sort(key=min)  # numbered in order of first appearance
    labels: list[int | None] = [None] * len(embeddings)
    for number, members in enumerate(groups):
        for i in members:
            labels[i] = number
    centres = [_unit(np.mean([units[i] for i in members], axis=0)) for members in groups]
    for i, unit in units.items():
        if labels[i] is None:
            scores = [float(unit @ centre) for centre in centres]
            if max(scores) >= SHORT_SAME:
                labels[i] = int(np.argmax(scores))
    return labels


def name_voices(labels: list[int | None], face_names: list[str | None]) -> dict[int, str]:
    """A name per voice: the face label most of its lines got ("Left speaker") when the face analysis agrees on it,
    else "Speaker N" (numbered by first appearance)."""
    names: dict[int, str] = {}
    for voice in sorted({label for label in labels if label is not None}):
        seen = [face for label, face in zip(labels, face_names, strict=True) if label == voice and face]
        top = max(set(seen), key=seen.count) if seen else None
        if top and seen.count(top) > len(seen) / 2 and top not in names.values():
            names[voice] = top
    number = 0
    for voice in sorted({label for label in labels if label is not None}):
        if voice not in names:
            number += 1
            while f"Speaker {number}" in names.values():
                number += 1
            names[voice] = f"Speaker {number}"
    return names


def suggest(source: Path, lines: list[tuple[int, float, float]], face: dict[int, str]) -> tuple[dict[int, str],
                                                                                              dict[int, str]]:
    """(line id → speaker name, line id → "face" | "voice") for (id, start, end) SOURCE lines. A face label wins on
    its line (it saw who talked); the voice fills the others and names its groups after the faces."""
    if not lines:
        return {}, {}
    labels = cluster(embed(source, [(start, end) for _, start, end in lines]),
                     [end - start for _, start, end in lines])
    names = name_voices(labels, [face.get(ident) for ident, _, _ in lines])
    speakers, sources = dict(face), {ident: "face" for ident in face}
    for (ident, _, _), label in zip(lines, labels, strict=True):
        if ident not in speakers and label is not None:
            speakers[ident], sources[ident] = names[label], "voice"
    return speakers, sources
