"""Does IP-Adapter keep cast members on model across different shots? (cast bible follow-up)

Text + seed alone drifted: a character's portrait and full body looked like different people. This trial renders
3 different shots (wide street, speaking close-up, seated side view) for human and animated cast members with
  text   the current shot prompt only (shots.prompt)
  face   + IP-Adapter plus-face SDXL on the portrait (humans only)
  plus   + IP-Adapter plus SDXL on the portrait (whole look: clothing, non-human designs)
Same prompt and seed per shot across conditions. Framing = mean face height as a share of the frame per shot
(a wide street shot should stay small; the first run at 0.7/0.6 turned every shot into a frontal portrait).
Humans are scored with OpenCV SFace (Apache-2.0, opencv_zoo):
cosine similarity of each shot's largest face to the portrait face; OpenCV's documented same-person threshold
is 0.363. Animated characters are judged on the contact sheets. Run from backend/ with the GPU free:

    python benchmarks/ipadapter_trial.py --out data/cast-trials/ipadapter

Needs ComfyUI_IPAdapter_plus in ComfyUI/custom_nodes, models/ipadapter/ip-adapter-plus{,-face}_sdxl_vit-h
.safetensors, models/clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors and data/models/
face_recognition_sface_2021dec.onnx.
"""
import argparse
import json
import subprocess
import sys
import threading
import time
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path.cwd()))
from app.config import settings  # noqa: E402
from app.models import Shot  # noqa: E402
from app.pipeline import cast, shots, visuals  # noqa: E402

SHOTS = {
    "street": dict(kind="wide", action="walking along a busy city street at dusk, full body in frame"),
    "kitchen": dict(kind="close_up", look="screen_left", action="talking, worried expression",
                    location="a small kitchen at night"),
    "cafe": dict(kind="two_shot", look="screen_right", action="sitting at a cafe table, laughing, side view",
                 location="a sunny cafe"),
}
ADAPTERS = {"face": "ip-adapter-plus-face_sdxl_vit-h.safetensors", "plus": "ip-adapter-plus_sdxl_vit-h.safetensors"}
ENCODER = "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
SAME_PERSON = 0.363  # OpenCV FaceRecognizerSF cosine threshold


def graph(prompt: str, seed: int, image: str | None, adapter: str | None, weight: float,
          start_at: float = 0.0) -> dict:
    nodes = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": settings.comfyui_checkpoint}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 768, "height": 1024, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "seed": seed,
            "steps": 4, "cfg": 1, "sampler_name": "euler", "scheduler": "sgm_uniform", "denoise": 1}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "trial"}},
    }
    if adapter:
        nodes["10"] = {"class_type": "IPAdapterModelLoader", "inputs": {"ipadapter_file": ADAPTERS[adapter]}}
        nodes["11"] = {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": ENCODER}}
        nodes["12"] = {"class_type": "LoadImage", "inputs": {"image": image}}
        nodes["13"] = {"class_type": "IPAdapterAdvanced", "inputs": {
            "model": ["1", 0], "ipadapter": ["10", 0], "image": ["12", 0], "clip_vision": ["11", 0],
            "weight": weight, "weight_type": "linear", "combine_embeds": "concat", "start_at": start_at, "end_at": 1.0,
            "embeds_scaling": "V only"}}
        nodes["5"]["inputs"]["model"] = ["13", 0]
    return nodes


def run(session, base, nodes) -> Image.Image:
    response = session.post(base + "/prompt", json={"prompt": nodes}, timeout=30)
    if response.status_code != 200:
        raise RuntimeError(response.text[:1500])
    job = response.json()["prompt_id"]
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        record = session.get(base + f"/history/{job}", timeout=10).json().get(job)
        if record:
            if not record["status"]["completed"]:
                raise visuals._execution_error(record["status"])
            image = record["outputs"]["7"]["images"][0]
            return Image.open(BytesIO(session.get(base + "/view", params=image, timeout=30).content)).convert("RGB")
        time.sleep(0.3)
    raise TimeoutError("image timed out")


class FaceID:
    def __init__(self):
        import cv2

        models = settings.data_dir / "models"
        self.cv2 = cv2
        self.detector = cv2.FaceDetectorYN.create(str(models / "face_detection_yunet_2023mar.onnx"), "",
                                                  (320, 320), 0.6, 0.3, 50)
        self.recognizer = cv2.FaceRecognizerSF.create(str(models / "face_recognition_sface_2021dec.onnx"), "")

    def feature(self, image: Image.Image):
        """(SFace feature, face height as a share of the frame) of the largest face, or (None, None)."""
        frame = self.cv2.cvtColor(np.asarray(image), self.cv2.COLOR_RGB2BGR)
        self.detector.setInputSize((frame.shape[1], frame.shape[0]))
        _, faces = self.detector.detect(frame)
        if faces is None:
            return None, None
        face = max(faces, key=lambda row: row[2] * row[3])
        return (self.recognizer.feature(self.recognizer.alignCrop(frame, face)),
                round(float(face[3]) / frame.shape[0], 3))

    def similarity(self, a, b) -> float | None:
        if a is None or b is None:
            return None
        return round(float(self.recognizer.match(a, b, self.cv2.FaceRecognizerSF_FR_COSINE)), 3)


class PeakMemory(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak, self.done = 0, threading.Event()

    def run(self):
        while not self.done.is_set():
            out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True).stdout.strip()
            if out.isdigit():
                self.peak = max(self.peak, int(out))
            time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cast", nargs="+", default=["asha", "daniel", "kabir", "nori", "bolt", "pip"])
    parser.add_argument("--face-weight", type=float, default=0.7)
    parser.add_argument("--plus-weight", type=float, default=0.6)
    parser.add_argument("--start-at", type=float, default=0.0,
                        help="start the adapter after this share of steps (early steps set the composition)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    faces = FaceID()
    members = [cast.get(ident) for ident in args.cast]
    if any(not member.images for member in members):
        raise SystemExit("Build the cast references first: python -m app.pipeline.cast --build")

    memory = PeakMemory()
    memory.start()
    started = time.monotonic()
    results = []
    with visuals._server(custom_nodes=True) as (session, base):
        for member in members:
            portrait_path = visuals.image_path(member.images[0])
            stored = session.post(base + "/upload/image", timeout=30, files={
                "image": (f"{member.id}.png", portrait_path.read_bytes(), "image/png")}).json()
            uploaded = "/".join(part for part in (stored.get("subfolder"), stored["name"]) if part)
            with Image.open(portrait_path) as portrait:
                reference, _ = faces.feature(portrait.convert("RGB"))
            conditions = ["text", "face", "plus"] if member.kind == "human" else ["text", "plus"]
            if not (settings.comfyui_dir.expanduser() / "ComfyUI/models/ipadapter" / ADAPTERS["plus"]).is_file():
                conditions.remove("plus")  # removed to save 0.85 GB: the app uses only the face adapter
            for shot_name, spec in SHOTS.items():
                spec = dict(spec)
                if spec["kind"] == "two_shot":  # one character here: keep the side view, not a second person
                    spec["kind"] = "wide"
                shot = Shot(cast=[member.id], **spec)
                prompt = shots.prompt(shot)
                seed = member.seed + 50 + list(SHOTS).index(shot_name)
                for condition in conditions:
                    adapter = None if condition == "text" else condition
                    weight = args.face_weight if condition == "face" else args.plus_weight
                    begun = time.monotonic()
                    image = run(session, base, graph(prompt, seed, uploaded, adapter, weight, args.start_at))
                    seconds = round(time.monotonic() - begun, 2)
                    name = f"{member.id}-{shot_name}-{condition}.png"
                    image.save(args.out / name)
                    found, face_height = faces.feature(image)
                    score = faces.similarity(reference, found) if member.kind == "human" else None
                    results.append({"cast": member.id, "kind": member.kind, "shot": shot_name,
                                    "condition": condition, "file": name, "seconds": seconds, "sface": score,
                                    "face_height": face_height})
                    print(json.dumps(results[-1]), flush=True)
    memory.done.set()
    elapsed = round(time.monotonic() - started, 1)

    for member in members:  # one sheet per character: rows = shots, columns = portrait + conditions
        rows = [item for item in results if item["cast"] == member.id]
        conditions = list(dict.fromkeys(item["condition"] for item in rows))
        tile_w, tile_h = 288, 384
        sheet = Image.new("RGB", (tile_w * (len(conditions) + 1), (tile_h + 24) * len(SHOTS)), "white")
        draw = ImageDraw.Draw(sheet)
        with Image.open(visuals.image_path(member.images[0])) as portrait:
            sheet.paste(portrait.convert("RGB").resize((tile_w, tile_h)), (0, 0))
        draw.text((6, tile_h + 4), "portrait (reference)", fill="black")
        for row, shot_name in enumerate(SHOTS):
            for column, condition in enumerate(conditions, start=1):
                item = next(i for i in rows if i["shot"] == shot_name and i["condition"] == condition)
                with Image.open(args.out / item["file"]) as image:
                    sheet.paste(image.resize((tile_w, tile_h)), (column * tile_w, row * (tile_h + 24)))
                label = f"{shot_name} / {condition}" + (f"  SFace {item['sface']}" if item["sface"] is not None
                                                         else "  no face" if member.kind == "human" else "")
                draw.text((column * tile_w + 6, row * (tile_h + 24) + tile_h + 4), label, fill="black")
        sheet.save(args.out / f"sheet-{member.id}.jpg", quality=88)

    summary = {}
    for condition in ("text", "face", "plus"):
        scores = [item["sface"] for item in results if item["kind"] == "human" and item["condition"] == condition]
        found = [score for score in scores if score is not None]
        if scores:
            summary[condition] = {
                "human_shots": len(scores), "face_found": len(found),
                "mean_sface": round(sum(found) / len(found), 3) if found else None,
                "same_person": sum(score >= SAME_PERSON for score in found)}
    framing = {}  # face height share per shot and condition: does the shot keep its framing?
    for shot_name in SHOTS:
        for condition in ("text", "face", "plus"):
            heights = [i["face_height"] for i in results if i["shot"] == shot_name and i["condition"] == condition
                       and i["face_height"] is not None]
            if heights:
                framing[f"{shot_name}/{condition}"] = round(sum(heights) / len(heights), 3)
    report = {"weights": {"face": args.face_weight, "plus": args.plus_weight}, "start_at": args.start_at,
              "framing_face_height": framing, "same_person_threshold": SAME_PERSON,
              "seconds_including_startup": elapsed, "peak_gpu_mib": memory.peak,
              "mean_seconds": {c: round(float(np.mean([i["seconds"] for i in results if i["condition"] == c])), 2)
                               for c in ("text", "face", "plus") if any(i["condition"] == c for i in results)},
              "summary": summary, "results": results}
    (args.out / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key != "results"}, indent=2))


if __name__ == "__main__":
    main()
