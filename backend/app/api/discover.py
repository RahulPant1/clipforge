"""Find videos for a topic: yt-dlp search, caption scoring, optional Gemma query expansion + judge."""

from fastapi import APIRouter, HTTPException, Query

from ..models import SmartJudge, SmartTopic
from ..pipeline import discover
from .deps import Services


def router(s: Services) -> APIRouter:
    router = APIRouter()
    library = s.library
    with_gemma = s.with_gemma

    @router.get("/api/discover")
    def discover_search(topic: str, cc: bool = True, min_minutes: float = 8, max_minutes: float = 90,
                        n: int = 15, queries: list[str] | None = Query(None)) -> dict:  # noqa: B008
        """YouTube search (yt-dlp, no API key) → long-form results; cc=True: Creative Commons only. Each result
        says how many times you've already done that video. Score them with /api/discover/score.
        `queries` (smart search: from /api/discover/expand) are all searched and merged instead of `topic`."""
        if not topic.strip():
            raise HTTPException(400, "type a topic")
        kw = {"n": max(1, min(n, 30)), "cc": cc, "min_minutes": min_minutes, "max_minutes": max_minutes}
        try:
            qs = [q for q in (queries or []) if q.strip()][:5]
            found = discover.search_many(qs, **kw) if qs else discover.search(topic, **kw)
        except Exception as e:
            raise HTTPException(502, f"YouTube search failed: {str(e)[:200]}") from e
        for r in found:
            r["done"] = len(library.lookup(r["url"]))
        return {"results": found}

    @router.post("/api/discover/expand")
    def discover_expand(body: SmartTopic) -> dict:
        """Smart search, step 1: Gemma turns the topic into a few different YouTube searches (topic always first)."""
        return {"queries": with_gemma(lambda llm: discover.expand_queries(body.topic, llm))}

    @router.post("/api/discover/judge")
    def discover_judge(body: SmartJudge) -> dict:
        """Smart search, step 2: Gemma reads the video's best caption moments and rates it 1-10 for the topic."""
        return with_gemma(lambda llm: discover.judge(body.id, body.topic, llm))

    @router.get("/api/discover/score")
    def discover_score(id: str, topic: str) -> dict:  # noqa: A002 - the video id, as in YouTube's URLs
        """How much of one video is about `topic`, from its captions (no download): score, moments, licence."""
        try:
            return discover.score(id, topic)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except Exception as e:
            raise HTTPException(502, f"couldn't read that video: {str(e)[:200]}") from e

    return router
