"""Daily Dose: a daily Instagram carousel of light India news and fun facts, told by a desi cast (Social → Daily
Dose, DailyDose.jsx, api/daily_dose.py). Research happens OUTSIDE the app, like Release Watch: Claude Code
(.claude/skills/daily-dose) or Codex follow docs/daily-dose-research.md and write ONE JSON item into
data/daily_dose/inbox/<id>.json. The app checks it, shows each fact beside its verbatim quote for your approval,
and draws the pages. Every post has its OWN heading (the day's news decides it) and one of FORMATS.

Rules the checker enforces: sources must match app/social/daily_sources.json (official bodies, sports bodies,
established news outlets, reference pages); every number shown is in that panel's verbatim evidence (the cast's lines
may use any item quote); lengths are refused, never cut; OFF_LIMITS topics (party politics, communal / religious
conflict, caste, crime victims) are refused; a story already posted is refused. The caption always says the
characters are AI-generated (the 2026 IT Rules ask for synthetic content to be labelled).

    python -m app.social.daily_dose --status | --sources | --covered | --check FILE | --review FILE
"""
import argparse
import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from threading import Lock

from PIL import Image, ImageDraw

from ..clips import carousel
from ..config import settings
from ..files import atomic_output
from . import release_watch as rw
from . import showcase

SOURCES = Path(__file__).resolve().parent / "daily_sources.json"
# format → (label on the page, panels min..max, what each panel needs besides title + fact)
FORMATS = {
    "scene": ("AAJ KA SCENE", (2, 4), ()),
    "sach_jhooth": ("SACH YA JHOOTH?", (1, 3), ("claim", "answer")),
    "numbers": ("DESI NUMBERS", (1, 2), ("number", "number_label")),
    "samjhao": ("NANI SAMJHAAO", (1, 1), ("steps",)),
    "trending": ("TRENDING KYUN HAI?", (1, 2), ()),
    "aaj_ke_din": ("AAJ KE DIN", (1, 3), ("year",)),
    "jugaad": ("JUGAAD OF THE WEEK", (1, 1), ()),
}
FORMAT_NAMES = {"scene": "Aaj Ka Scene", "sach_jhooth": "Sach Ya Jhooth?", "numbers": "Desi Numbers",
                "samjhao": "Nani Samjhaao", "trending": "Trending Kyun Hai?", "aaj_ke_din": "Aaj Ke Din",
                "jugaad": "Jugaad of the Week"}
# a suggestion only (the day's news decides): Monday = a rule explained … Sunday = the weekly jugaad
WEEKDAY = ("samjhao", "numbers", "sach_jhooth", "trending", "scene", "aaj_ke_din", "jugaad")
LANES = {"news": "Today's news", "sports": "Sports", "trending": "Trending & funny", "local": "Local & city",
         "money": "Money & rules", "science": "Science & space", "weather": "Weather", "history": "History",
         "offbeat": "Offbeat & jugaad"}
OFFICIAL_FIRST = ("money", "science", "weather")  # lanes with an official source for nearly every fact
LIMITS = {"heading": 44, "intro": 90, "title": 48, "fact": 180, "claim": 120, "number": 10, "number_label": 28,
          "step": 80, "line": 90, "evidence": 400, "hook": 125, "body": 600}
MAX_LINES = 2  # cast lines per panel
MAX_CAST = 4
# never joked about (refused): party politics, communal / religious conflict, caste, crime and its victims
OFF_LIMITS = re.compile(
    r"\b(bjp|congress party|indian national congress|aam aadmi|aap party|tmc|trinamool|dmk|aiadmk|shiv sena|ncp|bsp|"
    r"samajwadi|rjd|election|elections|electoral|polling booth|vote bank|ruling party|opposition party|communal|"
    r"riot|riots|lynch\w*|caste|casteist|dalit|temple dispute|mosque|masjid|blasphemy|conversion racket|rape|"
    r"murder\w*|suicide|molest\w*|acid attack|kidnap\w*|victim\w*|terror\w*)\b", re.I)
# allowed, but the cast's lines must stay about the news, never mock the person (a warning)
CAREFUL = re.compile(r"\b(prime minister|chief minister|modi|governor|chief justice|supreme court)\b", re.I)
AI_LABEL = "Characters are AI-generated."
GUESS_LINE = "Tumhara guess kya hai? Comment mein likho!"
DEFAULT_SERIES = {"name": "Daily Dose", "tagline": "Roz ki khabar, thodi masala ke saath",
                  "signature": "ROZ KA DOSE", "cast": [], "anchor": ""}
STATUSES = ("queued", "rendered", "published", "skipped")

_lock = Lock()


# ------------------------------------------------------------------ files

def folder() -> Path:
    return settings.data_dir / "daily_dose"


def inbox() -> Path:
    return folder() / "inbox"


def post_dir(ident: str) -> Path:
    return folder() / "posts" / ident


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path) as staged:
        staged.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _state() -> dict:
    state = _read(folder() / "state.json", {})
    return state if isinstance(state, dict) and isinstance(state.get("items"), dict) else {"items": {}}


def _store(ident: str, **fields) -> dict:
    with _lock:
        state = _state()
        state["items"].setdefault(ident, {}).update(fields)
        _write(folder() / "state.json", state)
        return state["items"][ident]


def series() -> dict:
    return {**DEFAULT_SERIES, **_read(folder() / "series.json", {})}


def save_series(patch: dict) -> dict:
    current = _read(folder() / "series.json", {})
    for key in ("name", "tagline", "signature"):
        if patch.get(key) is not None:
            current[key] = re.sub(r"\s+", " ", str(patch[key])).strip()[:60]
    if patch.get("cast") is not None:
        cast = list(dict.fromkeys(str(k) for k in patch["cast"] if str(k)))[:MAX_CAST]
        for ident in cast:
            showcase.host_member(ident)  # a design character, else KeyError / ValueError
        current["cast"] = cast
    if patch.get("anchor") is not None:
        current["anchor"] = str(patch["anchor"])
    if current.get("anchor") and current["anchor"] not in current.get("cast", []):
        raise ValueError("The anchor must be one of the cast")
    _write(folder() / "series.json", current)
    return series()


def publishers() -> list[dict]:
    return _sources_file()["publishers"]


def _sources_file() -> dict:
    return json.loads(SOURCES.read_text(encoding="utf-8"))


def leads() -> list[dict]:
    """Feeds to scan for story ideas (never sources themselves: open the article and quote it)."""
    return _sources_file().get("leads", [])


def satire(url: str) -> bool:
    bare = re.sub(r"^https?://(www\.)?", "", str(url or "").strip(), flags=re.I).lower()
    return any(bare.startswith(prefix) for prefix in _sources_file().get("never", {}).get("prefixes", []))


def publisher(url: str) -> dict | None:
    bare = re.sub(r"^https?://(www\.)?", "", str(url or "").strip(), flags=re.I)
    if bare == str(url or "").strip() or not bare:
        return None
    for entry in publishers():
        if any(bare.lower().startswith(prefix.lower()) for prefix in entry["prefixes"]):
            return entry
    return None


# ------------------------------------------------------------------ checking

def same_story(text) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def history() -> list[dict]:
    """Posted items, newest first: [{id, heading, titles, format, day, url}]."""
    posted = []
    for ident, entry in _state()["items"].items():
        if entry.get("status") == "published":
            posted.append({"id": ident, "heading": entry.get("heading", ident), "titles": entry.get("titles", []),
                           "format": entry.get("format", ""), "day": entry.get("published_on", ""),
                           "url": entry.get("url", "")})
    return sorted(posted, key=lambda p: p["day"], reverse=True)


def check(item: dict, ident: str | None = None, posted: list[dict] | None = None) -> list[dict]:
    """[{level: error|warning, field, message}]: an error keeps the item from being drawn."""
    problems: list[dict] = []

    def error(field, message):
        problems.append({"level": "error", "field": field, "message": message})

    def warn(field, message):
        problems.append({"level": "warning", "field": field, "message": message})

    def text(field, value, limit, required=True) -> str:
        if value is None or str(value).strip() == "":
            if required:
                error(field, "missing")
            return ""
        value = str(value)
        if len(value) > limit:
            error(field, f"{len(value)} characters, at most {limit} (shorten it: the page never cuts)")
        return value

    if not isinstance(item, dict):
        return [{"level": "error", "field": "item", "message": "not a JSON object"}]
    fmt = item.get("format")
    if fmt not in FORMATS:
        error("format", f"one of {', '.join(FORMATS)}")
        return problems
    _, (least, most), needs = FORMATS[fmt]
    sources = item.get("sources") if isinstance(item.get("sources"), list) else []
    if not sources:
        error("sources", "at least one source")
    kinds = []
    for k, source in enumerate(sources):
        found = publisher(source.get("url") if isinstance(source, dict) else None)
        kinds.append(found["kind"] if found else None)
        if satire(source.get("url") if isinstance(source, dict) else None):
            error(f"sources[{k}]", "a satire site: its news is made up, so it is never a source (and its jokes are "
                                   "never copied)")
        elif not found:
            error(f"sources[{k}]", "not an approved source (app/social/daily_sources.json): "
                                   f"{(source or {}).get('url') if isinstance(source, dict) else source!r}")
    cast = series().get("cast") or []
    words = [text("heading", item.get("heading"), LIMITS["heading"]), text("intro", item.get("intro"),
                                                                          LIMITS["intro"], False)]
    evidence_all: list[str] = []
    lines: list[tuple[str, str]] = []
    panels = item.get("panels") if isinstance(item.get("panels"), list) else []
    if not least <= len(panels) <= most:
        error("panels", f"{FORMAT_NAMES[fmt]} has {least}-{most} panels")
    for p, panel in enumerate(panels):
        where = f"panels[{p}]"
        if not isinstance(panel, dict):
            error(where, "not an object")
            continue
        if panel.get("lane") not in LANES:
            error(f"{where}.lane", f"one of {', '.join(LANES)}")
        source = panel.get("source")
        if not isinstance(source, int) or not 0 <= source < len(sources):
            error(f"{where}.source", "the index of one of the sources")
        elif panel.get("lane") in OFFICIAL_FIRST and kinds[source] not in ("official", None):
            warn(f"{where}.source", f"{LANES[panel['lane']]}: use the official body's own page when it has one")
        evidence = text(f"{where}.evidence", panel.get("evidence"), LIMITS["evidence"])
        evidence_all.append(evidence)
        shown = [text(f"{where}.title", panel.get("title"), LIMITS["title"]),
                 text(f"{where}.fact", panel.get("fact"), LIMITS["fact"])]
        if "claim" in needs:
            shown.append(text(f"{where}.claim", panel.get("claim"), LIMITS["claim"]))
            if not isinstance(panel.get("answer"), bool):
                error(f"{where}.answer", "true (sach) or false (jhooth)")
        if "number" in needs:
            shown.append(text(f"{where}.number", panel.get("number"), LIMITS["number"]))
            words.append(text(f"{where}.number_label", panel.get("number_label"), LIMITS["number_label"]))
        if "year" in needs:
            year = panel.get("year")
            if not isinstance(year, int) or not 1 <= year <= date.today().year:
                error(f"{where}.year", "the year, a whole number")
            elif str(year) not in evidence:
                error(f"{where}.year", f"{year} appears in no evidence quote")
        if "steps" in needs:
            steps = panel.get("steps") if isinstance(panel.get("steps"), list) else []
            if not 2 <= len(steps) <= 4:
                error(f"{where}.steps", "2-4 steps")
            shown += [text(f"{where}.steps[{k}]", step, LIMITS["step"]) for k, step in enumerate(steps)]
        for value in shown:
            invented = rw.unsupported(value, evidence)
            if invented:
                error(where, f"number(s) {', '.join(sorted(invented))} are not in this panel's evidence quote")
        words += shown
        talk = panel.get("lines") if isinstance(panel.get("lines"), list) else []
        if len(talk) > MAX_LINES:
            error(f"{where}.lines", f"at most {MAX_LINES} lines")
        for k, turn in enumerate(talk[:MAX_LINES]):
            if not isinstance(turn, dict):
                error(f"{where}.lines[{k}]", "an object: who, line")
                continue
            if turn.get("who") not in cast:
                error(f"{where}.lines[{k}].who", "one of the cast: " + (", ".join(cast) or
                                                                       "none set in Series settings"))
            if turn.get("reaction") is not None and turn.get("reaction") not in rw.REACTIONS:
                error(f"{where}.lines[{k}].reaction", f"one of {', '.join(rw.REACTIONS)}")
            lines.append((f"{where}.lines[{k}].line", text(f"{where}.lines[{k}].line", turn.get("line"),
                                                          LIMITS["line"])))
    caption = item.get("caption") if isinstance(item.get("caption"), dict) else {}
    lines += [("intro", words[1]), ("caption.hook", text("caption.hook", caption.get("hook"), LIMITS["hook"])),
              ("caption.body", text("caption.body", caption.get("body"), LIMITS["body"]))]
    every = " ".join(evidence_all)
    for field, value in lines:
        invented = rw.unsupported(value, every)
        if invented:
            error(field, f"number(s) {', '.join(sorted(invented))} appear in no evidence quote")
    everything = " ".join([*words, *(v for _, v in lines)])
    banned = sorted({m.group(0).lower() for m in OFF_LIMITS.finditer(everything)})
    if banned:
        error("topic", f"off-limits for this series ({', '.join(banned)}): no party politics, communal or caste "
                       "conflict, crime or its victims. Pick another story")
    careful = sorted({m.group(0).lower() for m in CAREFUL.finditer(everything)})
    if careful:
        warn("topic", f"mentions {', '.join(careful)}: keep the jokes on the news itself, never on the person")
    if _date(item.get("researched_at")) is None:
        error("researched_at", "the research date, YYYY-MM-DD")
    if item.get("researched_by") not in ("claude-code", "codex"):
        warn("researched_by", "claude-code or codex")
    for p, panel in enumerate(panels):
        if not isinstance(panel, dict):
            continue
        if not panel.get("lines"):
            warn(f"panels[{p}].lines", "no cast line: the fun is in their reactions")
    posted = history() if posted is None else posted
    titles = {same_story(t) for entry in posted if entry["id"] != ident for t in entry.get("titles", [])}
    for p, panel in enumerate(panels):
        if isinstance(panel, dict) and same_story(panel.get("title")) in titles:
            error(f"panels[{p}].title", "already posted: pick another story")
    if fmt == "jugaad" and any(entry["format"] == "jugaad" and _days_ago(entry["day"]) < 6 for entry in posted
                               if entry["id"] != ident):
        warn("format", "Jugaad of the Week was posted less than 6 days ago")
    return problems


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _days_ago(day) -> int:
    parsed = _date(day)
    return (date.today() - parsed).days if parsed else 9999


def items() -> list[dict]:
    """Every inbox file with its state and problems, newest first."""
    entries = []
    state = _state()["items"]
    for path in sorted(inbox().glob("*.json"), reverse=True) if inbox().is_dir() else []:
        ident = path.stem
        item = _read(path, None)
        problems = check(item, ident) if isinstance(item, dict) else [
            {"level": "error", "field": "file", "message": "not valid JSON"}]
        saved = state.get(ident, {})
        entries.append({"id": ident, "item": item if isinstance(item, dict) else None, "problems": problems,
                        "ok": not any(p["level"] == "error" for p in problems),
                        "status": saved.get("status", "queued"), "files": saved.get("files", []),
                        "caption": saved.get("caption", ""), "url": saved.get("url", "")})
    return entries


def get(ident: str) -> dict:
    for entry in items():
        if entry["id"] == ident:
            return entry
    raise KeyError(ident)


def cadence() -> dict:
    """next = research | post_waiting (an item is queued or drawn: post or skip it first) | done_today; plus the
    format the weekday suggests (the day's news may pick another)."""
    posted = history()
    last = posted[0] if posted else None
    waiting = [{"id": e["id"], "heading": (e["item"] or {}).get("heading", e["id"]), "status": e["status"]}
               for e in items() if e["status"] in ("queued", "rendered")]
    suggest = WEEKDAY[date.today().weekday()]
    if last and _days_ago(last["day"]) == 0:
        nxt, message = "done_today", "You posted today's dose. Next one tomorrow."
    elif waiting:
        nxt, message = "post_waiting", f"{len(waiting)} waiting: post or skip \"{waiting[0]['heading']}\" first."
    else:
        nxt, message = "research", "Ready for today's dose."
    return {"next": nxt, "message": message, "waiting": waiting, "suggested_format": suggest,
            "suggested_name": FORMAT_NAMES[suggest], "last": last}


def review(item: dict) -> list[dict]:
    """Every fact shown beside its verbatim quote and link, then the lines in the cast's voice."""
    sources = item.get("sources") or []
    rows = []
    for p, panel in enumerate(item.get("panels") or []):
        if not isinstance(panel, dict):
            continue
        source = sources[panel["source"]] if isinstance(panel.get("source"), int) and \
            0 <= panel["source"] < len(sources) else {}
        shown = [panel.get("title"), panel.get("fact"), panel.get("claim"),
                 f"{panel.get('number')} {panel.get('number_label')}" if panel.get("number") else None,
                 str(panel.get("year")) if panel.get("year") else None, *(panel.get("steps") or [])]
        if "answer" in panel:
            shown.append("Answer: " + ("SACH" if panel["answer"] else "JHOOTH"))
        rows.append({"field": f"Panel {p + 1} ({LANES.get(panel.get('lane'), '?')})",
                     "shown": " / ".join(str(s) for s in shown if s), "evidence": str(panel.get("evidence", "")),
                     "url": source.get("url", ""), "source": source.get("title", "")})
    for p, panel in enumerate(item.get("panels") or []):
        for turn in (panel.get("lines") or []) if isinstance(panel, dict) else []:
            rows.append({"field": f"Panel {p + 1} · {turn.get('who')}", "shown": str(turn.get("line", "")),
                         "evidence": "", "url": "", "source": ""})
    caption = item.get("caption") or {}
    for field, shown in (("Heading", item.get("heading")), ("Intro", item.get("intro")),
                         ("Caption hook", caption.get("hook")), ("Caption body", caption.get("body"))):
        if shown:
            rows.append({"field": field, "shown": str(shown), "evidence": "", "url": "", "source": ""})
    return rows


def review_text(item: dict) -> str:
    def clean(value) -> str:
        return re.sub(r"\s*\n\s*", " / ", str(value)).replace("|", "/")

    fmt = FORMAT_NAMES.get(item.get("format"), item.get("format"))
    out = [f"**{item.get('heading')}** ({fmt}, researched {item.get('researched_at')})", "",
           "| Shown on the page | Quote | Source |", "|---|---|---|"]
    rows = review(item)
    out += [f"| **{r['field']}**: {clean(r['shown'])} | \"{clean(r['evidence'])}\" | [{clean(r['source'] or 'page')}]"
            f"({r['url']}) |" for r in rows if r["evidence"]]
    out += ["", "Lines in the cast's voice (numbers in them are checked against the quotes):"]
    out += [f"- **{r['field']}**: {clean(r['shown'])}" for r in rows if not r["evidence"]]
    return "\n".join(out)


# ------------------------------------------------------------------ drawing (Release Watch's comic kit; a saffron
# header so the two series never look alike)

SAFFRON, TEAL, PAPER = (255, 153, 51), (19, 136, 131), (252, 245, 232)
FORMAT_COLOURS = {"scene": SAFFRON, "sach_jhooth": rw.CORAL, "numbers": rw.YELLOW, "samjhao": rw.MINT,
                  "trending": rw.CORAL, "aaj_ke_din": rw.YELLOW, "jugaad": rw.MINT}


def _header(img, draw, info: dict, item: dict, day: date, tag: str, page: str) -> int:
    top = 28
    font, lines = rw._fitted(draw, item["heading"].upper(), rw.W - 2 * rw.M - 70, (60, 54, 48, 42), 2, "head")
    height = 64 + len(lines) * (font.size + 4) + 26
    box = (rw.M, top, rw.W - rw.M - rw.SHADOW, top + height)
    rw._panel(draw, box, SAFFRON, radius=20)
    rw._halftone(img, box, rw._shade(SAFFRON, 0.92), grow="up", radius=18)
    name = carousel.clean(info["name"]).upper()
    name_font = rw._font(28, "head")
    draw.text((rw.M + 26, top + 18), name, font=name_font, fill=rw.NAVY)
    rw._tag(draw, (rw.M + 26 + int(draw.textlength(name, font=name_font)) + 16, top + 14), tag, rw.WHITE, rw.NAVY, 20)
    rw._tag(draw, (box[2] - 22, top + 14), f"{page} · {day.strftime('%d %b').upper()}", rw.NAVY, rw.CREAM, 20, "ra")
    y = top + 62
    for line in lines:
        draw.text(((box[0] + box[2]) // 2, y + font.size // 2), line, font=font, fill=rw.NAVY, anchor="mm")
        y += font.size + 4
    return box[3] + rw.SHADOW


def _footer(draw, info: dict, sources: list[dict]) -> None:
    names = list(dict.fromkeys((publisher(s["url"]) or {}).get("name", "") for s in sources))
    font, fit = rw._fitted(draw, "Source: " + " · ".join(n for n in names if n), 640, (22, 20, 18), 1, "bold")
    draw.text((rw.M, rw.H - 30), fit[0] if fit else "", font=font, fill=rw.NAVY, anchor="ls")
    signature = carousel.clean(info.get("signature", "")).upper()
    if signature:
        draw.text((rw.W - rw.M, rw.H - 30), signature, font=rw._font(28, "head"), fill=rw.NAVY, anchor="rs")


def _box_text(img, draw, box, text: str, fill, sizes=(40, 36, 32, 28, 26), kind="bold") -> None:
    rw._panel(draw, box, fill)
    x0, y0, x1, y1 = box
    font, lines = rw._fitted(draw, carousel.clean(text), x1 - x0 - 60, sizes, 6, kind)
    step = font.size + 10
    y = y0 + max(20, ((y1 - y0) - len(lines) * step) // 2)
    for line in lines:
        draw.text(((x0 + x1) // 2, y + step // 2), line, font=font, fill=rw.NAVY, anchor="mm")
        y += step


def _cast_rows(img, talk: list[dict], faces: list[Image.Image], top: int, floor: int) -> None:
    """Each line: the speaker in a panel + a bubble, sides alternating."""
    if not talk:
        return
    row = (floor - top) // len(talk)
    for k, (turn, face) in enumerate(zip(talk, faces, strict=True)):
        y0, y1 = top + k * row + 6, top + (k + 1) * row - 10
        width = min(round((y1 - y0) * 0.8), 300)
        left = k % 2 == 0
        panel = (rw.M, y0, rw.M + width, y1) if left else (rw.W - rw.M - rw.SHADOW - width, y0, rw.W - rw.M - rw.SHADOW,
                                                            y1)
        figure = rw._host_panel(img, face, panel)
        tip = figure[1] + (figure[3] - figure[1]) // 3
        if left:
            rw._bubble(img, turn["line"], (panel[2] + 50, y0, rw.W - rw.M - rw.SHADOW, y1), (panel[2] - 30, tip),
                       sizes=(34, 30, 27))
        else:
            rw._bubble(img, turn["line"], (rw.M, y0, panel[0] - 50, y1), (panel[0] + 30, tip), sizes=(34, 30, 27))


def _stamp(draw, centre, word: str, colour) -> None:
    font = rw._font(84, "head")
    width = int(draw.textlength(word, font=font)) + 70
    x, y = centre
    draw.rounded_rectangle([x - width // 2, y - 62, x + width // 2, y + 62], radius=18, outline=colour, width=10)
    draw.text((x, y), word, font=font, fill=colour, anchor="mm")


def _cover(item, anchor_face, day, info, total) -> Image.Image:
    img = Image.new("RGB", (rw.W, rw.H), PAPER)
    draw = ImageDraw.Draw(img)
    fmt = item["format"]
    y = _header(img, draw, info, item, day, FORMATS[fmt][0], f"1/{total}") + 24
    floor = rw.H - 70
    panels = item["panels"]
    if fmt == "sach_jhooth":
        teaser = [f"{k + 1}. {p['claim']}" for k, p in enumerate(panels)]
        title = "Sach ya jhooth? Socho, phir swipe karo"
    else:
        teaser = [f"{k + 1}. {p['title']}" for k, p in enumerate(panels)]
        title = "Aaj ki dose mein" if len(panels) > 1 else "Aaj ki dose"
    list_h = 70 + 64 * len(teaser) + (40 if fmt == "sach_jhooth" else 0)
    box = (rw.M, y, rw.W - rw.M - rw.SHADOW, y + list_h)
    rw._panel(draw, box, rw.WHITE)
    rw._tag(draw, (rw.M + 22, y + 16), title.upper(), FORMAT_COLOURS[fmt], rw.NAVY, 22)
    ty = y + 66
    for line in teaser:
        font, fit = rw._fitted(draw, carousel.clean(line), box[2] - box[0] - 50, (32, 28, 24), 2, "bold")
        for part in fit:
            draw.text((rw.M + 24, ty), part, font=font, fill=rw.NAVY)
            ty += font.size + 6
        ty += 18
    top = max(ty, box[3]) + 30
    if anchor_face is not None and floor - top > 240:
        tall = floor - top
        panel = (rw.M, top, rw.M + min(round(tall * 0.8), 400), floor)
        figure = rw._host_panel(img, anchor_face, panel)
        rw._bubble(img, item.get("intro") or "Chalo, aaj ki dose shuru karte hain!",
                   (panel[2] + 50, top, rw.W - rw.M - rw.SHADOW, floor - 20),
                   (panel[2] - 30, figure[1] + (figure[3] - figure[1]) // 3))
    _footer(draw, info, item["sources"])
    return img


def _panel_page(item, panel, faces, day, info, number, total, answer_page=False) -> Image.Image:
    img = Image.new("RGB", (rw.W, rw.H), PAPER)
    draw = ImageDraw.Draw(img)
    fmt = item["format"]
    y = _header(img, draw, info, item, day, FORMATS[fmt][0], f"{number}/{total}") + 20
    right = rw.W - rw.M - rw.SHADOW
    floor = rw.H - 66
    rw._tag(draw, (rw.M, y), LANES[panel["lane"]].upper(), TEAL, rw.WHITE, 22)
    font, fit = rw._fitted(draw, carousel.clean(panel["title"]), right - rw.M, (46, 40, 36), 2, "head")
    y += 48
    for line in fit:
        draw.text((rw.M, y), line, font=font, fill=rw.NAVY)
        y += font.size + 4
    y += 16
    if fmt == "sach_jhooth" and not answer_page:  # the question page: the claim, a big "?", the guess
        _box_text(img, draw, (rw.M, y, right, y + 300), panel["claim"], rw.WHITE, (46, 42, 38, 34), "black")
        draw.text((rw.W // 2, y + 400), "SACH YA JHOOTH?", font=rw._font(70, "head"), fill=rw.CORAL, anchor="mm")
        draw.text((rw.W // 2, y + 470), "Comment karo, phir swipe →", font=rw._font(32, "bold"), fill=rw.NAVY,
                  anchor="mm")
        if faces:  # the anchor asks for guesses
            _cast_rows(img, [{"line": GUESS_LINE}], faces[:1], y + 530, floor - 20)
        _footer(draw, info, [item["sources"][panel["source"]]])
        return img
    if fmt == "sach_jhooth":
        _stamp(draw, (rw.W // 2, y + 66), "SACH!" if panel["answer"] else "JHOOTH!",
               (19, 136, 8) if panel["answer"] else (200, 30, 30))
        y += 150
    elif fmt == "numbers":
        draw.text((rw.W // 2, y + 70), carousel.clean(panel["number"]), font=rw._font(150, "head"), fill=rw.NAVY,
                  anchor="mm")
        draw.text((rw.W // 2, y + 168), carousel.clean(panel["number_label"]).upper(), font=rw._font(34, "head"),
                  fill=TEAL, anchor="mm")
        y += 210
    elif fmt == "aaj_ke_din":
        rw._tag(draw, (rw.W // 2, y), str(panel["year"]), rw.NAVY, rw.YELLOW, 64, "ma")
        y += 110
    fact_h = 230 if fmt != "samjhao" else 150
    _box_text(img, draw, (rw.M, y, right, y + fact_h), panel["fact"], rw.WHITE)
    y += fact_h + rw.SHADOW + 18
    if fmt == "samjhao":
        for k, step in enumerate(panel.get("steps") or []):
            draw.ellipse([rw.M, y, rw.M + 52, y + 52], fill=rw.MINT, outline=rw.NAVY, width=rw.OUT)
            draw.text((rw.M + 26, y + 27), str(k + 1), font=rw._font(30, "head"), fill=rw.NAVY, anchor="mm")
            font, fit = rw._fitted(draw, carousel.clean(step), right - rw.M - 80, (30, 27, 24), 2, "bold")
            for n, line in enumerate(fit):
                draw.text((rw.M + 74, y + 8 + n * (font.size + 6)), line, font=font, fill=rw.NAVY)
            y += 30 + len(fit) * (font.size + 6)
        y += 10
    _cast_rows(img, panel.get("lines") or [], faces, y, floor - 20)
    _footer(draw, info, [item["sources"][panel["source"]]])
    return img


def faces_for(item: dict, info: dict, make: bool = True) -> tuple[Image.Image | None, list[list[Image.Image]]]:
    """The anchor (cover, happy) and one face per cast line, with the line's reaction (cached by showcase)."""
    anchor = None
    if info.get("anchor"):
        anchor = showcase.host_image(info["anchor"], rw.REACTIONS["happy"], make=make, pose="pointing")[0]
    per_panel = []
    for panel in item["panels"]:
        per_panel.append([showcase.host_image(turn["who"], rw.REACTIONS[turn.get("reaction") or "happy"],
                                              make=make)[0] for turn in panel.get("lines") or []])
    return anchor, per_panel


def render_pages(item: dict, anchor, faces: list[list], day: date, out: Path, info: dict | None = None) -> list[str]:
    info = info or series()
    panels = item["panels"]
    pages_per = 2 if item["format"] == "sach_jhooth" else 1
    total = 1 + pages_per * len(panels)
    pages = [_cover(item, anchor, day, info, total)]
    for k, (panel, panel_faces) in enumerate(zip(panels, faces, strict=True)):
        number = 2 + pages_per * k
        if item["format"] == "sach_jhooth":
            pages.append(_panel_page(item, panel, [anchor] if anchor is not None else [], day, info, number, total))
            number += 1
        pages.append(_panel_page(item, panel, panel_faces, day, info, number, total, answer_page=True))
    out.mkdir(parents=True, exist_ok=True)
    names = []
    for k, picture in enumerate(pages, 1):
        name = f"page_{k}.png"
        with atomic_output(out / name) as staged:
            picture.save(staged, format="PNG", optimize=True)
        names.append(name)
    for stale in out.glob("page_*.png"):
        if stale.name not in names:
            stale.unlink()
    return names


def caption(item: dict, info: dict | None = None) -> str:
    info = info or series()
    words = item["caption"]
    sources = "\n".join(f"{(publisher(s['url']) or {}).get('name', '')}: {s['url']}" for s in item["sources"])
    body = "\n\n".join(x for x in (words["hook"], words["body"], "Sources:\n" + sources, AI_LABEL,
                                    carousel.clean(info.get("tagline", ""))) if x)
    tags = rw.norm_tags(words.get("hashtags"), 30)[:rw.IG_MAX_HASHTAGS]
    return body + ("\n.\n.\n.\n" + " ".join(tags) if tags else "")


def render(ident: str, make_faces: bool = True) -> dict:
    entry = get(ident)
    if not entry["ok"]:
        raise ValueError("Fix the item first: " + "; ".join(f"{p['field']}: {p['message']}" for p in entry["problems"]
                                                            if p["level"] == "error"))
    if entry["status"] == "published":
        raise ValueError("Already posted")
    info = series()
    if not info.get("anchor"):
        raise ValueError("Pick the cast and the anchor in Series settings first")
    item = entry["item"]
    anchor, faces = faces_for(item, info, make_faces)
    day = _date(item.get("researched_at")) or date.today()
    files = render_pages(item, anchor, faces, day, post_dir(ident), info)
    words = caption(item, info)
    with atomic_output(post_dir(ident) / "caption.txt") as staged:
        staged.write_text(words + "\n", encoding="utf-8")
    _store(ident, status="rendered", files=files, caption=words, heading=item["heading"], format=item["format"],
           titles=[p.get("title", "") for p in item["panels"]])
    return get(ident)


def set_status(ident: str, status: str | None = None, url: str | None = None) -> dict:
    entry = get(ident)
    fields = {}
    if url is not None:
        fields["url"] = str(url).strip()[:500]
        if fields["url"]:
            status = status or "published"
    if status:
        if status not in STATUSES:
            raise ValueError(f"Status is one of {', '.join(STATUSES)}")
        if status == "published" and not entry["files"]:
            raise ValueError("Draw the pages first")
        fields["status"] = status
        if status == "published":
            fields["published_on"] = date.today().isoformat()
            fields["published_at"] = round(time.time())
    if fields:
        item = entry["item"] or {}
        _store(ident, heading=item.get("heading", ident), format=item.get("format", ""),
               titles=[p.get("title", "") for p in item.get("panels") or [] if isinstance(p, dict)], **fields)
    return get(ident)


# ------------------------------------------------------------------ the research procedure's commands

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", action="store_true", help="may I research today? which format is suggested?")
    parser.add_argument("--sources", action="store_true", help="the approved source prefixes")
    parser.add_argument("--covered", action="store_true", help="stories already posted")
    parser.add_argument("--check", type=Path, metavar="FILE")
    parser.add_argument("--review", type=Path, metavar="FILE")
    args = parser.parse_args(argv)
    if args.status:
        status = cadence()
        info = series()
        print(f"next: {status['next']}")
        print(status["message"])
        print(f"suggested format today: {status['suggested_format']} ({status['suggested_name']})")
        print(f"cast: {', '.join(info.get('cast') or []) or 'none (set it in Series settings)'} · anchor: "
              f"{info.get('anchor') or 'none'}")
        for waiting in status["waiting"]:
            print(f"waiting: {waiting['id']} · {waiting['heading']} · {waiting['status']}")
    if args.sources:
        for entry in publishers():
            print(f"{entry['name']} [{entry['kind']}]: {', '.join(entry['prefixes'])}")
        print("\nLeads (scan for ideas; open the article and quote it):")
        for lead in leads():
            print(f"  {lead['name']} [{lead['lane']}]: {lead['url']}")
        never = _sources_file().get("never", {}).get("prefixes", [])
        print("Never a source (satire, made-up news): " + ", ".join(never))
    if args.covered:
        for entry in history():
            print(f"{entry['day']} · {entry['heading']} · {'; '.join(entry['titles'])}")
    for path, show in ((args.check, False), (args.review, True)):
        if not path:
            continue
        item = _read(path, None)
        problems = check(item, path.stem) if isinstance(item, dict) else [
            {"level": "error", "field": "file", "message": "not valid JSON"}]
        for p in problems:
            print(f"{p['level']}: {p['field']}: {p['message']}")
        if any(p["level"] == "error" for p in problems):
            return 1
        print(review_text(item) if show else f"ok: {path.stem}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
