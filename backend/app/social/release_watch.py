"""Release Watch: a daily AI release one-pager (1080x1350, + up to 3 detail pages) hosted by a design character
(GPU Uncle), from research done OUTSIDE the app.

ClipForge stays local: the online research is run by Claude Code (/release-watch skill) or Codex, following
docs/release-watch-research.md, and lands as one JSON file per post in data/release_watch/inbox/. This module only
checks and draws it:
- check(item) → problems. Errors block drawing: every source must be an approved official page (app/
  release_sources.json, prefix match), every stat / detail point / laptop verdict carries a source and a verbatim
  evidence quote, and every number it shows must appear in that quote; numbers in the host's line, "why" and the hype
  check must appear in some evidence. Lengths are refused, never cut (the researcher fixes them).
- render() → page_1.png (the one-pager: header, host + speech bubble, What's new tiles, Why should you care, Hype
  check, Will it run on my laptop?, source footer) + page_2..4 for the item's detail pages. Host = showcase.
  host_image (the design's own cut-out, LivePortrait face when installed).
- caption = the researcher's hook/body + the laptop verdict + the sources + ≤ 5 hashtags.
State (episode number, status queued → rendered → published | skipped, url) in data/release_watch/state.json.
`python -m app.social.release_watch --check FILE` / `--covered` are what the research procedure runs.
"""
import argparse
import json
import math
import re
import sys
import threading
import time
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..clips import carousel, emoji
from ..clips.content import IG_MAX_HASHTAGS, norm_tags
from ..config import settings
from ..create import poses
from ..files import atomic_output
from ..pipeline import fonts
from . import comic_posters, poster_design, showcase

W, H, M = 1080, 1350, 40
SOURCES = Path(__file__).resolve().parent / "release_sources.json"
SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9.\-]{2,80}$")
KINDS = {"model": "MODEL ALERT", "agents": "AGENT NEWS", "tool": "NEW TOOL", "update": "BIG UPDATE"}  # header tag
TIERS = (8, 12, 16, 24, 48)  # GPU memory (GB) of common local setups: the GPU check shows which ones fit
BITS = {16: (), 8: ("fp8", "int8", "8-bit", "8bit", "q8"),  # lowest official precision → words an evidence quote
        4: ("4-bit", "4bit", "int4", "nf4", "fp4", "gguf", "awq", "gptq", "q4", "mlx")}  # must use to back it
OVERHEAD = 1.2  # weights × 1.2 ≈ GPU memory to run (cache, activations): an estimate, labelled as one
HYPE = ("solid", "mixed", "unproven")
ICONS = {"speed": "⚡", "image": "🖼", "video": "🎬", "audio": "🎧", "voice": "🗣", "cost": "💰", "context": "📚",
         "memory": "💾", "size": "🧠", "open": "🔓", "licence": "📜", "benchmark": "📊", "agent": "🤖", "tool": "🛠",
         "code": "💻", "language": "🌐", "accuracy": "🎯", "date": "📅", "gpu": "🖥", "search": "🔎", "safety": "🛡"}
# "The clever bit": one small illustrative diagram per post (drawn by rule, fixed words, never numbers)
DIAGRAMS = ("experts", "quantize", "reasoning", "context", "agent", "embedding", "decision", "robotics", "diffusion",
            "distill", "multimodal")
# what GPU Uncle holds up (a colour emoji beside him; "head" props float by his head)
PROPS = {"magnifier": ("🔍", "hand"), "calculator": ("🧮", "hand"), "money": ("💸", "hand"), "party": ("🎉", "hand"),
         "sleep": ("💤", "head"), "remote": ("🕹", "hand"), "shrink": ("🤏", "hand"), "fire": ("🔥", "hand"),
         "idea": ("💡", "head"), "warning": ("⚠", "hand"), "trophy": ("🏆", "hand"), "rocket": ("🚀", "hand")}
LIMITS = {"title": 40, "maker": 40, "headline": 48, "quote": 90, "stat_value": 8, "stat_label": 16, "why": 90,
          "hype": 90, "local_text": 45, "clever": 90, "page_title": 40, "point": 140, "aside": 90, "exchange": 110,
          "evidence": 400, "hook": 125, "body": 600}
MAX_AGE_DAYS = 14  # an item / a backlog candidate older than this is no longer news
SAME_MAKER_DAYS = 2  # a warning: the same maker posted this recently
SHORTLIST_MAX = 6  # candidates the agent may add per run (it asks you to pick one)
CANDIDATE_LIMITS = {"title": 60, "maker": 40, "pitch": 140}
# The areas every research run sweeps (docs/release-watch-research.md step 2); each candidate names its lane
LANES = {"llm": "LLMs", "agents": "Agents & coding agents", "image_video": "Image & video",
         "voice_music": "Voice, speech & music", "embedding_vision": "Embeddings, vision & multimodal",
         "local_tools": "Local AI & dev tools", "platform": "Prices, limits & platform updates"}
SCORE_MAX = 14  # the priority rubric's total (step 2)
STATUSES = ("queued", "rendered", "published", "skipped")
DEFAULT_SERIES = {"name": "GPU Uncle", "host": "gpu-uncle", "tagline": "Follow for daily AI bytes",
                  "signature": "Less hype. More bytes.", "gpu_test": "GPU check"}
# the host's face per release (item "reaction"): expressions.PRESETS / showcase.HOST_FACES names
REACTIONS = {"excited": "laugh", "happy": "happy", "shocked": "surprised", "sly": "wink", "suspicious": "suspicious",
             "unimpressed": "unimpressed", "confused": "confused", "sleepy": "sleepy"}
DEFAULT_REACTION = {"model": "shocked", "agents": "excited", "tool": "happy", "update": "happy"}
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
SCALED = re.compile(r"(\d+(?:[.,]\d+)*)(?:\s*(thousand|million|billion|trillion|[kmbt])(?![a-z]))?", re.I)
MULTIPLIER = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9, "t": 1e12,
              "trillion": 1e12}
ROUNDING = 0.05  # "1M" may stand for 1,048,576: a scaled number within 5 % of one in the quote

_lock = threading.Lock()


# ------------------------------------------------------------------ files

def folder() -> Path:
    return settings.data_dir / "release_watch"


def inbox() -> Path:
    return folder() / "inbox"


def post_dir(ident: str) -> Path:
    return folder() / "posts" / ident


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path) as staged:
        staged.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


MAX_SIDEKICKS = 2
EXCHANGE_LINES = (2, 4)


def series() -> dict:
    return {**DEFAULT_SERIES, **_read(folder() / "series.json", {})}


def save_series(patch: dict) -> dict:
    current = _read(folder() / "series.json", {})
    for key in ("name", "host", "tagline", "signature", "gpu_test"):
        if patch.get(key) is not None:
            current[key] = re.sub(r"\s+", " ", str(patch[key])).strip()[:60]
    if current.get("host"):
        showcase.host_member(current["host"])  # a design character, else KeyError / ValueError
    if patch.get("sidekicks") is not None:  # ≤ 2 regulars beside the host (the exchange page)
        kicks = [str(k) for k in patch["sidekicks"] if str(k) and str(k) != current.get("host", DEFAULT_SERIES["host"])]
        kicks = list(dict.fromkeys(kicks))[:MAX_SIDEKICKS]
        for kick in kicks:
            showcase.host_member(kick)
        current["sidekicks"] = kicks
    _write(folder() / "series.json", current)
    return series()


def _state() -> dict:
    return _read(folder() / "state.json", {"items": {}})


def _store(ident: str, **fields) -> dict:
    with _lock:
        state = _state()
        state["items"].setdefault(ident, {}).update(fields)
        _write(folder() / "state.json", state)
        return state["items"][ident]


def publishers() -> list[dict]:
    return json.loads(SOURCES.read_text(encoding="utf-8"))["publishers"]


def publisher_of(url: str) -> str | None:
    """The approved publisher of an official page, None for anything else."""
    bare = re.sub(r"^https?://(www\.)?", "", str(url or "").strip(), flags=re.I)
    if bare == str(url or "").strip() or not bare:
        return None  # not an http(s) link
    for publisher in publishers():
        if any(bare.lower().startswith(prefix.lower()) for prefix in publisher["prefixes"]):
            return publisher["name"]
    return None


# ------------------------------------------------------------------ checking

def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(str(text or ""))}


def _values(text: str) -> list[tuple[str, float, bool]]:
    """(digits, value, scaled?) for every number: "1M" → ("1", 1e6, True), "1,048,576" → ("1048576", 1048576, False)."""
    found = []
    for digits, unit in SCALED.findall(str(text or "")):
        raw = digits.replace(",", "")
        try:
            value = float(raw)
        except ValueError:
            continue
        found.append((raw, value * MULTIPLIER.get(unit.lower(), 1) if unit else value, bool(unit)))
    return found


def unsupported(shown: str, evidence: str) -> set[str]:
    """Numbers in `shown` that the evidence does not give: the same digits, or a rounded "1M" / "35 billion" within
    ROUNDING of a number the quote has (1,048,576 → 1M, 35B → 35 billion)."""
    quoted = _values(evidence)
    digits = {raw for raw, _, _ in quoted}
    missing = set()
    for raw, value, scaled in _values(shown):
        if raw in digits:
            continue
        if scaled and any(v and abs(value - v) <= ROUNDING * v for _, v, _ in quoted):
            continue
        missing.add(raw)
    return missing


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _positive(value, most: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= most


def _num(value) -> str:
    return f"{value:g}"


def _drop_gb(text: str, allowed: set) -> str:
    """text without the "N GB" GPU sizes the GPU check itself supplies (card sizes, the computed need): only with
    the unit, so "12 experts" is still checked against the quotes."""
    return re.sub(r"(\d+)\s*GB\b", lambda m: "" if int(m.group(1)) in allowed else m.group(0), text, flags=re.I)


def need_gb(local: dict) -> int | None:
    """Minimum GPU memory in GB: the maker's own figure, else total parameters × bits / 8 × OVERHEAD, rounded up.
    None = API only (or not enough to say)."""
    if not isinstance(local, dict) or local.get("weights") != "open":
        return None
    if _positive(local.get("vram_gb"), 1000):
        return math.ceil(local["vram_gb"])
    if _positive(local.get("params_b"), 5000) and local.get("bits") in BITS:
        return max(1, math.ceil(local["params_b"] * local["bits"] / 8 * OVERHEAD))
    return None


def fits(local: dict) -> list[int]:
    """The common card sizes (TIERS) the item fits on."""
    need = need_gb(local)
    return [tier for tier in TIERS if need is not None and need <= tier]


def gpu_summary(local: dict) -> str:
    """One line: "Needs about 21 GB of GPU memory at 4-bit (estimate). Fits 24 GB and 48 GB cards." """
    need = need_gb(local)
    if local.get("weights") == "api":
        return "API only: nothing to download."
    if need is None:
        return ""
    how = "(the maker's figure)" if _positive(local.get("vram_gb"), 1000) else f"at {local['bits']}-bit (estimate)"
    cards = fits(local)
    where = (f"Fits {' and '.join(f'{t} GB' for t in cards)} cards." if len(cards) <= 2 else
             f"Fits {cards[0]} GB cards and up.") if cards else f"More than {TIERS[-1]} GB: a server job."
    return f"Needs about {need} GB of GPU memory {how}. {where}"


def same_title(title) -> str:
    """"Qwen4-35B-A3B" and "Qwen 4 35B A3B" are the same release."""
    return re.sub(r"[^a-z0-9]", "", str(title or "").lower())


def same_url(url) -> str:
    bare = re.sub(r"^https?://(www\.)?", "", str(url or "").strip().lower())
    return re.split(r"[?#]", bare)[0].rstrip("/")


def _primary(item: dict) -> str:
    sources = item.get("sources") if isinstance(item.get("sources"), list) else []
    first = sources[0] if sources and isinstance(sources[0], dict) else {}
    return same_url(first.get("url") or item.get("url"))


def repeat_of(item: dict, record: dict) -> str | None:
    """The field that makes item a repeat of a posted record: same title, or the same main official page."""
    if same_title(item.get("title")) and same_title(item.get("title")) == same_title(record.get("title")):
        return "title"
    primary = _primary(item)
    if primary and primary == same_url(record.get("url_source") or (record.get("sources") or [""])[0]):
        return "sources[0]"
    return None


def _posted_day(record: dict) -> date:
    return date.fromtimestamp(record.get("published_at") or 0)


def _days_ago(record: dict) -> int:
    return (date.today() - _posted_day(record)).days


# Release Watch is written in English (GPU Uncle's lines too). Two or more of these in one field = romanized Hindi.
HINGLISH = {"hai", "hain", "kya", "nahi", "nahin", "bhai", "yaar", "toh", "bhi", "abhi", "kar", "karta", "karti",
            "karo", "raha", "rahi", "mera", "meri", "mujhe", "aur", "pehle", "ab", "ki", "ka", "ke", "ko", "se", "mein",
            "chalayega", "accha", "matlab", "wala", "wali", "kursi", "nazar", "diya", "lekin", "sab", "kuch"}
SKIP_TEXT = {"sources", "evidence", "url", "id", "released", "researched_at", "researched_by", "maker", "title"}


def _written(value, field=""):
    """(field, text) for every line the reader sees; quotes from sources and names are left out."""
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, dict):
        for key, inner in value.items():
            if key not in SKIP_TEXT:
                yield from _written(inner, f"{field}.{key}" if field else key)
    elif isinstance(value, list):
        for k, inner in enumerate(value):
            yield from _written(inner, f"{field}[{k}]")


def check(item: dict, covered: dict[str, str] | None = None, history: list[dict] | None = None) -> list[dict]:
    """Problems with an item: [{level: error|warning, field, message}]. Errors block drawing. covered = other inbox
    items' titles; history = everything posted (a repeat of either is an error)."""
    problems: list[dict] = []

    def error(field: str, message: str) -> None:
        problems.append({"level": "error", "field": field, "message": message})

    def text(field: str, value, limit: int, required: bool = True) -> str:
        value = value if isinstance(value, str) else ""
        if required and not value.strip():
            error(field, "missing")
        elif len(value) > limit:
            error(field, f"{len(value)} characters, at most {limit}")
        return value

    if not isinstance(item, dict):
        return [{"level": "error", "field": "", "message": "not a JSON object"}]
    ident = str(item.get("id", ""))
    if not SAFE_ID.match(ident):
        error("id", "lowercase letters, digits, dots and dashes (3-80), e.g. 2026-12-07-gemma-4")
    if item.get("kind") not in KINDS:
        error("kind", f"one of {', '.join(KINDS)}")
    if item.get("pose") is not None and item.get("pose") != "none" and item.get("pose") not in poses.POSES:
        error("pose", f"one of {', '.join(poses.POSES)}, none (or leave it out)")
    if item.get("reaction") is not None and item.get("reaction") not in REACTIONS:
        error("reaction", f"one of {', '.join(REACTIONS)} (or leave it out)")
    if item.get("prop") is not None and item.get("prop") not in PROPS:
        error("prop", f"one of {', '.join(PROPS)} (or leave it out)")
    text("title", item.get("title"), LIMITS["title"])
    text("maker", item.get("maker"), LIMITS["maker"])
    sources = item.get("sources") if isinstance(item.get("sources"), list) else []
    if not 1 <= len(sources) <= 6:
        error("sources", "1-6 official sources")
    evidence_all: list[str] = []
    for k, source in enumerate(sources):
        url = source.get("url") if isinstance(source, dict) else None
        if not publisher_of(url):
            error(f"sources[{k}]", f"not an approved official source: {url!r} (app/social/release_sources.json)")

    def grounded(field: str, entry: dict, shown: str) -> None:
        index, evidence = entry.get("source"), entry.get("evidence")
        if not isinstance(index, int) or not 0 <= index < len(sources):
            error(field, "source must be the index of an entry in sources")
        if not isinstance(evidence, str) or len(evidence.strip()) < 8:
            error(field, "evidence must quote the source page word for word")
            return
        if len(evidence) > LIMITS["evidence"]:
            error(field, f"evidence over {LIMITS['evidence']} characters: quote just the sentence")
        evidence_all.append(evidence)
        missing = unsupported(shown, evidence)
        if missing:
            error(field, f"number(s) {', '.join(sorted(missing))} not in the evidence quote")

    stats = item.get("stats") if isinstance(item.get("stats"), list) else []
    if len(stats) != 3:
        error("stats", "exactly 3 stats")
    for k, stat in enumerate(stats):
        if not isinstance(stat, dict):
            error(f"stats[{k}]", "not an object")
            continue
        if stat.get("icon") not in ICONS:
            error(f"stats[{k}].icon", f"one of {', '.join(ICONS)}")
        value = text(f"stats[{k}].value", stat.get("value"), LIMITS["stat_value"])
        label = text(f"stats[{k}].label", stat.get("label"), LIMITS["stat_label"])
        grounded(f"stats[{k}]", stat, f"{value} {label}")
    local = item.get("local") if isinstance(item.get("local"), dict) else {}
    shown = text("local.text", local.get("text"), LIMITS["local_text"])
    gpu_ok = set(TIERS)  # "N GB" his lines, the GPU text and the caption may say: card sizes + the computed need
    if local.get("weights") not in ("open", "api"):
        error("local.weights", "open (downloadable weights) or api (API / app only)")
    elif local["weights"] == "open":
        vram, params, bits = local.get("vram_gb"), local.get("params_b"), local.get("bits")
        if vram is not None:
            if not _positive(vram, 1000):
                error("local.vram_gb", "the maker's stated GPU memory in GB, a number")
            else:
                shown += f" {_num(vram)} GB"  # stated by the maker: must be in the quote
        else:
            if not _positive(params, 5000):
                error("local.params_b", "TOTAL parameters in billions (every expert of a MoE), a number")
            else:
                shown += f" {_num(params)}B"  # the quote must give the parameter count
            if bits not in BITS:
                error("local.bits", "16, 8 or 4: the lowest precision the maker ships officially")
        if need_gb(local) and local.get("vram_gb") is None:
            gpu_ok.add(need_gb(local))
    grounded("local", local, _drop_gb(shown, gpu_ok - {local.get("vram_gb")}))
    clever = item.get("clever")
    if clever is not None:
        if not isinstance(clever, dict):
            error("clever", "an object: diagram, text, source, evidence")
        else:
            if clever.get("diagram") not in DIAGRAMS:
                error("clever.diagram", f"one of {', '.join(DIAGRAMS)}")
            grounded("clever", clever, text("clever.text", clever.get("text"), LIMITS["clever"]))
    pages = item.get("pages") if isinstance(item.get("pages"), list) else []
    asides: list[tuple] = []  # the host's optional line per detail page
    if len(pages) > 3:
        error("pages", "at most 3 detail pages")
    for p, page in enumerate(pages[:3]):
        if not isinstance(page, dict):
            error(f"pages[{p}]", "not an object")
            continue
        text(f"pages[{p}].title", page.get("title"), LIMITS["page_title"])
        asides.append((f"pages[{p}].aside", page.get("aside") or "", LIMITS["aside"], False))
        points = page.get("points") if isinstance(page.get("points"), list) else []
        if not 2 <= len(points) <= 4:
            error(f"pages[{p}].points", "2-4 points")
        for k, point in enumerate(points):
            if isinstance(point, dict):
                grounded(f"pages[{p}].points[{k}]", point,
                         text(f"pages[{p}].points[{k}].text", point.get("text"), LIMITS["point"]))
    exchange = item.get("exchange")
    if exchange is not None:  # a short back-and-forth with the series' regulars (extra last page)
        if not isinstance(exchange, list) or not EXCHANGE_LINES[0] <= len(exchange) <= EXCHANGE_LINES[1]:
            error("exchange", f"{EXCHANGE_LINES[0]}-{EXCHANGE_LINES[1]} lines")
            exchange = []
        kicks = series().get("sidekicks") or []
        for k, turn in enumerate(exchange):
            if not isinstance(turn, dict):
                error(f"exchange[{k}]", "an object: who, line")
                continue
            if turn.get("who") != "host" and turn.get("who") not in kicks:
                error(f"exchange[{k}].who", "host or one of the series' sidekicks: " + (", ".join(kicks) or
                                                                                    "none set in Series settings"))
            if turn.get("reaction") is not None and turn.get("reaction") not in REACTIONS:
                error(f"exchange[{k}].reaction", f"one of {', '.join(REACTIONS)}")
            asides.append((f"exchange[{k}].line", turn.get("line"), LIMITS["exchange"], True))
        if exchange and not any(isinstance(t, dict) and t.get("who") != "host" for t in exchange):
            error("exchange", "at least one line from a sidekick")
    hype = item.get("hype_check") if isinstance(item.get("hype_check"), dict) else {}
    if hype.get("level") not in HYPE:
        error("hype_check.level", f"one of {', '.join(HYPE)}")
    caption = item.get("caption") if isinstance(item.get("caption"), dict) else {}
    every = " ".join(evidence_all)
    bits = local.get("bits") if local.get("weights") == "open" and local.get("vram_gb") is None else None
    if BITS.get(bits) and not any(word in every.lower() for word in BITS[bits]):
        error("local.bits", f"no evidence quote shows an official {bits}-bit version ({', '.join(BITS[bits][:5])}…): "
                            "quote it, or use the precision the maker ships")
    for field, value, limit, required in (
            ("headline", item.get("headline"), LIMITS["headline"], True),
            ("quote", item.get("quote"), LIMITS["quote"], True), ("why", item.get("why"), LIMITS["why"], True),
            ("hype_check.text", hype.get("text"), LIMITS["hype"], True), *asides,
            ("caption.hook", caption.get("hook"), LIMITS["hook"], True),
            ("caption.body", caption.get("body"), LIMITS["body"], True)):
        invented = unsupported(_drop_gb(text(field, value, limit, required), gpu_ok), every)
        if invented:
            error(field, f"number(s) {', '.join(sorted(invented))} appear in no evidence quote")
    released, researched = _date(item.get("released")), _date(item.get("researched_at"))
    if released is None:
        error("released", "the release date, YYYY-MM-DD")
    if researched is None:
        error("researched_at", "the research date, YYYY-MM-DD")
    if released and researched and (researched - released).days > MAX_AGE_DAYS:
        problems.append({"level": "warning", "field": "released",
                         "message": f"released {(researched - released).days} days before the research"})
    if item.get("researched_by") not in ("claude-code", "codex"):
        problems.append({"level": "warning", "field": "researched_by", "message": "claude-code or codex"})
    if clever is None:
        problems.append({"level": "warning", "field": "clever",
                         "message": "no clever bit: say how it works when an official page explains it"})
    if covered and ident not in covered:
        title = same_title(item.get("title"))
        twin = next((other for other, name in covered.items() if same_title(name) == title), None)
        if twin:
            error("title", f"already covered by {twin}")
    for record in history if history is not None else []:
        if record.get("id") == ident:
            continue
        twin = repeat_of(item, record)
        if twin:
            error(twin, f"already posted: {record.get('title')} ({_posted_day(record)}, {record.get('id')})")
        elif record.get("maker") == item.get("maker") and _days_ago(record) <= SAME_MAKER_DAYS:
            problems.append({"level": "warning", "field": "maker", "message":
                             f"{record.get('maker')} was posted {_days_ago(record)} day(s) ago: vary the maker "
                             "if another story is as good"})
    problems += poster_design.check_poster(item, poster_design.quotes(item), unsupported)
    for field, value in _written(item):
        words = set(re.findall(r"[a-z]+", value.casefold())) & HINGLISH
        if len(words) >= 2:
            problems.append({"level": "error", "field": field, "message":
                             f"write it in English, not romanized Hindi ({', '.join(sorted(words))})"})
    return problems


# ------------------------------------------------------------------ catalog of posts

def items() -> list[dict]:
    """Every inbox item, newest first, with its problems (repeats of other items and of the posted history
    included), its fact review and state."""
    found, titles = [], {}
    for path in sorted(inbox().glob("*.json")):
        data = _read(path, None)
        if isinstance(data, dict):
            titles[str(data.get("id", path.stem))] = str(data.get("title", ""))
    state = _state()["items"]
    posted = history()
    for path in sorted(inbox().glob("*.json"), reverse=True):
        data = _read(path, None)
        ident = data.get("id", path.stem) if isinstance(data, dict) else path.stem
        if isinstance(data, dict) and ident != path.stem:
            problems = [{"level": "error", "field": "id", "message": f"the file must be named {ident}.json"}]
        else:
            problems = check(data, {k: v for k, v in titles.items() if k != ident}, posted)
        saved = {"status": "queued", "episode": None, "files": [], "caption": "", "url": "", "version": 0,
                 **state.get(ident, {})}
        found.append({"id": ident, "item": data if isinstance(data, dict) else None, "problems": problems,
                      "ok": not any(p["level"] == "error" for p in problems),
                      "review": review(data) if isinstance(data, dict) else [], **saved})
    return found


def get(ident: str) -> dict:
    for entry in items():
        if entry["id"] == ident:
            return entry
    raise KeyError(ident)


def covered() -> list[str]:
    """What the research must not repeat: everything posted (even when its inbox file is gone) + every inbox item."""
    lines = [f"posted {_posted_day(r)} · {r.get('title')} · {r.get('maker')} · {r.get('url_source', '')}"
             for r in history()]
    posted = {r.get("id") for r in history()}
    lines += [f"{entry['id']} · {(entry['item'] or {}).get('title', '?')} · {entry['status']}"
              for entry in items() if entry["id"] not in posted]
    return lines


# ------------------------------------------------------------------ what was posted (never repeated)

def _record(ident: str, item: dict, saved: dict) -> dict:
    sources = [s.get("url", "") for s in item.get("sources", []) if isinstance(s, dict)]
    return {"id": ident, "title": item.get("title", ""), "maker": item.get("maker", ""), "kind": item.get("kind", ""),
            "headline": item.get("headline", ""), "released": item.get("released", ""),
            "published_at": saved.get("published_at") or round(time.time()), "url": saved.get("url", ""),
            "episode": saved.get("episode"), "url_source": sources[0] if sources else "", "sources": sources}


def history() -> list[dict]:
    """Every post you marked posted, newest first: data/release_watch/history.json. Records stay when the inbox file
    or the pages are deleted. Posts marked before the history existed are added from state.json once."""
    with _lock:
        records = _read(folder() / "history.json", [])
        known = {r.get("id") for r in records}
        added = False
        for ident, saved in _state()["items"].items():
            if saved.get("status") == "published" and ident not in known:
                item = _read(inbox() / f"{ident}.json", None)
                if isinstance(item, dict):
                    records.append(_record(ident, item, saved))
                    added = True
        if added:
            _write(folder() / "history.json", records)
    return sorted(records, key=lambda r: r.get("published_at") or 0, reverse=True)


def _remember(ident: str, posted: bool) -> None:
    """Add / update (posted) or remove (marked not posted after all) an item's history record."""
    with _lock:
        records = [r for r in _read(folder() / "history.json", []) if r.get("id") != ident]
        if posted:
            item = _read(inbox() / f"{ident}.json", None)
            if isinstance(item, dict):
                records.append(_record(ident, item, _state()["items"].get(ident, {})))
        _write(folder() / "history.json", records)


# ------------------------------------------------------------------ the shortlist you pick from (backlog)

def check_candidate(candidate: dict, posted: list[dict] | None = None, taken: list[dict] | None = None) -> list[str]:
    """Problems with one shortlist entry (empty = fine)."""
    if not isinstance(candidate, dict):
        return ["not a JSON object"]
    problems = []
    for key, limit in CANDIDATE_LIMITS.items():
        value = candidate.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{key}: missing")
        elif len(value) > limit:
            problems.append(f"{key}: {len(value)} characters, at most {limit}")
    if candidate.get("kind") not in KINDS:
        problems.append(f"kind: one of {', '.join(KINDS)}")
    if candidate.get("lane") not in LANES:
        problems.append(f"lane: one of {', '.join(LANES)}")
    score = candidate.get("score")
    if not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= SCORE_MAX:
        problems.append(f"score: the priority rubric's points, 0-{SCORE_MAX}")
    released = _date(candidate.get("released"))
    if released is None:
        problems.append("released: YYYY-MM-DD")
    elif (date.today() - released).days > MAX_AGE_DAYS:
        problems.append(f"released: more than {MAX_AGE_DAYS} days ago, no longer news")
    if not publisher_of(candidate.get("url")):
        problems.append(f"url: not an approved official source: {candidate.get('url')!r}")
    for record in posted or []:
        if repeat_of(candidate, record):
            problems.append(f"already posted: {record.get('title')} ({_posted_day(record)})")
    for item in taken or []:
        if same_title(item.get("title")) == same_title(candidate.get("title")):
            problems.append(f"already in the inbox: {item.get('id')}")
    return problems


def candidates(include_closed: bool = False) -> list[dict]:
    """The backlog: releases the agent found that you did not pick yet. Fresh (≤ MAX_AGE_DAYS since release), not
    posted, not in the inbox; highest priority score first, then newest. include_closed adds dropped / taken /
    stale ones."""
    saved = _read(folder() / "candidates.json", [])
    posted = history()
    inboxed = [e["item"] for e in items() if e["item"]]
    shown = []
    for candidate in saved:
        released = _date(candidate.get("released"))
        state = candidate.get("status", "open")
        if any(same_title(i.get("title")) == same_title(candidate.get("title")) for i in inboxed):
            state = "taken"
        elif any(repeat_of(candidate, r) for r in posted):
            state = "posted"
        elif released is None or (date.today() - released).days > MAX_AGE_DAYS:
            state = "stale"
        if state == "open" or include_closed:
            shown.append({**candidate, "status": state})
    return sorted(shown, key=lambda c: (c.get("score") or 0, c.get("released") or ""), reverse=True)


def add_shortlist(entries: list, researched_by: str = "") -> tuple[list[dict], list[str]]:
    """The agent's shortlist → the backlog. Returns (added or refreshed, problems per refused entry)."""
    if not isinstance(entries, list) or not entries:
        return [], ["the shortlist must be a JSON list of candidates"]
    if len(entries) > SHORTLIST_MAX:
        return [], [f"at most {SHORTLIST_MAX} candidates per shortlist"]
    posted = history()
    taken = [e["item"] for e in items() if e["item"]]
    added, refused = [], []
    with _lock:
        saved = _read(folder() / "candidates.json", [])
        for k, entry in enumerate(entries):
            problems = check_candidate(entry, posted, taken)
            if problems:
                refused.append(f"[{k}] {entry.get('title') if isinstance(entry, dict) else ''}: " + "; ".join(problems))
                continue
            record = {key: str(entry[key]).strip() for key in ("title", "maker", "kind", "released", "url", "pitch",
                                                                   "lane")}
            record["score"] = entry["score"]
            record["cid"] = re.sub(r"[^a-z0-9]+", "-", record["title"].lower()).strip("-")[:60] or f"c{k}"
            old = next((c for c in saved if same_title(c.get("title")) == same_title(record["title"])), None)
            if old is not None:
                if old.get("status") == "dropped":
                    refused.append(f"[{k}] {record['title']}: you dropped it before")
                    continue
                old.update({**record, "cid": old.get("cid", record["cid"])})
                added.append(old)
            else:
                record.update(status="open", found_at=date.today().isoformat(), found_by=researched_by)
                saved.append(record)
                added.append(record)
        cutoff = date.today().toordinal() - 2 * MAX_AGE_DAYS  # forget long-gone candidates
        saved = [c for c in saved if (_date(c.get("released")) or date.today()).toordinal() >= cutoff]
        _write(folder() / "candidates.json", saved)
    return added, refused


def _words(text) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)*", str(text or "").lower())


def find_candidates(query: str) -> list[dict]:
    """Backlog candidates matching what the user typed: a backlog id ("molmo-3"), a model or product name ("Molmo 3",
    "nano banana"), a maker ("Ai2") or any mix. An exact id wins; else candidates holding every typed word (in the
    title, maker, id or link), best first; else those holding most of them."""
    query = str(query or "").strip()
    open_ones = candidates()
    exact = [c for c in open_ones if c["cid"] == query.lower()]
    if exact or not query:
        return exact
    asked = _words(query)
    if not asked:
        return []
    scored = []
    for c in open_ones:
        title = " ".join(_words(c.get("title")))
        have = set(_words(" ".join(str(c.get(k, "")) for k in ("title", "maker", "cid", "url"))))
        hits = sum(1 for w in asked if w in have or any(h.startswith(w) for h in have if len(w) >= 3))
        if hits:
            scored.append((hits == len(asked), " ".join(asked) in title, hits, c.get("score", 0), c))
    if not scored:
        return []
    scored.sort(key=lambda t: t[:4], reverse=True)
    full = [t[4] for t in scored if t[0]]
    if full:
        return full
    best = scored[0][2]
    return [t[4] for t in scored if t[2] == best and best * 2 >= len(asked)]


def set_candidate(cid: str, status: str) -> dict:
    if status not in ("open", "dropped"):
        raise ValueError("open or dropped")
    with _lock:
        saved = _read(folder() / "candidates.json", [])
        for candidate in saved:
            if candidate.get("cid") == cid:
                candidate["status"] = status
                _write(folder() / "candidates.json", saved)
                return candidate
    raise KeyError(cid)


# ------------------------------------------------------------------ how often you post

def cadence() -> dict:
    """Aim: one post a day at most, ideally every 1-3 days. next = research (go ahead) | post_waiting (an item is
    drawn or queued but not posted: post or skip it first) | done_today (you posted today)."""
    posted = history()
    last = posted[0] if posted else None
    waiting = [{"id": e["id"], "title": (e["item"] or {}).get("title", e["id"]), "status": e["status"]}
               for e in items() if e["status"] in ("queued", "rendered")]
    backlog = len(candidates())
    days = _days_ago(last) if last else None
    if days == 0:
        nxt, message = "done_today", "You posted today. Next research tomorrow."
    elif waiting:
        nxt = "post_waiting"
        message = f"{len(waiting)} item(s) waiting: post or skip {waiting[0]['title']} before researching another."
    elif days is None:
        nxt, message = "research", "Nothing posted yet: research the first one."
    else:
        nxt = "research"
        message = f"Last post {days} day(s) ago." + (" Overdue: aim for one every 1-3 days." if days > 3 else "")
    return {"next": nxt, "message": message, "days_since": days, "backlog": backlog, "waiting": waiting,
            "last": {"id": last["id"], "title": last["title"], "day": _posted_day(last).isoformat(),
                     "url": last.get("url", "")} if last else None}


# ------------------------------------------------------------------ what you validate before drawing

def review(item: dict) -> list[dict]:
    """Every fact shown, next to the verbatim quote and the page it comes from: [{field, shown, evidence, url,
    source}]; then the lines in the host's / caption's voice that need no quote (shown without evidence)."""
    sources = item.get("sources") if isinstance(item.get("sources"), list) else []

    def row(field: str, shown: str, entry) -> dict:
        entry = entry if isinstance(entry, dict) else {}
        index = entry.get("source")
        source = sources[index] if isinstance(index, int) and 0 <= index < len(sources) else {}
        source = source if isinstance(source, dict) else {}
        return {"field": field, "shown": shown.strip(), "evidence": entry.get("evidence", ""),
                "url": source.get("url", ""), "source": source.get("title", "")}

    rows = []
    for k, stat in enumerate(item.get("stats") or []):
        if isinstance(stat, dict):
            rows.append(row(f"Number {k + 1}", f"{stat.get('value', '')} {stat.get('label', '')}", stat))
    clever = item.get("clever")
    if isinstance(clever, dict):
        rows.append(row("The clever bit", str(clever.get("text", "")), clever))
    local = item.get("local") if isinstance(item.get("local"), dict) else {}
    rows.append(row("GPU check", f"{gpu_summary(local)} {local.get('text', '')}", local))
    for p, page in enumerate(item.get("pages") or []):
        if isinstance(page, dict):
            for k, point in enumerate(page.get("points") or []):
                if isinstance(point, dict):
                    rows.append(row(f"Page {p + 2} · {page.get('title', '')} · {k + 1}", str(point.get("text", "")),
                                    point))
    hype = item.get("hype_check") if isinstance(item.get("hype_check"), dict) else {}
    caption_words = item.get("caption") if isinstance(item.get("caption"), dict) else {}
    for field, shown in (("Headline", item.get("headline")), ("His line", item.get("quote")),
                         ("Why care?", item.get("why")), (f"Hype check ({hype.get('level', '?')})", hype.get("text")),
                         ("Caption hook", caption_words.get("hook")), ("Caption body", caption_words.get("body"))):
        rows.append({"field": field, "shown": str(shown or ""), "evidence": "", "url": "", "source": ""})
    for k, turn in enumerate(item.get("exchange") or []):
        if isinstance(turn, dict):
            rows.append({"field": f"Exchange {k + 1} ({turn.get('who')})", "shown": str(turn.get("line") or ""),
                         "evidence": "", "url": "", "source": ""})
    return rows


def review_text(item: dict) -> str:
    """review() as Markdown, for the agent to show you before it hands the item over."""
    lines = [f"**{item.get('title')}** by {item.get('maker')} ({item.get('kind')}, released {item.get('released')})",
             "", "| Shown on the page | Official quote | Source |", "|---|---|---|"]

    def clean(text) -> str:
        return re.sub(r"\s*\n\s*", " / ", str(text)).replace("|", "/")

    for r in review(item):
        if r["evidence"]:
            lines.append(f"| **{r['field']}**: {clean(r['shown'])} | \"{clean(r['evidence'])}\" | "
                         f"[{clean(r['source'] or 'page')}]({r['url']}) |")
    lines += ["", "Lines in GPU Uncle's voice (numbers in them are checked against the quotes):"]
    lines += [f"- **{r['field']}**: {clean(r['shown'])}" for r in review(item) if not r["evidence"] and r["shown"]]
    return "\n".join(lines)


# ------------------------------------------------------------------ drawing (retro comic: cream, navy ink, outlines,
# offset shadows, halftone; yellow / coral / mint panels). Page 1 follows the series wireframe: headline → host +
# bubble → 3 numbers → the clever bit → why care → hype check | GPU test → source + signature.

CREAM, NAVY, YELLOW, CORAL, MINT = (248, 239, 226), (27, 42, 74), (255, 212, 71), (255, 119, 89), (62, 193, 164)
WHITE, SOFT, GREY = (255, 255, 255), (86, 98, 124), (214, 218, 226)
OUT, SHADOW = 3, 6  # outline width, shadow offset (the review: lighter than the first draft's 5 / 9)
TILE_COLOURS = (YELLOW, CORAL, MINT)

def need_colour(local: dict):
    """Mint = fits an 8 GB card, yellow = a 12-24 GB card, coral = bigger / API only."""
    cards = fits(local)
    return MINT if cards and cards[0] <= 8 else YELLOW if cards and cards[0] <= 24 else CORAL
HYPE_COLOURS = {"solid": MINT, "mixed": YELLOW, "unproven": CORAL}
FONTS = {  # first file found wins; tests / CI fall back to showcase's DejaVu
    "head": (settings.data_dir / "fonts" / "impact.ttf", "/usr/share/fonts/truetype/lato/Lato-Black.ttf"),
    "black": ("/usr/share/fonts/truetype/lato/Lato-Black.ttf",),
    "bold": ("/usr/share/fonts/truetype/lato/Lato-Bold.ttf",),
    "regular": ("/usr/share/fonts/truetype/lato/Lato-Medium.ttf",),
}


def _font(size: int, kind: str = "bold"):
    for path in FONTS.get(kind, ()):
        if Path(path).is_file():
            return ImageFont.truetype(str(path), size)
    return showcase._font(size, "regular" if kind == "regular" else "bold")


def _wrap(draw, text: str, font, width: int) -> list[str]:
    return carousel.wrap(draw, carousel.clean(text), font, width)


def _text_font(text: str, size: int, kind: str = "bold"):
    """The comic font, unless `text` is in an Indic script it can't draw (Hindi in Devanagari): then a font that can
    (fonts.font_for: Nirmala UI, Noto Sans Devanagari…); Pillow's raqm layout joins the letters and matras."""
    if fonts.script_of(text):
        family = fonts.font_for(text, None)
        found = fonts.pil_font(family, size) if family else None
        if found is not None:
            return found
    return _font(size, kind)


def _fitted(draw, text: str, width: int, sizes: tuple[int, ...], lines: int, kind: str = "bold"):
    """The biggest font whose wrap fits in `lines` lines."""
    for size in sizes:
        font = _text_font(text, size, kind)
        wrapped = _wrap(draw, text, font, width)
        if len(wrapped) <= lines:
            return font, wrapped
    font = _text_font(text, sizes[-1], kind)
    return font, _wrap(draw, text, font, width)[:lines]


def _emoji(img: Image.Image, char: str, centre: tuple[int, int], px: int) -> None:
    path = emoji.png(char, px) if char else None
    if path is None:
        return  # no emoji font: drawn without it
    glyph = Image.open(path).convert("RGBA")
    glyph.thumbnail((px, px))
    img.paste(glyph, (centre[0] - glyph.width // 2, centre[1] - glyph.height // 2), glyph)


def _icon(img: Image.Image, name: str, centre: tuple[int, int], px: int) -> None:
    _emoji(img, ICONS.get(name, ""), centre, px)


def _panel(draw, box, fill, radius: int = 16, shadow: bool = True) -> None:
    """A comic panel: hard navy shadow down-right, navy outline."""
    x0, y0, x1, y1 = box
    if shadow:
        draw.rounded_rectangle([x0 + SHADOW, y0 + SHADOW, x1 + SHADOW, y1 + SHADOW], radius=radius, fill=NAVY)
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=NAVY, width=OUT)


def _halftone(img: Image.Image, box, colour, step: int = 22, grow: str = "down", radius: int = 14) -> None:
    """Halftone dots inside a rounded box, bigger toward one side."""
    x0, y0, x1, y1 = (int(v) for v in box)
    layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    dots = ImageDraw.Draw(layer)
    for row, y in enumerate(range(step // 2, y1 - y0, step)):
        share = y / max(y1 - y0, 1) if grow == "down" else 1 - y / max(y1 - y0, 1)
        r = 1 + share * step * 0.22
        for x in range(step // 2 + (step // 2 if row % 2 else 0), x1 - x0, step):
            dots.ellipse([x - r, y - r, x + r, y + r], fill=(*colour, 255))
    mask = Image.new("L", layer.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([OUT, OUT, layer.width - OUT - 1, layer.height - OUT - 1], radius=radius,
                                           fill=255)
    layer.putalpha(Image.composite(layer.getchannel("A"), mask, mask))
    img.paste(layer, (x0, y0), layer)


def _shade(colour, by: float):
    return tuple(max(0, min(255, round(c * by))) for c in colour)


def _tag(draw, xy, text: str, fill, ink, size: int = 26, anchor: str = "la", kind: str = "head"):
    """A small outlined caption box (comic narration box) holding `text`; returns its box."""
    font = _font(size, kind)
    width = int(draw.textlength(text, font=font)) + 30
    height = size + 18
    x, y = xy
    if anchor == "ra":
        x -= width
    elif anchor == "ma":
        x -= width // 2
    box = (x, y, x + width, y + height)
    draw.rectangle([x + 4, y + 4, x + width + 4, y + height + 4], fill=NAVY)
    draw.rectangle(box, fill=fill, outline=NAVY, width=OUT)
    draw.text((x + width // 2, y + height // 2 + 1), text, font=font, fill=ink, anchor="mm")
    return box


def _balanced(draw, lines: list[str], font) -> list[str]:
    """Two lines of a headline broken where they are closest in width ("ONLY 3 / BILLION" read badly)."""
    if len(lines) != 2:
        return lines
    words = " ".join(lines).split()
    best = min(range(1, len(words)), key=lambda k: max(draw.textlength(" ".join(words[:k]), font=font),
                                                       draw.textlength(" ".join(words[k:]), font=font)))
    return [" ".join(words[:best]), " ".join(words[best:])]


def _header(img, draw, info: dict, episode: int, day: date, tag: str, headline: str, title: str) -> int:
    """Series line, the post's own headline (big), the model name in a navy pill. Returns the bottom."""
    top = 30
    font, lines = _fitted(draw, headline.upper(), W - 2 * M - 70, (62, 56, 50, 44, 40), 2, "head")
    lines = _balanced(draw, lines, font)
    step = font.size + 4
    height = 62 + len(lines) * step + 70
    box = (M, top, W - M - SHADOW, top + height)
    _panel(draw, box, YELLOW, radius=20)
    _halftone(img, box, _shade(YELLOW, 0.93), grow="up", radius=18)
    name_font = _font(28, "head")
    draw.text((M + 26, top + 18), carousel.clean(info["name"]).upper(), font=name_font, fill=NAVY)
    if tag:
        _tag(draw, (M + 26 + int(draw.textlength(carousel.clean(info["name"]).upper(), font=name_font)) + 16,
                    top + 14), tag, CORAL, NAVY, 20)
    _tag(draw, (box[2] - 22, top + 14), f"EP. {episode:03d} · {day.strftime('%d %b').upper()}", NAVY, CREAM, 20, "ra")
    y = top + 60
    centre = (box[0] + box[2]) // 2
    for line in lines:
        draw.text((centre, y + step // 2), line, font=font, fill=NAVY, anchor="mm")
        y += step
    pill_font, pill = _fitted(draw, title, W - 2 * M - 200, (30, 26, 22), 1, "black")
    text = pill[0] if pill else ""
    width = int(draw.textlength(text, font=pill_font)) + 44
    draw.rounded_rectangle([centre - width // 2, y + 12, centre + width // 2, y + 56], radius=22, fill=NAVY)
    draw.text((centre, y + 34), text, font=pill_font, fill=CREAM, anchor="mm")
    return box[3] + SHADOW


def _footer(draw, info: dict, item: dict) -> None:
    names = list(dict.fromkeys(publisher_of(s["url"]) for s in item["sources"]))
    font, lines = _fitted(draw, "Source: " + " · ".join(n for n in names if n), 600, (24, 21, 18), 1, "bold")
    draw.text((M, H - 30), lines[0] if lines else "", font=font, fill=NAVY, anchor="ls")
    signature = carousel.clean(info.get("signature", "")).upper()
    if signature:
        draw.text((W - M, H - 30), signature, font=_font(28, "head"), fill=NAVY, anchor="rs")


def _bubble(img, text: str, box: tuple[int, int, int, int], tip: tuple[int, int], sizes=(40, 36, 32, 28)) -> None:
    """A comic speech bubble (outline, tail joined to the body) centred vertically in box, tail to tip."""
    draw = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    font, lines = _fitted(draw, carousel.clean(text), x1 - x0 - 60, sizes, 5, "black")
    step = font.size + 8
    height = len(lines) * step + 50
    top = y0 + max(0, (y1 - y0 - height) // 2)
    mid = min(max(tip[1], top + 46), top + height - 46)
    side = x0 if tip[0] < x0 else x1
    inward = 30 if side == x0 else -30
    tail = [(side + inward, mid - 22), (side + inward, mid + 22), tip]
    border = OUT + 1
    draw.rounded_rectangle([x0 - border, top - border, x1 + border, top + height + border], radius=38, fill=NAVY)
    draw.polygon(tail, fill=NAVY)
    draw.line([*tail, tail[0]], fill=NAVY, width=border * 2, joint="curve")
    draw.rounded_rectangle([x0, top, x1, top + height], radius=34, fill=WHITE)
    draw.polygon(tail, fill=WHITE)
    for k, line in enumerate(lines):
        draw.text(((x0 + x1) // 2, top + 25 + k * step + step // 2 - 3), line, font=font, fill=NAVY, anchor="mm")


def _trimmed(host: Image.Image) -> Image.Image:
    return host.crop(host.getchannel("A").getbbox() or (0, 0, host.width, host.height))


def _host_free(img, host: Image.Image, area, prop: str | None) -> tuple[int, int, int, int]:
    """GPU Uncle without a box: a mint burst behind him, his cut-off waist below area's bottom (the number cards drawn
    after it cover it, so he stands behind them), a prop emoji beside him. Returns the figure's box."""
    x0, y0, x1, y1 = area
    host = _trimmed(host)
    tall = y1 - y0 + 26
    scale = min(tall / host.height, (x1 - x0) / host.width)
    figure = host.resize((max(1, round(host.width * scale)), max(1, round(host.height * scale))), Image.LANCZOS)
    left, top = x0 + (x1 - x0 - figure.width) // 2, y1 + 26 - figure.height
    cx, cy = (x0 + x1) // 2, top + figure.height * 0.42
    radius = min(x1 - x0, y1 - y0) * 0.5
    draw = ImageDraw.Draw(img)
    points = []
    for k in range(28):  # comic burst: alternating radii
        angle = k / 28 * 6.2832
        r = radius * (1.0 if k % 2 else 0.84)
        points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    draw.polygon([(x + 5, y + 5) for x, y in points], fill=NAVY)
    draw.polygon(points, fill=MINT, outline=NAVY, width=OUT)
    img.paste(figure, (left, top), figure)
    if prop in PROPS:
        char, where = PROPS[prop]
        if where == "head":  # beside the head, never on the face
            _emoji(img, char, (min(left + figure.width + 30, x1 + 10), top + 34), 84)
        else:
            _emoji(img, char, (left + int(figure.width * 0.9), y1 - 70), 120)
    return left, top, left + figure.width, top + figure.height


def _host_panel(img, host: Image.Image, box) -> tuple[int, int, int, int]:
    """The host in a mint panel (detail pages)."""
    draw = ImageDraw.Draw(img)
    _panel(draw, box, MINT, radius=20)
    _halftone(img, box, _shade(MINT, 0.9), radius=18)
    x0, y0, x1, y1 = box
    host = _trimmed(host)
    inner = Image.new("RGBA", (x1 - x0 - 2 * OUT, y1 - y0 - 2 * OUT), (0, 0, 0, 0))
    scale = min((inner.width - 20) / host.width, (inner.height - 10) / host.height)
    figure = host.resize((max(1, round(host.width * scale)), max(1, round(host.height * scale))), Image.LANCZOS)
    left, top = (inner.width - figure.width) // 2, inner.height - figure.height
    inner.paste(figure, (left, top), figure)
    img.paste(inner, (x0 + OUT, y0 + OUT), inner)
    return (x0 + OUT + left, y0 + OUT + top, x0 + OUT + left + figure.width, y0 + OUT + top + figure.height)


# ---- the clever bit: small illustrative diagrams, fixed words only

def _arrow(draw, a, b, width: int = 5) -> None:
    draw.line([a, b], fill=NAVY, width=width)
    angle = math.atan2(b[1] - a[1], b[0] - a[0])
    head = [b, (b[0] - 18 * math.cos(angle - 0.45), b[1] - 18 * math.sin(angle - 0.45)),
            (b[0] - 18 * math.cos(angle + 0.45), b[1] - 18 * math.sin(angle + 0.45))]
    draw.polygon(head, fill=NAVY)


def _block(draw, box, fill, label: str = "", size: int = 24) -> None:
    draw.rounded_rectangle(box, radius=10, fill=fill, outline=NAVY, width=OUT)
    if label:
        draw.text(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), label, font=_font(size, "black"), fill=NAVY,
                  anchor="mm")


def _diagram(img, draw, name: str, box) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    small = _font(22, "bold")
    if name == "experts":  # a grid of experts, a few lit per token
        cols, rows, gap = 12, 3, 10
        size = min((w - 140 - gap * (cols - 1)) // cols, (h - gap * (rows - 1)) // rows)
        gx = x1 - cols * size - (cols - 1) * gap
        lit = {(0, 4), (1, 5), (2, 5)}
        draw.text((x0, y0 + h // 2 - 12), "each token", font=small, fill=SOFT, anchor="lm")
        _arrow(draw, (x0 + 4, y0 + h // 2 + 16), (gx - 16, y0 + h // 2 + 16), 4)
        for r in range(rows):
            for c in range(cols):
                x, y = gx + c * (size + gap), y0 + (h - rows * size - (rows - 1) * gap) // 2 + r * (size + gap)
                draw.rounded_rectangle([x, y, x + size, y + size], radius=6, fill=MINT if (r, c) in lit else GREY,
                                       outline=NAVY if (r, c) in lit else _shade(GREY, 0.85), width=OUT)
    elif name == "quantize":  # full-size block → squeezed block
        _block(draw, (x0 + 60, y0 + 10, x0 + 60 + int(w * 0.34), y1 - 10), YELLOW, "full size")
        _arrow(draw, (x0 + 80 + int(w * 0.34), y0 + h // 2), (x0 + int(w * 0.56), y0 + h // 2))
        side = int(h * 0.55)
        _block(draw, (x0 + int(w * 0.6), y0 + (h - side) // 2, x0 + int(w * 0.6) + side * 2, y0 + (h + side) // 2),
               MINT, "squeezed", 22)
    elif name == "reasoning":  # thinking steps before the answer
        n = 5
        for k in range(n):
            cx = x0 + 40 + k * (w - 260) // (n - 1)
            r = 14 + k * 4
            draw.ellipse([cx - r, y0 + h // 2 - r, cx + r, y0 + h // 2 + r], fill=YELLOW, outline=NAVY, width=OUT)
            if k:
                px = x0 + 40 + (k - 1) * (w - 260) // (n - 1)
                draw.line([(px + 14 + (k - 1) * 4, y0 + h // 2), (cx - r, y0 + h // 2)], fill=NAVY, width=3)
        _arrow(draw, (x1 - 210, y0 + h // 2), (x1 - 170, y0 + h // 2))
        _block(draw, (x1 - 160, y0 + h // 2 - 34, x1, y0 + h // 2 + 34), MINT, "answer")
        draw.text((x0 + 40, y0 + h // 2 + 50), "thinks step by step", font=small, fill=SOFT, anchor="lm")
    elif name == "context":  # a long row of pages, all in view
        n = 16
        pw = (w - 20) // n
        for k in range(n):
            x = x0 + 10 + k * pw
            draw.rectangle([x, y0 + 30, x + pw - 8, y1 - 40], fill=WHITE, outline=NAVY, width=2)
            for line in range(3):
                ly = y0 + 46 + line * 14
                draw.line([(x + 6, ly), (x + pw - 14, ly)], fill=GREY, width=3)
        draw.line([(x0 + 10, y1 - 26), (x1 - 18, y1 - 26)], fill=CORAL, width=5)
        draw.text(((x0 + x1) // 2, y1 - 6), "read in one go", font=small, fill=SOFT, anchor="ms")
    elif name == "agent":  # plan → act → check, and round again
        labels = ("plan", "act", "check")
        bw = (w - 200) // 3
        for k, label in enumerate(labels):
            bx = x0 + 20 + k * (bw + 80)
            _block(draw, (bx, y0 + 10, bx + bw, y0 + h // 2 + 10), TILE_COLOURS[k], label)
            if k:
                _arrow(draw, (bx - 74, y0 + h // 4 + 10), (bx - 8, y0 + h // 4 + 10))
        draw.line([(x0 + 20 + 2 * (bw + 80) + bw // 2, y0 + h // 2 + 12), (x0 + 20 + 2 * (bw + 80) + bw // 2, y1 - 14),
                   (x0 + 20 + bw // 2, y1 - 14)], fill=NAVY, width=4)
        _arrow(draw, (x0 + 20 + bw // 2, y1 - 14), (x0 + 20 + bw // 2, y0 + h // 2 + 16), 4)
    elif name == "embedding":  # similar meanings land close together
        import random
        rng = random.Random(7)
        for k, (cx, cy) in enumerate(((0.2, 0.4), (0.5, 0.65), (0.8, 0.35))):
            for _ in range(9):
                px, py = x0 + (cx + rng.uniform(-0.08, 0.08)) * w, y0 + (cy + rng.uniform(-0.25, 0.25)) * h
                draw.ellipse([px - 10, py - 10, px + 10, py + 10], fill=TILE_COLOURS[k], outline=NAVY, width=2)
        draw.text((x1, y1 - 4), "close = similar meaning", font=small, fill=SOFT, anchor="rs")
    elif name == "decision":  # options scored, best picked
        widths = (0.45, 0.85, 0.6)
        bh = (h - 30) // 3
        for k, share in enumerate(widths):
            y = y0 + k * (bh + 15)
            draw.text((x0, y + bh // 2), f"option {'ABC'[k]}", font=small, fill=NAVY, anchor="lm")
            best = k == 1
            draw.rounded_rectangle([x0 + 130, y, x0 + 130 + int((w - 200) * share), y + bh], radius=8,
                                   fill=MINT if best else GREY, outline=NAVY, width=OUT if best else 2)
        draw.text((x1, y0 + bh + 15 + bh // 2), "✓ pick", font=_font(26, "black"), fill=NAVY, anchor="rm")
    elif name == "robotics":  # see → think → move
        for k, (char, label) in enumerate((("👁", "sees"), ("🧠", "decides"), ("🦾", "acts"))):
            cx = x0 + w // 6 + k * w // 3
            _emoji(img, char, (cx, y0 + h // 2 - 14), 80)
            draw.text((cx, y1 - 4), label, font=small, fill=SOFT, anchor="ms")
            if k:
                _arrow(draw, (cx - w // 3 + 70, y0 + h // 2 - 14), (cx - 70, y0 + h // 2 - 14))
    elif name == "diffusion":  # noise → picture, step by step
        import random
        rng = random.Random(3)
        side = h - 20
        for k in range(3):
            bx = x0 + 40 + k * (w - 80 - side) // 2
            tile = Image.new("RGB", (side, side), CREAM)
            px = tile.load()
            for yy in range(side):
                for xx in range(side):
                    clean = MINT if (xx - side / 2) ** 2 + (yy - side / 2) ** 2 < (side / 3) ** 2 else YELLOW
                    noise = 1 - k / 2
                    if rng.random() < noise * 0.9:
                        px[xx, yy] = tuple(rng.randint(60, 230) for _ in range(3))
                    else:
                        px[xx, yy] = clean
            img.paste(tile, (bx, y0 + 10))
            draw.rectangle([bx, y0 + 10, bx + side, y0 + 10 + side], outline=NAVY, width=OUT)
            if k:
                prev = x0 + 40 + (k - 1) * (w - 80 - side) // 2 + side
                _arrow(draw, (prev + 14, y0 + 10 + side // 2), (bx - 14, y0 + 10 + side // 2))
    elif name == "distill":  # a big teacher → a small student
        _block(draw, (x0 + 60, y0 + 6, x0 + 60 + int(w * 0.3), y1 - 6), YELLOW, "teacher")
        _arrow(draw, (x0 + 80 + int(w * 0.3), y0 + h // 2), (x0 + int(w * 0.6) - 20, y0 + h // 2))
        side = int(h * 0.6)
        _block(draw, (x0 + int(w * 0.6), y0 + (h - side) // 2, x0 + int(w * 0.6) + int(side * 1.8),
                      y0 + (h + side) // 2), MINT, "student", 22)
    else:  # multimodal: text, image, video → one model
        for k, char in enumerate(("📝", "🖼", "🎬")):
            cy = y0 + 20 + k * (h - 40) // 2
            _emoji(img, char, (x0 + 60, cy), 52)
            _arrow(draw, (x0 + 100, cy), (x0 + int(w * 0.45) - 10, y0 + h // 2), 4)
        _block(draw, (x0 + int(w * 0.45), y0 + h // 2 - 44, x0 + int(w * 0.75), y0 + h // 2 + 44), MINT, "one model")
        _arrow(draw, (x0 + int(w * 0.75) + 10, y0 + h // 2), (x1 - 80, y0 + h // 2))
        _emoji(img, "💬", (x1 - 40, y0 + h // 2), 56)


def _section(img, draw, box, title: str, chip, body: str, size: int = 26, lines: int = 2, fill=WHITE,
             ink=NAVY) -> None:
    _panel(draw, box, fill)
    _tag(draw, (box[0] + 22, box[1] + 16), title, chip, NAVY, 24)
    font, wrapped = _fitted(draw, body, box[2] - box[0] - 50, (size, size - 2, size - 4), lines, "bold")
    for k, line in enumerate(wrapped):
        draw.text((box[0] + 26, box[1] + 72 + k * (font.size + 8)), line, font=font, fill=ink)


def _gpu_box(img, draw, local: dict, box, info: dict) -> None:
    """The GPU check: the minimum GPU memory (coloured by the smallest card that fits), how it was worked out, the
    researcher's one-line why, and the common card sizes as chips (filled = fits)."""
    _panel(draw, box, NAVY)
    x0, y0, x1, y1 = box
    draw.text((x0 + 24, y0 + 16), carousel.clean(info.get("gpu_test", "")).upper(), font=_font(26, "head"),
              fill=YELLOW)
    need = need_gb(local)
    big = f"{need} GB" if need is not None else "API ONLY"
    font = _font(50 if need is not None else 44, "head")
    draw.text((x0 + 24, y0 + 48), big, font=font, fill=need_colour(local))
    if need is not None:
        how = "maker's figure" if _positive(local.get("vram_gb"), 1000) else f"at {local['bits']}-bit · estimate"
        left = x0 + 24 + draw.textlength(big, font=font) + 14
        draw.text((left, y0 + 58), "minimum", font=_font(20, "bold"), fill=CREAM)
        draw.text((left, y0 + 80), how, font=_font(18, "medium"), fill=GREY)
    small, fit = _fitted(draw, local["text"], x1 - x0 - 48, (21, 19, 18), 1, "bold")
    draw.text((x0 + 24, y0 + 112), fit[0] if fit else "", font=small, fill=CREAM)
    if need is None:
        return
    cards, gap = fits(local), 8
    chip_w = (x1 - x0 - 48 - gap * (len(TIERS) - 1)) // len(TIERS)
    for k, tier in enumerate(TIERS):
        cx = x0 + 24 + k * (chip_w + gap)
        chip = (cx, y1 - 52, cx + chip_w, y1 - 18)
        ok = tier in cards
        draw.rounded_rectangle(chip, 10, fill=MINT if ok else NAVY, outline=MINT if ok else SOFT, width=2)
        draw.text(((chip[0] + chip[2]) // 2, (chip[1] + chip[3]) // 2), f"{tier}GB", font=_font(19, "head"),
                  fill=NAVY if ok else GREY, anchor="mm")


def _one_pager(item: dict, host: Image.Image, episode: int, day: date, info: dict) -> Image.Image:
    img = Image.new("RGB", (W, H), CREAM)
    draw = ImageDraw.Draw(img)
    top = _header(img, draw, info, episode, day, KINDS[item["kind"]], item["headline"], item["title"])
    right = W - M - SHADOW
    floor = H - 66  # above the footer
    # bottom row: hype check | GPU check
    row_h = 196
    row_top = floor - row_h
    half = (right - M - 20) // 2
    hype = item["hype_check"]
    _section(img, draw, (M, row_top, M + half, floor), "HYPE CHECK", WHITE, hype["text"], 24, 4,
             fill=HYPE_COLOURS[hype["level"]])
    _gpu_box(img, draw, item["local"], (M + half + 20, row_top, right, floor), info)
    # why care
    why_h = 120
    why_top = row_top - 22 - why_h
    _section(img, draw, (M, why_top, right, why_top + why_h), "WHY CARE?", YELLOW, item["why"], 27, 2)
    # the clever bit
    clever = item.get("clever")
    bottom = why_top - 22
    if clever:
        font, fit = _fitted(draw, clever["text"], right - M - 60, (27, 25, 23), 2, "bold")
        clever_h = 214 + len(fit) * (font.size + 6)
        box = (M, bottom - clever_h, right, bottom)
        _panel(draw, box, WHITE)
        _tag(draw, (box[0] + 22, box[1] + 16), "THE CLEVER BIT", MINT, NAVY, 24)
        draw.text((box[2] - 24, box[1] + 30), "illustration", font=_font(20, "bold"), fill=SOFT, anchor="rm")
        _diagram(img, draw, clever["diagram"], (box[0] + 36, box[1] + 72, box[2] - 36, box[1] + 186))
        for k, line in enumerate(fit):
            draw.text(((box[0] + box[2]) // 2, box[1] + 212 + k * (font.size + 6)), line, font=font, fill=NAVY,
                      anchor="mm")
        bottom = box[1] - 22
    # three numbers: drawn after the host, so he stands behind them
    tiles_h = 120
    tiles_top = bottom - tiles_h
    host_area = (M, top - 10, M + 400, tiles_top)  # he pops over the header's bottom edge
    figure = _host_free(img, host, host_area, item.get("prop"))
    _bubble(img, item["quote"], (M + 420, top + 30, right, tiles_top - 26),
            (figure[2] - int((figure[2] - figure[0]) * 0.18), figure[1] + int((figure[3] - figure[1]) * 0.3)))
    gap = 20
    width = (right - M - gap * 2) // 3
    for k, stat in enumerate(item["stats"]):
        x = M + k * (width + gap)
        _panel(draw, (x, tiles_top, x + width, tiles_top + tiles_h), TILE_COLOURS[k % 3])
        font, fit = _fitted(draw, stat["value"], width - 90, (60, 52, 44, 36), 1, "head")
        value = fit[0] if fit else ""
        span = int(draw.textlength(value, font=font)) + 46
        start = x + (width - span) // 2
        _icon(img, stat["icon"], (start + 18, tiles_top + 46), 36)
        draw.text((start + 46, tiles_top + 46), value, font=font, fill=NAVY, anchor="lm")
        font, fit = _fitted(draw, stat["label"], width - 24, (24, 21), 1, "bold")
        draw.text((x + width // 2, tiles_top + 95), fit[0] if fit else "", font=font, fill=NAVY, anchor="mm")
    _footer(draw, info, item)
    return img


def _detail_page(item: dict, page: dict, host: Image.Image, episode: int, day: date, info: dict, number: int,
                 total: int) -> Image.Image:
    img = Image.new("RGB", (W, H), CREAM)
    draw = ImageDraw.Draw(img)
    y = _header(img, draw, info, episode, day, f"{number} / {total}", page["title"], item["title"]) + 30
    floor = H - 66 - SHADOW
    for size in (38, 34, 30):  # the biggest text that leaves the host his corner
        font = _font(size, "regular")
        wrapped = [_wrap(draw, point["text"], font, W - 2 * M - 150) for point in page["points"]]
        heights = [30 + len(lines) * (size + 12) + 46 for lines in wrapped]
        if y + sum(h + SHADOW + 20 for h in heights) <= floor - 300:
            break
    for k, (point, lines, height) in enumerate(zip(page["points"], wrapped, heights, strict=True)):
        _panel(draw, (M, y, W - M - SHADOW, y + height), WHITE)
        cx, cy = M + 56, y + 50
        draw.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=TILE_COLOURS[k % 3], outline=NAVY, width=OUT)
        draw.text((cx, cy + 2), str(k + 1), font=_font(32, "head"), fill=NAVY, anchor="mm")
        for n, line in enumerate(lines):
            draw.text((M + 106, y + 24 + n * (font.size + 12)), line, font=font, fill=NAVY)
        link = re.sub(r"^https?://(www\.)?", "", item["sources"][point["source"]]["url"]).rstrip("/")
        _, short = _fitted(draw, f"Source: {link}", W - 2 * M - 160, (21,), 1, "bold")
        draw.text((M + 106, y + height - 40), short[0] if short else "", font=_font(21, "bold"), fill=SOFT)
        y += height + SHADOW + 20
    room = floor - y
    if room > 240:
        tall = min(room - 6, 430)
        panel = (M, floor - tall, M + min(round(tall * 0.82), 360), floor)
        figure = _host_panel(img, host, panel)
        _bubble(img, page.get("aside") or info.get("signature") or "",
                (panel[2] + 56, panel[1], W - M - SHADOW, floor - 30),
                (panel[2] - 30, figure[1] + (figure[3] - figure[1]) // 3))
    _footer(draw, info, item)
    return img


def exchange_faces(item: dict, info: dict, host: Image.Image, make: bool = True) -> list[Image.Image]:
    """One picture per exchange line: the host as drawn, a sidekick with the line's reaction face (cached)."""
    faces = []
    for turn in item.get("exchange") or []:
        if turn["who"] == "host":
            faces.append(host)
        else:
            mood = REACTIONS[turn.get("reaction") or "sly"]
            faces.append(showcase.host_image(turn["who"], mood, make=make)[0])
    return faces


def _exchange_page(item: dict, talk: list[dict], faces: list[Image.Image], episode: int, day: date, info: dict,
                   number: int, total: int) -> Image.Image:
    """The regulars talk it over: one row per line, the speaker in a panel (host left, sidekicks right) + bubble."""
    img = Image.new("RGB", (W, H), CREAM)
    draw = ImageDraw.Draw(img)
    y = _header(img, draw, info, episode, day, f"{number} / {total}", "Meanwhile, at the bench", item["title"]) + 30
    floor = H - 66 - SHADOW
    row = (floor - y) // len(talk)
    for k, (turn, face) in enumerate(zip(talk, faces, strict=True)):
        top, bottom = y + k * row + 8, y + (k + 1) * row - 12
        width = min(round((bottom - top) * 0.82), 330)
        left = turn["who"] == "host"
        panel = (M, top, M + width, bottom) if left else (W - M - SHADOW - width, top, W - M - SHADOW, bottom)
        figure = _host_panel(img, face, panel)
        tip_y = figure[1] + (figure[3] - figure[1]) // 3
        if left:
            _bubble(img, turn["line"], (panel[2] + 56, top, W - M - SHADOW, bottom), (panel[2] - 30, tip_y),
                    sizes=(36, 32, 28))
        else:
            _bubble(img, turn["line"], (M, top, panel[0] - 56, bottom), (panel[0] + 30, tip_y), sizes=(36, 32, 28))
    _footer(draw, info, item)
    return img


def _poster_gpu(item):
    local = item["local"]
    need = need_gb(local)
    if need is None:
        return None
    basis = "Maker’s figure" if local.get("vram_gb") else f"Estimate at {local['bits']}-bit"
    return f"{need} GB", [basis, local["text"]]


def design_content(item):
    return poster_design.content("release-watch", item, _poster_gpu(item))


def render_pages(item: dict, host: Image.Image, episode: int, day: date, out_dir: Path,
                 info: dict | None = None, exchange: list[Image.Image] | None = None,
                 *, detail_hosts: list[Image.Image] | None = None, design: dict | None = None,
                 summary_host: Image.Image | None = None) -> list[str]:
    info = info or series()
    details = item.get("pages") or []
    talk = item.get("exchange") if exchange else None
    total = 1 + len(details) + (1 if talk else 0) + bool(design)
    figures = detail_hosts if detail_hosts is not None else [host] * len(details)
    if design:
        painter = poster_renderer()
        cover = poster_design.render_cover(painter, design_content, item, design, host)
        detail = details[0] if details else {}
        cards = [(f"Fact {i}", point["text"]) for i, point in enumerate(detail.get("points", []), 1)]
        clever = (item.get("clever") or {}).get("text")
        layout = design["layout"]
        if layout not in ("whiteboard", "diagram") and clever:
            cards.insert(0, ("The clever bit", clever))
        if layout not in ("comic_splash", "impact", "bulletin", "marquee", "scrapbook", "front_page"):
            cards.insert(0, ("Why care?", item["why"]))
        speech = detail.get("aside")
        if not speech and cards and not cards[0][0].startswith("Fact "):
            speech = cards.pop(0)[1]
        second = comic_posters.page(
            painter, design, item["title"], detail.get("title") or "At a glance",
            summary_host or host, role=1, cards=cards, stats=item["stats"], local=item["local"],
            hype=item["hype_check"], info=info, speech=speech or info.get("signature", ""),
            diagram=(item.get("clever") or {}).get("diagram") if layout == "comic_splash" else None,
            sources=item["sources"], page_label="2 / 2")
        pages = [cover, second]
    else:
        pages = [_one_pager(item, host, episode, day, info)]
        pages += [_detail_page(item, page, figure, episode, day, info, k, total)
                  for k, (page, figure) in enumerate(zip(details, figures, strict=True), 2)]
        if talk:
            pages.append(_exchange_page(item, talk, exchange, episode, day, info, total, total))
    out_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for k, picture in enumerate(pages, 1):
        name = f"page_{k}.png"
        with atomic_output(out_dir / name) as staged:
            picture.save(staged, format="PNG", optimize=True)
        names.append(name)
    for stale in out_dir.glob("page_*.png"):
        if stale.name not in names:
            stale.unlink()
    return names


def caption(item: dict, info: dict | None = None, *, compact=False) -> str:
    info = info or series()
    local = item["local"]
    test = carousel.clean(info.get("gpu_test") or "GPU check")
    lines = [item["caption"]["hook"], item["caption"]["body"], f"{test}: {gpu_summary(local)} {local['text']}",
             "Sources:\n" + "\n".join(f"{publisher_of(s['url'])}: {s['url']}" for s in item["sources"]),
             carousel.clean(info.get("tagline", ""))]
    if compact:
        extra = []
        for section in (item.get("pages") or [])[1:]:
            extra.append("\n".join([section["title"], *("• " + p["text"] for p in section["points"]),
                                    section.get("aside") or ""]).strip())
        if item.get("exchange"):
            extra.append("\n".join(f"{turn['who']}: {turn['line']}" for turn in item["exchange"]))
        lines[2:2] = extra
    body = "\n\n".join(line for line in lines if line)
    inline = {tag.lower() for tag in re.findall(r"#\w+", body)}
    tags = [t for t in norm_tags(item["caption"].get("hashtags"), 30) if t.lower() not in inline]
    tags = tags[:max(IG_MAX_HASHTAGS - len(inline), 0)]
    return body + ("\n.\n.\n.\n" + " ".join(tags) if tags else "")


def reaction(item: dict) -> str:
    return item.get("reaction") or DEFAULT_REACTION[item["kind"]]


# the host's body follows the news like his face does (only poses made in Character Studio → Poses are used)
POSE_FOR = {"excited": "celebrating", "happy": "thumbs_up", "shocked": "facepalm", "sly": "pointing",
            "suspicious": "arms_crossed", "unimpressed": "shrug", "confused": "thinking", "sleepy": "relaxed"}


def pose(item: dict) -> str:
    """The item's pose ("none" = the standing design), else the reaction's; a price drop points at the number."""
    chosen = item.get("pose")
    if chosen:
        return chosen
    words = " ".join(str(item.get(k) or "") for k in ("headline", "why")).lower()
    if any(w in words for w in ("price", "cheaper", "free tier", "costs less", "price cut")):
        return "pointing"
    return POSE_FOR.get(reaction(item), "thumbs_up")


def _detail_poses(pages: list[dict], available: set[str], cover: str) -> list[str | None]:
    used = {cover}
    chosen = []
    for page in pages:
        title = page["title"].casefold()
        if re.search(r"\b(scores?|benchmarks?|numbers?|results?|prices?|costs?|speed|performance)\b", title):
            options = ("pointing", "holding_card", "thinking")
        elif re.search(r"\b(use|uses|using|workflow|build|start|try|examples?|applications?)\b", title):
            options = ("holding_card", "thinking", "pointing")
        else:
            options = ("thinking", "holding_card", "pointing")
        saved = [name for name in options if name in available]
        name = next((name for name in saved if name not in used), saved[0] if saved else None)
        chosen.append(name)
        if name:
            used.add(name)
    return chosen


def release_watch_module():
    import sys

    return sys.modules[__name__]


def poster_renderer():
    import sys

    return sys.modules[__name__]


def render(ident: str, make_faces: bool = True) -> dict:
    return _render(ident, make_faces)


def _render(ident: str, make_faces: bool, preview=None, selection=None) -> dict:
    """Draw an item's pages + caption (LivePortrait face when make_faces and installed). Status → rendered."""
    entry = get(ident)
    if not entry["ok"]:
        raise ValueError("Fix the item first: " + "; ".join(f"{p['field']}: {p['message']}" for p in entry["problems"]
                                                            if p["level"] == "error"))
    if preview is None and entry["status"] == "published":
        raise ValueError("Already posted")
    design = poster_design.selected(release_watch_module(), entry, selection)
    info = series()
    if entry["item"].get("poster_host"):
        info = {**info, "host": entry["item"]["poster_host"]}
    showcase.host_member(info["host"])
    chosen = pose(entry["item"])
    host, _ = showcase.host_image(info["host"], REACTIONS[reaction(entry["item"])], make=make_faces,
                                  pose=None if chosen == "none" else chosen)
    with _lock:
        state = _state()["items"]
        episode = entry.get("episode") or 1 + max((s.get("episode") or 0 for s in state.values()), default=0)
    day = _date(entry.get("rendered_on")) or date.today()
    item = entry["item"]
    cast_faces = None if design else exchange_faces(item, info, host, make_faces)
    detail_hosts = None
    summary_host = None
    if (item.get("pages") or design) and not item.get("pose"):
        available = {name for name in poses.POSES if poses.path(info["host"], name).is_file()}
        figures = {None: host, chosen: host}
        detail_hosts = []
        pages_for_poses = item.get("pages") or []
        if design:
            pages_for_poses = pages_for_poses[:1] or [{"title": "Key numbers"}]
        for name in _detail_poses(pages_for_poses, available, chosen):
            if name not in figures:
                figures[name] = showcase.host_image(info["host"], REACTIONS[reaction(item)], make=False, pose=name)[0]
            detail_hosts.append(figures[name])
        if design:
            summary_host = detail_hosts[0]
    words = caption(item, info, compact=bool(design))
    if design and len(words) > 2200:
        raise ValueError("Extra sections exceed the caption limit. Shorten the draft or choose Classic.")
    files = render_pages(item, host, episode, day, preview or post_dir(ident), info, cast_faces,
                         detail_hosts=detail_hosts, design=design, summary_host=summary_host)
    if preview is not None:
        return {"files": files}
    with atomic_output(post_dir(ident) / "caption.txt") as staged:
        staged.write_text(words + "\n", encoding="utf-8")
    saved_design = entry.get("design") or design
    _store(ident, status="rendered", design=saved_design, rendered_design=saved_design, poster_used=design,
           episode=episode, rendered_on=day.isoformat(), files=files, caption=words,
           version=int(entry.get("version") or 0) + 1)
    return get(ident)


def edit(ident: str, patch: dict) -> dict:
    """Your changes: the host's line / reaction / why / hype text / caption (written back to the inbox file, checked
    again, redrawn without new faces: a new reaction is drawn by render()), status, url."""
    entry = get(ident)
    item = entry["item"]
    if item is None:
        raise ValueError("The inbox file is not valid JSON")
    editable = ("headline", "quote", "why", "hype", "hook", "body", "reaction", "prop", "pose", "poster_host")
    words = {key: patch[key] for key in editable if patch.get(key) is not None}
    if words:
        changed = json.loads(json.dumps(item))
        changed.update({k: words[k] for k in ("headline", "quote", "why", "reaction") if k in words})
        if "poster_host" in words:
            host_id = words["poster_host"]
            if host_id and host_id not in {host["id"] for host in showcase.host_choices()}:
                raise ValueError("Choose a saved design character.")
            changed["poster_host"] = host_id or None
            if host_id != item.get("poster_host"):
                changed["pose"] = None
        if "prop" in words:
            changed["prop"] = words["prop"] or None  # "" = none
        if "pose" in words:
            changed["pose"] = words["pose"] or None  # "" = follow the reaction, "none" = standing
        if "hype" in words:
            changed["hype_check"] = {**changed.get("hype_check", {}), "text": words["hype"]}
        for key in ("hook", "body"):
            if key in words:
                changed["caption"] = {**changed.get("caption", {}), key: words[key]}
        errors = [p for p in check(changed) if p["level"] == "error"]
        if errors:
            raise ValueError("; ".join(f"{p['field']}: {p['message']}" for p in errors))
        _write(inbox() / f"{ident}.json", changed)
        if entry["files"]:
            entry = render(ident, make_faces=False)
    fields = {}
    if patch.get("status"):
        if patch["status"] not in STATUSES:
            raise ValueError(f"Status is one of {', '.join(STATUSES)}")
        if patch["status"] == "published" and not entry["files"]:
            raise ValueError("Draw the pages first")
        fields["status"] = patch["status"]
    if "url" in patch:
        fields["url"] = str(patch["url"] or "").strip()[:500]
        if fields["url"] and entry["files"]:
            fields["status"] = "published"
    if fields.get("status") == "published" and entry.get("design") != entry.get("rendered_design"):
        raise ValueError("Draw the pages with the saved design first")
    if fields.get("status") == "published" and entry["status"] != "published":
        fields["published_at"] = round(time.time())
    if fields:
        _store(ident, **fields)
        posted = fields.get("status", entry["status"]) == "published"
        if posted or entry["status"] == "published":
            _remember(ident, posted)  # the history: added, updated (a new link) or removed (not posted after all)
    elif words and entry["status"] == "published":
        _remember(ident, True)
    return get(ident)


# ------------------------------------------------------------------ the research procedure's commands

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Release Watch: the research procedure's commands")
    parser.add_argument("--status", action="store_true", help="last post, items waiting, backlog: may I research?")
    parser.add_argument("--covered", action="store_true", help="everything posted or in the inbox: never repeat it")
    parser.add_argument("--backlog", action="store_true", help="candidates found earlier and not picked yet")
    parser.add_argument("--find", metavar="TEXT", help="backlog candidates matching an id, model name or maker")
    parser.add_argument("--sources", action="store_true", help="list the approved publishers")
    parser.add_argument("--shortlist", metavar="FILE", help="add a JSON list of candidates to the backlog")
    parser.add_argument("--by", default="", help="who researched (claude-code | codex), with --shortlist")
    parser.add_argument("--check", metavar="FILE", help="check an item JSON (exit 1 on errors)")
    parser.add_argument("--review", metavar="FILE", help="print an item's facts beside their quotes, for the user")
    args = parser.parse_args(argv)
    code = 0
    if args.status:
        status = cadence()
        last = status["last"]
        print(f"next: {status['next']}")
        print(status["message"])
        print(f"last post: {last['day']} · {last['title']}" if last else "last post: none")
        for waiting in status["waiting"]:
            print(f"waiting: {waiting['id']} · {waiting['title']} · {waiting['status']}")
        print(f"backlog: {status['backlog']} candidate(s) (--backlog)")
        kicks = series().get("sidekicks") or []
        print(f"host: {series()['host']} · sidekicks: {', '.join(kicks) or 'none (no exchange)'}")
    if args.covered:
        print("\n".join(covered()) or "nothing yet")
    if args.find is not None:
        found = find_candidates(args.find)
        print(f"match: {len(found)}" + ("" if found else f" (nothing in the backlog matches {args.find!r})"))
        for c in found:
            print(f"{c['cid']} · score {c.get('score', '?')} · {c['title']} · {c['maker']} · "
                  f"{LANES.get(c.get('lane'), c.get('lane', '?'))} · released {c['released']} · {c['url']}"
                  f"\n    {c['pitch']}")
    if args.backlog:
        for c in candidates():
            print(f"{c['cid']} · score {c.get('score', '?')} · {c['title']} · {c['maker']} · "
                  f"{LANES.get(c.get('lane'), c.get('lane', '?'))} · released {c['released']} · {c['url']}"
                  f"\n    {c['pitch']}")
        if not candidates():
            print("backlog empty")
    if args.sources:
        for publisher in publishers():
            print(f"{publisher['name']}: {', '.join(publisher['prefixes'])}")
    if args.shortlist:
        data = _read(Path(args.shortlist), None)
        added, refused = add_shortlist(data if data is not None else "", args.by)
        for candidate in added:
            print(f"added: {candidate['cid']} · {candidate['title']}")
        for problem in refused:
            print(f"refused: {problem}")
        code = 1 if refused and not added else code
    for path, mode in ((args.check, "check"), (args.review, "review")):
        if not path:
            continue
        data = _read(Path(path), None)
        if not isinstance(data, dict):
            print(f"error: {path} is not a JSON object")
            return 1
        if mode == "review":
            print(review_text(data))
            continue
        titles = {e["id"]: (e["item"] or {}).get("title", "") for e in items() if e["id"] != data.get("id")}
        problems = check(data, titles, history())
        for problem in problems:
            print(f"{problem['level']}: {problem['field']}: {problem['message']}")
        if any(p["level"] == "error" for p in problems):
            return 1
        print(f"ok: {data.get('id')} — save it as {inbox() / (str(data.get('id')) + '.json')}")
    return code


if __name__ == "__main__":
    sys.exit(main())

