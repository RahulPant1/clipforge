"""End-to-end story short through the app's own code: brief → Gemma dialogue + shot list → cast shots with the
face adapter, best-of-N on cast face + eyeline → B-roll → two-voice Kokoro narration → full cut → Check shots.

    cd backend && python benchmarks/story_e2e.py --brief "..." --cast asha kabir --out data/story-tests/run1

Writes short.mp4, story.json (dialogue, shots, prompts), check.json (shot QA), contact.jpg (one frame per shot)
and timings.json. Needs Ollama (GEMMA_MODEL), local ComfyUI and Kokoro; run with the GPU otherwise idle.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path.cwd()))
from app.config import settings  # noqa: E402
from app.models import ScriptNarrationRequest, ScriptShortRequest, Shot  # noqa: E402
from app.pipeline import animate, music, script_short, shots, story, visuals  # noqa: E402
from app.pipeline.llm import OllamaClient  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--brief", required=True)
    parser.add_argument("--cast", nargs="+", required=True)
    parser.add_argument("--seed", type=int, default=7100)
    parser.add_argument("--model", default=settings.story_model, help="Ollama model that writes the story")
    parser.add_argument("--attempts", type=int, default=3, help="best-of-N takes per shot (1 = off)")
    parser.add_argument("--expressive", action="store_true", help="Chatterbox clones of the cast's Kokoro voices")
    parser.add_argument("--motion", choices=("auto", "parallax", "push", "pan-zoom", "ltx", "wan"), default="auto",
                        help="ltx / wan = image-to-video: the characters move (animate.py)")
    parser.add_argument("--music", action="store_true", help="a generated score (ACE-Step) ducked under the voices")
    parser.add_argument("--lipsync", action="store_true", help="MuseTalk on speaking single shots (lipsync.py)")
    parser.add_argument("--upscale", action="store_true", help="Real-ESRGAN 2x stills")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    timings = {}

    began = time.monotonic()
    llm = OllamaClient(model=args.model or None)
    try:
        planned = story.write(args.brief, args.cast, llm)
    finally:
        llm.unload()
    timings["story_s"] = round(time.monotonic() - began, 1)
    plan = [Shot.model_validate(shot) for shot in planned["shots"]]
    requests = [shots.visual_prompt(shot, seed=args.seed + index).model_copy(update={"upscale": args.upscale})
                for index, shot in enumerate(plan)]
    if args.expressive:
        planned["line_voices"] = {line: voice.replace("kokoro:", "chatterbox:")
                                  for line, voice in planned["line_voices"].items()}
    planned["prompts"] = [item.prompt for item in requests]
    planned["identity"] = [item.identity_image for item in requests]
    (args.out / "story.json").write_text(json.dumps(planned, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: planned[k] for k in ("title", "text", "scene_starts", "problems", "words")}, indent=1,
                     ensure_ascii=False), flush=True)

    began = time.monotonic()
    images = shots.best_of(requests, plan, attempts=args.attempts)
    failed = [item["error"] for item in images if "error" in item]
    if failed:
        raise SystemExit(f"Image generation failed: {failed[0]}")
    timings["images_s"] = round(time.monotonic() - began, 1)

    planned["best_of"] = [{"passed": item.get("passed"), "attempts": item.get("attempts")} for item in images]
    for index, item in enumerate(images):
        shot_file = args.out / f"shot-{index + 1}.png"
        shot_file.unlink(missing_ok=True)
        os.link(visuals.image_path(item["id"]), shot_file)  # a second name for the still, not a copy

    # Narration first: AI motion is rendered to each scene's real length.
    first_voice = planned["line_voices"].get(0) or next(iter(planned["line_voices"].values()))
    began = time.monotonic()
    narration = ScriptNarrationRequest(text=planned["text"], voice=first_voice, line_voices=planned["line_voices"],
                                       pauses=planned["pauses"])
    preview_id = script_short.preview(narration)["id"]
    timings["narration_s"] = round(time.monotonic() - began, 1)
    meta = script_short._preview_metadata(preview_id)
    edges = [meta["lines"][line]["start"] for line in planned["scene_starts"]] + [meta["duration"]]
    edges[0] = 0.0
    lengths = [round(b - a, 2) for a, b in zip(edges, edges[1:], strict=False)]

    began = time.monotonic()
    if args.motion in ("ltx", "wan"):
        moved = animate.animate_many([(item["id"], requests[i].prompt, lengths[i]) for i, item in enumerate(images)],
                                     engine=args.motion, seed=args.seed, attempts=args.attempts,
                                     portraits=[shots.portraits(shot) for shot in plan])
        failed = [item["error"] for item in moved if "error" in item]
        if failed:
            raise SystemExit(f"{args.motion} motion failed: {failed[0]}")
        assets = [item["asset"] for item in moved]
        if args.lipsync:  # the speaking singles get their scene's slice of the narration on the mouth
            from app.pipeline import broll, lipsync

            began_sync = time.monotonic()
            for i, (shot, item) in enumerate(zip(plan, moved, strict=True)):
                if shot.speaker and len(shot.cast) == 1 and shot.kind in ("close_up", "over_shoulder"):
                    synced = lipsync.sync_scene(broll.library_root() / item["name"], script_short.preview_file(
                        preview_id), edges[i], edges[i + 1], f"{images[i]['id'][:12]}-{i}")
                    assets[i] = synced["asset"]
                    planned.setdefault("lipsync", []).append({"shot": i, **synced})
            timings["lipsync_s"] = round(time.monotonic() - began_sync, 1)
        planned["motion"] = [{k: item.get(k) for k in ("seconds", "frames", "cast", "passed", "tries")}
                             for item in moved]
    else:
        assets = []
        for index, item in enumerate(images):
            motion = args.motion if args.motion != "auto" else (
                "pan-zoom" if plan[index].kind in ("wide", "establishing") else "push")
            assets.append(visuals.save(item["id"], motion)["id"])
    timings["broll_s"] = round(time.monotonic() - began, 1)
    (args.out / "story.json").write_text(json.dumps(planned, indent=2, ensure_ascii=False) + "\n")

    music_track = ""
    if args.music:
        began = time.monotonic()
        llm = OllamaClient()
        try:
            prompt = music.suggest(planned["text"], llm)
        finally:
            llm.unload()
        music_track = music.generate(prompt, min(30, max(10, round(meta["duration"]) + 1)))
        planned["music_prompt"] = prompt
        timings["music_s"] = round(time.monotonic() - began, 1)
        (args.out / "story.json").write_text(json.dumps(planned, indent=2, ensure_ascii=False) + "\n")

    request = ScriptShortRequest(
        text=planned["text"], voice=first_voice, line_voices=planned["line_voices"], pauses=planned["pauses"],
        assets=assets, scene_starts=planned["scene_starts"], shots=plan, caption_style="karaoke",
        title=planned["title"], preview_id=preview_id, music=music_track, music_gain_db=-4 if music_track else 0)
    began = time.monotonic()
    video, starts, token = script_short.preview_cut(request)
    timings["cut_s"] = round(time.monotonic() - began, 1)
    (args.out / "short.mp4").write_bytes(video)
    began = time.monotonic()
    report = script_short.check_cut(request.model_copy(update={"cut_token": token}))
    timings["check_s"] = round(time.monotonic() - began, 1)
    (args.out / "check.json").write_text(json.dumps(report, indent=2) + "\n")
    cached, _ = script_short._read_cut(token)
    layout = json.loads((cached / "caption_layout.json").read_text())
    (args.out / "caption_layout.json").write_text(json.dumps(layout) + "\n")

    tiles = []
    for index, start in enumerate(starts[:-1]):
        middle = (start + starts[index + 1]) / 2
        frame = args.out / f"frame-{index + 1}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{middle:.2f}", "-i", str(args.out / "short.mp4"),
                        "-frames:v", "1", "-vf", "scale=270:480", str(frame)], check=True)
        with Image.open(frame) as image:
            tiles.append(image.convert("RGB"))
        frame.unlink()  # only the contact sheet is kept
    sheet = Image.new("RGB", (270 * len(tiles), 480 + 40), "white")
    draw = ImageDraw.Draw(sheet)
    for index, tile in enumerate(tiles):
        sheet.paste(tile, (270 * index, 0))
        shot = plan[index]
        draw.text((270 * index + 4, 484), f"{index + 1} {shot.kind} {'+'.join(shot.cast)}", fill="black")
        draw.text((270 * index + 4, 500), f"captions {layout[index]['position']}", fill="black")
    sheet.save(args.out / "contact.jpg", quality=88)
    duration = starts[-1]
    timings["duration_s"] = round(duration, 2)
    (args.out / "timings.json").write_text(json.dumps(timings, indent=2) + "\n")
    print(json.dumps({"timings": timings, "passed": report["passed"],
                      "overall": report["overall"], "shots": [
                          {"kind": s["kind"], "failed": [c["name"] for c in s["checks"] if c["passed"] is False]}
                          for s in report["shots"]]}, indent=1))


if __name__ == "__main__":
    main()
