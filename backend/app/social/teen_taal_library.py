"""Social → Teen Taal: what the screen shows and runs. Episodes, their stage tracker (worked out from the files, so a
stage finished in Claude Code, Codex or here reads the same; progress.md is shown as the log), the editorial bundle
(read-only, safe paths), search across episodes, the agent prompts to copy (docs/teen-taal/prompts) and the local
stages to run (teen_taal / teen_taal_audio) with a run log. The app never calls a cloud model: agent stages are
copied into Claude Code or Codex by the user."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import podcast_feed
from . import teen_taal as tt
from . import teen_taal_audio as audio

REPO = Path(__file__).resolve().parents[3]
PROMPTS = REPO / "docs" / "teen-taal" / "prompts"
SAFE = re.compile(r"^[\w.\-]+$")
READABLE = {".md", ".txt", ".json"}
# Rewrites under the story rules (docs/teen-taal/story-review.md), kept beside the reviewed draft
V2_FILES = ("story.en.v2.md", "additions.v2.md", "v2-notes.md")
YOUTUBE_ID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/)([\w-]{11})")
MAX_CLIP = 300  # seconds of audio served for listening

# id, label, kind, model (agent) or gpu (local)
STAGES = (
    ("prepare", "Download, transcribe, voice hints", "local", "gpu"),
    ("second-pass", "Second transcription (VAD off)", "local", "gpu"),
    ("extract", "Extract the inventory", "agent", "Opus"),
    ("repair", "Repair flagged items from the audio", "local", "gpu"),
    ("slices", "Per-item slices", "local", ""),
    ("check", "Check the inventory", "agent", "Sonnet"),
    ("drafts", "Shortlist, source texts, drafts", "agent", "Opus"),
    ("short", "Select short anecdotes", "local", ""),
    ("collections", "Short-anecdote collections", "agent", "Opus"),
    ("review", "Review every draft", "agent", "Sonnet"),
    ("finish", "Archive, index, check", "local", ""),
)
LOCAL = {s[0] for s in STAGES if s[2] == "local"}
GPU = {s[0] for s in STAGES if s[3] == "gpu"}
AGENT = {s[0] for s in STAGES if s[2] == "agent"}
# other shows: no second pass (prepare transcribes once) and no short-anecdote collections yet
OTHER_SHOWS = {"extract", "repair", "slices", "check", "drafts", "review", "finish"}


def root() -> Path:
    return tt.data_root()


def work_dir(ident: str) -> Path:
    if not SAFE.match(ident or "") or ident.startswith("."):
        raise KeyError(ident)
    work = root() / ident
    if not work.is_dir():
        raise KeyError(ident)
    return work


def podcast_root() -> Path:
    from ..config import settings

    return settings.data_dir / "experiments"


def podcast_dir(show: str, ident: str) -> Path:
    if show == "teen-taal":
        return work_dir(ident)
    if any(not SAFE.fullmatch(part) or part.startswith((".", "_")) for part in (show, ident)):
        raise KeyError(ident)
    base = podcast_root()
    series = base / show
    work = series / ident
    if (series.is_symlink() or work.is_symlink() or (work / "claude").is_symlink()
            or not (work / "episode.info.json").is_file()):
        raise KeyError(ident)
    return work


def import_podcast(show: str, name: str, title: str, url: str, language: str, drafts: list[str],
                   audio_url: str = "", feed: str = "") -> str:
    """A new podcast episode folder: from a YouTube link (yt-dlp downloads it), or from an episode picked in the
    show's RSS feed (audio_url = its audio file, downloaded directly; url = its page, the link in the credits)."""
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", show) or show == "teen-taal":
        raise ValueError("Use a podcast slug such as cyrus-says")
    if not name.strip() or not title.strip() or language not in ("hi", "en") or not drafts or (
        set(drafts) - {"hi", "en"}
    ):
        raise ValueError("Enter a show, title and supported languages")
    parsed = urlsplit(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Use an HTTPS episode link")
    extra: dict = {}
    if audio_url.strip():
        if any(urlsplit(link.strip()).scheme != "https" for link in (audio_url, feed or "https://x")):
            raise ValueError("Use HTTPS feed and audio links")
        ident = podcast_feed.episode_id(audio_url)
        page = url.strip()
        extra = {"audio_url": audio_url.strip(), "feed_url": (feed or "").strip()}
    elif parsed.hostname in audio.YOUTUBE_HOSTS:
        ident = youtube_id(url)
        page = f"https://www.youtube.com/watch?v={ident}"
    else:
        raise ValueError("Use a YouTube episode link, or pick the episode from the show's RSS feed")
    series = podcast_root() / show
    work = series / ident
    if series.is_symlink() or work.is_symlink():
        raise ValueError("Invalid podcast folder")
    try:
        work.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise ValueError("This episode already exists. Open it from Episodes.") from None
    meta = {"show_title": name.strip(), "title": title.strip(), "language": language,
            "draft_languages": drafts, "webpage_url": page, **extra}
    audio.write_text(work / "episode.info.json", json.dumps(meta, ensure_ascii=False))
    return ident


def outcomes(show: str, ident: str, key: str, values: dict) -> dict:
    work = podcast_dir(show, ident)
    if not SAFE.fullmatch(key) or key.startswith("."):
        raise KeyError(key)
    if key not in {item["id"] for item in _inventory(work)}:
        raise KeyError(key)
    folder = work / "claude" / "outcomes"
    folder.mkdir(parents=True, exist_ok=True)
    audio.write_text(folder / f"{key}.json", json.dumps(values))
    return values


def podcast_episodes() -> list[dict]:
    rows = [{**row, "show": "teen-taal", "show_title": "Teen Taal", "language": "hi"} for row in episodes()]
    for meta_path in sorted(podcast_root().glob("*/*/episode.info.json")):
        work = meta_path.parent
        show = work.parent.name
        if show == "teen-taal":
            continue
        try:
            podcast_dir(show, work.name)
        except KeyError:
            continue
        meta = _json(meta_path, {}) or {}
        rows.append({**info(work), "show": show, "show_title": meta.get("show_title") or show.replace("-", " ").title(),
                     "language": meta.get("language"), "draft_languages": meta.get("draft_languages", ["en"]),
                     "items": len(_inventory(work)),
                     "drafts": len(_review_folders(work / "claude"))})
    return rows


def podcast_stories(query: str = "", show: str = "", kind: str = "", review: str = "", region: str = "",
                    offset: int = 0) -> dict:
    query, region = query.strip().casefold(), region.strip().casefold()
    rows = []
    for episode in podcast_episodes():
        if show and show != episode["show"]:
            continue
        work = podcast_dir(episode["show"], episode["id"])
        folders = tt.find_folders(work / "claude")
        drafts = tt.draft_folders(folders)
        _, in_collection = collection_index(work / "claude")
        for item in _inventory(work):
            if kind and kind != item.get("type"):
                continue
            location = str(item.get("region") or "")
            if region and region not in location.casefold():
                continue
            text = " ".join(str(item.get(k) or "") for k in ("title_en", "title_hi", "teller", "writer",
                                                            "gist_en", "gist_hi", "id", "region")).casefold()
            if query not in text:
                continue
            folder = drafts.get(item["id"])
            state = tt.review_state(work, folder) if folder else "extracted"
            if review and review != state:
                continue
            rows.append({**item, "episode": episode["id"], "episode_title": episode["title"],
                         "show": episode["show"], "show_title": episode["show_title"], "review": state,
                         "status": status(item, folder, in_collection)})
    rows.sort(key=lambda row: (row["review"] not in ("reviewed", "review_recorded"), -(row.get("worth") or 0)))
    return {"results": rows[offset:offset + 50], "total": len(rows)}



THUMB_URL = "https://i.ytimg.com/vi/{id}/hqdefault.jpg"  # YouTube's own still of the episode (480x360)


def thumbnail(ident: str) -> Path:
    """The episode's YouTube thumbnail, fetched once into claude/thumbnail.jpg (the folder name is the video id).
    KeyError when it can't be had (no network, private video): the UI then shows a blank box."""
    from urllib.request import urlopen

    path = work_dir(ident) / "claude" / "thumbnail.jpg"
    if path.is_file():
        return path
    try:
        with urlopen(THUMB_URL.format(id=ident), timeout=10) as response:  # noqa: S310 (fixed https host)
            data = response.read()
    except OSError:
        raise KeyError(ident) from None
    if not data.startswith(b"\xff\xd8"):
        raise KeyError(ident)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _inventory(work: Path) -> list[dict]:
    for name in ("inventory.final.json", "inventory.json"):
        data = _json(work / "claude" / name)
        if data and isinstance(data.get("items"), list):
            return data["items"]
    return []


def info(work: Path) -> dict:
    """Title, link, code (e185) and number: claude/episode.json, else episode.info.json and the inventory ids."""
    meta = _json(work / "episode.info.json", {}) or {}
    saved = _json(work / "claude" / "episode.json", {}) or {}
    items = _inventory(work)
    code = saved.get("code") or meta.get("code") or (items[0]["id"].split("-")[0] if items else "")
    number = saved.get("number") or (int(code[1:]) if code[1:].isdigit() else None)
    return {"id": work.name, "title": saved.get("title") or meta.get("title") or work.name,
            "url": saved.get("url") or meta.get("webpage_url") or f"https://www.youtube.com/watch?v={work.name}",
            "code": code, "number": number}


def _review_folders(editorial: Path) -> list[Path]:
    folders = tt.find_folders(editorial) if (editorial / "items").is_dir() else {}
    drafts = {f for f in folders.values() if (f / "story.en.md").is_file()}
    for kind in ("anecdotes", "thoughts"):
        drafts |= {f for f in (editorial / kind).glob("*/") if (f / "story.en.md").is_file()}
    return sorted(drafts)


def _done(work: Path, stage: str) -> bool:
    editorial = work / "claude"
    items = _inventory(work)
    if stage == "prepare":
        return tt.ready(work / "transcript.labeled.txt")
    if stage == "second-pass":
        return (work / "tx-merged" / "transcript.json").is_file()
    if stage == "extract":
        return bool(items)
    if stage == "repair":  # done when repaired, or when the inventory flags nothing to repair
        return any((editorial / "repaired").glob("*.txt")) or (
            bool(items) and not any(i.get("untranscribed") or i.get("garbled") for i in items))
    if stage == "slices":
        folders = tt.find_folders(editorial) if (editorial / "items").is_dir() else {}
        return bool(items) and all(i["id"] in folders and (folders[i["id"]] / tt.RAW).is_file() for i in items)
    if stage == "check":
        return (editorial / "inventory.final.json").is_file()
    if stage == "drafts":
        return any(f.parent.name == "items" for f in _review_folders(editorial))
    if stage == "short":
        return (editorial / "anecdotes" / "selection.json").is_file()
    if stage == "collections":
        hosts = _json(editorial / "anecdotes" / "selection.json", {}) or {}
        return all((editorial / "anecdotes" / h / "story.en.md").is_file() for h in hosts)
    if stage == "review":
        drafts = _review_folders(editorial)
        return bool(drafts) and all(tt.review_state(work, f) in ("reviewed", "review_recorded") for f in drafts)
    if stage == "finish":
        return (editorial / "index.md").is_file() and not tt.bundle_gaps(work)
    raise ValueError(stage)


def stages(work: Path, show: str = "teen-taal") -> list[dict]:
    """done / skipped (a later stage is done: E20 predates some stages) / next / todo."""
    steps = STAGES if show == "teen-taal" else (
        ("prepare", "Download and transcribe", "local", "gpu"),
        *(step for step in STAGES if step[0] in OTHER_SHOWS),
    )
    done = [_done(work, s[0]) for s in steps]
    out, next_found = [], False
    for i, (ident, label, kind, extra) in enumerate(steps):
        if done[i]:
            state = "done"
        elif any(done[i + 1:]) and ident != "finish":
            state = "skipped"
        elif not next_found:
            state, next_found = "next", True
        else:
            state = "todo"
        out.append({"id": ident, "label": label, "kind": kind, "model": extra if kind == "agent" else "",
                    "gpu": extra == "gpu", "state": state})
    return out


def run_state(work: Path) -> dict | None:
    return _json(work / "claude" / "run.json")


def host_names() -> list[str]:
    """The show's hosts, from hosts.json (the voice hints)."""
    data = _json(tt.data_root() / "hosts.json", {}) or {}
    return list((data.get("hosts") or {}) if isinstance(data, dict) else [])


def host_cast() -> dict:
    """{host: character id} for drawing the hosts (data_root/hosts_cast.json): ORIGINAL stand-in characters made
    from a description in Character Studio, never a likeness of the real people (no photos)."""
    saved = _json(tt.data_root() / "hosts_cast.json", {}) or {}
    return {host: saved[host] for host in host_names() if isinstance(saved, dict) and saved.get(host)}


def set_host_cast(mapping: dict) -> dict:
    from ..create import cast

    hosts = host_names()
    clean = {}
    for host, ident in (mapping or {}).items():
        if host not in hosts:
            raise ValueError(f"Unknown host: {host}")
        if ident:
            member = cast.get(str(ident))  # KeyError for an unknown character
            if not member.design or not member.images:
                raise ValueError(f"{member.name} is not a design character")
            clean[host] = member.id
    path = tt.data_root() / "hosts_cast.json"
    path.write_text(json.dumps(clean, indent=1, ensure_ascii=False), encoding="utf-8")
    return host_cast()


def episodes() -> list[dict]:
    out = []
    if not root().is_dir():
        return out
    for work in sorted(p for p in root().iterdir() if p.is_dir() and SAFE.match(p.name) and not p.name.startswith(
            (".", "_"))):
        if not ((work / "episode.info.json").is_file() or (work / "claude").is_dir()):
            continue
        st = stages(work)
        items = _inventory(work)
        out.append({**info(work), "items": len(items),
                    "drafts": len(_review_folders(work / "claude")),
                    "done": sum(s["state"] in ("done", "skipped") for s in st), "stages": len(st),
                    "next": next((s["label"] for s in st if s["state"] == "next"), None),
                    "running": (run_state(work) or {}).get("state") in ("queued", "running"),
                    "updated": max((f.stat().st_mtime for f in (work / "progress.md", work / "claude")
                                    if f.exists()), default=None)})
    return sorted(out, key=lambda e: (e["number"] is None, e["number"] or 0))


def _files(folder: Path, editorial: Path) -> list[str]:
    return sorted(str(p.relative_to(editorial)) for p in folder.glob("*") if p.suffix in READABLE and p.is_file())


def collection_index(editorial: Path) -> tuple[list[dict], dict[str, str]]:
    collections = []
    in_collection = {}
    for kind in ("anecdotes", "thoughts"):
        for folder in sorted((editorial / kind).glob("*/")):
            if not tt.ready(folder / "story.en.md"):
                continue
            collections.append({"kind": kind, "host": folder.name, "files": _files(folder, editorial)})
            additions = folder / "additions.md"
            coverage = additions.read_text(encoding="utf-8").splitlines() if tt.ready(additions) else []
            line = next((line for line in coverage if line.lstrip("*").startswith("Covers:")), "")
            for item_id in re.findall(r"\be\d+-\d+\b", line):
                in_collection.setdefault(item_id, folder.name)
    return collections, in_collection


def detail(ident: str, show: str = "teen-taal") -> dict:
    work = podcast_dir(show, ident)
    editorial = work / "claude"
    items = _inventory(work)
    folders = tt.find_folders(editorial) if (editorial / "items").is_dir() else {}
    drafts = tt.draft_folders(folders)
    shortlist = (_json(editorial / "shortlist.json", {}) or {}).get("selected", [])
    collections, in_collection = collection_index(editorial)
    out_items = []
    for item in items:
        folder = folders.get(item["id"])
        draft = drafts.get(item["id"])
        files = _files(folder, editorial) if folder else []
        if draft is not None and draft != folder:
            files.extend(path for path in _files(draft, editorial) if Path(path).name in tt.DRAFT_FILES + V2_FILES)
        out_items.append({k: item.get(k) for k in ("id", "type", "teller", "writer", "title_en", "title_hi", "spans",
                                                    "reply_span", "gist_en", "worth", "completeness", "missing")}
                         | {"folder": folder.name if folder else None,
                            "files": files,
                            "outcomes": _json(editorial / "outcomes" / f'{item["id"]}.json', {}) or {},
                            "shortlisted": item["id"] in shortlist,
                            "region": item.get("region"),
                            "review": tt.review_state(work, draft) if draft else "extracted",
                            "status": status(item, draft, in_collection)})
    progress = (editorial / "progress.md")
    texts = {name: (editorial / name).read_text(encoding="utf-8") if (editorial / name).is_file() else ""
             for name in ("audio-checks.md", "review-summary.md", "shortlist.md")}
    meta = _json(work / "episode.info.json", {}) or {}
    try:
        source = audio.find_audio(work)
        has_audio = show == "teen-taal" or source.resolve().is_relative_to(work.resolve())
    except FileNotFoundError:
        has_audio = False
    return {**info(work), "show": show, "show_title": ("Teen Taal" if show == "teen-taal" else
                                                      meta.get("show_title") or show.replace("-", " ").title()),
            "language": "hi" if show == "teen-taal" else meta.get("language"),
            "has_audio": has_audio,
            "stages": stages(work, show),
            "draft_languages": meta.get("draft_languages", ["hi", "en"] if show == "teen-taal" else ["en"]),
            "run": run_state(work),
            "progress": progress.read_text(encoding="utf-8").splitlines() if progress.is_file() else [],
            "items": out_items, "shortlist": shortlist, "collections": collections, "texts": texts,
            "listening": _json(editorial / "listening.json", {}) or {}}


def status(item: dict, folder: Path | None, in_collection: dict) -> dict:
    """story (has a Medium story) | collection (in a host's collection) | possible (worth >= 3, not written yet) |
    thin (worth <= 2: too short or slight for a story of its own)."""
    if folder and (folder / "story.en.md").is_file():
        return {"kind": "story"}
    if item["id"] in in_collection:
        return {"kind": "collection", "host": in_collection[item["id"]]}
    return {"kind": "possible" if (item.get("worth") or 0) >= 3 else "thin"}


def read_file(ident: str, rel: str, show: str = "teen-taal") -> str:
    """One file of the editorial bundle: claude/<safe parts>, .md/.txt/.json only."""
    editorial = podcast_dir(show, ident) / "claude"
    parts = Path(rel).parts
    if not parts or len(parts) > 3 or any(not SAFE.match(p) or p.startswith(".") for p in parts):
        raise ValueError("not a bundle file")
    path = editorial.joinpath(*parts)
    if path.suffix not in READABLE or not path.resolve().is_relative_to(editorial.resolve()) or not path.is_file():
        raise KeyError(rel)
    return path.read_text(encoding="utf-8")


def search(query: str, limit: int = 100) -> list[dict]:
    q = query.casefold().strip()
    if not q:
        return []
    out = []
    for episode in episodes():
        work = root() / episode["id"]
        folders = tt.find_folders(work / "claude") if (work / "claude" / "items").is_dir() else {}
        for item in _inventory(work):
            text = " ".join(str(item.get(k) or "") for k in ("title_en", "title_hi", "teller", "writer", "type",
                                                             "gist_en", "id")).casefold()
            if q in text:
                folder = folders.get(item["id"])
                out.append({"episode": episode["id"], "number": episode["number"], "id": item["id"],
                            "type": item["type"], "teller": item.get("teller"), "writer": item.get("writer"),
                            "title_en": item.get("title_en"), "title_hi": item.get("title_hi"),
                            "worth": item.get("worth"), "folder": folder.name if folder else None})
    out.sort(key=lambda r: -(r["worth"] or 0))
    return out[:limit]


ITEM_ID = tt.ITEM_ID  # one rule for every show (e185-07, zk-03)


TEEN_TAAL_HOSTS = "Hosts said on air: Kamlesh (Taau), Kuldeep (Sardar), Asif (Khancha)."
TEEN_TAAL_SPEAKERS = "Speaker names are voice hints (Taau = Kamlesh, Sardar = Kuldeep, Khancha = Asif)."
UNKNOWN_SPEAKERS = ('Speaker names are voice hints where present; "?" = unknown: tell the speakers apart by content '
                    "(the show brief says how).")


def show_words(work: Path, show: str, meta: dict) -> dict:
    """What a stage prompt says about the show: the episode's name, language, hosts and which brief to read."""
    if show == "teen-taal":
        return {"episode": f"Teen Taal Season 2 Episode {meta['number'] or '?'}", "language": "Hindi",
                "hosts": TEEN_TAAL_HOSTS, "speaker_note": TEEN_TAAL_SPEAKERS,
                "show_brief": f"{REPO}/docs/teen-taal/brief/00-show.md"}
    saved = _json(work / "episode.info.json", {}) or {}
    show_title = saved.get("show_title") or show.replace("-", " ").title()
    guest = f" Guest: {saved['guest']}." if saved.get("guest") else ""
    brief = work.parent / "show.md"
    return {"episode": f"{show_title}: {meta['title']}",
            "language": "English" if saved.get("language") == "en" else "Hindi",
            "hosts": f"Hosts and guests: see the show brief.{guest}", "speaker_note": UNKNOWN_SPEAKERS,
            "show_brief": f"{brief.resolve()} (the show brief, read INSTEAD of the Teen Taal part of "
                          f"{REPO}/docs/teen-taal/brief/00-show.md, whose input-file and ground rules still apply)"}


def prompt(ident: str, stage: str, items: list[str] | None = None, show: str = "teen-taal") -> dict:
    """The agent prompt for a stage, or stage "write" = Medium stories for the chosen items."""
    if stage == "write":
        if not items or len(items) > 20 or not all(ITEM_ID.fullmatch(i) for i in items):
            raise ValueError("choose 1-20 items")
    elif stage not in AGENT:
        raise ValueError(f"{stage} is not an agent stage")
    work = podcast_dir(show, ident)
    meta = info(work)
    template = (PROMPTS / f"{stage}.md").read_text(encoding="utf-8")
    model = "Opus" if stage == "write" else next(s[3] for s in STAGES if s[0] == stage)
    return {"stage": stage, "model": model, "text": template.format(
        folder=str(work.resolve()), repo=str(REPO), code=meta["code"] or f"e{meta['number'] or ''}",
        number=meta["number"] or "?", url=meta["url"], items=", ".join(items or []), code_folder=work.name,
        **show_words(work, show, meta))}


# ------------------------------------------------------------------ new episodes and local runs

def feed_episodes(url: str) -> dict:
    """A show's RSS feed: its title, language and newest episodes with audio, each marked when already imported."""
    feed = podcast_feed.episodes(url)
    have = {p.parent.name for p in podcast_root().glob("*/rss-*/episode.info.json")}
    for row in feed["episodes"]:
        row["imported"] = row["id"] in have
    return feed


def youtube_id(url: str) -> str:
    match = YOUTUBE_ID.search(url or "")
    if not match:
        raise ValueError("Paste a YouTube link to the episode")
    return match.group(1)


def create(url: str, number: int) -> str:
    """A new episode folder with claude/episode.json; prepare (download etc.) runs as a background stage."""
    if not isinstance(number, int) or not 1 <= number <= 9999:
        raise ValueError("episode number 1-9999")
    ident = youtube_id(url)
    work = root() / ident
    (work / "claude").mkdir(parents=True, exist_ok=True)
    saved = _json(work / "claude" / "episode.json", {}) or {}
    audio.write_text(work / "claude" / "episode.json", json.dumps(
        {**saved, "url": f"https://www.youtube.com/watch?v={ident}", "number": number, "code": f"e{number}"}) + "\n")
    return ident


def _record(work: Path, **fields) -> dict:
    state = {**(run_state(work) or {}), **fields, "at": time.time()}
    audio.write_text(work / "claude" / "run.json", json.dumps(state, ensure_ascii=False))
    return state


def recover_interrupted() -> None:
    """A fresh server queue cannot contain a stage left in a saved active state."""
    for work in [*root().glob("*/"), *(p.parent for p in podcast_root().glob("*/*/episode.info.json")
                                      if p.parent.parent.name != "teen-taal")]:
        if work.is_symlink() or (work / "claude").is_symlink():
            continue
        if (run_state(work) or {}).get("state") in ("queued", "running"):
            _record(work, state="interrupted", error="Interrupted by server restart. Run the stage again.")


def queued(ident: str, stage: str, show: str = "teen-taal") -> dict:
    if stage not in (LOCAL if show == "teen-taal" else LOCAL & (OTHER_SHOWS | {"prepare"})):
        raise ValueError(f"{stage} is not a local stage")
    work = podcast_dir(show, ident)
    if (run_state(work) or {}).get("state") in ("queued", "running"):
        raise RuntimeError("a stage is already queued or running for this episode")
    return _record(work, stage=stage, state="queued", log=[], error=None)


def stopped(ident: str, show: str = "teen-taal") -> None:
    _record(podcast_dir(show, ident), state="stopped")


def run(ident: str, stage: str, show: str = "teen-taal") -> None:
    """Run one local stage (in the background queue; the caller holds GPU_LOCK for GPU stages)."""
    work = podcast_dir(show, ident)
    log: list[str] = []

    def sink(message: str) -> None:
        log.append(str(message))
        _record(work, log=log[-60:])

    token = audio.SINK.set(sink)
    _record(work, state="running", log=[])
    try:
        meta = info(work)
        hosts = root() / "hosts.json"
        if stage == "prepare":
            source = (_json(work / "episode.info.json", {}) or {}).get("audio_url") or meta["url"]
            audio.prepare(work, source, hosts if show == "teen-taal" else None)
            if show == "teen-taal":
                audio.second_pass(work)
                audio.prepare(work, None, hosts, rebuild=True)
        elif stage == "second-pass":
            audio.second_pass(work)
            audio.prepare(work, None, hosts, rebuild=True)
        elif stage == "repair":
            items = [i for i in _inventory(work) if i.get("untranscribed") or i.get("garbled")]
            audio.repair(work, items, 5.0, False)
        elif stage == "slices":
            count, _ = tt.output_slices(work, None)
            sink(f"{count} raw.txt written")
        elif stage == "short":
            sink(f"selected {tt.load_json(tt.output_short_selection(work))}")
        elif stage == "finish":
            sink(f"archived {tt.output_archives(work)} items")
            tt.output_index(work)
            if show == "teen-taal":
                tt.output_catalog(root())
            tt.output_catalog(tt.podcast_root())
            gaps = tt.bundle_gaps(work)
            sink("bundle complete" if not gaps else "still missing: " + "; ".join(gaps[:10]))
        else:
            raise ValueError(stage)
        _record(work, state="done", log=log[-60:])
    except Exception as e:  # recorded for the screen; the queue keeps going
        _record(work, state="failed", error=str(e)[:500], log=log[-60:])
        raise
    finally:
        audio.SINK.reset(token)


def clip_path(ident: str, start: int, end: int, show: str = "teen-taal") -> Path:
    """A wav of the episode between start and end (≤ MAX_CLIP s), cached in claude/audio-clips/."""
    if start < 0 or end <= start or end - start > MAX_CLIP:
        raise ValueError(f"a range of up to {MAX_CLIP} s")
    work = podcast_dir(show, ident)
    out = work / "claude" / "audio-clips" / f"{start}-{end}.wav"
    if show != "teen-taal" and not out.resolve().is_relative_to(work.resolve()):
        raise KeyError(ident)
    if not out.is_file():
        try:
            source = audio.find_audio(work)
        except FileNotFoundError:
            raise KeyError(ident) from None
        if show != "teen-taal" and not source.resolve().is_relative_to(work.resolve()):
            raise KeyError(ident)
        audio.clip(source, start, end, out)
    return out


def set_listening(ident: str, key: str, done: bool, note: str = "", show: str = "teen-taal") -> dict:
    """Your ear checks: claude/listening.json {key: {done, note, at}}."""
    if not key or len(key) > 200 or len(note) > 1000:
        raise ValueError("key ≤ 200 and note ≤ 1000 characters")
    path = podcast_dir(show, ident) / "claude" / "listening.json"
    data = _json(path, {}) or {}
    data[key] = {"done": bool(done), "note": note, "at": time.time()}
    audio.write_text(path, json.dumps(data, ensure_ascii=False, indent=1))
    return data
