"""Which local Ollama model writes the best 15-30 s dialogue? Same briefs, same cast, same story.py prompt and repair.

    cd backend && python benchmarks/story_llm_compare.py --out data/story-tests/llm-compare \\
        --models gemma4:e4b-it-q4_K_M qwen3:8b qwen3.5:4b

Per model x brief: seconds (first call includes the model load), whether the JSON validated, spoken words,
lines, words per line, plan problems, and the dialogue itself (report.md) for reading side by side. Thinking is
off for every model (CONTENT_THINK=false, as the app writes posts and stories). Each model is unloaded after.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from app.pipeline import story  # noqa: E402
from app.pipeline.llm import OllamaClient  # noqa: E402

BRIEFS = [
    ("password", ["asha", "kabir"], "Asha catches her teenage nephew Kabir using the same password for every account "
     "and shows him why that is risky, ending with him setting up a password manager. Light, warm, a little funny."),
    ("pizza", ["miso", "pip"], "A cat and a fox argue about whose turn it is to guard the last slice of pizza."),
    ("spare-key", ["asha", "vikram"], "A daughter and her father meet in a kitchen at night; she left home years ago. "
     "A spare key sits on the table between them."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    results = []
    for model in args.models:
        llm = OllamaClient(model=model)
        try:
            for name, ids, brief in BRIEFS:
                began = time.monotonic()
                record = {"model": model, "brief": name}
                try:
                    planned = story.write(brief, ids, llm)
                    lines = planned["text"].splitlines()
                    pauses = sum(planned["pauses"].values())
                    record.update(ok=True, words=planned["words"], lines=len(lines),
                                  estimated_s=round(planned["words"] / 2.75 + pauses + 0.3 * len(lines), 1),
                                  words_per_line=round(planned["words"] / len(lines), 1),
                                  shots=len(planned["shots"]), problems=planned["problems"],
                                  title=planned["title"], dialogue=[
                                      f"{speaker}: {line}" for speaker, line in zip(planned["speakers"], lines,
                                                                                   strict=True)])
                except Exception as error:  # an invalid story is a result, not a crash
                    record.update(ok=False, error=str(error)[:300])
                record["seconds"] = round(time.monotonic() - began, 1)
                results.append(record)
                print(json.dumps({k: v for k, v in record.items() if k != "dialogue"}, ensure_ascii=False), flush=True)
        finally:
            llm.unload()
    (args.out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    report = ["# Story dialogue by model", ""]
    for name, _, brief in BRIEFS:
        report += [f"## {name}", "", f"> {brief}", ""]
        for record in (r for r in results if r["brief"] == name):
            head = f"### {record['model']} ({record['seconds']} s"
            if not record["ok"]:
                report += [head + ") — FAILED", "", record["error"], ""]
                continue
            report += [head + f", {record['words']} words, {record['shots']} shots)", f"**{record['title']}**", ""]
            report += [f"- {line}" for line in record["dialogue"]] + [""]
    (args.out / "report.md").write_text("\n".join(report), encoding="utf-8")


if __name__ == "__main__":
    main()
