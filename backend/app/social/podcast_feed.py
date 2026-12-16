"""Podcast Stories from a show's open RSS feed: the episode list (title, page, audio file, date, length) and a direct
download of one episode's audio, so a show that publishes its feed needs no YouTube copy and no yt-dlp. Standard
library only; fetch and open are injectable so the tests stay offline."""
from __future__ import annotations

import hashlib
import shutil
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

from .daily_leads import USER_AGENT

MAX_FEED = 30_000_000  # a 2,000-episode feed is ~15 MB
MAX_AUDIO = 2_000_000_000
MAX_EPISODES = 200  # newest first
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
AUDIO_TYPES = {"audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/m4a": "m4a",
               "audio/aac": "aac", "audio/ogg": "ogg", "audio/opus": "opus", "audio/wav": "wav", "audio/x-wav": "wav",
               "audio/flac": "flac"}
AUDIO_EXTS = set(AUDIO_TYPES.values())


def _https(url: str) -> str:
    url = (url or "").strip()
    if urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError("Use an HTTPS link")
    return url


def fetch(url: str, timeout: float = 30) -> bytes:
    request = urllib.request.Request(_https(url), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (https only, checked above)
        data = response.read(MAX_FEED + 1)
    if len(data) > MAX_FEED:
        raise ValueError("The feed is too large")
    return data


def _seconds(text: str | None) -> int | None:
    """itunes:duration as seconds: "3180", "52:57" or "00:52:57"."""
    parts = (text or "").strip().split(":")
    if not parts[0] or not all(p.isdigit() for p in parts) or len(parts) > 3:
        return None
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


def _date(text: str | None) -> str:
    try:
        return parsedate_to_datetime((text or "").strip()).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return ""


def audio_ext(url: str, content_type: str = "") -> str:
    """The file extension for an episode's audio: its MIME type, else its path."""
    ext = AUDIO_TYPES.get((content_type or "").split(";")[0].strip().lower())
    if ext:
        return ext
    suffix = Path(urlsplit(url).path).suffix.lower().lstrip(".")
    return suffix if suffix in AUDIO_EXTS else ""


def episode_id(audio_url: str) -> str:
    """A stable folder name: the audio link without its query (tracking parameters change), hashed."""
    parts = urlsplit(audio_url.strip())
    return "rss-" + hashlib.sha1(f"{parts.hostname}{parts.path}".encode()).hexdigest()[:10]


def episodes(feed_url: str, fetch: Callable[[str], bytes] = fetch, limit: int = MAX_EPISODES) -> dict:
    """The show and its newest episodes that carry an audio file (enclosure)."""
    feed_url = _https(feed_url)
    try:
        raw = fetch(feed_url)
    except OSError as e:  # URLError, HTTPError, timeouts
        raise ValueError(f"Could not read the feed: {e}") from None
    try:
        channel = ET.fromstring(raw).find("channel")
    except ET.ParseError:
        channel = None
    if channel is None:
        raise ValueError("That link is not an RSS podcast feed")
    rows = []
    for item in channel.findall("item"):
        enclosure = item.find("enclosure")
        audio = (enclosure.get("url") or "").strip() if enclosure is not None else ""
        kind = (enclosure.get("type") or "") if enclosure is not None else ""
        if urlsplit(audio).scheme != "https" or not (audio_ext(audio, kind) or kind.startswith("audio/")):
            continue
        page = (item.findtext("link") or "").strip()
        rows.append({"id": episode_id(audio), "title": " ".join((item.findtext("title") or "").split()),
                     "audio": audio, "page": page if urlsplit(page).scheme == "https" else "",
                     "published": _date(item.findtext("pubDate")),
                     "duration": _seconds(item.findtext(f"{ITUNES}duration"))})
    rows.sort(key=lambda row: row["published"], reverse=True)
    language = (channel.findtext("language") or "").strip().lower()
    return {"feed": feed_url, "title": " ".join((channel.findtext("title") or "").split()),
            "language": "hi" if language.startswith("hi") else "en" if language.startswith("en") else "",
            "link": (channel.findtext("link") or "").strip(), "total": len(rows), "episodes": rows[:limit]}


def download(url: str, work: Path, opener: Callable = urllib.request.urlopen) -> Path:
    """The episode's audio as work/episode.<ext> (streamed through a .part file, so a broken download is not used)."""
    request = urllib.request.Request(_https(url), headers={"User-Agent": USER_AGENT})
    with opener(request, timeout=60) as response:
        ext = audio_ext(response.geturl() if hasattr(response, "geturl") else url,
                        response.headers.get("Content-Type", "")) or audio_ext(url)
        if not ext:
            raise ValueError("The feed's link is not an audio file")
        size = int(response.headers.get("Content-Length") or 0)
        if size > MAX_AUDIO:
            raise ValueError("The episode audio is too large")
        part = work / f"episode.{ext}.part"
        with part.open("wb") as out:
            shutil.copyfileobj(response, out, 1 << 20)
    if not part.stat().st_size:
        part.unlink()
        raise ValueError("The episode audio was empty")
    target = work / f"episode.{ext}"
    part.replace(target)
    return target
