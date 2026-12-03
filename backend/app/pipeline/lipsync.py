"""Lip-sync a speaking shot's clip to its scene of the narration (opt-in; MuseTalk 1.5, MIT).

workers/lipsync_worker.py runs MuseTalk in the Chatterbox env (cv2 + torchvision 0.21 added) on YuNet face boxes:
the landmark box stretched to 256 px with a small chin margin (as MuseTalk's own preprocessing; a padded square
blurred and darkened the mouth in the first trial), only the mouth/jaw blended back, lightly sharpened. Measured on
a 2.9 s Wan close-up: 43 frames in 26 s, 5.1 GB VRAM; the mouth reads natural. Sync quality is NOT measured by a
proper metric yet (a crude mouth-darkness vs loudness correlation could not tell synced from unsynced) — judge by
eye before relying on it.

sync_scene(): slices the narration for the scene [start, end) so the generated mouth lines up with the mix the
short uses, runs the worker, and saves the result as B-roll "Generated/AI motion … (lip-sync).mp4" (video only:
Script → Short mixes the narration itself). Frames = the audio's length; a shorter clip holds its last frame.
"""
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..config import settings
from ..files import atomic_output
from . import broll

WORKER = Path(__file__).resolve().parents[2] / "workers" / "lipsync_worker.py"


def _checkout() -> Path:
    return settings.musetalk_dir.expanduser() / "MuseTalk"


def setup() -> str | None:
    python = settings.chatterbox_dir.expanduser() / "venv/bin/python"
    models = _checkout() / "models"
    needed = [python, models / "musetalkV15/unet.pth", models / "sd-vae/diffusion_pytorch_model.safetensors",
              models / "whisper/model.safetensors", settings.data_dir / "models/face_detection_yunet_2023mar.onnx"]
    missing = [path.name for path in needed if not path.is_file()]
    return f"Lip-sync needs {', '.join(missing)}" if missing else None


def sync_scene(clip: Path, narration: Path, start: float, end: float, name: str) -> dict:
    """→ {"asset", "name", "frames"}; raises RuntimeError with the worker's last error line."""
    missing = setup()
    if missing:
        raise RuntimeError(missing)
    relative = Path("Generated") / f"AI motion {name} (lip-sync).mp4"
    output = broll.library_root() / relative
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        work = Path(folder)
        line = work / "line.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(narration), "-af",
                        f"atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS", "-ac", "1", "-ar", "16000",
                        str(line)], check=True, capture_output=True, timeout=120)
        synced = work / "synced.mp4"
        job = {"musetalk": str(_checkout()), "video": str(clip), "audio": str(line), "out": str(synced),
               "yunet": str((settings.data_dir / "models/face_detection_yunet_2023mar.onnx").resolve())}
        (work / "job.json").write_text(json.dumps(job))
        environment = {**os.environ, "HF_HUB_OFFLINE": "1"}
        environment.pop("LD_LIBRARY_PATH", None)  # ClipForge's CUDA 12 Whisper wheels must not leak in
        result = subprocess.run([str(settings.chatterbox_dir.expanduser() / "venv/bin/python"), str(WORKER),
                                 str(work / "job.json")], cwd=_checkout(), env=environment, capture_output=True,
                                text=True, timeout=900)
        done = [row for row in result.stdout.splitlines() if row.startswith("LIPSYNC_DONE")]
        if result.returncode or not done:
            detail = (result.stderr or result.stdout).strip().splitlines()
            raise RuntimeError("Lip-sync failed" + (f": {detail[-1][:240]}" if detail else ""))
        with atomic_output(output) as staged:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(synced), "-an", "-c:v", "copy",
                            "-movflags", "+faststart", str(staged)], check=True, capture_output=True, timeout=120)
    return {"asset": broll.asset_id(relative), "name": relative.as_posix(),
            **json.loads(done[0].split(" ", 1)[1])}
