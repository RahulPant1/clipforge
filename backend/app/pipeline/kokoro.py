"""Local preset narration voices for Script → Short."""
import json
import re
import subprocess
from pathlib import Path

from ..config import settings

_PREFIX = "kokoro:"
_PRESETS = {
    "af_heart": ("Heart · US English", "en-us"),
    "af_bella": ("Bella · US English", "en-us"),
    "am_michael": ("Michael · US English", "en-us"),
    "bf_emma": ("Emma · UK English", "en-gb"),
    "bm_george": ("George · UK English", "en-gb"),
    # Hindi voices (already in voices-v1.0.bin). Measured with a Whisper read-back: Devanagari text with Hindi
    # phonemes reads right ("are beta phon rakho aur khana"); Latin-letter Hinglish with Hindi phonemes is garbled
    # (espeak spells it), so a line without Devanagari is read with English phonemes in the same Indian voice.
    "hf_alpha": ("Alpha · Hindi (woman)", "hi"),
    "hf_beta": ("Beta · Hindi (woman)", "hi"),
    "hm_omega": ("Omega · Hindi (man)", "hi"),
    "hm_psi": ("Psi · Hindi (man)", "hi"),
}
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


def language_for(key: str, line: str) -> str:
    """The phoneme language for one line: a Hindi voice reads Latin-letter lines as English (see _PRESETS)."""
    language = _PRESETS[key][1]
    return "en-us" if language == "hi" and not DEVANAGARI.search(line) else language
_WORKER = Path(__file__).resolve().parents[2] / "tts" / "kokoro_worker.py"


def available() -> bool:
    directory = settings.kokoro_dir.expanduser()
    return all((directory / file).is_file() for file in (
        "venv/bin/python", "kokoro-v1.0.onnx", "voices-v1.0.bin",
    ))


def voices() -> list[dict]:
    return [{"id": _PREFIX + key, "name": name} for key, (name, _) in _PRESETS.items()] if available() else []


def speaks_hindi(voice: str) -> bool:
    """A Kokoro Hindi voice: its lines should be written in Devanagari to be pronounced as Hindi."""
    return is_preset(voice) and _PRESETS.get(voice.removeprefix(_PREFIX), ("", ""))[1] == "hi"


def is_preset(voice: str) -> bool:
    return voice.startswith(_PREFIX)


def fingerprint(voice: str) -> tuple[int, int]:
    if voice.removeprefix(_PREFIX) not in _PRESETS:
        raise ValueError("Choose an available Kokoro voice")
    if not available():
        raise ValueError("Kokoro is unavailable. Install the local model first.")
    directory = settings.kokoro_dir.expanduser()
    return tuple((directory / file).stat().st_mtime_ns for file in ("kokoro-v1.0.onnx", "voices-v1.0.bin"))


def speak(voice: str, lines: list[str], work: Path, names: list[str]) -> None:
    fingerprint(voice)
    key = voice.removeprefix(_PREFIX)
    directory = settings.kokoro_dir.expanduser().resolve()
    payload = {"voice": key, "language": _PRESETS[key][1],
               "items": [{"text": line, "path": str((work / name).resolve()), "language": language_for(key, line)}
                         for line, name in zip(lines, names, strict=True)]}
    try:
        result = subprocess.run([str(directory / "venv/bin/python"), str(_WORKER), str(directory)],
                                input=json.dumps(payload), capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("The local Kokoro worker did not finish") from error
    if result.returncode:
        detail = result.stderr.strip().splitlines()
        raise RuntimeError("Kokoro could not generate narration" + (f": {detail[-1][:220]}" if detail else ""))
