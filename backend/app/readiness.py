"""Ready to run? One look at what this machine can do right now, before a long story or a batch of videos.

checks() → [{id, area, label, state, detail, fix}]: state "ok" | "warn" (runs, but slower / a fallback is used /
could run out) | "fail" (that feature cannot run) | "off" (optional, not set up). Every check is cheap (files,
/proc/meminfo, one nvidia-smi, one Ollama /api/tags) and never raises: a check that breaks reports "warn" with
the error. GET /api/system/check → Ready.jsx (rail "Ready to run?") and the notices on the Stories / explainer /
New job forms (areas)."""
import logging
import shutil
import subprocess
from pathlib import Path

from .config import settings

log = logging.getLogger(__name__)

DISK_FAIL_GB = 5
DISK_WARN_GB = 25  # a story with S2V shots + ComfyUI temp files can take several GB
VRAM_FREE_WARN_GB = 5.5  # S2V / LTX reserve ~5-7.5 GB: another app on the GPU makes them swap or fail
RAM_AVAILABLE_WARN_GB = 4
AREAS = ("machine", "video", "story", "voice", "explainer")


def _check(id: str, area: str, label: str, state: str, detail: str = "", fix: str = "") -> dict:
    return {"id": id, "area": area, "label": label, "state": state, "detail": detail, "fix": fix}


def meminfo() -> dict:
    """GiB: MemTotal, MemAvailable, SwapTotal, SwapFree ({} when unreadable)."""
    found = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                found[key] = int(value.split()[0]) / 2**20
    except (OSError, ValueError):
        pass
    return found


def gpu() -> dict | None:
    """{name, total_gb, used_gb, utilization} of the first GPU, None without nvidia-smi / a GPU."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
        name, total, used, *load = [part.strip() for part in out.strip().splitlines()[0].split(",")]
        return {"name": name, "total_gb": int(total) / 1024, "used_gb": int(used) / 1024,
                "utilization": int(load[0]) if load and load[0].isdigit() else None}
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return None


def ollama_models() -> list[str] | None:
    """Model names Ollama has, None when it does not answer."""
    import requests

    try:
        response = requests.get(f"{settings.ollama_url}/api/tags", timeout=4)
        response.raise_for_status()
        return [model["name"] for model in response.json().get("models", [])]
    except (requests.RequestException, ValueError):
        return None


def _has(models: list[str], name: str) -> bool:
    return name in models or (":" not in name and f"{name}:latest" in models)


def _machine(busy: bool) -> list[dict]:
    out = []
    card = gpu()
    if card is None:
        out.append(_check("gpu", "machine", "Graphics card", "fail", "nvidia-smi does not answer: no CUDA GPU in WSL",
                          "Update the NVIDIA Windows driver; WSL gets the GPU from it."))
    else:
        free = card["total_gb"] - card["used_gb"]
        detail = f"{card['name']}: {free:.1f} of {card['total_gb']:.1f} GB free"
        if busy:
            out.append(_check("gpu", "machine", "Graphics card", "ok", detail + " (a ClipForge job is using it)"))
        elif free < VRAM_FREE_WARN_GB:
            out.append(_check("gpu", "machine", "Graphics card", "warn", detail,
                              "Something else holds GPU memory: close games, browsers with video, other AI apps "
                              "(or an Ollama model still loaded) before a story."))
        else:
            out.append(_check("gpu", "machine", "Graphics card", "ok", detail))
    memory = meminfo()
    if memory:
        total, available = memory.get("MemTotal", 0), memory.get("MemAvailable", 0)
        swap = memory.get("SwapTotal", 0) - memory.get("SwapFree", 0)
        detail = f"{available:.1f} of {total:.1f} GB free" + (f", {swap:.1f} GB in swap" if swap >= 0.5 else "")
        if available < RAM_AVAILABLE_WARN_GB and not busy:
            out.append(_check("ram", "machine", "Memory (WSL)", "warn", detail,
                              "Close other programs; stop ComfyUI or Ollama runs you started yourself."))
        else:
            out.append(_check("ram", "machine", "Memory (WSL)", "ok", detail))
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(settings.data_dir).free / 2**30
        state = "fail" if free < DISK_FAIL_GB else "warn" if free < DISK_WARN_GB else "ok"
        out.append(_check("disk", "machine", "Disk space", state, f"{free:.0f} GB free for ClipForge's data",
                          "" if state == "ok" else
                          "Free space: History → reclaim the source cache, `python -m app.clips.source_archive "
                          "--apply`, or `python benchmarks/prune.py --apply`."))
    except OSError as error:
        out.append(_check("disk", "machine", "Disk space", "warn", f"could not check: {error}"))
    ffmpeg = shutil.which("ffmpeg")
    out.append(_check("ffmpeg", "machine", "FFmpeg", "ok" if ffmpeg else "fail",
                      ffmpeg or "not found: nothing can be rendered", "" if ffmpeg else "sudo apt install ffmpeg"))
    return out


def _models() -> list[dict]:
    models = ollama_models()
    if models is None:
        return [_check("ollama", "video", "Ollama (clip picking, posts, story writing)", "fail",
                       f"no answer at {settings.ollama_url}",
                       "Start Ollama (`ollama serve`, or the Windows app with OLLAMA_HOST=0.0.0.0) and check "
                       "OLLAMA_URL.")]
    out = [_check("ollama", "video", "Ollama", "ok", f"{len(models)} models")]
    gemma = settings.gemma_model
    out.append(_check("gemma", "video", f"Language model {gemma}", "ok" if _has(models, gemma) else "fail",
                      "installed" if _has(models, gemma) else "not in Ollama: clips cannot be picked",
                      "" if _has(models, gemma) else f"ollama pull {gemma}"))
    writer = settings.story_model
    if writer and writer != gemma:
        found = _has(models, writer)
        out.append(_check("story_model", "story", f"Story writer {writer}", "ok" if found else "warn",
                          "installed" if found else f"not in Ollama: stories are written by {gemma} (stiffer lines)",
                          "" if found else f"ollama pull {writer}"))
    return out


def _story() -> list[dict]:
    from .create import animate, expressions, parallax, talking
    from .pipeline import comfy

    out = []
    images = comfy.status()["setup"]
    out.append(_check("comfyui", "story", "Images (ComfyUI + SDXL)", "fail" if images else "ok",
                      images or "ready", "docs/setup.md → Images and animation (ComfyUI)" if images else ""))
    if images:
        return out
    ltx = animate.setup("ltx")
    out.append(_check("ltx", "story", "AI motion (LTX)", "warn" if ltx else "ok",
                      (ltx + ": shots get camera moves instead") if ltx else "ready",
                      "docs/setup.md → Images and animation (ComfyUI)" if ltx else ""))
    s2v = talking.setup()
    if s2v is None:
        ram = talking.ram_gb()
        out.append(_check("s2v", "story", "Talking shots (Wan S2V)", "ok",
                          f"ready ({ram:.1f} GB WSL memory; about 10-30 min per talking shot — a Quick draft first "
                          "takes minutes)"))
    else:
        out.append(_check("s2v", "story", "Talking shots (Wan S2V)", "warn",
                          s2v + ": speaking shots use LTX + quick lips from the voice",
                          "Raise memory= in %UserProfile%\\.wslconfig, then `wsl --shutdown`" if "memory" in s2v
                          else ""))
    depth = parallax.available()
    out.append(_check("parallax", "story", "Depth camera moves", "warn" if depth else "ok",
                      (depth + ": a slow push is used instead") if depth else "ready"))
    faces = expressions.available()
    out.append(_check("expressions", "story", "Character expressions and talking lips (LivePortrait)",
                      "off" if faces else "ok", (faces + ": characters keep their design face and talking shots get a "
                                                 "painted mouth") if faces else "ready"))
    return out


def _voice() -> list[dict]:
    from .voice import chatterbox, kokoro, tts

    out = []
    preset = kokoro.available()
    out.append(_check("kokoro", "voice", "Narration voices (Kokoro)", "ok" if preset else "fail",
                      "ready" if preset else "not set up: stories and explainers have no voices",
                      "" if preset else "docs/setup.md → Kokoro narration voices"))
    lively = chatterbox.available()
    out.append(_check("chatterbox", "voice", "Expressive voices (Chatterbox)", "ok" if lively else "off",
                      "ready" if lively else "not set up (optional)", "" if lively else "scripts/setup_chatterbox.sh"))
    cloned = tts.python().exists()
    out.append(_check("voice_library", "voice", "Your own voice (Qwen3-TTS)", "ok" if cloned else "off",
                      "ready" if cloned else "not set up (optional)", "" if cloned else "scripts/setup_tts.sh"))
    return out


def checks(busy: bool = False) -> list[dict]:
    """Every check, machine first. busy = a ClipForge job holds the GPU (its memory use is expected then)."""
    out = []
    for part in (lambda: _machine(busy), _models, _voice, _story):
        try:
            out += part()
        except Exception as error:  # one broken check must not hide the others
            log.exception("Readiness check failed")
            out.append(_check("check", "machine", "A check", "warn", f"could not run: {error}"[:200]))
    return out


def summary(items: list[dict]) -> dict:
    states = [item["state"] for item in items]
    return {"ready": "fail" not in states, "fail": states.count("fail"), "warn": states.count("warn")}
