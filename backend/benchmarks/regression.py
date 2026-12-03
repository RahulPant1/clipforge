"""Regression suite: the fixed briefs (benchmarks/briefs.json) through the real pipeline, one table per run.

    cd backend && python benchmarks/regression.py                 # all briefs, default options
    cd backend && python benchmarks/regression.py --only emotional-scene --motion parallax

Story briefs run story_job.make (the app's Story flow) with their `cast`; the explainer brief runs explainer.make;
the repurposed brief needs a saved video job and is reported as skipped. Each run lands in data/regression/<date>/
with one folder per brief, results.json and results.md (duration vs the brief's target, words, shots, checks that
failed, lowest cast match, minutes to make). The previous run's table is compared, so a change that makes things
worse shows up as a regression line, not something noticed weeks later.
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from app.config import settings  # noqa: E402
from app.pipeline import explainer, story_job  # noqa: E402
from app.pipeline.llm import OllamaClient  # noqa: E402

BRIEFS = Path(__file__).with_name("briefs.json")
EXPLAINER_SCRIPT = ("During the day, sunlight hits tiny air molecules and scatters in every direction. "
                    "Blue light has a short wavelength, so it scatters about five times more than red. "
                    "That scattered blue reaches your eyes from all over the sky. "
                    "At sunset, light travels through much more air before it reaches you. "
                    "Most of the blue is scattered away on that long path, so reds and oranges are left.")


def run_brief(brief: dict, out: Path, options: story_job.StoryOptions) -> dict:
    began = time.monotonic()
    if brief["id"] == "explainer":
        llm = OllamaClient(model=settings.story_model or None)
        try:
            made = explainer.make(EXPLAINER_SCRIPT, "kokoro:am_michael", out / "explainer.mp4", llm, landscape=False)
        finally:
            llm.unload()
        return {"seconds": made["seconds"], "beats": len(made["beats"]),
                "make_seconds": round(time.monotonic() - began)}
    if "cast" not in brief:
        return {"skipped": "needs a saved video job"}
    return story_job.make(brief["brief"], brief["cast"], out, options,
                          progress=lambda stage, fraction, message: print(f"  [{fraction:4.0%}] {message}", flush=True))


def table(results: dict, briefs: dict, previous: dict | None) -> str:
    rows = ["| brief | seconds (target) | words | shots | failed checks | lowest cast | minutes | vs last run |",
            "|---|---|---|---|---|---|---|---|"]
    for ident, result in results.items():
        target = "-".join(str(v) for v in briefs[ident].get("seconds", []))
        if "skipped" in result or "error" in result:
            rows.append(f"| {ident} | ({target}) | | | {result.get('skipped') or 'ERROR: ' + result['error'][:80]} "
                        "| | | |")
            continue
        failed = ", ".join(f"{k} {v}" for k, v in (result.get("failed") or {}).items()) or "none"
        change = ""
        before = (previous or {}).get(ident) or {}
        if before.get("failed") is not None and result.get("failed") is not None:
            delta = sum(result["failed"].values()) - sum(before["failed"].values())
            change = "same" if delta == 0 else (f"**{delta:+d} failures**" if delta > 0 else f"{delta:+d} failures")
        rows.append(f"| {ident} | {result.get('seconds')} ({target}) | {result.get('words', '')} | "
                    f"{result.get('shots', result.get('beats', ''))} | {failed} | {result.get('cast_min', '')} | "
                    f"{round(result.get('make_seconds', 0) / 60, 1)} | {change} |")
    return "\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="*", help="brief ids (default: all)")
    parser.add_argument("--motion", default="ltx")
    parser.add_argument("--talking", choices=("auto", "s2v", "mouth"), default="auto")
    parser.add_argument("--no-music", action="store_true")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    briefs = {b["id"]: b for b in json.loads(BRIEFS.read_text())["briefs"]}
    root = settings.data_dir / "regression"
    runs = sorted(p for p in root.glob("*/results.json")) if root.is_dir() else []
    previous = json.loads(runs[-1].read_text()) if runs else None
    out = root / datetime.now().strftime("%Y-%m-%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    options = story_job.StoryOptions(motion=args.motion, talking=args.talking, music=not args.no_music, seed=args.seed)
    results = {}
    for ident, brief in briefs.items():
        if args.only and ident not in args.only:
            continue
        print(f"== {ident}", flush=True)
        try:
            results[ident] = run_brief(brief, out / ident, options)
        except Exception as error:  # one failing brief is a result, not the end of the suite
            results[ident] = {"error": str(error)}
        (out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    report = (f"# Regression run {out.name}\n\nOptions: motion {args.motion}, talking shots {args.talking}, "
              f"music {not args.no_music}, seed {args.seed}"
              + (f"; compared with {runs[-1].parent.name}" if runs else "; first run") + "\n\n"
              + table(results, briefs, previous))
    (out / "results.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
