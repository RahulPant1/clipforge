"""Medium drafts (Social → Medium drafts): the user's own stories and poems for Medium, drafted by Claude Code / Codex
in his voice (docs/medium/voice.md) and kept as Markdown files in docs/medium/drafts/. The app lists, reads, edits
and creates them, and gives the text to paste into Medium (editor notes dropped, the AI disclosure kept first)."""
import re
from datetime import datetime
from pathlib import Path

from ..files import atomic_output

REPO = Path(__file__).resolve().parents[3]
ROOT = REPO / "docs" / "medium"
SAFE = re.compile(r"^[\w\-]+\.md$")
PLACEHOLDER = re.compile(r"\[your detail[^\]]*\]", re.IGNORECASE)
DISCLOSURE = re.compile(r"^\*?\(Opening note for Medium:\s*\"(.+?)\"\)\*?$", re.DOTALL)
MAX_TEXT = 60_000


def drafts_dir() -> Path:
    return ROOT / "drafts"


def voice_path() -> Path:
    return ROOT / "voice.md"


def _path(name: str) -> Path:
    if not SAFE.match(name or ""):
        raise KeyError(name)
    path = drafts_dir() / name
    if not path.is_file():
        raise KeyError(name)
    return path


def title_of(text: str, fallback: str = "") -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def kind_of(text: str) -> str:
    """poem = mostly short lines with no sentence-long paragraphs."""
    body = [p for p in _paragraphs(publishable(text)) if not p.startswith("#") and p != "---"]
    if not body:
        return "empty"
    short = sum(len(p) <= 80 and "\n" not in p for p in body)
    return "poem" if short / len(body) >= 0.7 else "story"


def publishable(text: str) -> str:
    """What goes to Medium: the title, the AI disclosure first, the body. Editor notes ("*Draft for …*") dropped."""
    out, disclosure = [], ""
    for para in _paragraphs(text):
        match = DISCLOSURE.match(para)
        if match:
            disclosure = " ".join(match.group(1).split())
        elif para.startswith("*Draft for"):
            continue
        else:
            out.append(para)
    if disclosure:
        at = 1 if out and out[0].startswith("# ") else 0
        out.insert(at, f"*{disclosure}*")
    return "\n\n".join(out) + "\n"


def summary(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    words = len(re.findall(r"\w+", publishable(text)))
    return {"name": path.name, "title": title_of(text, path.stem), "kind": kind_of(text), "words": words,
            "placeholders": len(PLACEHOLDER.findall(text)),
            "modified": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="minutes")}


def drafts() -> list[dict]:
    folder = drafts_dir()
    if not folder.is_dir():
        return []
    return [summary(p) for p in sorted(folder.glob("*.md"), reverse=True) if SAFE.match(p.name)]


def read(name: str) -> dict:
    path = _path(name)
    text = path.read_text(encoding="utf-8")
    return {**summary(path), "text": text, "publishable": publishable(text),
            "missing": PLACEHOLDER.findall(text)}


def _clean(text: str) -> str:
    text = str(text).replace("\r\n", "\n").strip() + "\n"
    if len(text) > MAX_TEXT:
        raise ValueError(f"At most {MAX_TEXT} characters")
    return text


def save(name: str, text: str) -> dict:
    path = _path(name)
    text = _clean(text)
    if not title_of(text):
        raise ValueError('Keep the title line at the top ("# Title")')
    with atomic_output(path) as staged:
        staged.write_text(text, encoding="utf-8")
    return read(name)


def slug(title: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
    return words[:50].rstrip("-") or "draft"


def create(title: str) -> dict:
    """A new empty draft, numbered after the last one: NN-slug.md."""
    title = str(title or "").strip()
    if not title or len(title) > 120:
        raise ValueError("A title of 1-120 characters")
    folder = drafts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    numbers = [int(m.group(1)) for p in folder.glob("*.md") if (m := re.match(r"(\d+)-", p.name))]
    name = f"{max(numbers, default=0) + 1:02d}-{slug(title)}.md"
    text = (f"# {title}\n\n*Draft for Rahul to edit.*\n\n"
            "*(Opening note for Medium: \"Written with AI assistance, edited by me.\")*\n\n---\n\n"
            "[your detail: start writing here]\n")
    (folder / name).write_text(text, encoding="utf-8")
    return read(name)


def voice() -> str:
    path = voice_path()
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def save_voice(text: str) -> str:
    text = _clean(text)
    if len(text) < 200:
        raise ValueError("The voice guide is too short to be the real one")
    with atomic_output(voice_path()) as staged:
        staged.write_text(text, encoding="utf-8")
    return text


def draft_prompt(idea: str, form: str = "poem") -> str:
    """Text to paste into Claude Code / Codex: a new draft in the user's voice."""
    idea = str(idea or "").strip()
    if not idea:
        raise ValueError("Say what the piece is about")
    form = "poem" if form == "poem" else "short story"
    return (f"Write a new Medium {form} draft for me about: {idea}\n\n"
            "Read docs/medium/voice.md first and write in that voice. Save it as the next numbered file in "
            "docs/medium/drafts/ (NN-short-title.md) with a \"# Title\" line, a \"*Draft for Rahul to edit.*\" note, "
            "and the line *(Opening note for Medium: \"Written with AI assistance, edited by me.\")*. "
            "If it comes from a Teen Taal item, read that item's files and credit the episode and listener; use only "
            "what they say. Never invent my memories: leave **[your detail: …]** where one is needed.")
