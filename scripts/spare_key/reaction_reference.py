"""Make a wider reaction reference that keeps the close-up portrait's face pixel for pixel.

The two Spare Key keyframes draw the sister as different women: the wide panel's face was the source of the
earlier wider-kitchen reference, and it does not match the close-up. This script starts from the close-up
(over-the-shoulder) panel instead, places it smaller inside a 1344x768 canvas and lets the local SDXL Lightning
model outpaint only the surroundings (hair top, torso, table, room). The untouched panel is then composited back
with a feathered edge, so the face, tear, earring and eyeline are exactly the close-up's. Run from backend/:

    cd backend && python ../scripts/spare_key/reaction_reference.py \
      --out data/animation/the-spare-key/quality/reaction-ref

It writes candidate-<seed>.png for each seed, plus candidates.jpg (a labeled sheet) and reference.json. Copy the
chosen candidate to reference.png for local_shot.py.
"""
import argparse
import json
import sys
import time
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path.cwd()))
from app.pipeline import visuals  # noqa: E402  (run from backend/)

KEYFRAMES = Path("data/animation/the-spare-key/keyframes.png")
PANEL_TOP = 471  # the keyframe sheet's seam is at rows 469-470
CANVAS = (1344, 768)  # SDXL bucket; 1.75:1 like the 448x256 LTX takes
PROMPT = (
    "cinematic film still, medium shot of a tearful woman with dark curly shoulder-length hair in a mustard knit "
    "cardigan sitting at a wooden kitchen table at night, hands resting on the table, listening quietly, "
    "warm pendant lamp light, dark rainy kitchen window and shelves softly out of focus behind her, "
    "over-the-shoulder framing with the dark shoulder of a man blurred in the left foreground, "
    "warm low-key lighting, shallow depth of field, 35mm film look"
)


def inset(box, amount):
    return (box[0] + amount, box[1] + amount, box[2] - amount, box[3] - amount)


def soft_rect(box, blur) -> Image.Image:
    mask = Image.new("L", CANVAS, 0)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    return mask.filter(ImageFilter.GaussianBlur(blur))


def canvas(panel: Image.Image, zoom: float, top: int, margin: int):
    """The panel scaled to 1/zoom of the canvas width over a blurred, stretched copy of itself (so the model
    continues its colours and layout instead of a grey frame). Alpha marks what SDXL keeps: the panel minus a
    `margin` band at its edges, which is repainted so the seam blends."""
    width = round(CANVAS[0] / zoom)
    height = round(panel.height * width / panel.width)
    left = (CANVAS[0] - width) // 2
    box = (left, top, left + width, top + height)
    if box[3] > CANVAS[1]:
        raise ValueError("The panel does not fit; lower --top or raise --zoom")
    image = panel.resize(CANVAS, Image.BILINEAR).filter(ImageFilter.GaussianBlur(48))
    image.paste(panel.resize((width, height), Image.LANCZOS), box[:2])
    image = image.convert("RGBA")
    image.putalpha(soft_rect(inset(box, margin), margin / 2))
    return image, box


def keep_mask(box, margin) -> Image.Image:
    """For the final composite: fully the close-up inside inset(box, 3*margin), fading out by 2*margin."""
    mask = soft_rect(inset(box, 2 * margin), margin / 2)
    mask.paste(255, inset(box, 3 * margin))
    return mask


def graph(name: str, seed: int, prompt: str, denoise: float) -> dict:
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": visuals.settings.comfyui_checkpoint}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "4": {"class_type": "LoadImage", "inputs": {"image": name}},  # mask = 1 - alpha (soft)
        "9": {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["1", 2]}},
        "5": {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["9", 0], "mask": ["4", 1]}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["5", 0],
            "seed": seed, "steps": 4, "cfg": 1, "sampler_name": "euler", "scheduler": "sgm_uniform",
            "denoise": denoise}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "reaction"}},
    }


def run(session, base, name, seed, prompt, denoise) -> Image.Image:
    response = session.post(base + "/prompt", json={"prompt": graph(name, seed, prompt, denoise)}, timeout=15)
    response.raise_for_status()
    job = response.json()["prompt_id"]
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        record = session.get(base + f"/history/{job}", timeout=10).json().get(job)
        if record:
            if not record["status"]["completed"]:
                raise visuals._execution_error(record["status"])
            image = record["outputs"]["8"]["images"][0]
            data = session.get(base + "/view", params=image, timeout=15).content
            return Image.open(BytesIO(data)).convert("RGB")
        time.sleep(0.5)
    raise TimeoutError("Outpainting timed out")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[2101, 2102, 2103, 2104])
    parser.add_argument("--zoom", type=float, default=1.35, help="How much wider than the close-up panel")
    parser.add_argument("--top", type=int, default=150, help="Panel top in the canvas (room for hair above)")
    parser.add_argument("--feather", type=int, default=28, help="Edge band (px) repainted to hide the seam")
    parser.add_argument("--denoise", type=float, default=0.9, help="How freely the surroundings are repainted")
    parser.add_argument("--prompt", default=PROMPT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    with Image.open(KEYFRAMES) as sheet:
        panel = sheet.convert("RGB").crop((0, PANEL_TOP, sheet.width, sheet.height))
    prepared, box = canvas(panel, args.zoom, args.top, args.feather)
    prepared.save(args.out / "canvas.png")
    keep = keep_mask(box, args.feather)
    upload = BytesIO()
    prepared.save(upload, format="PNG")

    started = time.monotonic()
    results = []
    with visuals._server() as (session, base):
        stored = session.post(base + "/upload/image", timeout=15,
                              files={"image": ("canvas.png", upload.getvalue(), "image/png")}).json()
        name = "/".join(part for part in (stored.get("subfolder"), stored["name"]) if part)
        for seed in args.seeds:
            painted = run(session, base, name, seed, args.prompt, args.denoise)
            painted.save(args.out / f"painted-{seed}.png")
            if painted.size != CANVAS:
                raise RuntimeError(f"Unexpected outpaint size {painted.size}")
            final = Image.composite(prepared.convert("RGB"), painted, keep)
            path = args.out / f"candidate-{seed}.png"
            final.save(path)
            # The kept region must match the close-up exactly (checks the composite, not the model).
            inner = inset(box, 3 * args.feather)
            same = np.array_equal(np.asarray(final.crop(inner)), np.asarray(prepared.convert("RGB").crop(inner)))
            results.append({"seed": seed, "file": path.name, "face_region_unchanged": same})
    elapsed = round(time.monotonic() - started, 1)

    thumbs = [Image.open(args.out / item["file"]).resize((672, 384)) for item in results]
    sheet = Image.new("RGB", (672 * 2, 384 * ((len(thumbs) + 1) // 2)))
    for index, thumb in enumerate(thumbs):
        ImageDraw.Draw(thumb).text((8, 8), f"seed {results[index]['seed']}", fill="yellow")
        sheet.paste(thumb, ((index % 2) * 672, (index // 2) * 384))
    sheet.save(args.out / "candidates.jpg", quality=90)
    report = {"source": f"{KEYFRAMES} rows {PANEL_TOP}-end (close-up panel)", "canvas": CANVAS, "panel_box": box,
              "zoom": args.zoom, "denoise": args.denoise,
              "unchanged_core": inset(box, 3 * args.feather), "prompt": args.prompt,
              "seconds_including_startup": elapsed, "candidates": results}
    (args.out / "reference.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
