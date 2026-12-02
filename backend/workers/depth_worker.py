"""Depth map for one image with Depth Anything V2 Small (Apache-2.0; Base/Large are CC-BY-NC — do not swap in).

Runs in ComfyUI's venv (it has torch + transformers), never imported by ClipForge:
    <comfy venv>/bin/python workers/depth_worker.py <model dir> <image> <out.png>
Writes a 16-bit PNG of relative inverse depth scaled to 0..65535 (bright = near), same size as the image.
CPU only: the model is 25 M parameters (~1 s per still) and the GPU stays free for image generation.
"""
import sys

import numpy as np
import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModelForDepthEstimation


def main(model_dir: str, image_path: str, out_path: str) -> None:
    torch.set_num_threads(4)
    processor = AutoImageProcessor.from_pretrained(model_dir, local_files_only=True)
    model = AutoModelForDepthEstimation.from_pretrained(model_dir, local_files_only=True).eval()
    image = Image.open(image_path).convert("RGB")
    with torch.inference_mode():
        predicted = model(**processor(images=image, return_tensors="pt")).predicted_depth
        depth = torch.nn.functional.interpolate(predicted.unsqueeze(1), size=image.size[::-1], mode="bicubic",
                                                align_corners=False).squeeze().numpy()
    low, high = np.percentile(depth, (1, 99))
    scaled = np.clip((depth - low) / max(high - low, 1e-6), 0, 1)
    Image.fromarray((scaled * 65535).astype(np.uint16)).save(out_path)
    print("DEPTH_DONE", image.size, round(float(depth.min()), 3), round(float(depth.max()), 3))


if __name__ == "__main__":
    main(*sys.argv[1:4])
