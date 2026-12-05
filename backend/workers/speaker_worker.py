"""Speaker embeddings for "who said this line": Chatterbox's VoiceEncoder (MIT, the 256-d speaker-verification LSTM its
TTS uses to condition on a voice; weights already cached with Chatterbox). CPU only: a few seconds for a clip.

Runs in the Chatterbox env (~/.local/share/clipforge-chatterbox/venv), never imported by ClipForge:
    <venv>/bin/python workers/speaker_worker.py job.json
job.json: {"audio": a wav (16 kHz mono), "spans": [[start, end], ...] in seconds}
Prints SPEAKER_DONE + {"embeddings": [[256 floats] | null per span], "load_seconds"}. A span under 0.4 s → null.
"""
import json
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import torch
from chatterbox.models.voice_encoder import VoiceEncoder
from huggingface_hub import hf_hub_download
from safetensors.torch import load_file

RATE = 16000
SHORTEST = 0.4


def main(job_path: str) -> None:
    job = json.loads(Path(job_path).read_text())
    began = time.monotonic()
    torch.set_num_threads(4)
    encoder = VoiceEncoder()
    encoder.load_state_dict(load_file(hf_hub_download(repo_id="ResembleAI/chatterbox", filename="ve.safetensors")))
    encoder.eval()
    audio, _ = librosa.load(job["audio"], sr=RATE, mono=True)
    loaded = round(time.monotonic() - began, 1)
    out = []
    with torch.inference_mode():
        for start, end in job["spans"]:
            piece = audio[int(start * RATE):int(end * RATE)]
            if len(piece) < SHORTEST * RATE or not np.abs(piece).max() > 1e-4:
                out.append(None)
                continue
            embedding = encoder.embeds_from_wavs([piece], sample_rate=RATE, as_spk=False)[0]
            out.append([round(float(v), 5) for v in embedding])
    print("SPEAKER_DONE", json.dumps({"embeddings": out, "load_seconds": loaded}))


if __name__ == "__main__":
    main(sys.argv[1])
