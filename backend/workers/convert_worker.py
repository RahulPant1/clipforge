"""Voice conversion with ChatterboxVC (Resemble AI, MIT; PerTh watermark in the audio): YOUR recording's words,
timing and intonation in another voice's timbre. Uses the Chatterbox weights already cached for TTS (s3gen + conds).

Runs in the Chatterbox env (~/.local/share/clipforge-chatterbox/venv), never imported by ClipForge. One process =
one model load:
    <venv>/bin/python workers/convert_worker.py job.json
job.json: {"target": reference wav of the voice to sound like (its first 10 s are used),
           "items": [{"src": wav, "out": wav}]}
Each output has the source's exact length (24 kHz mono). Prints one JSON line per file and a CONVERT_DONE summary.
"""
import json
import sys
import time
from pathlib import Path

import torch
import torchaudio
from chatterbox.vc import ChatterboxVC


def main(job_path: str) -> None:
    job = json.loads(Path(job_path).read_text())
    began = time.monotonic()
    model = ChatterboxVC.from_pretrained(device="cuda")
    model.set_target_voice(job["target"])
    loaded = round(time.monotonic() - began, 1)
    for item in job["items"]:
        started = time.monotonic()
        source, rate = torchaudio.load(item["src"])
        length = round(source.shape[-1] * model.sr / rate)
        wav = model.generate(item["src"])[..., :length]
        if wav.shape[-1] < length:  # the decoder can come out a frame short: pad with silence
            wav = torch.nn.functional.pad(wav, (0, length - wav.shape[-1]))
        out = Path(item["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        torchaudio.save(str(out), wav, model.sr)
        print(json.dumps({"file": str(out), "seconds": round(time.monotonic() - started, 2),
                          "audio_seconds": round(length / model.sr, 2)}), flush=True)
    print("CONVERT_DONE", json.dumps({"load_seconds": loaded, "sample_rate": model.sr,
                                      "peak_vram_mib": round(torch.cuda.max_memory_allocated() / 2**20)}))


if __name__ == "__main__":
    main(sys.argv[1])
