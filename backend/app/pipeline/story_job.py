"""Story → short as one background job: brief + cast in, a checked vertical short out (the app's "Story" flow).

make() is the whole chain the story benchmarks proved, in one place for the app and the regression suite:
  write (story.py, STORY_MODEL) → cast stills with best-of-N (shots.best_of: face, outfit, eyeline, two-shot face
  pass) → narration (Kokoro / Chatterbox / saved voices per character) → motion (animate.py: LTX default, Wan, or
  a still move) → optional lip-sync on speaking singles (lipsync.py) → optional score (ACE-Step) → the Script → Short
  cut (room tone, captions off faces, levelled audio) → Check shots → contact sheet.
Everything lands in data/stories/<id>/: short.mp4, story.json, check.json, timings.json, contact.jpg.
StoryJobs runs one at a time in a background thread (the caller passes `run`, which holds the GPU lock) and keeps
each job's progress in job.json, so it survives the browser closing; a server restart marks a running job failed.
"""
from __future__ import annotations  # StoryJobs.list() would shadow the builtin in annotations

import json
import logging
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import Lock
from uuid import uuid4

from ..config import settings
from ..files import atomic_output

log = logging.getLogger(__name__)

STAGES = ("writing", "images", "narration", "motion", "music", "cut", "check")


@dataclass
class StoryOptions:
    motion: str = "ltx"  # ltx | wan | parallax | push | pan-zoom | auto
    lipsync: bool = False
    music: bool = True
    expressive: bool = False  # Chatterbox clones of the cast's Kokoro voices
    attempts: int = 3
    seed: int | None = None
    upscale: bool = False


def _write(path: Path, data) -> None:
    with atomic_output(path) as staged:
        staged.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def make(brief: str, cast_ids: list[str], out: Path, options: StoryOptions | None = None, progress=None,
         llm_factory=None) -> dict:
    """Run the chain; progress(stage, fraction 0..1, message). Raises RuntimeError on a failed stage."""
    from ..models import ScriptNarrationRequest, ScriptShortRequest, Shot
    from . import animate, broll, music, script_short, shots, story, visuals
    from .llm import OllamaClient

    options = options or StoryOptions()
    seed = options.seed if options.seed is not None else int(time.time()) % 100000
    report = progress or (lambda stage, fraction, message: None)
    factory = llm_factory or (lambda model=None: OllamaClient(model=model))
    out.mkdir(parents=True, exist_ok=True)
    timings = {}

    def timed(name, began):
        timings[f"{name}_s"] = round(time.monotonic() - began, 1)

    report("writing", 0.02, "Writing the dialogue and shot list")
    began = time.monotonic()
    llm = factory(settings.story_model or None)
    try:
        planned = story.write(brief, cast_ids, llm)
    finally:
        llm.unload()
    timed("story", began)
    plan = [Shot.model_validate(shot) for shot in planned["shots"]]
    requests = [shots.visual_prompt(shot, seed=seed + index).model_copy(update={"upscale": options.upscale})
                for index, shot in enumerate(plan)]
    if options.expressive:
        planned["line_voices"] = {line: voice.replace("kokoro:", "chatterbox:")
                                  for line, voice in planned["line_voices"].items()}
    planned.update(brief=brief, cast=cast_ids, options=asdict(options), prompts=[r.prompt for r in requests])
    _write(out / "story.json", planned)

    report("images", 0.1, f"Generating {len(plan)} shots")
    began = time.monotonic()
    from . import composite

    designed = [i for i, shot in enumerate(plan) if composite.is_design_shot(shot)]
    drawn = [i for i in range(len(plan)) if i not in designed]
    images = [None] * len(plan)
    if drawn:  # people and older animated cast: generated per shot, best-of-N on face, outfit and eyeline
        made = shots.best_of([requests[i] for i in drawn], [plan[i] for i in drawn], attempts=options.attempts,
                             progress=lambda k, r: r and report("images", 0.1 + 0.25 * (k + 1) / len(plan),
                                                                f"Shot {drawn[k] + 1} of {len(plan)}"))
        for i, item in zip(drawn, made, strict=True):
            images[i] = item
    if designed:  # design characters: composited from their one design sheet, so they cannot drift
        report("images", 0.3, f"Placing the animated characters in {len(designed)} shots")
        made = composite.shot_images([plan[i] for i in designed], [requests[i].prompt for i in designed],
                                     seed=seed)
        for i, item in zip(designed, made, strict=True):
            images[i] = item
    failed = [item["error"] for item in images if "error" in item]
    if failed:
        raise RuntimeError(f"Image generation failed: {failed[0]}")
    timed("images", began)
    planned["best_of"] = [{"passed": item.get("passed"), "attempts": item.get("attempts")} for item in images]
    for index, item in enumerate(images):
        still = out / f"shot-{index + 1}.png"
        still.unlink(missing_ok=True)
        os.link(visuals.image_path(item["id"]), still)

    report("narration", 0.38, "Recording the voices")
    first_voice = planned["line_voices"].get(0) or next(iter(planned["line_voices"].values()))
    began = time.monotonic()
    narration = ScriptNarrationRequest(text=planned["text"], voice=first_voice, line_voices=planned["line_voices"],
                                       pauses=planned["pauses"])
    preview_id = script_short.preview(narration)["id"]
    timed("narration", began)
    meta = script_short._preview_metadata(preview_id)
    edges = [meta["lines"][line]["start"] for line in planned["scene_starts"]] + [meta["duration"]]
    edges[0] = 0.0
    lengths = [round(b - a, 2) for a, b in zip(edges, edges[1:], strict=False)]

    began = time.monotonic()
    if options.motion in ("ltx", "wan"):
        report("motion", 0.45, f"Animating {len(plan)} shots ({options.motion.upper()})")
        moved = animate.animate_many(
            [(item["id"], requests[i].prompt, lengths[i]) for i, item in enumerate(images)], engine=options.motion,
            seed=seed, attempts=options.attempts, portraits=[shots.portraits(shot) for shot in plan],
            progress=lambda i, r: report("motion", 0.45 + 0.3 * (i + 1) / len(plan), f"Shot {i + 1} moving"))
        failed = [item["error"] for item in moved if "error" in item]
        if failed:
            raise RuntimeError(f"{options.motion} motion failed: {failed[0]}")
        assets = [item["asset"] for item in moved]
        planned["motion"] = [{k: item.get(k) for k in ("seconds", "frames", "cast", "passed", "tries")}
                             for item in moved]
        if options.lipsync:
            from . import lipsync

            for i, (shot, item) in enumerate(zip(plan, moved, strict=True)):
                if shot.speaker and len(shot.cast) == 1 and shot.kind in ("close_up", "over_shoulder"):
                    report("motion", 0.76, f"Lip-sync on shot {i + 1}")
                    synced = lipsync.sync_scene(broll.library_root() / item["name"],
                                                script_short.preview_file(preview_id), edges[i], edges[i + 1],
                                                f"{images[i]['id'][:12]}-{i}")
                    assets[i] = synced["asset"]
                    planned.setdefault("lipsync", []).append({"shot": i, **synced})
    else:
        report("motion", 0.45, "Adding camera moves")
        assets = []
        for index, item in enumerate(images):
            move = options.motion if options.motion != "auto" else (
                "pan-zoom" if plan[index].kind in ("wide", "establishing") else "push")
            assets.append(visuals.save(item["id"], move)["id"])
    timed("motion", began)
    _write(out / "story.json", planned)

    music_track = ""
    if options.music and music.available():
        report("music", 0.8, "Composing the score")
        began = time.monotonic()
        llm = factory(None)
        try:
            planned["music_prompt"] = music.suggest(planned["text"], llm)
        finally:
            llm.unload()
        music_track = music.generate(planned["music_prompt"], min(30, max(10, round(meta["duration"]) + 1)))
        timed("music", began)

    report("cut", 0.88, "Cutting the short")
    request = ScriptShortRequest(
        text=planned["text"], voice=first_voice, line_voices=planned["line_voices"], pauses=planned["pauses"],
        assets=assets, scene_starts=planned["scene_starts"], shots=plan, caption_style="karaoke",
        title=planned["title"], preview_id=preview_id, music=music_track, music_gain_db=-4 if music_track else 0)
    began = time.monotonic()
    video, starts, token = script_short.preview_cut(request)
    timed("cut", began)
    (out / "short.mp4").write_bytes(video)

    report("check", 0.95, "Checking every shot")
    began = time.monotonic()
    checked = script_short.check_cut(request.model_copy(update={"cut_token": token}))
    timed("check", began)
    _write(out / "check.json", checked)
    contact_sheet(out, starts, plan)
    timings["duration_s"] = round(starts[-1], 2)
    _write(out / "timings.json", timings)
    _write(out / "story.json", planned)
    return summary(out)


def contact_sheet(out: Path, starts: list[float], plan) -> None:
    from PIL import Image, ImageDraw

    tiles = []
    for index, start in enumerate(starts[:-1]):
        middle = (start + starts[index + 1]) / 2
        frame = out / f".frame-{index}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{middle:.2f}", "-i", str(out / "short.mp4"),
                        "-frames:v", "1", "-vf", "scale=270:480", str(frame)], check=True, capture_output=True)
        with Image.open(frame) as image:
            tiles.append(image.convert("RGB"))
        frame.unlink()
    sheet = Image.new("RGB", (270 * max(1, len(tiles)), 480 + 24), "white")
    draw = ImageDraw.Draw(sheet)
    for index, tile in enumerate(tiles):
        sheet.paste(tile, (270 * index, 0))
        draw.text((270 * index + 4, 486), f"{index + 1} {plan[index].kind} {'+'.join(plan[index].cast)}",
                  fill="black")
    sheet.save(out / "contact.jpg", quality=88)


def summary(out: Path) -> dict:
    """The numbers the Story screen and the regression table show for a finished story folder."""
    planned = json.loads((out / "story.json").read_text(encoding="utf-8"))
    checked = json.loads((out / "check.json").read_text(encoding="utf-8"))
    timings = json.loads((out / "timings.json").read_text(encoding="utf-8"))
    failed = {}
    for shot in checked["shots"]:
        for check in shot["checks"]:
            if check["passed"] is False:
                failed[check["name"]] = failed.get(check["name"], 0) + 1
    for check in checked["overall"]:
        if check["passed"] is False:
            failed[check["name"]] = failed.get(check["name"], 0) + 1
    casts = [min(c["value"].values()) for s in checked["shots"] for c in s["checks"]
             if c["name"] == "cast" and c["value"]]
    return {"title": planned.get("title"), "seconds": timings.get("duration_s"), "words": planned.get("words"),
            "shots": len(checked["shots"]), "passed": checked["passed"], "failed": failed,
            "cast_min": round(min(casts), 3) if casts else None,
            "make_seconds": round(sum(v for k, v in timings.items() if k != "duration_s"), 1)}


class StoryJobs:
    """Background story jobs in data/stories/<id>/job.json (one at a time; `run` wraps the GPU lock)."""

    def __init__(self, make_fn=None):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="story")
        self._lock = Lock()
        self._make = make_fn or make
        self._recover()

    @staticmethod
    def root() -> Path:
        return settings.data_dir / "stories"

    def folder(self, ident: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{10}", ident):
            raise KeyError(ident)
        return self.root() / ident

    def _save(self, ident: str, record: dict) -> None:
        folder = self.folder(ident)
        folder.mkdir(parents=True, exist_ok=True)
        _write(folder / "job.json", record)

    def get(self, ident: str) -> dict:
        path = self.folder(ident) / "job.json"
        if not path.is_file():
            raise KeyError(ident)
        return json.loads(path.read_text(encoding="utf-8"))

    def list(self) -> list[dict]:
        records = []
        for path in self.root().glob("*/job.json") if self.root().is_dir() else []:
            try:
                records.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(records, key=lambda record: record.get("created", 0), reverse=True)

    def _recover(self) -> None:
        for record in self.list():
            if record.get("status") in ("queued", "running"):
                record.update(status="failed", error="ClipForge restarted while this story was being made.")
                self._save(record["id"], record)

    def submit(self, brief: str, cast_ids: list[str], options: StoryOptions, run) -> dict:
        with self._lock:
            if sum(record.get("status") in ("queued", "running") for record in self.list()) >= 4:
                raise RuntimeError("Four stories are already waiting; try again when one finishes.")
            ident = uuid4().hex[:10]
            record = {"id": ident, "status": "queued", "brief": brief, "cast": cast_ids, "options": asdict(options),
                      "stage": "queued", "progress": 0.0, "message": "Waiting for the GPU", "created": time.time()}
            self._save(ident, record)
        self._pool.submit(self._process, ident, run)
        return record

    def _process(self, ident: str, run) -> None:
        record = self.get(ident)
        options = StoryOptions(**record["options"])

        def progress(stage, fraction, message):
            record.update(status="running", stage=stage, progress=round(fraction, 3), message=message)
            self._save(ident, record)

        try:
            result = run(lambda: self._make(record["brief"], record["cast"], self.folder(ident), options, progress))
            record.update(status="done", stage="done", progress=1.0, message="Your story is ready", result=result)
        except Exception as error:  # one failed story must not stop the queue
            log.exception("Story %s failed", ident)
            record.update(status="failed", error=getattr(error, "detail", None) or str(error)[:400])
        self._save(ident, record)
