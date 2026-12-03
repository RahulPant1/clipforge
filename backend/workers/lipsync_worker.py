"""Lip-sync a speaking shot to its line with MuseTalk 1.5 (MIT; sd-vae-ft-mse MIT; whisper-tiny Apache-2.0).

Runs in the Chatterbox env (torch 2.6 cu124 + diffusers/transformers/librosa; opencv-python-headless added) with
the MuseTalk checkout on sys.path, never imported by ClipForge:
    <venv>/bin/python workers/lipsync_worker.py job.json
job.json: {"musetalk": checkout dir, "video": shot mp4, "audio": line wav, "out": mp4, "yunet": onnx path}
Instead of MuseTalk's own mmpose/face-parsing stack (heavy installs), faces are tracked with YuNet per frame and
smoothed; each 256 px face crop goes through MuseTalk's VAE + UNet with the line's Whisper features and only the
LOWER face (mouth, chin) is blended back through a feathered mask, so eyes and hair stay the animated shot's own.
The clip is held on its last frame when the line is longer than the shot. Prints LIPSYNC_DONE {frames, peak}.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import torch

job = json.loads(Path(sys.argv[1]).read_text())
sys.path.insert(0, job["musetalk"])
from musetalk.models.unet import PositionalEncoding, UNet  # noqa: E402
from musetalk.models.vae import VAE  # noqa: E402
from musetalk.utils.audio_processor import AudioProcessor  # noqa: E402
from transformers import WhisperModel  # noqa: E402

FPS = 24
SMOOTH = 0.6  # exponential smoothing of the face box between frames (stops crop jitter)
CHIN_MARGIN = 0.08  # MuseTalk 1.5's extra_margin below the landmark box, as a share of the face height
models = Path(job["musetalk"]) / "models"


def read_frames(path: str) -> list[np.ndarray]:
    cap = cv2.VideoCapture(path)
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames


def face_boxes(frames: list[np.ndarray]) -> list[tuple[int, int, int, int] | None]:
    detector = cv2.FaceDetectorYN.create(job["yunet"], "", (320, 320), 0.6, 0.3, 50)
    boxes, last = [], None
    for frame in frames:
        height, width = frame.shape[:2]
        detector.setInputSize((width, height))
        _, faces = detector.detect(frame)
        if faces is not None:
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])[:4]
            # MuseTalk's own preprocessing crops the landmark box (brow → chin) plus a small chin margin and STRETCHES
            # it to 256x256; a padded square (the first trial) put the mouth where the model never saw one → blur
            box = np.array([x, y, w, h * (1 + CHIN_MARGIN)])
            last = box if last is None else SMOOTH * last + (1 - SMOOTH) * box
        boxes.append(None if last is None else tuple(int(round(v)) for v in last))
    return boxes


def lower_mask(size: int) -> np.ndarray:
    """Mouth and jaw only (below the nose tip), feathered: MuseTalk regenerates the lower half of its crop."""
    mask = np.zeros((size, size), np.float32)
    cv2.ellipse(mask, (size // 2, int(size * 0.76)), (int(size * 0.30), int(size * 0.20)), 0, 0, 360, 1.0, -1)
    return cv2.GaussianBlur(mask, (0, 0), size * 0.035)[..., None]


def sharpen(image: np.ndarray) -> np.ndarray:
    """Unsharp mask: the 256 px prediction is upscaled into the shot and reads soft next to the original face."""
    blurred = cv2.GaussianBlur(image, (0, 0), 1.2)
    return cv2.addWeighted(image, 1.6, blurred, -0.6, 0)


def main() -> None:
    device, dtype = torch.device("cuda:0"), torch.float16
    torch.cuda.reset_peak_memory_stats()
    frames = read_frames(job["video"])
    boxes = face_boxes(frames)
    with torch.inference_mode():
        audio = AudioProcessor(str(models / "whisper"))
        whisper = WhisperModel.from_pretrained(str(models / "whisper"), local_files_only=True)
        whisper = whisper.to(device=device, dtype=dtype).eval()
        features, length = audio.get_audio_feature(job["audio"])
        chunks = audio.get_whisper_chunk(features, device, dtype, whisper, length, fps=FPS)
        del whisper
        vae = VAE(str(models / "sd-vae"), use_float16=True)
        vae.vae.eval()
        unet = UNet(str(models / "musetalkV15/musetalk.json"), str(models / "musetalkV15/unet.pth"),
                    use_float16=True, device=device).model.eval()
        position = PositionalEncoding(384).half().to(device)
        step = torch.tensor([0], device=device)
        mask = lower_mask(256)
        height, width = frames[0].shape[:2]
        with tempfile.TemporaryDirectory() as folder:
            silent = Path(folder) / "video.mp4"
            writer = cv2.VideoWriter(str(silent), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (width, height))
            for index, feature in enumerate(chunks):
                frame = frames[min(index, len(frames) - 1)].copy()  # hold the last frame past the shot
                box = boxes[min(index, len(boxes) - 1)]
                if box is not None:
                    x, y, w, h = box
                    x0, y0, x1, y1 = max(0, x), max(0, y), min(width, x + w), min(height, y + h)
                    crop = cv2.resize(frame[y0:y1, x0:x1], (256, 256), interpolation=cv2.INTER_LANCZOS4)
                    predicted = unet(vae.get_latents_for_unet(crop), step,
                                     encoder_hidden_states=position(feature[None])).sample
                    mouth = cv2.resize(np.uint8(vae.decode_latents(predicted)[0]), (x1 - x0, y1 - y0),
                                       interpolation=cv2.INTER_LANCZOS4)
                    region_mask = cv2.resize(mask, (x1 - x0, y1 - y0))[..., None]
                    original = frame[y0:y1, x0:x1]
                    blended = np.float32(sharpen(mouth)) * region_mask + np.float32(original) * (1 - region_mask)
                    frame[y0:y1, x0:x1] = np.uint8(np.clip(blended, 0, 255))
                writer.write(frame)
            writer.release()
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(silent), "-i", job["audio"],
                            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-shortest", job["out"]], check=True)
    print("LIPSYNC_DONE", json.dumps({"frames": len(chunks), "shot_frames": len(frames),
                                      "faces": sum(box is not None for box in boxes),
                                      "peak_vram_mib": round(torch.cuda.max_memory_allocated() / 2**20)}))


if __name__ == "__main__":
    main()
