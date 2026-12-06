"""Audience profiles: who you talk to on each platform (data/audiences.json, all jobs; Brand → Audiences).

Per platform: active (you post there), who, what they come for, notes (tone, language, what to avoid). Used by
- fit.py: a clip whose words match who/wants for a platform gets +1 there ("matches your audience: hiring,
  interview"), an inactive platform is shown greyed and never "best"; the Gemma prompt gets the profile
- content.py: the post prompt gets an "Audience" line (block()); generate_all writes no post for an inactive
  platform (the "new angle" button still writes one on demand)
No profile = exactly the behaviour before (every platform active, no extra prompt line)."""
import logging
import re

from ..config import settings
from ..files import atomic_output
from ..models import Audiences, PlatformAudience

log = logging.getLogger(__name__)

STOP = {"about", "their", "there", "they", "them", "with", "from", "that", "this", "those", "these", "want", "wants",
        "people", "who", "what", "into", "like", "more", "most", "some", "just", "your", "you're", "also",
        "very", "really", "come", "comes", "looking", "learn", "learning", "content", "videos", "video", "posts",
        "short", "shorts", "audience", "followers", "mostly", "other", "things", "stuff", "good", "great", "over",
        "first", "second", "last", "next", "every", "always", "never", "best", "better", "make", "made", "help",
        "need", "know", "time", "times", "year", "years", "even", "much", "many", "only", "still", "then", "than",
        "when", "where", "which", "while", "will", "would", "could", "should", "been", "being", "have", "here",
        "life", "lives", "real", "right", "thing", "think", "world", "young", "older", "simple", "easy"}
SHORT_STOP = {"the", "and", "you", "are", "for", "not", "but", "can", "all", "get", "how", "who", "why", "our", "out",
              "one", "two", "now", "new", "way", "day", "see", "say", "let", "got", "use", "any", "was", "has", "had",
              "him", "her", "his", "she", "its", "too", "yes", "did", "own", "they", "off", "per", "via", "etc", "lot"}
SUFFIXES = ("ations", "ation", "ings", "ing", "ers", "er", "ed", "es", "s", "e")
STEM = 6  # after the suffix comes off, words match on their first 6 letters (negotiation / negotiating)


def path():
    return settings.data_dir / "audiences.json"


def load() -> Audiences:
    try:
        return Audiences.model_validate_json(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Audiences()
    except (OSError, ValueError) as error:  # a broken file must not stop posts being written
        log.warning("ignoring %s: %s", path(), error)
        return Audiences()


def save(audiences: Audiences, platforms) -> Audiences:
    clean = Audiences(platforms={key: PlatformAudience(
        active=item.active, who=" ".join(item.who.split()), wants=" ".join(item.wants.split()),
        notes=" ".join(item.notes.split())) for key, item in audiences.platforms.items() if key in platforms})
    path().parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path()) as staged:
        staged.write_text(clean.model_dump_json(indent=2), encoding="utf-8")
    return clean


def profile(platform: str, audiences: Audiences | None = None) -> PlatformAudience:
    return (audiences or load()).platforms.get(platform) or PlatformAudience()


def active(platform: str, audiences: Audiences | None = None) -> bool:
    return profile(platform, audiences).active


def describe(platform: str, audiences: Audiences | None = None) -> str:
    """One line about this platform's audience ("" when nothing is filled in)."""
    item = profile(platform, audiences)
    parts = [f"who: {item.who}" if item.who else "", f"they come for: {item.wants}" if item.wants else "",
             f"notes: {item.notes}" if item.notes else ""]
    return "; ".join(part for part in parts if part)


def block(platform: str, audiences: Audiences | None = None) -> str:
    """The post prompt's audience lines ("" without a profile)."""
    text = describe(platform, audiences)
    return (f"Your reader on this platform: {text}.\nWrite THIS post for that reader: open with what matters to them, "
            "speak to their situation, use their words, and follow the notes. Speak TO them: never claim to be one of "
            "them or invent anything about yourself. The facts still come only from the clip.\n") if text else ""


def stem(word: str) -> str:
    """hiring / hired / hire → "hir"; interviews → "interv"; engineers / engineering → "engine"."""
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)]
            break
    return word[:STEM]


def _stems(text: str) -> set[str]:
    return {stem(word) for word in re.findall(r"[a-z][a-z'-]+", text.lower()) if _topic(word)}


def _topic(word: str) -> bool:
    """A word that can say what an audience is about: "job", "salary" — not "the", "people", "first"."""
    return (len(word) >= 4 and word not in STOP) or (len(word) == 3 and word not in SHORT_STOP)


def matches(platform: str, words: list[str], audiences: Audiences | None = None) -> list[str]:
    """The clip's words that match who/wants of this platform's audience (first form seen, ≤ 4)."""
    item = profile(platform, audiences)
    wanted = _stems(f"{item.who} {item.wants}")
    if not wanted:
        return []
    found: dict[str, str] = {}
    for word in words:
        word = word.lower().strip(".,!?\"'()")
        if _topic(word) and stem(word) in wanted:
            found.setdefault(stem(word), word)
    return list(found.values())[:4]
