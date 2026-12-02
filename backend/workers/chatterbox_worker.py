"""Speak lines with Chatterbox (Resemble AI, MIT; retired research since Aug 2026, PerTh watermark in the audio).

Runs in its own env (~/.local/share/clipforge-chatterbox/venv: torch 2.6 cu124, transformers 5.2 — it pins
versions that clash with clipforge-tts), never imported by ClipForge. One process = one model load:
    <venv>/bin/python workers/chatterbox_worker.py job.json
job.json: {"out_dir": ..., "voice": optional reference wav (10 s+) to clone, "lines": [{"text", "name",
"exaggeration" 0.25-2 (0.5 = neutral), "cfg_weight" 0-1 (lower = slower, more deliberate)}]}
Prints one JSON line per file and a CHATTERBOX_DONE summary (load seconds, peak VRAM).
"""
import json
import sys
import time
from pathlib import Path

import torch
import torchaudio
from chatterbox.tts import ChatterboxTTS


def main(job_path: str) -> None:
    job = json.loads(Path(job_path).read_text())
    out = Path(job["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    began = time.monotonic()
    model = ChatterboxTTS.from_pretrained(device="cuda")
    loaded = round(time.monotonic() - began, 1)
    for line in job["lines"]:
        started = time.monotonic()
        wav = model.generate(line["text"], audio_prompt_path=job.get("voice"),
                             exaggeration=line.get("exaggeration", 0.5), cfg_weight=line.get("cfg_weight", 0.5))
        path = out / (line["name"] if line["name"].endswith(".wav") else f"{line['name']}.wav")
        torchaudio.save(str(path), wav, model.sr)
        print(json.dumps({"file": str(path), "seconds": round(time.monotonic() - started, 2),
                          "audio_seconds": round(wav.shape[-1] / model.sr, 2)}), flush=True)
    print("CHATTERBOX_DONE", json.dumps({"load_seconds": loaded, "sample_rate": model.sr,
                                         "peak_vram_mib": round(torch.cuda.max_memory_allocated() / 2**20)}))


if __name__ == "__main__":
    main(sys.argv[1])
