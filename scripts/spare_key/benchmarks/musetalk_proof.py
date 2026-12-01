"""MuseTalk 1.5 lower-face proof on a stabilized close-up (the Wav2Lip vs MuseTalk same-line benchmark).

Run from a MuseTalk checkout (its `models/` folder holds whisper, sd-vae and musetalkV15) with a CUDA PyTorch:

    python /path/to/clipforge/scripts/spare_key/benchmarks/musetalk_proof.py SHOT_DIR OUT.mp4 [--crop square]

SHOT_DIR needs `stabilized.mp4` (640x352, from track_composite.py prepare) and `same-line.wav`. The face box is
resized to 256 px, passed through the VAE/UNet with the line's Whisper features, and pasted back unblended;
track_composite.py composite then feathers it onto the original frames. This bypasses MuseTalk's own landmark
detector, face parser and blending, and the face is only ~141x176 px in the source, so the result measures this
harness more than the model.
"""
import argparse
from pathlib import Path

import cv2
import numpy as np
import torch
from musetalk.models.unet import PositionalEncoding, UNet
from musetalk.models.vae import VAE
from musetalk.utils.audio_processor import AudioProcessor
from transformers import WhisperModel

# (top, bottom, left, right) in the 640x352 stabilized shot.
CROPS = {"portrait": (9, 185, 300, 441), "square": (22, 174, 284, 436)}

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("source", type=Path)
parser.add_argument("target", type=Path)
parser.add_argument("--crop", choices=CROPS, default="portrait")
args = parser.parse_args()
top, bottom, left, right = CROPS[args.crop]

torch.manual_seed(2026)
device = torch.device("cuda:0")
dtype = torch.float16
assert torch.cuda.is_available(), "CUDA is required for this proof"
torch.cuda.reset_peak_memory_stats()
with torch.inference_mode():
    audio = AudioProcessor("models/whisper")
    whisper = WhisperModel.from_pretrained("models/whisper", local_files_only=True)
    whisper = whisper.to(device=device, dtype=dtype).eval()
    feats, length = audio.get_audio_feature(str(args.source / "same-line.wav"))
    chunks = audio.get_whisper_chunk(feats, device, dtype, whisper, length, fps=24)
    del whisper
    vae = VAE("models/sd-vae", use_float16=True)
    vae.vae.eval()
    unet = UNet("models/musetalkV15/musetalk.json", "models/musetalkV15/unet.pth", use_float16=True,
                device=device).model.eval()
    pos = PositionalEncoding(384).half().to(device)
    time_step = torch.tensor([0], device=device)
    cap = cv2.VideoCapture(str(args.source / "stabilized.mp4"))
    writer = cv2.VideoWriter(str(args.target), cv2.VideoWriter_fourcc(*"mp4v"), 24, (640, 352))
    if not cap.isOpened() or not writer.isOpened():
        raise RuntimeError("Could not open video input or output")
    count = 0
    for feat in chunks:
        ok, frame = cap.read()
        if not ok:
            break
        count += 1
        crop = cv2.resize(frame[top:bottom, left:right], (256, 256), interpolation=cv2.INTER_LANCZOS4)
        prediction = unet(vae.get_latents_for_unet(crop), time_step, encoder_hidden_states=pos(feat[None])).sample
        result = vae.decode_latents(prediction)[0]
        frame[top:bottom, left:right] = cv2.resize(np.uint8(result), (right - left, bottom - top))
        writer.write(frame)
    writer.release()
    cap.release()
    print("Generated", count, "frames. Peak torch allocated MiB:", round(torch.cuda.max_memory_allocated() / 2**20))
