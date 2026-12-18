"""The app's four parts (Clips, Create, Voice, Social) and which are switched on (Settings → Parts).

One app, one install, one GPU queue; a part that is off is hidden in the UI (home tile, rail, buttons), its items
are left out of "Needs you" and Ready to run?, and its background clocks skip their work (the watched folder for
Clips, planned story edits for Create) until it is on again. Work already queued or running still shows in Activity
(it holds the GPU and can be stopped) and finishes. Nothing is deleted: switching a part back on shows everything
as it was. data/parts.json = {"off": [...]}; no file = every part on.
"""
import json
import threading

from .config import settings
from .files import atomic_output

PARTS = {
    "clips": {"label": "Clips", "blurb": "Long video → Shorts and posts"},
    "create": {"label": "Create", "blurb": "Stories, explainers, narrated shorts, characters"},
    "voice": {"label": "Voice", "blurb": "Voice Library, re-voice a recording"},
    "social": {"label": "Social", "blurb": "Release Watch, Daily Dose, Podcast Stories, Medium drafts"},
}
# Activity queue kinds (activity.KINDS) and attention kinds → their part
KIND_PART = {"video": "clips", "story": "create", "story_edit": "create", "explainer": "create",
             "explainer_edit": "create", "studio": "create", "storyboard": "create", "character": "create",
             "teen-taal": "social"}
# Ready to run? check areas (readiness.AREAS) → their part; "machine" belongs to every part
AREA_PART = {"video": "clips", "story": "create", "explainer": "create", "voice": "voice"}
_lock = threading.Lock()


def _path():
    return settings.data_dir / "parts.json"


def off() -> set[str]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {part for part in data.get("off", []) if part in PARTS} if isinstance(data, dict) else set()


def is_on(part: str) -> bool:
    return part not in off()


def listing() -> list[dict]:
    hidden = off()
    return [{"id": part, **info, "on": part not in hidden} for part, info in PARTS.items()]


def save(patch: dict) -> list[dict]:
    """{part: bool, ...} → stored; unknown parts refused; at least one part stays on."""
    unknown = sorted(set(patch) - set(PARTS))
    if unknown:
        raise ValueError(f"Unknown part: {', '.join(unknown)}")
    with _lock:
        hidden = off()
        for part, on in patch.items():
            (hidden.discard if on else hidden.add)(part)
        if hidden >= set(PARTS):
            raise ValueError("Keep at least one part on")
        _path().parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(_path()) as staged:
            staged.write_text(json.dumps({"off": sorted(hidden)}, indent=1), encoding="utf-8")
    return listing()


def kind_on(kind: str) -> bool:
    part = KIND_PART.get(kind)
    return part is None or is_on(part)


def area_on(area: str) -> bool:
    part = AREA_PART.get(area)
    return part is None or is_on(part)
