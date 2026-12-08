"""Chatterbox narration presets for Script → Short (more expressive than Kokoro; measured below).

benchmarks/voice_delivery_compare.py, 6 emotional dialogue lines: pitch variation 5.1 semitones (Kokoro af_heart
3.0), every word read back correctly by Whisper at exaggeration 0.5; at 0.9 one word was garbled ("Pathward
Manager"), so "lively" stops at 0.7. ~1.5-4 s per line on the RTX 4060 after a 9.5 s load, 3.2 GB VRAM peak.
Chatterbox is MIT, retired research since Aug 2026, and stamps an inaudible PerTh watermark into its audio.

Runs workers/chatterbox_worker.py in its own env (CHATTERBOX_DIR/venv: torch 2.6 cu124, transformers 5.2 clash
with clipforge-tts; setuptools < 81 for perth's pkg_resources). One process per batch = one model load; the
GPU is held by the caller (gpu_work). Output: 24 kHz mono 16-bit WAV, the same format as Kokoro, so dialogue
lines can mix the two engines. Same interface as kokoro.py: voices / is_preset / fingerprint / speak.
Expressive Kokoro presets ("chatterbox:af_heart") clone a cached Kokoro reading (reference()), so dialogue keeps
distinct voices.
"""
import json
import os
import subprocess
from pathlib import Path

from ..config import settings

_PREFIX = "chatterbox:"
_PRESETS = {  # id → (name, exaggeration, cfg_weight)
    "natural": ("Chatterbox · natural", 0.5, 0.5),
    "lively": ("Chatterbox · lively", 0.7, 0.4),
}
# Expressive versions of the Kokoro presets: Chatterbox clones a ~12 s Kokoro reading of REFERENCE_TEXT, so each
# cast member keeps their own (synthetic) voice with Chatterbox's delivery. No real person's voice is involved.
REFERENCE_TEXT = ("I walked down to the harbour this morning, and the light on the water was beautiful. "
                  "Honestly, I didn't expect it to feel so calm. Do you ever notice how quiet the town gets "
                  "before everyone wakes up? It's my favourite part of the day.")


def _kokoro_presets() -> dict[str, tuple[str, float, float]]:
    from . import kokoro

    return {voice["id"].removeprefix("kokoro:"): (voice["name"].split(" · ")[0] + " · expressive (Chatterbox)",
                                                   0.5, 0.5) for voice in kokoro.voices()}


def _presets() -> dict[str, tuple[str, float, float]]:
    return {**_PRESETS, **_kokoro_presets()}


def reference(key: str) -> Path | None:
    """The Kokoro reading Chatterbox clones for an expressive Kokoro preset (made once, cached)."""
    if key in _PRESETS:
        return None
    from . import kokoro

    path = settings.data_dir / "voices" / "chatterbox_refs" / f"{key}.wav"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        kokoro.speak(f"kokoro:{key}", [REFERENCE_TEXT], path.parent, [path.name])
    return path
_WORKER = Path(__file__).resolve().parents[2] / "workers" / "chatterbox_worker.py"


def _python() -> Path:
    return settings.chatterbox_dir.expanduser() / "venv/bin/python"


def available() -> bool:
    return _python().is_file()


def voices() -> list[dict]:
    return [{"id": _PREFIX + key, "name": name} for key, (name, _, _) in _presets().items()] if available() else []


def is_preset(voice: str) -> bool:
    return voice.startswith(_PREFIX)


def fingerprint(voice: str) -> tuple:
    key = voice.removeprefix(_PREFIX)
    presets = _presets()
    if key not in presets:
        raise ValueError("Choose an available Chatterbox voice")
    if not available():
        raise ValueError("Chatterbox is unavailable. Install it first (scripts/setup_chatterbox.sh).")
    return (key, *presets[key][1:], REFERENCE_TEXT if key not in _PRESETS else "", _python().stat().st_mtime_ns)


def speak(voice: str, lines: list[str], work: Path, names: list[str]) -> None:
    fingerprint(voice)
    key = voice.removeprefix(_PREFIX)
    _, exaggeration, cfg_weight = _presets()[key]
    cloned = reference(key)
    job = {"out_dir": str(work.resolve()), **({"voice": str(cloned.resolve())} if cloned else {}), "lines": [
        {"text": text, "name": name, "exaggeration": exaggeration, "cfg_weight": cfg_weight}
        for text, name in zip(lines, names, strict=True)]}
    job_path = work / "chatterbox-job.json"
    job_path.write_text(json.dumps(job), encoding="utf-8")
    environment = {**os.environ, "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1"}
    environment.pop("LD_LIBRARY_PATH", None)  # ClipForge's CUDA 12 Whisper wheels must not leak in
    try:
        result = subprocess.run([str(_python()), str(_WORKER), str(job_path)], capture_output=True, text=True,
                                env=environment, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("The local Chatterbox worker did not finish") from error
    if result.returncode or "CHATTERBOX_DONE" not in result.stdout:
        detail = result.stderr.strip().splitlines()
        raise RuntimeError("Chatterbox could not generate narration" + (f": {detail[-1][:220]}" if detail else ""))
