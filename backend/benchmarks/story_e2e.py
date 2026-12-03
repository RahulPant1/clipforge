"""End-to-end story short through the app's own code: brief → Gemma dialogue + shot list → cast shots with the
face adapter, best-of-N on cast face + eyeline → B-roll → two-voice Kokoro narration → full cut → Check shots.

    cd backend && python benchmarks/story_e2e.py --brief "..." --cast asha kabir --out data/story-tests/run1

Writes short.mp4, story.json (dialogue, shots, prompts), check.json (shot QA), contact.jpg (one frame per shot)
and timings.json. Needs Ollama (GEMMA_MODEL), local ComfyUI and Kokoro; run with the GPU otherwise idle.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from app.pipeline.story_job import StoryOptions, make  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--brief", required=True)
    parser.add_argument("--cast", nargs="+", required=True)
    parser.add_argument("--seed", type=int, default=7100)
    parser.add_argument("--attempts", type=int, default=3, help="best-of-N takes per shot (1 = off)")
    parser.add_argument("--expressive", action="store_true", help="Chatterbox clones of the cast's Kokoro voices")
    parser.add_argument("--motion", choices=("auto", "parallax", "push", "pan-zoom", "ltx", "wan"), default="auto",
                        help="ltx / wan = image-to-video: the characters move (animate.py)")
    parser.add_argument("--music", action="store_true", help="a generated score (ACE-Step) ducked under the voices")
    parser.add_argument("--lipsync", action="store_true", help="MuseTalk on speaking single shots (lipsync.py)")
    parser.add_argument("--upscale", action="store_true", help="Real-ESRGAN 2x stills")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    options = StoryOptions(motion=args.motion, lipsync=args.lipsync, music=args.music, expressive=args.expressive,
                           attempts=args.attempts, seed=args.seed, upscale=args.upscale)
    result = make(args.brief, args.cast, args.out, options,
                  progress=lambda stage, fraction, message: print(f"[{fraction:4.0%}] {stage}: {message}", flush=True))
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
