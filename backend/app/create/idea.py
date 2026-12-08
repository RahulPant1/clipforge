"""Start from an idea: one brief box → which kind of video to make (rule-based, no model, instant).

The app has three ways to turn an idea into a video, and choosing between them was left to the user:
  story      characters act it out (dialogue, a moment, a conflict) — story_job.py
  explainer  a hand draws the ideas while a voice explains them (how / what / why / steps) — whiteboard.py
  studio     a narrated short over generated or local pictures (facts, lists, news, a pitch) — Content Studio
recommend() picks one from the brief's words and says why; the user can still choose another. The cast members the
brief names are returned so the story form starts with them selected.
"""
import re

EXPLAIN = ("explain", "explainer", "how does", "how do", "how to", "what is", "what are", "why does", "why do",
           "difference between", "step by step", "steps to", "tutorial", "teach", "learn", "beginners",
           "works", "concept", "vs ", "versus")
STORY = ("story", "dialogue", "conversation", "argue", "argues", "argument", "talks", "says", "asks", "tells",
         "meet", "meets", "catches", "friends", "scene", "comedy", "joke", "fable", "bedtime", "episode",
         "funny", "adventure", "surprise")


def _hits(text: str, words: tuple[str, ...]) -> list[str]:
    return [word.strip() for word in words if re.search(rf"\b{re.escape(word.strip())}", text)]


def recommend(brief: str, members: list[dict]) -> dict:
    """→ {"format": story|explainer|studio, "why": str, "cast": [ids named in the brief], "scores": {...}}."""
    text = " " + re.sub(r"\s+", " ", brief.lower()) + " "
    named = [member["id"] for member in members
             if re.search(rf"\b{re.escape(member['name'].split()[0].lower())}\b", text)]
    story_words, explain_words = _hits(text, STORY), _hits(text, EXPLAIN)
    scores = {"story": len(story_words) + 2 * len(named), "explainer": len(explain_words), "studio": 0}
    if not brief.strip():
        return {"format": None, "why": "", "cast": [], "scores": scores}
    if scores["story"] > scores["explainer"]:
        reason = (f"it names {len(named)} character{'s' if len(named) != 1 else ''}" if named
                  else f"it describes a scene (\"{story_words[0]}\")")
        return {"format": "story", "why": f"An animated story: {reason}.", "cast": named, "scores": scores}
    if scores["explainer"]:
        return {"format": "explainer", "cast": named, "scores": scores,
                "why": f"A whiteboard explainer: it asks to explain something (\"{explain_words[0]}\")."}
    return {"format": "studio", "cast": named, "scores": scores,
            "why": "A narrated short with pictures: no characters or how-to in the brief."}
