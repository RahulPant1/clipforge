"""A Medium article from a Release Watch item, written mostly by YOU (Projects → Release Watch → Medium article).

Medium's AI content policy (help.medium.com, "Artificial Intelligence (AI) content policy"): AI-assisted writing must
be disclosed at the start of the story; mostly-AI writing with little human editing is not distributed; AI-written
stories can't go behind the paywall; AI-generated images need a caption saying so. So nothing here is model-written:
- the facts are the item's VERBATIM evidence quotes from the makers' official pages (already checked by
  release_watch.check and approved by you in the fact review), each linked to its page, with the stat labels
  as bold leads; no sentence the research agent wrote is reused
- the GPU line is release_watch.gpu_summary() (arithmetic + a fixed sentence)
- the title, your take and the optional sections are typed by you; the app only asks guiding questions
- a disclosure paragraph opens the story; page 1's picture gets an AI-image caption (GPU Uncle is AI-made art)
share() counts your words against the app's own text (the makers' quotes are theirs, counted apart); copied() flags
answers that copy 8+ words in a row from the AI-written research text; repeats() flags a take too close to an earlier
article's. Saved per item as posts/<id>/medium.json, apart from the Instagram post (its status never changes here).
"""
import html
import re
import time

from . import release_watch as rw

MIN_TAKE = 150  # words in "My take" before the article is ready to copy
COPY_RUN = 8  # this many words in a row from the AI-written research text = copied, not yours
SIMILAR = 0.35  # 3-word-shingle Jaccard between two takes above this = too close to an earlier article
LIMITS = {"title": 100, "subtitle": 140, "take": 4000, "run": 1500, "doubts": 1500, "try": 1500, "url": 300}
TEXT_FIELDS = ("take", "run", "doubts", "try")
PROMPTS = {  # guiding questions only: the app never writes these sections
    "title": "Your own title (Medium shows it big). Say what YOU think it means, not the press line.",
    "subtitle": "Optional one-line subtitle.",
    "take": "Why did this release catch your eye? What does it change for people like your readers? Would you use "
            "it, and for what? Write it the way you'd explain it to a friend.",
    "run": "Optional: would you run it yourself? On what machine, or why not?",
    "doubts": "Optional: what are you not sure about yet? What would you want to see tested?",
    "try": "Optional: what would you try first with it?",
}
HEADINGS = {"take": "My take", "facts": "What {maker} says", "run": "Can you run it at home?",
            "doubts": "What I'm not sure about", "try": "What I'd try first", "sources": "Sources"}
DISCLOSURE = ("A note on how this was made: AI tools helped me find this release and collect the quotes below from "
              "{maker}'s official pages. I checked each quote against those pages. The opinions in this story "
              "are my own and written by me.")
IMAGE_CAPTION = ("This image includes AI-generated artwork: the GPU Uncle character was created with an AI image "
                 "program. The facts on it are quoted from the official sources listed below.")
WORD = re.compile(r"[\w'’]+")


def path(ident: str):
    return rw.post_dir(ident) / "medium.json"


def load(ident: str) -> dict:
    data = rw._read(path(ident), {})
    return {key: str(data.get(key) or "") for key in LIMITS} | {"updated_at": data.get("updated_at")}


def save(ident: str, patch: dict) -> dict:
    """Store your answers (trimmed to LIMITS; unknown keys ignored) and return the built article."""
    entry = rw.get(ident)  # KeyError → 404
    if not isinstance(entry.get("item"), dict):
        raise ValueError("This inbox file is not a readable item")
    current = load(ident)
    for key, most in LIMITS.items():
        if key in patch and patch[key] is not None:
            text = str(patch[key]).replace("\r\n", "\n").strip()
            current[key] = re.sub(r"\s+", " ", text) if key in ("title", "subtitle", "url") else text
            current[key] = current[key][:most]
    current["updated_at"] = round(time.time())
    rw._write(path(ident), current)
    return build(entry, current)


def words(text: str) -> list[str]:
    return WORD.findall(str(text or "").lower())


def facts(item: dict) -> list[dict]:
    """One row per distinct (source, quote), in page order: stats → clever → local → detail points. Stat value +
    label become the bold lead (several stats can share a quote); other quotes stand alone."""
    rows, seen = [], {}
    sources = item.get("sources") or []

    def add(obj: dict, lead: str = "") -> None:
        evidence = str(obj.get("evidence") or "").strip()
        k = obj.get("source")
        if not evidence or not isinstance(k, int) or not 0 <= k < len(sources):
            return
        key = (k, evidence)
        if key not in seen:
            seen[key] = len(rows)
            src = sources[k]
            rows.append({"leads": [], "quote": evidence, "url": src.get("url", ""),
                         "source": src.get("title") or rw.publisher_of(src.get("url", "")) or src.get("url", "")})
        if lead and lead not in rows[seen[key]]["leads"]:
            rows[seen[key]]["leads"].append(lead)

    for stat in item.get("stats") or []:
        add(stat, f"{stat.get('value', '')} {str(stat.get('label', '')).lower()}".strip())
    for key in ("clever", "local"):
        if isinstance(item.get(key), dict):
            add(item[key])
    for page in item.get("pages") or []:
        for point in page.get("points") or []:
            add(point)
    return rows


def ai_text(item: dict) -> str:
    """Everything the research agent (an AI) wrote in its own words: answers must not copy it."""
    parts = [item.get(k, "") for k in ("headline", "quote", "why")]
    parts += [(item.get("hype_check") or {}).get("text", ""), (item.get("clever") or {}).get("text", ""),
              (item.get("local") or {}).get("text", "")]
    parts += [(item.get("caption") or {}).get(k, "") for k in ("hook", "body")]
    for page in item.get("pages") or []:
        parts += [page.get("aside", "")] + [p.get("text", "") for p in page.get("points") or []]
    return " \n ".join(str(p or "") for p in parts)


def _runs(tokens: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)}


def copied(answer: str, source: str, n: int = COPY_RUN) -> bool:
    return bool(_runs(words(answer), n) & _runs(words(source), n))


def similarity(a: str, b: str) -> float:
    x, y = _runs(words(a), 3), _runs(words(b), 3)
    return len(x & y) / len(x | y) if x and y else 0.0


def repeats(ident: str, take: str) -> list[str]:
    """Earlier articles whose take is too close to this one (Medium: no near-identical, templated posts)."""
    found = []
    for other in sorted((rw.folder() / "posts").glob("*/medium.json")):
        if other.parent.name == ident:
            continue
        earlier = rw._read(other, {}).get("take", "")
        if earlier and similarity(take, earlier) > SIMILAR:
            found.append(other.parent.name)
    return found


def _blocks(entry: dict, answers: dict) -> list[tuple[str, str, str]]:
    """The article as (kind, text, who) blocks; who = you | app | quote | note (disclosure, image caption, source
    links: required notes, not counted as writing). Kinds: title subtitle disclosure image
    h2 p quote link."""
    item = entry["item"]
    maker = item.get("maker", "the maker")
    out = [("title", answers["title"], "you")]
    if answers["subtitle"]:
        out.append(("subtitle", answers["subtitle"], "you"))
    out.append(("disclosure", DISCLOSURE.format(maker=maker), "note"))
    if entry.get("files"):
        out.append(("image", IMAGE_CAPTION, "note"))
    out += [("h2", HEADINGS["take"], "app")] + [("p", para, "you") for para in _paragraphs(answers["take"])]
    rows = facts(item)
    if rows:
        out.append(("h2", HEADINGS["facts"].format(maker=maker), "app"))
        for row in rows:
            out.append(("quote", row, "quote"))
    if isinstance(item.get("local"), dict):
        out += [("h2", HEADINGS["run"], "app"), ("p", rw.gpu_summary(item["local"]), "app")]
        out += [("p", para, "you") for para in _paragraphs(answers["run"])]
    for key in ("doubts", "try"):
        if answers[key]:
            out += [("h2", HEADINGS[key], "app")] + [("p", para, "you") for para in _paragraphs(answers[key])]
    sources = [s for s in item.get("sources") or [] if isinstance(s, dict) and s.get("url")]
    if sources:
        out.append(("h2", HEADINGS["sources"], "app"))
        out += [("link", s, "note") for s in sources]
    return out


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", str(text or "")) if p.strip()]


def _plain(kind: str, value) -> str:
    if kind == "quote":
        return ", ".join(value["leads"]) + " " + value["quote"] + " " + value["source"]
    if kind == "link":
        return f"{rw.publisher_of(value['url']) or ''} {value.get('title', '')}"
    return str(value)


def share(blocks: list[tuple[str, str, str]]) -> dict:
    count = {"you": 0, "app": 0, "quote": 0}
    for kind, value, who in blocks:
        if who == "note":
            continue
        if kind == "quote":  # the bold leads are the app's labels, the quote is the maker's
            count["app"] += len(words(", ".join(value["leads"])))
            count["quote"] += len(words(value["quote"]))
        else:
            count[who] += len(words(_plain(kind, value)))
    own = count["you"] + count["app"]
    return {"yours": count["you"], "app": count["app"], "quoted": count["quote"],
            "share": round(count["you"] / own, 2) if own else 0.0}


def markdown(blocks: list[tuple[str, str, str]], image_name: str = "page_1.png") -> str:
    lines = []
    for kind, value, _ in blocks:
        if kind == "title":
            lines.append(f"# {value}")
        elif kind == "subtitle":
            lines.append(f"## {value}")
        elif kind == "disclosure":
            lines.append(f"*{value}*")
        elif kind == "image":
            lines.append(f"![{value}]({image_name})\n*{value}*")
        elif kind == "h2":
            lines.append(f"## {value}")
        elif kind == "quote":
            lead = f"**{', '.join(value['leads'])}**: " if value["leads"] else ""
            lines.append(f"> {lead}“{value['quote']}” ([{value['source']}]({value['url']}))")
        elif kind == "link":
            item = (f"- [{value.get('title') or value['url']}]({value['url']})"
                    f" ({rw.publisher_of(value['url']) or 'official page'})")
            if lines and lines[-1].startswith("- ["):
                lines[-1] += "\n" + item
                continue
            lines.append(item)
        else:
            lines.append(value)
    return "\n\n".join(lines) + "\n"


def to_html(blocks: list[tuple[str, str, str]]) -> str:
    """For the clipboard: Medium's editor keeps headings, italics, quotes and links when this is pasted. The
    picture can't come from localhost, so its caption stands where you add the image by hand."""
    e = html.escape
    parts, links = [], []
    for kind, value, _ in blocks:
        if kind == "title":
            parts.append(f"<h1>{e(value)}</h1>")
        elif kind == "subtitle":
            parts.append(f"<h2>{e(value)}</h2>")
        elif kind == "disclosure":
            parts.append(f"<p><em>{e(value)}</em></p>")
        elif kind == "image":
            parts.append(f"<p><em>{e(value)}</em></p>")
        elif kind == "h2":
            parts.append(f"<h3>{e(value)}</h3>")
        elif kind == "quote":
            lead = f"<strong>{e(', '.join(value['leads']))}</strong>: " if value["leads"] else ""
            parts.append(f"<blockquote>{lead}“{e(value['quote'])}” "
                         f"(<a href=\"{e(value['url'])}\">{e(value['source'])}</a>)</blockquote>")
        elif kind == "link":
            links.append(f"<li><a href=\"{e(value['url'])}\">{e(value.get('title') or value['url'])}</a> "
                         f"({e(rw.publisher_of(value['url']) or 'official page')})</li>")
            continue
        else:
            parts.append(f"<p>{e(value)}</p>")
    if links:
        parts.append("<ul>" + "".join(links) + "</ul>")
    return "\n".join(parts)


def build(entry: dict, answers: dict | None = None) -> dict:
    """The article + what is missing, warnings and the word share, for the editor and the copy buttons."""
    answers = answers if answers is not None else load(entry["id"])
    item = entry["item"]
    blocks = _blocks(entry, answers)
    take_words = len(words(answers["take"]))
    missing = []
    if not answers["title"]:
        missing.append("a title in your own words")
    if take_words < MIN_TAKE:
        missing.append(f"your take: {take_words} of at least {MIN_TAKE} words")
    warnings = []
    research = ai_text(item)
    for key in ("title", "subtitle", *TEXT_FIELDS):
        run = COPY_RUN if key in TEXT_FIELDS else min(COPY_RUN, len(words(answers[key])))  # a title: all of it
        if run >= 3 and copied(answers[key], research, run):
            warnings.append(f"{PROMPT_NAMES[key]} copies the AI-written research text: put it in your own words")
    for other in repeats(entry["id"], answers["take"]) if take_words >= 20 else []:
        warnings.append(f"Your take reads very close to the article for {other}: Medium holds back near-identical "
                        f"posts, so say something new")
    counts = share(blocks)
    if counts["share"] < 0.6 and not missing:
        warnings.append("Most of the text that isn't quoted is still the app's: add more of your own view")
    tags = [re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", t.lstrip("#"))
            for t in rw.norm_tags((item.get("caption") or {}).get("hashtags"), 30)][:5]
    return {"answers": answers, "prompts": PROMPTS, "min_take": MIN_TAKE, "missing": missing, "warnings": warnings,
            "ready": not missing, "words": counts, "markdown": markdown(blocks), "html": to_html(blocks),
            "image": entry["files"][0] if entry.get("files") else None, "image_caption": IMAGE_CAPTION,
            "tags": tags, "facts": len(facts(item))}


PROMPT_NAMES = {"title": "The title", "subtitle": "The subtitle", "take": "Your take", "run": "\"Can you run it\"",
                "doubts": "\"Not sure about\"", "try": "\"Try first\""}


def get(ident: str) -> dict:
    entry = rw.get(ident)
    if not isinstance(entry.get("item"), dict):
        raise ValueError("This inbox file is not a readable item")
    return build(entry)
