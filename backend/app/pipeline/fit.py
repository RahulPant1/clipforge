"""Where this clip fits: a 1-10 fit per platform (YouTube Shorts, Instagram Reels, X, LinkedIn) with reasons.

score() is RULES on what ClipForge already knows about the clip: length, how fast it is spoken, the hook (short,
question, number), the clip judge's verdict on the clip as it is now, numbers said, what is on screen (scenes.json
kinds inside the clip, a no-speech clip), work/career words (LinkedIn), opinion and list wording (X), a quotable
sentence, swearing. No model: cheap, shown as soon as clips exist (GET /api/jobs/{id}/fit) and always about the
clip as it is (a trim changes it).

explain() is optional (POST /api/jobs/{id}/fit, a GPU turn): the language model reads the clip's words + the rule
scores and answers per platform {fit, why}. Final score = the mean of rule and model; the why is shown under it.
Stored on the clip (Clip.fit) with the span it was judged on; a trim since makes it "outdated" (rules still shown).

Use: badges in the Pick and Posts steps; POST_FIT_MIN (off by default) leaves out the post for a platform whose
fit is below it when shorts are produced — "Write it anyway" writes it on demand (the "new angle" endpoint).
Audience profiles (audience.py, Brand → Audiences): a clip whose words match who/wants for a platform gets +1 there
(+2 for 3+ words); a platform you don't post on is marked inactive and never "best"; the Gemma prompt gets each
profile next to PLATFORM_NOTES."""
import logging
import re
from dataclasses import dataclass, field

from ..models import Audiences, Clip, PlatformFit, PlatformScore, Segment
from . import audience
from .content import NAMES, clip_text, plain

log = logging.getLogger(__name__)

PLATFORMS = ("youtube", "instagram", "x", "linkedin")
WHY_MAX = 160

WORK = {"career", "job", "jobs", "hiring", "hire", "interview", "interviews", "salary", "salaries", "manager",
        "managers", "boss", "team", "teams", "leader", "leadership", "business", "businesses", "startup",
        "startups", "company", "companies", "product", "customer", "customers", "client", "clients", "revenue",
        "profit", "growth", "market", "marketing", "sales", "founder", "founders", "invest", "investing",
        "investor", "investors", "strategy", "skill", "skills", "productivity", "promotion", "resume", "linkedin",
        "office", "work", "working", "colleague", "colleagues", "negotiate", "negotiation", "economy", "industry",
        "employee", "employees", "employer", "remote", "meeting", "meetings", "deadline", "project", "projects",
        "decision", "decisions", "data", "engineer", "engineering", "software", "ai", "sell", "selling", "sold",
        "money", "price", "pricing", "brand", "entrepreneur", "entrepreneurs", "income", "finance", "financial",
        "careers", "recruiter", "recruiters", "candidate", "candidates"}
LESSON = {"learned", "learnt", "lesson", "lessons", "mistake", "mistakes", "advice", "realised", "realized",
          "taught", "framework", "principle", "rule"}
OPINION = ("nobody", "everyone", "most people", "the truth", "actually", "wrong", "myth", "unpopular", "overrated",
           "underrated", "stop ", "never ", "always ", "should", "biggest", "secret", "the problem", "i think",
           "in my opinion", "hot take", "honestly", "the real reason", "lie", "scam")
ORDINAL = re.compile(r"\b(first|second|third|fourth|fifth|step (?:one|two|three|four|\d)|"
                     r"number (?:one|two|three|1|2|3))\b", re.I)  # a list = two DIFFERENT ones ("my first story": no)
COUNTED = re.compile(r"\b(two|three|four|five|six|seven|\d) (reasons|steps|ways|things|tips|rules|mistakes|lessons|"
                     r"questions|parts|habits|signs)\b", re.I)
SWEAR = re.compile(r"\b(fuck\w*|shit\w*|bitch\w*|asshole|bastard|damn)\b", re.I)
NUMBER = re.compile(r"\d|%|\b(hundred|thousand|million|billion|lakh|crore|percent)\b", re.I)
VISUAL_KINDS = {"screen", "slides", "demo", "product", "people", "outdoor"}

PLATFORM_NOTES = {
    "youtube": "YouTube Shorts: broad audience scrolling fast; needs a hook in the first 2 seconds, one clear idea, "
               "a payoff before the end; 15-45 s works best.",
    "instagram": "Instagram Reels: visual and emotional, relatable or surprising moments, a line people save or "
                 "share; shorter is better (under 30 s ideal).",
    "x": "X: text-first readers; an opinion, a surprising claim, a number or a list that starts a thread or a "
         "debate; the clip backs up the post.",
    "linkedin": "LinkedIn: professionals; a work, career or business lesson, calm and credible; no swearing, no "
                "clickbait; a takeaway someone would share with colleagues.",
}

SCHEMA = {
    "type": "object",
    "properties": {p: {"type": "object", "properties": {"fit": {"type": "integer"}, "why": {"type": "string"}},
                       "required": ["fit", "why"]} for p in PLATFORMS},
    "required": list(PLATFORMS),
}

PROMPT = """You decide where a short video clip would do well. Platforms and what works there:
{notes}

The clip ({seconds:.0f} s). Hook shown at the start: "{hook}"
What is said:
\"\"\"{text}\"\"\"

What ClipForge measured: {facts}

For EACH platform give fit 1-10 (10 = made for it) and why: ONE short sentence (max 20 words) about THIS clip, naming
what makes it fit or not. Where an audience is given, judge for THAT audience.
Judge only from the clip above; do not invent facts about it."""


@dataclass
class Facts:
    seconds: float
    words: int
    wpm: float
    hook_words: int
    hook_question: bool
    hook_number: bool
    verdict: str | None  # clip judge on the clip as it is now
    numbers: bool
    visual: float  # share of the clip on screen content (scenes), 1.0 = a no-speech clip
    work: int  # work/career words
    lesson: bool
    opinion: int
    listing: bool
    quotable: str  # a short standalone sentence ("" none)
    swearing: bool
    tokens: list[str] = field(default_factory=list)  # the clip's words (audience matches)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def facts(clip: Clip, segs: list[Segment], scenes=None) -> Facts:
    """What the rules look at (scenes: scenes.SceneIndex or None)."""
    from .judge import current

    text = clip_text(segs, clip)
    no_speech = bool(clip.visual and clip.options.caption_style == "none")
    seconds = max(0.1, clip.end - clip.start)
    words = 0 if no_speech else len(text.split())
    lower = f" {text.lower()} "
    tokens = re.findall(r"[a-z']+", lower)
    visual = 1.0 if no_speech else 0.0
    if scenes is not None and not no_speech:
        inside = 0.0
        for scene in getattr(scenes, "scenes", []):
            overlap = min(scene.end, clip.end) - max(scene.start, clip.start)
            if overlap > 0 and scene.kind in VISUAL_KINDS:
                inside += overlap
        visual = min(1.0, inside / seconds)
    quotable = next((s for s in _sentences(text) if 6 <= len(s.split()) <= 20 and not s.lower().startswith(
        ("and ", "but ", "so ", "because ", "it ", "this ", "that "))), "")
    hook = clip.hook or ""
    return Facts(
        seconds=seconds, words=words, wpm=words / seconds * 60, hook_words=len(hook.split()),
        hook_question="?" in hook, hook_number=bool(NUMBER.search(hook)),
        verdict=clip.review.verdict if current(clip) else None, numbers=bool(NUMBER.search(text)) and not no_speech,
        visual=round(visual, 2), work=sum(token in WORK for token in tokens),
        lesson=any(token in LESSON for token in tokens), opinion=sum(lower.count(word) for word in OPINION),
        listing=len({m.lower() for m in ORDINAL.findall(text)}) >= 2 or bool(COUNTED.search(text)),
        quotable=quotable, swearing=bool(SWEAR.search(text)),
        tokens=[] if no_speech else text.split())


def _clamp(value: float) -> int:
    return int(max(1, min(10, round(value))))


def _verdict(f: Facts, score: float, why: list[str]) -> float:
    if f.verdict == "ready":
        why.append("complete thought (clip judge)")
        return score + 1
    if f.verdict == "reject":
        why.append("the clip judge rejected it")
        return score - 3
    if f.verdict == "needs_context":
        why.append("needs context to make sense")
        return score - 2
    return score


def rules(f: Facts, audiences: Audiences | None = None) -> dict[str, tuple[int, list[str]]]:
    """{platform: (score 1-10, reasons)} — reasons are short phrases, positive and negative."""
    out = _platform_rules(f)
    for platform, (value, why) in out.items():
        hits = audience.matches(platform, f.tokens, audiences)
        if hits:
            why.append(f"matches your audience: {', '.join(hits)}")
            out[platform] = (_clamp(value + (2 if len(hits) >= 3 else 1)), why)
    return out


def _platform_rules(f: Facts) -> dict[str, tuple[int, list[str]]]:
    out = {}
    strong_hook = 0 < f.hook_words <= 9 and (f.hook_question or f.hook_number)

    why: list[str] = []  # YouTube Shorts
    score = 5.0
    if strong_hook:
        score += 2
        why.append("short hook with a question or number")
    elif 0 < f.hook_words <= 9:
        score += 1
        why.append("short hook")
    if 15 <= f.seconds <= 45:
        score += 1
        why.append(f"{f.seconds:.0f} s is a good Shorts length")
    elif f.seconds > 50:
        score -= 1
        why.append(f"{f.seconds:.0f} s is long for Shorts")
    if f.wpm >= 150:
        score += 0.5
        why.append("fast, energetic delivery")
    if f.visual >= 0.3:
        score += 1
        why.append("something to watch on screen")
    out["youtube"] = (_clamp(_verdict(f, score, why)), why)

    why, score = [], 5.0  # Instagram Reels
    if f.seconds <= 30:
        score += 1.5
        why.append(f"{f.seconds:.0f} s suits Reels")
    elif f.seconds > 45:
        score -= 1.5
        why.append(f"{f.seconds:.0f} s is long for Reels")
    if f.visual >= 0.3:
        score += 1.5
        why.append("visual moment")
    elif f.visual == 0 and f.words:
        score -= 0.5
        why.append("a talking head only")
    if strong_hook:
        score += 1
        why.append("scroll-stopping hook")
    if f.quotable:
        score += 0.5
        why.append("has a line people could save")
    out["instagram"] = (_clamp(_verdict(f, score, why)), why)

    why, score = [], 4.0  # X
    if f.opinion >= 2:
        score += 2.5
        why.append("a strong opinion or claim to debate")
    elif f.opinion == 1:
        score += 1
        why.append("takes a position")
    if f.listing:
        score += 1.5
        why.append("a list that turns into a thread")
    if f.numbers:
        score += 1
        why.append("numbers to quote")
    if f.quotable:
        score += 1
        why.append("a quotable sentence")
    if f.visual >= 0.99:
        score -= 2
        why.append("no words to write a post from")
    out["x"] = (_clamp(_verdict(f, score, why)), why)

    why, score = [], 3.5  # LinkedIn
    if f.work >= 4:
        score += 3.5
        why.append("about work, career or business")
    elif f.work >= 2:
        score += 2
        why.append("touches on work or business")
    elif f.words:
        why.append("not about work or business")
    if f.lesson:
        score += 1.5
        why.append("a lesson or mistake to share")
    if f.numbers:
        score += 0.5
        why.append("concrete numbers")
    if f.swearing:
        score -= 3
        why.append("swearing")
    if f.visual >= 0.99:
        score -= 2
        why.append("no words to build a post on")
    out["linkedin"] = (_clamp(_verdict(f, score, why)), why)
    return out


def _span(clip: Clip) -> tuple[float, float]:
    return round(clip.start, 2), round(clip.end, 2)


def outdated(clip: Clip) -> bool:
    """The model's fit was for another span (trimmed since)."""
    return bool(clip.fit) and (abs(clip.fit.start - clip.start) >= 0.05 or abs(clip.fit.end - clip.end) >= 0.05)


def score(clip: Clip, segs: list[Segment], scenes=None) -> dict:
    """{platform: {score, rule, model, why, reasons, outdated}} + best (platforms by score), for the UI."""
    audiences = audience.load()
    found = rules(facts(clip, segs, scenes), audiences)
    stale = outdated(clip)
    platforms = {}
    for platform in PLATFORMS:
        rule, reasons = found[platform]
        model = None if not clip.fit or stale else clip.fit.scores.get(platform)
        final = rule if model is None else _clamp((rule + model.model) / 2)
        platforms[platform] = {"name": NAMES[platform], "score": final, "rule": rule,
                               "model": model.model if model else None, "why": model.why if model else "",
                               "reasons": reasons, "active": audience.active(platform, audiences)}
    best = sorted((p for p in PLATFORMS if platforms[p]["active"]), key=lambda p: -platforms[p]["score"])
    return {"platforms": platforms, "best": best, "explained": bool(clip.fit) and not stale, "outdated": stale}


def explain(clip: Clip, segs: list[Segment], llm, scenes=None, think: bool | None = False) -> PlatformFit:
    """One model call: per platform {fit, why}; fields validated, a missing platform keeps its rule score only."""
    f = facts(clip, segs, scenes)
    audiences = audience.load()
    found = rules(f, audiences)
    measured = "; ".join(f"{NAMES[p]} rule score {found[p][0]} ({', '.join(found[p][1]) or 'nothing special'})"
                         for p in PLATFORMS)
    notes = "\n".join(f"- {PLATFORM_NOTES[p]}" + (f" YOUR audience there: {audience.describe(p, audiences)}."
                                                    if audience.describe(p, audiences) else "") for p in PLATFORMS)
    prompt = PROMPT.format(notes=notes, seconds=f.seconds,
                           hook=clip.hook, text=clip_text(segs, clip, limit=1800), facts=measured)
    raw = llm.chat_json(prompt, SCHEMA, think=think) or {}
    scores = {}
    for platform in PLATFORMS:
        item = raw.get(platform)
        if not isinstance(item, dict):
            continue
        try:
            value = _clamp(float(item.get("fit")))
        except (TypeError, ValueError):
            continue
        why = plain(str(item.get("why") or "")).strip()
        if len(why) > WHY_MAX:
            why = why[:WHY_MAX].rsplit(" ", 1)[0] + "…"
        scores[platform] = PlatformScore(model=value, why=why)
    if not scores:
        raise ValueError("The model gave no usable platform scores")
    start, end = _span(clip)
    return PlatformFit(start=start, end=end, scores=scores, model=getattr(llm, "model", None))


def skip(clip: Clip, segs: list[Segment], scenes=None, minimum: int = 0) -> set[str]:
    """Platforms whose fit is below `minimum` (POST_FIT_MIN; 0 = none skipped)."""
    if minimum <= 0:
        return set()
    platforms = score(clip, segs, scenes)["platforms"]
    return {platform for platform, item in platforms.items() if item["score"] < minimum}
