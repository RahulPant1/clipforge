"""Newsletter Week: GPU Uncle's weekly one-pager "What N newsletters said this week" (Social → Release Watch).

Research is OUTSIDE the app, like Release Watch: Claude Code reads the user's Gmail label (docs/newsletter-week.md) and
writes ONE JSON file into data/release_watch/weekly/<id>.json. The app checks and draws it.

Copyright rule: newsletter writing is the newsletters' own. The file holds only story names, makers, how many
newsletters named a story, the senders' NAMES, claims re-stated in our own words, and official sources with verbatim
quotes from the MAKER's page (never from a newsletter). check() can't see the mail:
the agent's doc enforces the rest.

Inflation (the score) is computed, never chosen: a story's share of claims with no official page behind them. A claim
marked "official" needs an approved source (release_sources.json) + a verbatim quote holding every number it shows.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw

from ..clips import carousel
from ..files import atomic_output
from . import release_watch as rw
from . import showcase

SAFE_ID = re.compile(r"^week-\d{4}-\d{2}-\d{2}$")
LIMITS = {"headline": 48, "title": 40, "maker": 40, "claim": 90, "quote": 90, "sender": 30, "hook": 120, "body": 600}
STORIES = (3, 5)
CLAIMS = (1, 4)
SENDERS_SHOWN = 6
STATUSES = ("queued", "rendered", "published")


def folder() -> Path:
    return rw.folder() / "weekly"


def _path(ident: str) -> Path:
    if not SAFE_ID.match(ident or ""):
        raise KeyError(ident)
    return folder() / f"{ident}.json"


def out_dir(ident: str) -> Path:
    _path(ident)
    return folder() / ident


def inflation(story: dict) -> int:
    """Per cent of a story's claims that no official page backs."""
    claims = story.get("claims") or []
    return round(100 * sum(c.get("status") != "official" for c in claims) / len(claims)) if claims else 0


def week_inflation(item: dict) -> int:
    stories = item.get("stories") or []
    return round(sum(inflation(s) for s in stories) / len(stories)) if stories else 0


def verdict(story: dict) -> str:
    score = inflation(story)
    return "BACKED" if score == 0 else "PARTLY BACKED" if score < 60 else "MOSTLY HYPE"


def _text(problems: list, where: str, value, limit: int) -> None:
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{where}: missing")
    elif len(value) > limit:
        problems.append(f"{where}: {len(value)} characters, at most {limit}")


def check(item: dict) -> list[str]:
    """Problems (empty = ready to draw)."""
    if not isinstance(item, dict):
        return ["not a JSON object"]
    problems: list[str] = []
    if not SAFE_ID.match(str(item.get("id", ""))):
        problems.append("id: week-YYYY-MM-DD (the last day of the week read)")
    count = item.get("newsletters")
    if not isinstance(count, int) or count < 2:
        problems.append("newsletters: how many different newsletters were read (2 or more)")
        count = 0
    _text(problems, "headline", item.get("headline"), LIMITS["headline"])
    _text(problems, "quote", item.get("quote"), LIMITS["quote"])
    caption = item.get("caption") or {}
    _text(problems, "caption.hook", caption.get("hook"), LIMITS["hook"])
    _text(problems, "caption.body", caption.get("body"), LIMITS["body"])
    stories = item.get("stories")
    if not isinstance(stories, list) or not STORIES[0] <= len(stories) <= STORIES[1]:
        return problems + [f"stories: {STORIES[0]}-{STORIES[1]} stories"]
    evidence = []
    for n, story in enumerate(stories, 1):
        where = f"stories[{n}]"
        if not isinstance(story, dict):
            problems.append(f"{where}: not an object")
            continue
        _text(problems, f"{where}.title", story.get("title"), LIMITS["title"])
        _text(problems, f"{where}.maker", story.get("maker"), LIMITS["maker"])
        mentions = story.get("mentions")
        if not isinstance(mentions, int) or not 1 <= mentions <= max(count, 1):
            problems.append(f"{where}.mentions: 1 to newsletters ({count})")
        senders = story.get("senders")
        if not isinstance(senders, list) or not senders or len(senders) > (mentions or 0):
            problems.append(f"{where}.senders: the newsletters' names, as many as mentions at most")
        else:
            for name in senders:
                _text(problems, f"{where}.senders", name, LIMITS["sender"])
        claims = story.get("claims")
        if not isinstance(claims, list) or not CLAIMS[0] <= len(claims) <= CLAIMS[1]:
            problems.append(f"{where}.claims: {CLAIMS[0]}-{CLAIMS[1]} claims")
            continue
        for k, claim in enumerate(claims, 1):
            spot = f"{where}.claims[{k}]"
            if not isinstance(claim, dict):
                problems.append(f"{spot}: not an object")
                continue
            _text(problems, f"{spot}.claim", claim.get("claim"), LIMITS["claim"])
            if claim.get("status") not in ("official", "no_source"):
                problems.append(f"{spot}.status: official or no_source")
            elif claim["status"] == "official":
                if not rw.publisher_of(claim.get("source")):
                    problems.append(f"{spot}.source: not an approved official page: {claim.get('source')!r}")
                quote = claim.get("evidence")
                if not isinstance(quote, str) or len(quote.strip()) < 10:
                    problems.append(f"{spot}.evidence: the verbatim sentence from the official page")
                else:
                    evidence.append(quote)
                    missing = rw.unsupported(claim.get("claim") or "", quote)
                    if missing:
                        problems.append(f"{spot}: numbers {', '.join(sorted(missing))} not in its evidence")
            elif claim.get("source") or claim.get("evidence"):
                problems.append(f"{spot}: a no_source claim has no source or evidence (a newsletter is never one)")
    words = " ".join([item.get("headline") or "", item.get("quote") or "", caption.get("hook") or "",
                      caption.get("body") or ""])
    missing = rw.unsupported(words, " ".join(evidence)) - {str(count)} - {
        str(s.get("mentions")) for s in stories if isinstance(s, dict)} - {
        str(inflation(s)) for s in stories if isinstance(s, dict)} - {str(week_inflation(item))}
    if missing:
        problems.append(f"headline/quote/caption: numbers {', '.join(sorted(missing))} are in no official quote")
    return problems


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _state() -> dict:
    return _read(folder() / "state.json")


def _store(ident: str, **fields) -> None:
    state = _state()
    state[ident] = {**state.get(ident, {}), **fields}
    folder().mkdir(parents=True, exist_ok=True)
    with atomic_output(folder() / "state.json") as staged:
        staged.write_text(json.dumps(state, indent=1), encoding="utf-8")


def get(ident: str) -> dict:
    path = _path(ident)
    if not path.is_file():
        raise KeyError(ident)
    item = _read(path)
    problems = check(item) if item else ["not valid JSON"]
    saved = _state().get(ident, {})
    return {"id": ident, "item": item, "problems": problems, "ok": not problems,
            "status": saved.get("status", "queued"), "files": saved.get("files", []), "caption": saved.get("caption"),
            "inflation": week_inflation(item) if item else None, "version": saved.get("version", 0)}


def items() -> list[dict]:
    paths = sorted(folder().glob("week-*.json"), reverse=True) if folder().is_dir() else []
    return [get(path.stem) for path in paths if SAFE_ID.match(path.stem)]


def caption(item: dict, info: dict) -> str:
    lines = [item["caption"]["hook"], item["caption"]["body"],
             "\n".join(f"{s['title']}: named in {s['mentions']}/{item['newsletters']}, {inflation(s)}% of the claims "
                       "with no official page" for s in item["stories"]),
             "Official sources:\n" + "\n".join(dict.fromkeys(c["source"] for s in item["stories"]
                                                             for c in s["claims"] if c["status"] == "official")),
             carousel.clean(info.get("tagline", ""))]
    return "\n\n".join(line for line in lines if line)


# ------------------------------------------------------------------ drawing: Release Watch's comic style
def _meter(draw, box, value: int) -> None:
    """A horizontal 0-100 % bar: mint → yellow → coral as the hype grows."""
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(box, radius=(y1 - y0) // 2, fill=rw.WHITE, outline=rw.NAVY, width=rw.OUT)
    fill = rw.MINT if value < 34 else rw.YELLOW if value < 67 else rw.CORAL
    if value > 0:
        end = x0 + max(int((x1 - x0) * value / 100), y1 - y0)
        draw.rounded_rectangle((x0, y0, end, y1), radius=(y1 - y0) // 2, fill=fill, outline=rw.NAVY, width=rw.OUT)


def one_pager(item: dict, host: Image.Image, day: date, info: dict, episode: int) -> Image.Image:
    img = Image.new("RGB", (rw.W, rw.H), rw.CREAM)
    draw = ImageDraw.Draw(img)
    right = rw.W - rw.M - rw.SHADOW
    top = rw._header(img, draw, info, episode, day, "WEEKLY HYPE METER", item["headline"],
                     f"What {item['newsletters']} newsletters said this week")
    floor = rw.H - 66
    # the week's meter at the bottom
    meter_top = floor - 120
    rw._panel(draw, (rw.M, meter_top, right, floor), rw.WHITE)
    rw._tag(draw, (rw.M + 22, meter_top + 14), "THIS WEEK'S HYPE", rw.CORAL, rw.NAVY, 22)
    week = week_inflation(item)
    draw.text((right - 24, meter_top + 30), f"{week}% NOT BACKED", font=rw._font(26, "head"), fill=rw.NAVY,
              anchor="rm")
    _meter(draw, (rw.M + 24, meter_top + 64, right - 24, meter_top + 96), week)
    # one row per story
    stories = item["stories"]
    gap = 14
    row_h = min(150, (meter_top - 22 - (top + 250)) // len(stories) - gap)
    rows_top = meter_top - 22 - len(stories) * (row_h + gap) + gap
    for k, story in enumerate(stories):
        y = rows_top + k * (row_h + gap)
        score = inflation(story)
        rw._panel(draw, (rw.M, y, right, y + row_h), rw.WHITE)
        font, fit = rw._fitted(draw, story["title"], 520, (34, 30, 26), 1, "head")
        draw.text((rw.M + 22, y + 16), fit[0] if fit else "", font=font, fill=rw.NAVY)
        draw.text((rw.M + 22, y + 58), carousel.clean(story["maker"]), font=rw._font(22, "bold"), fill=rw.SOFT)
        names = ", ".join(carousel.clean(n) for n in story["senders"][:SENDERS_SHOWN])
        font, fit = rw._fitted(draw, f"Named in {story['mentions']}/{item['newsletters']}: {names}", 560,
                               (20, 18), 1, "regular")
        draw.text((rw.M + 22, y + row_h - 36), fit[0] if fit else "", font=font, fill=rw.NAVY)
        tag = verdict(story)
        colour = rw.MINT if score == 0 else rw.YELLOW if score < 60 else rw.CORAL
        rw._tag(draw, (right - 22, y + 16), tag, colour, rw.NAVY, 22, "ra")
        backed = sum(c["status"] == "official" for c in story["claims"])
        draw.text((right - 22, y + 70), f"{backed} of {len(story['claims'])} claims on an official page",
                  font=rw._font(20, "bold"), fill=rw.NAVY, anchor="ra")
        _meter(draw, (right - 300, y + row_h - 42, right - 22, y + row_h - 20), score)
    # host + bubble between the header and the rows
    figure = rw._host_free(img, host, (rw.M, top - 10, rw.M + 300, rows_top - 16), None)
    rw._bubble(img, item["quote"], (rw.M + 320, top + 24, right, rows_top - 30),
               (figure[2] - int((figure[2] - figure[0]) * 0.18), figure[1] + int((figure[3] - figure[1]) * 0.3)),
               sizes=(34, 30, 28, 26))
    signature = carousel.clean(info.get("signature", "")).upper()
    draw.text((rw.M, rw.H - 30), "Claims checked on the makers' own pages", font=rw._font(22, "bold"), fill=rw.NAVY,
              anchor="ls")
    if signature:
        draw.text((rw.W - rw.M, rw.H - 30), signature, font=rw._font(28, "head"), fill=rw.NAVY, anchor="rs")
    return img


def render(ident: str, make_faces: bool = True) -> dict:
    entry = get(ident)
    if not entry["ok"]:
        raise ValueError("Fix the file first: " + "; ".join(entry["problems"]))
    info = rw.series()
    showcase.host_member(info["host"])
    reaction = "suspicious" if entry["inflation"] >= 50 else "happy"
    host, _ = showcase.host_image(info["host"], rw.REACTIONS[reaction], make=make_faces,
                                  pose="arms_crossed" if entry["inflation"] >= 50 else "thumbs_up")
    saved = _state().get(ident, {})
    episode = saved.get("episode") or 1 + sum(1 for s in _state().values() if s.get("episode"))
    day = date.fromisoformat(ident[5:])
    picture = one_pager(entry["item"], host, day, info, episode)
    target = out_dir(ident)
    target.mkdir(parents=True, exist_ok=True)
    with atomic_output(target / "page_1.png") as staged:
        picture.save(staged, format="PNG", optimize=True)
    words = caption(entry["item"], info)
    with atomic_output(target / "caption.txt") as staged:
        staged.write_text(words + "\n", encoding="utf-8")
    _store(ident, status="rendered", episode=episode, files=["page_1.png"], caption=words,
           version=int(saved.get("version") or 0) + 1)
    return get(ident)


def set_status(ident: str, status: str) -> dict:
    if status not in STATUSES:
        raise ValueError(f"status: one of {', '.join(STATUSES)}")
    get(ident)
    _store(ident, status=status)
    return get(ident)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Newsletter Week (docs/newsletter-week.md)")
    parser.add_argument("--check", metavar="FILE", help="check a weekly JSON file")
    parser.add_argument("--list", action="store_true", help="the weekly files and their status")
    args = parser.parse_args(argv)
    if args.check:
        item = _read(Path(args.check))
        problems = check(item) if item else ["not valid JSON"]
        for problem in problems:
            print("error:", problem)
        if not problems:
            print(f"ok (hype not backed: {week_inflation(item)}%)")
        return 1 if problems else 0
    for entry in items():
        print(entry["id"], entry["status"], "ok" if entry["ok"] else f"{len(entry['problems'])} problems")
    return 0


if __name__ == "__main__":
    sys.exit(main())
