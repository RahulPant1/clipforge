"""Whole-video content plan: which shorts go to which platform, in which format, and what to post first.

make(clips, segs, scenes) is RULES on top of fit.py (no model, instant, always about the clips as they are now):
- a clip goes to a platform when its fit there is ≥ GOOD; a platform you post on (audience.py) whose clips all
  score lower still gets its best clip when that one reaches OKAY — so every platform has something to post
- the format is one of the platform's existing creative angles (content.ANGLES), chosen from what the clip has:
  a list → X thread / Instagram listicle / LinkedIn framework (or "mistakes"); a number → X stat hook / YouTube
  number title / LinkedIn insight; a quotable line → X quote (+ the 1:1 quote card); a lesson → LinkedIn lesson /
  Instagram save-this; an opinion → hot take / contrarian / challenge; on-screen action → Instagram POV
- extras that already exist: the Instagram carousel (CAROUSEL_ENABLED), quote cards for X / LinkedIn (QUOTE_CARDS)
- order per platform = fit, best first ("post first"); clips that fit nowhere are listed as left out, with why
Each item says whether its post is written in the planned angle; POST .../content/{platform} {"angle"} writes it so.
"""
from ..config import settings
from ..models import Clip, Segment
from . import audience, fit
from .content import ANGLES, NAMES

GOOD = 7
OKAY = 5
FORMAT = {"youtube": "Short", "instagram": "Reel", "x": "Post with the clip", "linkedin": "Post with the clip"}


def angles_for(platform: str, f: fit.Facts) -> list[tuple[str, str]]:
    """[(angle key in content.ANGLES[platform], why)] best first, from what the clip has; the last ones always apply,
    so a platform's clips can each take a different angle."""
    out: list[tuple[str, str]] = []
    if platform == "x":
        out += [("thread", "it lists points: one per post")] if f.listing else []
        out += [("hot_take", "it takes a strong position")] if f.opinion >= 2 else []
        out += [("stat_hook", "it has a number to lead with")] if f.numbers else []
        out += [("quote_card", "it has a quotable line")] if f.quotable else []
        return out + [("question", "a question gets replies"), ("one_liner", "one memorable line")]
    if platform == "instagram":
        out += [("listicle", "it lists points")] if f.listing else []
        out += [("save_this", "practical: people save it")] if f.lesson or f.work >= 2 else []
        out += [("pov", "something to watch")] if f.visual >= 0.3 else []
        out += [("myth_fact", "it pushes back on a belief")] if f.opinion else []
        return out + [("relatable", "a relatable moment"), ("story", "a tiny story")]
    if platform == "youtube":
        out += [("how_to", "it shows how, step by step")] if f.listing else []
        out += [("number", "a number makes the title concrete")] if f.hook_number or f.numbers else []
        out += [("challenge", "it challenges a belief")] if f.opinion >= 2 else []
        return out + [("curiosity", "a curiosity gap fits a single idea"), ("you_focus", "speaks to the viewer")]
    if f.listing:  # LinkedIn
        out.append(("mistakes", "it lists mistakes and fixes") if "mistake" in " ".join(f.tokens).lower()
                   else ("framework", "its steps make a framework"))
    out += [("lesson", "a lesson to share")] if f.lesson else []
    out += [("data_insight", "it has a number to build on")] if f.numbers else []
    out += [("contrarian", "a respectful contrarian take")] if f.opinion >= 2 else []
    return out + [("story", "a short story with a takeaway"), ("lesson", "a lesson to share")]


def angle_for(platform: str, f: fit.Facts, taken: set[str] = frozenset()) -> tuple[str, str]:
    """The best angle not yet taken on this platform in the plan (else the best one)."""
    options = angles_for(platform, f)
    return next((option for option in options if option[0] not in taken), options[0])


def _extras(platform: str, f: fit.Facts) -> list[str]:
    out = []
    if platform == "instagram" and settings.carousel_enabled:
        out.append("carousel")
    if platform in ("x", "linkedin") and settings.quote_cards and f.quotable:
        out.append("quote card")
    return out


def make(clips: list[Clip], segs: list[Segment], scenes=None) -> dict:
    """The plan for these clips: {platforms: [{key, name, active, items: [...]}], left_out, summary}."""
    audiences = audience.load()
    scored = {}
    for clip in clips:
        f = fit.facts(clip, segs, scenes)
        scored[clip.index] = (clip, f, fit.score(clip, segs, scenes))
    platforms, used = [], set()
    for platform in ANGLES:
        active = audience.active(platform, audiences)
        ranked = sorted(scored.values(), key=lambda item: -item[2]["platforms"][platform]["score"])
        chosen = [item for item in ranked if item[2]["platforms"][platform]["score"] >= GOOD]
        if active and not chosen and ranked and ranked[0][2]["platforms"][platform]["score"] >= OKAY:
            chosen = ranked[:1]
        items, taken = [], set()
        for rank, (clip, f, result) in enumerate(chosen if active else []):
            angle, because = angle_for(platform, f, taken)
            taken.add(angle)
            post = clip.content.get(platform)
            item = result["platforms"][platform]
            items.append({
                "clip": clip.index, "title": clip.title, "score": item["score"], "first": rank == 0,
                "format": FORMAT[platform], "angle": angle, "angle_label": ANGLES[platform][angle][0],
                "because": because, "why": item["why"] or ", ".join(item["reasons"][:2]),
                "extras": _extras(platform, f),
                "post": "missing" if post is None else "planned" if post.angle == angle else "other_angle",
                "post_angle": ANGLES[platform].get(post.angle, (post.angle,))[0] if post else None})
            used.add(clip.index)
        platforms.append({"key": platform, "name": NAMES[platform], "active": active, "items": items})
    left_out = []
    for index, (clip, _, result) in scored.items():
        if index in used:
            continue
        best = max(result["platforms"].values(), key=lambda item: item["score"])
        left_out.append({"clip": index, "title": clip.title, "best": best["name"], "score": best["score"],
                         "why": "; ".join(best["reasons"][:2]) or "nothing stands out"})
    return {"platforms": platforms, "left_out": left_out, "summary": summary(platforms)}


def summary(platforms: list[dict]) -> str:
    """'2 YouTube Shorts, 1 LinkedIn post (framework), 1 X thread' — what the plan amounts to."""
    parts = []
    for platform in platforms:
        items = platform["items"]
        if not items:
            continue
        noun = {"youtube": "YouTube Short", "instagram": "Reel", "x": "X post", "linkedin": "LinkedIn post"}[
            platform["key"]]
        threads = sum(item["angle"] == "thread" for item in items)
        label = f"{len(items)} {noun}{'s' if len(items) > 1 else ''}"
        if platform["key"] == "x" and threads:
            label += f" ({threads} thread{'s' if threads > 1 else ''})"
        parts.append(label)
    return ", ".join(parts) if parts else "No clip fits a platform you post on well enough yet."
