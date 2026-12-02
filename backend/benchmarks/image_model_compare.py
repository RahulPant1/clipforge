"""SDXL Lightning vs FLUX.1-schnell (GGUF Q4_K_S), each with and without the Real-ESRGAN 2x pass.

    cd backend && python benchmarks/image_model_compare.py --out data/image-tests/compare

Same prompts and seeds per condition, through visuals.generate (the app's own workflows). Records seconds per
image (from the progress callback; the first image of a condition includes model loading), session seconds
including ComfyUI startup, peak GPU-wide memory (nvidia-smi) and the lowest MemAvailable in WSL (FLUX keeps a
6.8 GB UNet and the 4.9 GB T5 in a 9 GB VM). Writes one sheet per prompt with the conditions side by side.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path.cwd()))
from app.models import VisualPrompt  # noqa: E402
from app.pipeline import visuals  # noqa: E402

PROMPTS = [
    ("kitchen", "cinematic film still, a small warm kitchen at night, a single brass key on a wooden table, rain on "
     "the window, pendant lamp light, shallow depth of field, 35mm photograph"),
    ("lighthouse", "cinematic film still, an old lighthouse keeper on a rocky shore at dawn holding a glass bottle "
     "with a rolled paper message, sea spray, golden light, 35mm photograph"),
    ("asha", "cinematic film still, natural skin texture, soft practical lighting, 35mm photograph, shallow depth of "
     "field, close-up shot, head and shoulders, Asha speaking, looking toward screen right, in a sunny living room. "
     "Featuring Asha: Indian woman in her early 30s, warm brown eyes, shoulder-length wavy black hair, small gold "
     "nose stud, mustard-yellow cotton kurta top, thin silver bangle on her left wrist"),
    ("explainer", "a clean editorial illustration of sunlight scattering in the atmosphere, blue sky above and a red "
     "sunset horizon, simple shapes, soft gradients, no text"),
]
CONDITIONS = [("sdxl", False), ("sdxl", True), ("flux", False), ("flux", True)]


class Monitor(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak_gpu, self.min_ram, self.done = 0, 10**9, threading.Event()

    def run(self):
        while not self.done.is_set():
            out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True).stdout.strip()
            if out.isdigit():
                self.peak_gpu = max(self.peak_gpu, int(out))
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable"):
                    self.min_ram = min(self.min_ram, int(line.split()[1]) // 1024)
            time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=4242)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    report = []
    for model, upscale in CONDITIONS:
        name = model + ("+esrgan" if upscale else "")
        stamps, monitor = {}, Monitor()
        monitor.start()
        began = time.monotonic()

        def progress(index, result, stamps=stamps):
            stamps.setdefault(index, {})["end" if result else "start"] = time.monotonic()

        results = visuals.generate([VisualPrompt(prompt=text, seed=args.seed, model=model, upscale=upscale)
                                    for _, text in PROMPTS], progress=progress)
        monitor.done.set()
        session = round(time.monotonic() - began, 1)
        per_image = [round(stamps[i]["end"] - stamps[i]["start"], 1) for i in sorted(stamps) if "end" in stamps[i]]
        entry = {"condition": name, "session_s_including_startup": session, "per_image_s": per_image,
                 "peak_gpu_mib": monitor.peak_gpu, "min_available_ram_mib": monitor.min_ram,
                 "errors": [r["error"] for r in results if "error" in r], "files": []}
        for (label, _), result in zip(PROMPTS, results, strict=False):
            if "id" in result:
                target = args.out / f"{label}-{name}.png"
                target.unlink(missing_ok=True)
                os.link(visuals.image_path(result["id"]), target)  # a second name, not a copy
                entry["files"].append(target.name)
        report.append(entry)
        print(json.dumps({k: v for k, v in entry.items() if k != "files"}), flush=True)
    (args.out / "results.json").write_text(json.dumps(report, indent=2) + "\n")

    names = [m + ("+esrgan" if u else "") for m, u in CONDITIONS]
    for label, _ in PROMPTS:
        tiles = [args.out / f"{label}-{name}.png" for name in names]
        sheet = Image.new("RGB", (384 * len(tiles), 512 + 22), "white")
        draw = ImageDraw.Draw(sheet)
        for index, tile in enumerate(tiles):
            if tile.is_file():
                with Image.open(tile) as image:
                    sheet.paste(image.convert("RGB").resize((384, 512), Image.LANCZOS), (384 * index, 0))
            draw.text((384 * index + 6, 516), names[index], fill="black")
        sheet.save(args.out / f"sheet-{label}.jpg", quality=90)
        # detail crop: the centre 256x256 of each at native resolution (shows what the upscale adds)
        crops = Image.new("RGB", (256 * len(tiles), 256), "white")
        for index, tile in enumerate(tiles):
            if tile.is_file():
                with Image.open(tile) as image:
                    w, h = image.size
                    crops.paste(image.convert("RGB").crop((w // 2 - 128, h // 3 - 128, w // 2 + 128, h // 3 + 128)),
                                (256 * index, 0))
        crops.save(args.out / f"detail-{label}.jpg", quality=92)


if __name__ == "__main__":
    main()
