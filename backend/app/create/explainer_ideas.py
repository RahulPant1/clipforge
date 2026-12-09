"""Explainer topic ideas (Create → Explainer, "Topic ideas"). Claude Code finds them OUTSIDE the app in the user's
newsletter label (docs/explainer-ideas.md) and adds them with `python -m app.create.explainer_ideas --add FILE`.

Only the TOPIC is borrowed: an idea holds our own topic line and angle plus where it came from (the sender's name and
the issue's subject, for the user's reference). The script is written later by the Explainer itself (draft_script).
State: data/explainers/ideas.json, newest first; "used" / "dropped" hide an idea.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from ..config import settings
from ..files import atomic_output

LIMITS = {"topic": 90, "angle": 240, "sender": 40, "subject": 160}
STATUSES = ("new", "used", "dropped")
MAX_ADD = 10


def _path() -> Path:
    return settings.data_dir / "explainers" / "ideas.json"


def _key(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60]


def _saved() -> list[dict]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write(ideas: list[dict]) -> None:
    _path().parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(_path()) as staged:
        staged.write_text(json.dumps(ideas, indent=1, ensure_ascii=False), encoding="utf-8")


def ideas(include_closed: bool = False) -> list[dict]:
    return [i for i in _saved() if include_closed or i.get("status", "new") == "new"]


def check_idea(idea) -> list[str]:
    if not isinstance(idea, dict):
        return ["not a JSON object"]
    problems = []
    for field, limit in LIMITS.items():
        value = idea.get(field)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{field}: missing")
        elif len(value) > limit:
            problems.append(f"{field}: {len(value)} characters, at most {limit}")
    return problems


def add(entries: list) -> tuple[list[dict], list[str]]:
    """New ideas in front; a topic already saved (any status) is refused."""
    if not isinstance(entries, list):
        return [], ["the file must hold a JSON list"]
    saved = _saved()
    known = {i["id"] for i in saved}
    added, refused = [], []
    for entry in entries[:MAX_ADD]:
        problems = check_idea(entry)
        key = _key(entry.get("topic", "")) if isinstance(entry, dict) else ""
        if not problems and key in known:
            problems = ["already saved"]
        if problems:
            refused.append(f"{(entry or {}).get('topic', '?') if isinstance(entry, dict) else '?'}: "
                           + "; ".join(problems))
            continue
        idea = {"id": key, **{f: entry[f].strip() for f in LIMITS}, "added": date.today().isoformat(),
                "status": "new"}
        added.append(idea)
        known.add(key)
    if added:
        _write(added + saved)
    return added, refused


def set_status(ident: str, status: str) -> dict:
    if status not in STATUSES:
        raise ValueError(f"status: one of {', '.join(STATUSES)}")
    saved = _saved()
    for idea in saved:
        if idea["id"] == ident:
            idea["status"] = status
            _write(saved)
            return idea
    raise KeyError(ident)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Explainer topic ideas (docs/explainer-ideas.md)")
    parser.add_argument("--add", metavar="FILE", help="add ideas from a JSON list")
    parser.add_argument("--list", action="store_true", help="every saved idea with its status")
    args = parser.parse_args(argv)
    if args.add:
        try:
            entries = json.loads(Path(args.add).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            print("error:", error)
            return 1
        added, refused = add(entries)
        for idea in added:
            print("added:", idea["topic"])
        for line in refused:
            print("refused:", line)
        return 0
    for idea in ideas(include_closed=True):
        print(f"{idea['status']:8} {idea['topic']}  ({idea['sender']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
