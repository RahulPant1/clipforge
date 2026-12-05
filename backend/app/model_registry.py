"""The model registry (app/model_registry.json): what ClipForge runs, measured VRAM, and licence status.

    python -m app.model_registry            # table of every entry
    python -m app.model_registry --check    # entries blocking monetized use (non-commercial, unknown, unchecked)
                                            # + conditional ones whose conditions to keep in mind
"""
import argparse
import json
from pathlib import Path

PATH = Path(__file__).with_name("model_registry.json")
FIELDS = ("id", "role", "where", "version", "licence", "licence_checked", "commercial", "vram_peak_mib", "in_app")
COMMERCIAL = ("yes", "conditional", "no", "unknown")


def load(path: Path = PATH) -> list[dict]:
    models = json.loads(path.read_text(encoding="utf-8"))["models"]
    seen = set()
    for model in models:
        missing = [field for field in FIELDS if field not in model]
        if missing or model["commercial"] not in COMMERCIAL or model["id"] in seen:
            raise ValueError(f"Invalid registry entry {model.get('id')}: missing {missing} or bad commercial/id")
        if model["licence_checked"] and not model.get("licence_source"):
            raise ValueError(f"{model['id']}: a checked licence needs licence_source")
        if model["commercial"] == "conditional" and not model.get("conditions"):
            raise ValueError(f"{model['id']}: a conditional licence needs its conditions")
        seen.add(model["id"])
    return models


def blocking(models: list[dict], *, in_app_only: bool = False) -> list[dict]:
    """Entries that block monetized use: known non-commercial, unknown terms, or nobody has read the licence yet."""
    return [m for m in models if (m["in_app"] or not in_app_only)
            and (m["commercial"] in ("no", "unknown") or not m["licence_checked"])]


def conditional(models: list[dict], *, in_app_only: bool = False) -> list[dict]:
    """Allowed with conditions (revenue thresholds, use restrictions to pass on, GPL when bundled)."""
    return [m for m in models if (m["in_app"] or not in_app_only) and m["commercial"] == "conditional"
            and m["licence_checked"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="List entries that block monetized use")
    parser.add_argument("--app", action="store_true", help="Only what the app runs (not benchmark scripts)")
    args = parser.parse_args(argv)
    models = load()
    rows = blocking(models, in_app_only=args.app) if args.check else models
    for m in rows:
        print(_row(m))
    if args.check:
        print(f"{len(rows)} of {len(models)} entries block monetized use.")
        conditions = conditional(models, in_app_only=args.app)
        if conditions:
            print(f"\n{len(conditions)} allowed with conditions:")
            for m in conditions:
                print(f"{m['id']:32} {m['conditions']}")
    return 1 if args.check and rows else 0


def _row(m: dict) -> str:
    vram = "?" if m["vram_peak_mib"] is None else f"{m['vram_peak_mib']} MiB"
    status = ("licence unchecked" if not m["licence_checked"] else "NON-COMMERCIAL" if m["commercial"] == "no"
              else "terms unknown" if m["commercial"] == "unknown"
              else f"conditional ({m['licence']})" if m["commercial"] == "conditional" else f"ok ({m['licence']})")
    note = f" — {m['conditions']}" if m["commercial"] in ("no", "unknown") and m.get("conditions") else ""
    return f"{m['id']:32} {'app' if m['in_app'] else 'script':6} {vram:>9}  {status}{note}"


if __name__ == "__main__":
    raise SystemExit(main())
