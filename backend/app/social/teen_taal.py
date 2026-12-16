#!/usr/bin/env python3
"""Teen Taal episodes (docs/teen-taal.md): the file stages of the workflow (status, slices, short selection,
archive, index, check, catalog) and the command line `python -m app.social.teen_taal <command> <episode>`, shared
by Claude Code, Codex and the app's Social → Teen Taal screen."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
from datetime import date
from pathlib import Path
from urllib.parse import quote

from ..config import settings
from .teen_taal_audio import (
    MODEL,
    clip,
    find_audio,
    load_json,
    prepare,
    repair,
    second_pass,
    seconds,
    stamp,
    write_text,
)


def data_root() -> Path:
    """TEEN_TAAL_DIR, else data/experiments/teen-taal: one folder per episode (YouTube id), hosts.json, CATALOG.md."""
    return Path(settings.teen_taal_dir or settings.data_dir / "experiments" / "teen-taal")


# <show code>-<number>: Teen Taal's e185-07, or another show's own code (zk-03). The code never holds a hyphen:
# item folders are "<code>-<number>-<slug>".
ITEM_ID = re.compile(r"[a-z][a-z0-9]{0,11}-\d+\Z")
CODE = re.compile(r"[a-z][a-z0-9]{0,11}\Z")
HEADINGS = {"anecdote": "Anecdotes", "story": "Stories", "letter": "Letters", "comment": "Comments",
            "thought": "Thoughts"}
SOURCE_FILES = ("source.hi.md", "source.en.md", "notes.md")
DRAFT_FILES = ("story.hi.md", "story.en.md", "additions.md", "review.md")
ARCHIVE = "archive.md"
RAW = "raw.txt"
CONTEXT = 60  # seconds of transcript kept around each span in raw.txt
UNCOVERED_MIN = 60  # stretches no item covers, this long or more, go to uncovered.txt for the checker
LINE = re.compile(r"\[(\d+:\d{2}(?::\d{2})?)\]")


def labelled_lines(work: Path) -> list[tuple[int | None, str]]:
    """transcript.labeled.txt as (seconds or None for marks/gaps, line)."""
    out = []
    for line in (work / "transcript.labeled.txt").read_text(encoding="utf-8").splitlines():
        match = LINE.match(line)
        out.append((seconds(match.group(1)) if match else None, line))
    return out


def window(lines: list[tuple[int | None, str]], start: float, end: float) -> list[str]:
    """Lines from start to end, marks and gap notes between them kept."""
    out, inside = [], False
    for t, line in lines:
        if t is not None:
            inside = start <= t <= end
            if t > end:
                break
        if inside:
            out.append(line)
    return out


def item_folder(editorial: Path, folders: dict[str, Path], item: dict) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", item["title_en"].lower()).strip("-")[:40].rstrip("-")
    return folders.get(item["id"], editorial / "items" / f"{item['id']}-{slug or item['type']}")


SHORT_MIN, SHORT_MAX = 30, 180  # seconds: shorter ones may slip, longer ones stand alone
SHORT_PER_HOST = 8  # E100: 29 picked, the writer kept 19; a collection of the best few reads better


def output_short_selection(work: Path) -> Path:
    """Short anecdotes/stories (30 s-3 min, worth >= 3, complete enough to land: completeness >= 3, not shortlisted)
    grouped by teller, >= 2 per host, the best SHORT_PER_HOST per host in time order ->
    claude/anecdotes/selection.json for the per-host collection pieces. Their raw.txt slices are written again from
    the checked inventory: the checker may have added or moved items after the first slices (E100: e100-63 was
    selected with no folder)."""
    editorial = work / "claude"
    _, items = inventory(editorial / "inventory.final.json")
    shortlist = editorial / "shortlist.json"
    selected = set(load_json(shortlist).get("selected", [])) if shortlist.is_file() else set()
    by_host: dict[str, list[dict]] = {}
    for item in items:
        length = sum(seconds(b) - seconds(a) for a, b in item["spans"])
        if (item["type"] in ("anecdote", "story") and SHORT_MIN <= length <= SHORT_MAX and item["worth"] >= 3
                and item["completeness"] >= 3 and item["id"] not in selected):
            by_host.setdefault(item.get("teller") or "?", []).append(item)
    order = {item["id"]: n for n, item in enumerate(items)}
    chosen = {}
    for host, found in by_host.items():
        if len(found) < 2 or host == "?":
            continue
        best = sorted(found, key=lambda i: (-i["worth"], -i["completeness"], order[i["id"]]))[:SHORT_PER_HOST]
        chosen[host] = sorted((i["id"] for i in best), key=order.get)
    path = editorial / "anecdotes" / "selection.json"
    write_text(path, json.dumps(chosen, ensure_ascii=False, indent=1) + "\n")
    if chosen:
        output_slices(work, {i for ids in chosen.values() for i in ids})
    return path


def output_slices(work: Path, only: set[str] | None) -> tuple[int, Path]:
    """Per item raw.txt (its spans ± CONTEXT s, and the repaired transcription) + uncovered.txt. Agents read these
    instead of the whole transcript: it is what makes the checker and the writers cheap."""
    editorial = work / "claude"
    path = editorial / "inventory.final.json"
    _, items = inventory(path if path.is_file() else editorial / "inventory.json")
    folders = find_folders(editorial)
    lines = labelled_lines(work)
    written = 0
    for item in items:
        if only is not None and item["id"] not in only:
            continue
        out = [f"# {item['id']} · {item['type']} · {item.get('writer') or item.get('teller', '')} · "
               f"{item['title_en']}",
               f"Spans {item['spans']}" + (f" · reply {item['reply_span']}" if item.get("reply_span") else ""),
               f"Each block = the span ± {CONTEXT} s of transcript.labeled.txt ('+' lines: second transcription, "
               "VAD off). Names are voice hints.", ""]
        spans = [*item["spans"], *([item["reply_span"]] if item.get("reply_span") else [])]
        for left, right in spans:
            out += [f"## {left}–{right} (shown from {stamp(max(0, seconds(left) - CONTEXT))} to "
                    f"{stamp(seconds(right) + CONTEXT)})", *window(lines, seconds(left) - CONTEXT,
                                                                   seconds(right) + CONTEXT), ""]
        repaired = editorial / "repaired" / f"{item['id']}.txt"
        if repaired.is_file():
            out += ["## Repaired: the spans transcribed again from the audio", repaired.read_text(encoding="utf-8")]
        write_text(item_folder(editorial, folders, item) / RAW, "\n".join(out) + "\n")
        written += 1
    covered = [(seconds(a), seconds(b)) for item in items
               for a, b in [*item["spans"], *([item["reply_span"]] if item.get("reply_span") else [])]]
    timed = [(t, line) for t, line in lines if t is not None]
    out, stretch = ["# Stretches no inventory item covers (≥ 60 s): the checker reads these for missed items", ""], []

    def flush():
        if stretch and timed and stretch[-1][0] - stretch[0][0] >= UNCOVERED_MIN:
            out.extend([f"## {stamp(stretch[0][0])}–{stamp(stretch[-1][0])}", *(line for _, line in stretch), ""])

    for t, line in timed:
        if any(a <= t <= b for a, b in covered):
            flush()
            stretch = []
        else:
            stretch.append((t, line))
    flush()
    uncovered = editorial / "uncovered.txt"
    write_text(uncovered, "\n".join(out) + "\n")
    return written, uncovered


def episode_dir(value: str) -> Path:
    path = Path(value).expanduser()
    return (data_root() / path if len(path.parts) == 1 and not path.exists() else path).resolve()


def inventory(path: Path) -> tuple[dict, list[dict]]:
    data = load_json(path)
    items = data["items"]
    known = set()
    for item in items:
        ident = item["id"]
        if not ITEM_ID.fullmatch(ident) or ident in known:
            raise ValueError(f"Invalid or repeated item ID {ident!r} in {path}")
        known.add(ident)
        if item["type"] not in HEADINGS:
            raise ValueError(f"Unknown type on {ident}: {item['type']}")
        for score in ("worth", "completeness"):
            if type(item[score]) is not int or not 1 <= item[score] <= 5:
                raise ValueError(f"{ident}: {score} must be an integer from 1 to 5")
        spans = item["spans"]
        if not spans or any(seconds(left) >= seconds(right) for left, right in spans):
            raise ValueError(f"{ident}: expected positive-duration source spans")
        if item.get("reply_span"):
            left, right = item["reply_span"]
            if seconds(left) >= seconds(right):
                raise ValueError(f"{ident}: expected a positive-duration reply span")
    return data, items


def find_folders(editorial: Path) -> dict[str, Path]:
    result = {}
    for folder in sorted((editorial / "items").glob("*/")):
        item_id = "-".join(folder.name.split("-", 2)[:2])
        if not ITEM_ID.fullmatch(item_id):
            continue
        if item_id in result:
            raise ValueError(f"More than one source folder for {item_id}")
        result[item_id] = folder
    return result


def draft_folders(folders: dict[str, Path]) -> dict[str, Path]:
    # Process direct drafts first so a grouped piece cannot shadow an item's own draft.
    result = {
        item_id: folder
        for item_id, folder in folders.items()
        if any((folder / name).is_file() for name in DRAFT_FILES[:2])
    }
    for folder in list(result.values()):
        additions = folder / "additions.md"
        if not additions.is_file():
            continue
        coverage = next(
            (line for line in additions.read_text(encoding="utf-8").splitlines()
             if line.lstrip("*").startswith("Covers")),
            "",
        )
        if " only" not in coverage:
            for related in re.findall(r"\be\d+-\d+\b", coverage.split(".", 1)[0]):
                if related in folders:
                    result.setdefault(related, folder)
    return result


def cell(value: str) -> str:
    return str(value).replace("|", r"\|").replace("\n", " ")


def link(label: str, path: Path, base: Path) -> str:
    return f"[{label}]({quote(path.relative_to(base).as_posix())})"


def item_links(editorial: Path, source: Path | None, draft: Path | None) -> str:
    links = []
    for folder, names in ((source, SOURCE_FILES), (draft, DRAFT_FILES)):
        for name in names:
            if folder and (folder / name).is_file():
                label = name.removesuffix(".md")
                if source and folder != source and name.startswith("story."):
                    label = f"grouped {label}"
                links.append(link(label, folder / name, editorial))
    if source and ready(source / ARCHIVE):
        links.append(link("transcript archive", source / ARCHIVE, editorial))
    return " · ".join(links)


def archive_spans(segments: list[dict], spans: list[list[str]], heading: str) -> list[str]:
    output = [f"## {heading}", ""]
    for left, right in spans:
        start, end = seconds(left), seconds(right)
        output.extend((f"### {left}–{right}", ""))
        cursor = start
        for segment in segments:
            first, last = segment["start"], segment["end"]
            if first >= end:
                break
            if last <= start:
                continue
            if first - cursor >= 8:
                output.append(f"- [… {round(first - cursor)} s not transcribed …]")
            output.append(f"- **{stamp(first)}** {segment['text'].strip()}")
            cursor = max(cursor, last)
        if cursor < end and (end - cursor >= 8 or cursor == start):
            output.append(f"- [… {round(end - cursor)} s not transcribed …]")
        output.append("")
    return output


def output_archives(work: Path) -> int:
    editorial = work / "claude"
    _, items = inventory(editorial / "inventory.final.json")
    folders = find_folders(editorial)
    transcript = work / f"tx-{MODEL}" / "transcript.json"
    segments = load_json(transcript)
    if not segments:
        raise ValueError(f"Empty transcript: {transcript}")
    written = 0
    sources_required, _ = editorial_files(work)
    for item in items:
        item_id = item["id"]
        slug = re.sub(r"[^a-z0-9]+", "-", item["title_en"].lower()).strip("-")[:40].rstrip("-")
        folder = folders.get(item_id, editorial / "items" / f"{item_id}-{slug or item['type']}")
        if all(ready(folder / name) for name in sources_required):
            continue
        output = [
            "# " + " · ".join(title for title in (item.get("title_hi"), item["title_en"]) if title), "",
            f"{item_id} · {item['type']} · {item.get('writer') or item.get('teller', '')}", "",
            "Machine transcript in the checked inventory’s time ranges. Segment edges can include adjacent speech.",
            "The English paragraph is the checked synopsis. The original machine transcription follows.",
            "", "## English synopsis", "", item.get("gist_en", ""), "",
        ]
        if item.get("missing"):
            output.extend(("## Source uncertainty", "", item["missing"], ""))
        output.extend(archive_spans(segments, item["spans"], "Source transcript"))
        if item.get("reply_span"):
            output.extend(archive_spans(segments, [item["reply_span"]], "Host reply transcript"))
        write_text(folder / ARCHIVE, "\n".join(output) + "\n")
        written += 1
    return written


def output_index(work: Path) -> Path:
    editorial = work / "claude"
    data, items = inventory(editorial / "inventory.final.json")
    sources = find_folders(editorial)
    drafts = draft_folders(sources)
    output = [
        f"# {data.get('episode', work.name)}", "",
        f"{len(items)} items · Worth and completeness are scored separately, from 1 to 5.", "",
    ]
    for name, title in (("shortlist.md", "Editorial shortlist"), ("audio-checks.md", "Audio and boundary checks"),
                        ("review-summary.md", "Editorial review")):
        if (editorial / name).is_file():
            output.append(f"- [{title}]({name})")
    hosts = [
        folder for folder in sorted((editorial / "thoughts").glob("*/"))
        if (folder / "story.en.md").is_file()
    ]
    if hosts:
        output.extend(("", "## Host collections", ""))
        for host in hosts:
            output.append(f"- {cell(host.name)} · {item_links(editorial, None, host)}")
    short = [folder for folder in sorted((editorial / "anecdotes").glob("*/")) if (folder / "story.en.md").is_file()]
    if short:
        output.extend(("", "## Short-anecdote collections", ""))
        for host in short:
            links = item_links(editorial, None, host)
            if (host / "sources.md").is_file():
                links += " · " + link("sources", host / "sources.md", editorial)
            output.append(f"- {cell(host.name)} · {links}")
    for kind, title in HEADINGS.items():
        group = [item for item in items if item["type"] == kind]
        if not group:
            continue
        output.extend(("", f"## {title}", "",
                       "| ID | Time | Teller or writer | Worth | Complete | Title | Files |",
                       "|---|---|---|---:|---:|---|---|"))
        for item in sorted(group, key=lambda item: -item["worth"]):
            item_id = item["id"]
            who = cell(item.get("writer") or item.get("teller", ""))
            title = " · ".join(cell(text) for text in (item["title_en"], item.get("title_hi")) if text)
            files = item_links(editorial, sources.get(item_id), drafts.get(item_id))
            output.append(
                f"| {item_id} | {item['spans'][0][0]} | {who} | {item['worth']} | "
                f"{item['completeness']} | {title} | {files} |"
            )
    path = editorial / "index.md"
    write_text(path, "\n".join(output) + "\n")
    return path


def podcast_root() -> Path:
    """data/experiments: one folder per show (teen-taal, slow-interview…), each with one folder per episode."""
    return settings.data_dir / "experiments"


SHOW_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}\Z")
YOUTUBE = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/)([\w-]{11})")
SHOW_TEMPLATE = """# {title}: the show brief (read first, every stage; it replaces docs/teen-taal/brief/00-show.md)

Fill this in once per show; every episode of it reads it. Episode details (the guest, the setting) are in each
episode's episode.info.json ("guest", "notes").

- **What the show is**: [format, language, usual length, where it is published]
- **Host(s)**: [name as said on air, role; how to tell them apart in the transcript]
- **Guests / listeners**: [who else speaks; how letters or comments appear, if any]
- **Usual flow**: [intro, segments, teaser at the start to skip, ads]
- **Item ID code**: `{code}-NN` (set per episode in episode.info.json "code").

Item types, boundaries, scores and the transcript rules are as in docs/teen-taal/brief/ (01-extract onwards), read
for this show. Ground rules: never invent; unclear = [?]; private people by first name; credit the show with the
episode link and the timestamp.
"""


def new_episode(show: str, url: str, *, title: str, code: str, language: str = "hi", guest: str = "",
                name: str | None = None, root: Path | None = None) -> Path:
    """A podcast episode folder for any show but Teen Taal: <root>/<show>/<name>/ with episode.info.json (title,
    show, official link, language, item code, guest) and the first progress.md line. The show brief <show>/show.md
    is written as a template when the show has none. Run prepare next."""
    root = root or podcast_root()
    if show == "teen-taal":
        raise ValueError("Teen Taal episodes are folders under the teen-taal root, named by YouTube id")
    if not SHOW_NAME.fullmatch(show):
        raise ValueError("show: lowercase letters, digits and hyphens (slow-interview)")
    if not CODE.fullmatch(code):
        raise ValueError("code: lowercase letters and digits, no hyphen (zk, e2)")
    if language not in ("hi", "en"):
        raise ValueError("language: hi or en")
    if not url.startswith("https://"):
        raise ValueError("url: the official https link to the episode")
    match = YOUTUBE.search(url)
    name = name or (match.group(1) if match else None)
    if not name or not re.fullmatch(r"[\w-]{1,60}", name):
        raise ValueError("name the episode folder (--name), e.g. zakir-khan-<video id>")
    work = root / show / name
    if (work / "episode.info.json").exists():
        raise ValueError(f"{work} already exists")
    (work / "claude").mkdir(parents=True, exist_ok=True)
    meta = {"title": title.strip(), "show_title": "", "webpage_url": url, "language": language,
            "draft_languages": ["hi", "en"] if language == "hi" else ["en"], "code": code}
    if guest.strip():
        meta["guest"] = guest.strip()
    brief = root / show / "show.md"
    if brief.is_file():
        first = brief.read_text(encoding="utf-8").splitlines()[0]
        meta["show_title"] = first.lstrip("# ").split(":")[0].strip()
    else:
        meta["show_title"] = show.replace("-", " ").title()
        write_text(brief, SHOW_TEMPLATE.format(title=meta["show_title"], code=code))
    write_text(work / "episode.info.json", json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    write_text(work / "claude" / "progress.md",
               f"{date.today():%Y-%m-%d} · stage 0 new · {meta['show_title']}: {meta['title']} · {url} · "
               f"code {code} · read {brief} first\n")
    return work


def output_catalog(root: Path) -> Path:
    """CATALOG.md under root: an episode folder, a show folder, or the podcast root with every show (Show column)."""
    paths = sorted({*root.glob("claude/inventory.final.json"), *root.glob("*/claude/inventory.final.json"),
                    *root.glob("*/*/claude/inventory.final.json")})
    if not paths:
        raise ValueError(f"No completed episode inventories under {root}")
    shows = {path.relative_to(root).parts[0] for path in paths if len(path.relative_to(root).parts) == 4}
    output = ["# Podcast Stories catalog" if shows else "# Teen Taal catalog", "",
              "Search these rows by show, English or Hindi title, host, guest, listener, or item type.", "",
              "| Show | Episode | ID | Type | Teller or writer | Time | Worth | Complete | Title | Source |",
              "|---|---|---|---|---|---|---:|---:|---|---|"]
    for path in paths:
        editorial = path.parent
        parts = path.relative_to(root).parts
        meta = load_json(editorial.parent / "episode.info.json") if (editorial.parent / "episode.info.json").is_file() \
            else {}
        show = cell(meta.get("show_title") or (parts[0] if len(parts) == 4 else root.name).replace("-", " ").title())
        data, items = inventory(path)
        folders = find_folders(editorial)
        index = editorial / "index.md"
        title = cell(data.get("episode", editorial.parent.name))
        episode = link(title, index, root) if index.is_file() else title
        for item in items:
            item_id = item["id"]
            folder = folders.get(item_id)
            source = ""
            if folder:
                source = " · ".join(link(name, folder / name, root)
                                    for name in (*SOURCE_FILES[:2], ARCHIVE) if ready(folder / name))
            who = cell(item.get("writer") or item.get("teller", ""))
            title = " · ".join(cell(text) for text in (item["title_en"], item.get("title_hi")) if text)
            output.append(
                f"| {show} | {episode} | {item_id} | {item['type']} | {who} | {item['spans'][0][0]} | "
                f"{item['worth']} | {item['completeness']} | {title} | {source} |"
            )
    path = root / "CATALOG.md"
    write_text(path, "\n".join(output) + "\n")
    return path


def editorial_files(work: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    meta = work / "episode.info.json"
    languages = load_json(meta).get("draft_languages", ["hi", "en"]) if meta.is_file() else ["hi", "en"]
    if languages == ["en"]:
        return ("source.en.md", "notes.md"), ("story.en.md", "additions.md", "review.md")
    if languages == ["hi", "en"]:
        return SOURCE_FILES, DRAFT_FILES
    raise ValueError('draft_languages must be ["en"] or ["hi", "en"]')


def ready(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def review_state(work: Path, draft: Path) -> str:
    if not ready(draft / "review.md"):
        return "draft"
    checkpoint = draft / "review-checkpoint.json"
    if not ready(checkpoint):
        return "review_recorded"
    sources, drafts = editorial_files(work)
    try:
        saved = load_json(checkpoint)
        if all(saved.get(name) == (draft / name).read_text(encoding="utf-8")
               for name in (*sources, *drafts[:-1])):
            return "reviewed"
    except (AttributeError, ValueError, OSError):
        pass
    return "changes_since_review"


def editorial_packet(work: Path, item_id: str, mode: str) -> None:
    """Print one item's working context or save its reviewed revision."""
    sources_required, drafts_required = editorial_files(work)
    editorial = work / "claude"
    _, items = inventory(editorial / "inventory.final.json")
    selected = next((item for item in items if item["id"] == item_id), None)
    folders = find_folders(editorial)
    if selected is None or item_id not in folders:
        raise ValueError(f"{item_id}: no checked item folder")
    source = folders[item_id]
    draft = draft_folders(folders).get(item_id, source)
    if draft != source:
        raise ValueError(f"{item_id}: grouped draft lives in {draft.name}; review the whole group")
    paths = [source / name for name in sources_required]
    if mode != "write":
        paths += [draft / name for name in drafts_required[:-1]]
    missing = [path.name for path in paths if not ready(path)]
    if missing:
        raise ValueError(f"{item_id}: missing or empty {', '.join(missing)}")
    contents = {path.name: path.read_text(encoding="utf-8") for path in paths}
    empty = [name for name, body in contents.items() if not body.strip()]
    if empty:
        raise ValueError(f"{item_id}: blank {', '.join(empty)}")
    if mode != "write":
        info = work / "episode.info.json"
        episode_url = load_json(info).get("webpage_url") if ready(info) else None
        for name in drafts_required[:-2]:
            links = re.findall(r"https?://[^\s)>]+", contents[name])
            if not links or (episode_url and episode_url not in links):
                raise ValueError(f"{item_id}: {name} needs an episode credit link")

    checkpoint = draft / "review-checkpoint.json"
    if mode == "checkpoint":
        review = draft / "review.md"
        if not ready(review) or not review.read_text(encoding="utf-8").strip():
            raise ValueError(f"{item_id}: write review.md before recording a checkpoint")
        write_text(checkpoint, json.dumps(contents, ensure_ascii=False, indent=2) + "\n")
        print(f"Saved reviewed revision: {checkpoint}")
        return
    if mode == "changes":
        if not ready(checkpoint):
            raise ValueError(f"{item_id}: no checkpoint; run a full review first")
        previous = load_json(checkpoint)
        if previous == contents:
            print(f"{item_id}: unchanged since the review checkpoint")
            return
        if any(previous.get(name) != contents[name] for name in sources_required):
            raise ValueError(f"{item_id}: source or provenance changed; run a full review")
        for name in drafts_required[:-1]:
            diff = "\n".join(difflib.unified_diff(previous.get(name, "").splitlines(), contents[name].splitlines(),
                                                 fromfile=f"reviewed/{name}", tofile=name, lineterm=""))
            if diff:
                print(diff)
        return

    print(f"# {item_id} · {mode}\nFolder: {source}\nEvidence if needed: {source / 'raw.txt'}")
    print(f"Source spans: {selected['spans']} · reply: {selected.get('reply_span') or 'none'}")
    shortlist = editorial / "shortlist.md"
    if ready(shortlist):
        for line in shortlist.read_text(encoding="utf-8").splitlines():
            if line.startswith("|") and re.search(rf"\b{re.escape(item_id)}\b", line.split("|")[1]):
                print(f"Shortlist: {line}")
    for name, body in contents.items():
        print(f"\n## {name}\n\n{body.rstrip()}")


def bundle_gaps(work: Path) -> list[str]:
    """Check handoff structure. Audio verification and factual review are editorial stages."""
    sources_required, drafts_required = editorial_files(work)
    editorial = work / "claude"
    path = editorial / "inventory.final.json"
    if not ready(path):
        return ["checked inventory (claude/inventory.final.json)"]
    _, items = inventory(path)
    sources = find_folders(editorial)
    drafts = draft_folders(sources)
    gaps = []
    for name in ("check-notes.md", "review-summary.md", "index.md"):
        if not ready(editorial / name):
            gaps.append(name)
    selected_path = editorial / "shortlist.json"
    shortlist = load_json(selected_path) if ready(selected_path) else None
    selected = shortlist["selected"] if shortlist is not None else []
    expected_drafts = shortlist.get("draft_ids", selected) if shortlist is not None else []
    editorial_sources = set(selected) | set(expected_drafts) | set(drafts)
    for item in items:
        item_id = item["id"]
        folder = sources.get(item_id)
        if not folder:
            gaps.append(f"{item_id}: source folder")
        elif shortlist is not None and item_id not in editorial_sources and ready(folder / ARCHIVE):
            continue
        else:
            gaps.extend(f"{item_id}: {name}" for name in sources_required if not ready(folder / name))

    if shortlist is not None:
        known = {item["id"] for item in items}
        if len(set(selected)) != len(selected):
            gaps.append("shortlist: repeated selection IDs")
        for item_id in selected:
            if item_id not in known:
                gaps.append(f"{item_id}: shortlist ID missing from checked inventory")
            elif item_id not in sources:
                gaps.append(f"{item_id}: selected item needs source files")
        for name in ("shortlist.md", "audio-checks.md"):
            if not ready(editorial / name):
                gaps.append(name)
        for item_id in expected_drafts:
            if item_id not in known or item_id not in drafts:
                gaps.append(f"{item_id}: shortlisted draft")
    elif not drafts:
        gaps.append("shortlist.json (or existing drafts for a pre-workflow episode)")

    for folder in sorted(set(drafts.values()) | set((editorial / "thoughts").glob("*/"))):
        if folder.parent.name == "thoughts" and not any(folder.iterdir()):
            continue
        gaps.extend(f"{folder.name}: {name}" for name in drafts_required if not ready(folder / name))
        if review_state(work, folder) == "changes_since_review":
            gaps.append(f"{folder.name}: changes since review")
    return gaps


def status(work: Path) -> None:
    print(work)
    sources_required, drafts_required = editorial_files(work)
    editorial = work / "claude"
    if not ready(work / "transcript.labeled.txt"):
        print("Next: prepare the local audio and transcript.")
    elif not ready(editorial / "inventory.json") and not ready(editorial / "inventory.final.json"):
        print("Next: extract the full inventory.")
    elif not ready(editorial / "inventory.final.json"):
        print("Next: repair suspect audio ranges and run the independent inventory check.")
    else:
        _, items = inventory(editorial / "inventory.final.json")
        print(f"Checked inventory: {len(items)} items.")
        shortlist = editorial / "shortlist.json"
        if ready(shortlist):
            selection = load_json(shortlist)
            folders = find_folders(editorial)
            for item_id in selection.get("draft_ids", selection["selected"]):
                folder = folders.get(item_id)
                if folder is None or not all(ready(folder / name) for name in sources_required):
                    phase = "source needed"
                elif not all(ready(folder / name) for name in drafts_required[:-1]):
                    phase = "draft needed"
                else:
                    phase = {"draft": "review needed", "review_recorded": "review recorded",
                             "reviewed": "review verified", "changes_since_review": "changes since review"}[
                                 review_state(work, folder)]
                print(f"- {item_id}: {phase}")
        gaps = bundle_gaps(work)
        if gaps:
            print(f"Remaining bundle files or checks ({len(gaps)}):")
            for gap in gaps:
                print(f"- {gap}")
        else:
            print("Editorial bundle is complete.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "prepare", "second-pass", "repair", "slices", "short", "clip", "archive", "index", "check",
                 "packet"):
        command = commands.add_parser(name)
        command.add_argument("episode_dir", help="path, or a directory name under the default data root")
        if name == "prepare":
            command.add_argument("--url", help="download the official episode when audio is missing")
            command.add_argument("--hosts", type=Path, help="optional verified host embedding JSON")
        elif name == "repair":
            command.add_argument("--item", action="append", help="repair this item ID (repeatable)")
            command.add_argument("--all", action="store_true", help="repair every item")
            command.add_argument("--force", action="store_true", help="replace existing repair files")
            command.add_argument("--pad", type=float, default=5.0, help="seconds of context on each side")
        elif name == "slices":
            command.add_argument("--item", action="append", help="only this item ID (repeatable)")
            command.add_argument("--shortlist", action="store_true", help="only the items in shortlist.json")
        elif name == "clip":
            command.add_argument("start", type=seconds)
            command.add_argument("end", type=seconds)
        elif name == "packet":
            command.add_argument("item")
            command.add_argument("--mode", choices=("write", "review", "changes", "checkpoint"), default="review")
    catalog = commands.add_parser("catalog", help="CATALOG.md over every show (or the given folder)")
    catalog.add_argument("data_root", nargs="?", type=Path, default=None)
    new = commands.add_parser("new", help="a new episode of a show other than Teen Taal")
    new.add_argument("show", help="show folder name, e.g. slow-interview")
    new.add_argument("url", help="the official episode link")
    new.add_argument("--title", required=True)
    new.add_argument("--code", required=True, help="the item ID code for this episode, e.g. zk (items zk-01…)")
    new.add_argument("--language", choices=("hi", "en"), default="hi")
    new.add_argument("--guest", default="")
    new.add_argument("--name", help="episode folder name (default: the YouTube id)")
    args = parser.parse_args()

    try:
        if args.command == "catalog":
            print(output_catalog((args.data_root or podcast_root()).resolve()))
            return 0
        if args.command == "new":
            work = new_episode(args.show, args.url, title=args.title, code=args.code, language=args.language,
                               guest=args.guest, name=args.name)
            print(f"{work}\nnext: fill {work.parent / 'show.md'} if new, then prepare {work} --url {args.url}")
            return 0
        work = episode_dir(args.episode_dir)
        if args.command == "status":
            status(work)
        elif args.command == "packet":
            editorial_packet(work, args.item, args.mode)
        elif args.command == "prepare":
            prepare(work, args.url, args.hosts.resolve() if args.hosts else work.parent / "hosts.json")
        elif args.command == "second-pass":
            second_pass(work)
            prepare(work, None, work.parent / "hosts.json", rebuild=True)
        elif args.command == "slices":
            only = set(args.item) if args.item else None
            if args.shortlist:
                only = (only or set()) | set(load_json(work / "claude" / "shortlist.json")["selected"])
            count, uncovered = output_slices(work, only)
            print(f"{count} raw.txt written · {uncovered}")
        elif args.command == "short":
            path = output_short_selection(work)
            print(path, load_json(path))
        elif args.command == "repair":
            editorial = work / "claude"
            path = editorial / "inventory.final.json"
            _, items = inventory(path if path.is_file() else editorial / "inventory.json")
            if args.pad < 0:
                raise ValueError("--pad must be nonnegative")
            if args.item:
                unknown = set(args.item) - {item["id"] for item in items}
                if unknown:
                    raise ValueError(f"Unknown repair IDs: {', '.join(sorted(unknown))}")
                items = [item for item in items if item["id"] in args.item]
            elif not args.all:
                items = [item for item in items if item.get("untranscribed") or item.get("garbled")]
            repair(work, items, args.pad, args.force)
        elif args.command == "clip":
            name = f"{stamp(args.start)}-{stamp(args.end)}".replace(":", "-") + ".wav"
            output = work / "claude" / "audio-clips" / name
            clip(find_audio(work), args.start, args.end, output)
            print(output)
        elif args.command == "archive":
            print(f"Archived {output_archives(work)} items.")
        elif args.command == "index":
            print(output_index(work))
        elif args.command == "check":
            gaps = bundle_gaps(work)
            if gaps:
                for gap in gaps:
                    print(f"Missing or invalid: {gap}")
                return 1
            print("Editorial bundle is complete.")
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
