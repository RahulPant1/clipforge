"""Trim benchmark outputs to what is read later: results, reports, sheets, finished cuts and listening files.

    cd backend && python benchmarks/prune.py            # dry run: lists what would go and the bytes
    cd backend && python benchmarks/prune.py --apply

Kept in every output folder: *.json, *.md, *.log, *.txt, contact/sheet/detail/candidates images, short.mp4 (the cut
a run produced) and *.wav (voice A/B pairs are the deliverable of voice_delivery_compare). Removed: raw stills and
per-frame PNGs the sheets were built from, which a rerun regenerates from the same seeds.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from app.config import settings  # noqa: E402

ROOTS = ("cast-trials", "story-tests", "image-tests", "voice-tests")
KEEP_SUFFIXES = {".json", ".md", ".log", ".txt", ".wav"}
KEEP_PREFIXES = ("contact", "sheet", "detail", "candidates")
KEEP_NAMES = {"short.mp4"}


def removable(path: Path) -> bool:
    return not (path.suffix in KEEP_SUFFIXES or path.name in KEEP_NAMES or path.name.startswith(KEEP_PREFIXES))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="delete (default: list only)")
    args = parser.parse_args(argv)
    total = count = 0
    for root in ROOTS:
        folder = settings.data_dir / root
        if not folder.is_dir():
            continue
        found = [path for path in folder.rglob("*") if path.is_file() and removable(path)]
        size = sum(path.stat().st_size for path in found)
        print(f"{root}: {len(found)} files, {size / 2**20:.1f} MiB")
        total, count = total + size, count + len(found)
        if args.apply:
            for path in found:
                path.unlink()
    print(f"{'removed' if args.apply else 'would remove'} {count} files, {total / 2**20:.1f} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
