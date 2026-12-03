"""Series: recurring characters, sets and a theme across episodes (data/series/<id>.json).

A channel grows on recurring characters. A series fixes what should stay the same from episode to episode:
  cast       the characters (episodes may add guests)
  template   the format (story_templates.json), e.g. comedy or fable
  logline    what the show is about, given to the writer every time
  sets       location → still of the empty set (composite.py): episode 4's workshop is episode 1's workshop
  music      the theme (an ACE-Step track made once, 30 s, reused under every episode)
  episodes   number, story id, title and dialogue, so the writer gets "previously" and never repeats a plot
Pure file store: story_job.make() reads it before writing and calls add_episode() after a finished episode.
"""
import json
import re
import time
from pathlib import Path
from threading import Lock
from uuid import uuid4

from ..config import settings
from ..files import atomic_output

PREVIOUSLY = 3  # episodes summarised for the writer
_lock = Lock()


def templates() -> list[dict]:
    path = Path(__file__).resolve().parents[1] / "story_templates.json"
    return json.loads(path.read_text(encoding="utf-8"))["templates"]


def template(ident: str | None) -> dict | None:
    if not ident:
        return None
    for item in templates():
        if item["id"] == ident:
            return item
    raise KeyError(ident)


def _root() -> Path:
    return settings.data_dir / "series"


def _path(ident: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{10}", ident):
        raise KeyError(ident)
    return _root() / f"{ident}.json"


def get(ident: str) -> dict:
    path = _path(ident)
    if not path.is_file():
        raise KeyError(ident)
    return json.loads(path.read_text(encoding="utf-8"))


def save(record: dict) -> dict:
    _root().mkdir(parents=True, exist_ok=True)
    with atomic_output(_path(record["id"])) as staged:
        staged.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return record


def items() -> list[dict]:
    found = []
    for path in sorted(_root().glob("*.json")) if _root().is_dir() else []:
        try:
            found.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(found, key=lambda record: record.get("created", 0), reverse=True)


def create(name: str, logline: str, cast_ids: list[str], template_id: str | None = None) -> dict:
    if not name.strip() or not cast_ids:
        raise ValueError("Name the series and choose its characters")
    template(template_id)  # KeyError for an unknown format
    return save({"id": uuid4().hex[:10], "name": name.strip()[:80], "logline": logline.strip()[:400],
                 "cast": cast_ids, "template": template_id or "dialogue", "sets": {}, "music": "",
                 "episodes": [], "created": time.time()})


def next_number(record: dict) -> int:
    return max((episode["number"] for episode in record["episodes"]), default=0) + 1


def previously(record: dict) -> str:
    """What the writer is told about the show and its latest episodes (never repeat a plot, keep continuity)."""
    parts = [f"This is an episode of the series \"{record['name']}\"." + (f" {record['logline']}"
                                                                      if record.get("logline") else "")]
    latest = sorted(record["episodes"], key=lambda episode: episode["number"])[-PREVIOUSLY:]
    for episode in latest:
        dialogue = " / ".join(episode.get("lines", []))[:320]
        parts.append(f"Episode {episode['number']} \"{episode['title']}\": {dialogue}")
    if record.get("sets"):  # the exact names: "workshop kitchen" vs "workshop" drew a second set in episode 2
        names = ", ".join(f'"{place}"' for place in record["sets"])
        parts.append(f"The show's sets so far: {names}. Use one of these exact location names unless the story "
                     "truly needs a new place.")
    if latest:
        parts.append("Write a NEW situation (never repeat an earlier plot or punchline); the characters may "
                     "remember what happened before.")
    return "\n".join(parts)


def add_episode(ident: str, story_id: str, number: int, title: str, lines: list[str], sets: dict[str, str],
                music: str) -> dict:
    """Record a finished episode and keep its sets and theme for the next ones (first one wins)."""
    with _lock:
        record = get(ident)
        record["episodes"] = [e for e in record["episodes"] if e["story"] != story_id] + [
            {"number": number, "story": story_id, "title": title, "lines": lines[:14], "made": time.time()}]
        for place, image in sets.items():
            record["sets"].setdefault(place, image)
        if music and not record.get("music"):
            record["music"] = music
        return save(record)
