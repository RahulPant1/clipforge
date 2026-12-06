"""Which language a job's posts are written in (Content Studio).

Job.post_language = auto | english | hinglish | hindi. Auto follows what Whisper heard (transcript_info.json):
- Hindi (or Urdu: Whisper often labels spoken Hindi "ur") → Hinglish in Latin letters, or Hindi in Devanagari when the
  job's transcript is Devanagari (Hinglish captions switched off) — posts match the captions
- English → settings.content_language (CONTENT_LANGUAGE, "English" unless you changed it)
- another language Whisper names (Spanish, German…) → that language
Each language has its own instruction for the prompt: "Hinglish" alone made the model write Devanagari or plain English.
Hinglish posts are romanised after the model (hinglish.to_latin), so a Devanagari word that slips through still reads.
"""
import json
import re
from pathlib import Path

from ..config import settings
from . import hinglish

CHOICES = ("auto", "english", "hinglish", "hindi")
INSTRUCTIONS = {
    "English": "English.",
    "Hinglish": ("Hinglish: Hindi and English mixed the way people in India text and post, written ONLY in Latin "
                 "letters (like \"Interview mein yeh galti mat karna\"), never in Devanagari. Write Hindi sentences "
                 "(hai, ka, ki, mein, nahi, toh, kya, yeh) with English words mixed in where Indians say them in "
                 "English (job, salary, interview, app) — not English sentences with a Hindi word here and there. "
                 "Hashtags in Latin letters."),
    "Hindi": ("Hindi in Devanagari script, simple everyday Hindi as people speak it; technical words people say in "
              "English may stay in English. Hashtags may be in English."),
}
NAMES = {"english": "English", "hinglish": "Hinglish", "hindi": "Hindi"}
SPOKEN = {"en": "English", "hi": "Hindi", "ur": "Hindi", "es": "Spanish", "fr": "French", "de": "German",
          "pt": "Portuguese", "it": "Italian", "nl": "Dutch", "ta": "Tamil", "te": "Telugu", "mr": "Marathi",
          "bn": "Bengali", "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi", "ja": "Japanese",
          "ko": "Korean", "zh": "Chinese", "ar": "Arabic", "ru": "Russian", "tr": "Turkish", "id": "Indonesian"}


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def configured() -> str:
    """CONTENT_LANGUAGE as one of our names when it is one ("hinglish" → "Hinglish"), else as written."""
    value = (settings.content_language or "English").strip()
    return NAMES.get(value.lower(), value)


def resolve(choice: str, spoken: str | None, devanagari: bool) -> tuple[str, str]:
    """(language name, why) for a choice and what was heard."""
    if choice in NAMES:
        return NAMES[choice], "you chose it"
    heard = SPOKEN.get((spoken or "").lower())
    if heard == "Hindi":
        return ("Hindi", "Hindi speech, Devanagari captions") if devanagari else ("Hinglish", "Hindi speech")
    if heard and heard != "English":
        return heard, f"{heard} speech"
    return configured(), "English speech" if heard else "your default"


def for_job(job_dir: Path) -> dict:
    """{choice, name, why, spoken} for the job in this folder (job.json + transcript_info.json + transcript)."""
    job = _read(job_dir / "job.json")
    choice = job.get("post_language") if job.get("post_language") in CHOICES else "auto"
    spoken = _read(job_dir / "transcript_info.json").get("language")
    devanagari = False
    if choice == "auto" and SPOKEN.get((spoken or "").lower()) == "Hindi":
        devanagari = hinglish.state(job_dir) == "devanagari"
    name, why = resolve(choice, spoken, devanagari)
    return {"choice": choice, "name": name, "why": why, "spoken": spoken}


# Hinglish check: share of words that are common Hindi words. Measured on a trial job (Raj Shamani podcast, English
# speech, gemma4): Hinglish X/LinkedIn posts 18-31 %, drifting ones 8 %, the plain-English one 0 % → MIN 0.10.
HINDI_WORDS = frozenset("hai hain ka ki ke mein nahi nahin aur toh kya ho se ko yeh ye woh wo bhi kar karo karna "
                        "kiya tha thi raha rahe rahi apna apni apne sab bahut kuch jo hum tum aap ek pe "
                        "ab jab tab kaise kyun kyon chahiye lekin magar abhi sirf zaroor saal".split())  # no words that
# are English too ("the", "main", "hi", "par"): "the biggest brokerage" counted as Hindi
HINGLISH_MIN = 0.10
RETRY_NOTE = ("\nYour previous draft was mostly English. Write it again in real Hinglish: Hindi sentences in Latin "
              "letters (hai, ka, ki, mein, nahi, toh, kya, yeh) with English words only where Indians say them in "
              "English.")


def hindi_share(text: str) -> float:
    """Share of the Latin-letter words that are common Hindi words (0 = plain English)."""
    words = re.findall(r"[a-z']+", (text or "").lower())
    return sum(word in HINDI_WORDS for word in words) / len(words) if words else 0.0


def instruction(name: str) -> str:
    """The prompt's Language line for this language."""
    return INSTRUCTIONS.get(name, f"{name}.")


def finish(value, name: str):
    """Hinglish: any Devanagari the model wrote anyway → Latin letters (every string, nested)."""
    if name != "Hinglish":
        return value
    if isinstance(value, str):
        return hinglish.to_latin(value)
    if isinstance(value, list):
        return [finish(item, name) for item in value]
    if isinstance(value, dict):
        return {key: finish(item, name) for key, item in value.items()}
    return value
