import io
import json

import pytest

from app.social import podcast_feed as pf
from app.social import teen_taal_audio as audio
from app.social import teen_taal_library as lib

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>
<title>Bhaunchak</title><language>hi</language><link>https://www.spreaker.com/show/bhaunchak</link>
<item><title>Older  story</title><link>https://www.spreaker.com/episode/1</link>
  <pubDate>Mon, 02 Nov 2026 05:30:00 +0000</pubDate><itunes:duration>2:21</itunes:duration>
  <enclosure url="https://api.spreaker.com/download/episode/1/a.mp3?tracking=x" type="audio/mpeg" length="1"/></item>
<item><title>Newer story</title><link>https://www.spreaker.com/episode/2</link>
  <pubDate>Tue, 03 Nov 2026 05:30:00 +0000</pubDate><itunes:duration>00:52:57</itunes:duration>
  <enclosure url="https://cdn.example.org/2.m4a" type="audio/x-m4a" length="1"/></item>
<item><title>No audio</title><pubDate>Wed, 04 Nov 2026 05:30:00 +0000</pubDate></item>
<item><title>Plain http</title><enclosure url="http://cdn.example.org/3.mp3" type="audio/mpeg"/></item>
</channel></rss>"""


def test_feed_lists_newest_audio_episodes_and_refuses_what_is_not_a_feed():
    feed = pf.episodes("https://www.spreaker.com/show/1/episodes/feed", fetch=lambda url: FEED.encode())
    assert (feed["title"], feed["language"], feed["total"]) == ("Bhaunchak", "hi", 2)
    newer, older = feed["episodes"]
    assert (newer["title"], newer["published"], newer["duration"]) == ("Newer story", "2026-11-03", 3177)
    assert (older["title"], older["duration"], older["page"]) == ("Older story", 141, "https://www.spreaker.com/episode/1")
    # the folder name ignores tracking parameters, so the same episode is found again
    assert older["id"] == pf.episode_id("https://api.spreaker.com/download/episode/1/a.mp3?tracking=y")
    with pytest.raises(ValueError, match="not an RSS"):
        pf.episodes("https://example.org/page", fetch=lambda url: b"<html><body>hi</body></html>")

    def offline(url):
        raise OSError("no network")

    with pytest.raises(ValueError, match="Could not read"):
        pf.episodes("https://example.org/feed", fetch=offline)
    with pytest.raises(ValueError, match="HTTPS"):
        pf.episodes("http://example.org/feed", fetch=lambda url: FEED.encode())


class _Response(io.BytesIO):
    def __init__(self, data: bytes, kind: str):
        super().__init__(data)
        self.headers = {"Content-Type": kind, "Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def test_download_writes_the_audio_beside_the_episode(tmp_path):
    opener = lambda request, timeout: _Response(b"ID3audio", "audio/mpeg")  # noqa: E731
    path = pf.download("https://cdn.example.org/episode?id=7", tmp_path, opener=opener)
    assert path.name == "episode.mp3" and path.read_bytes() == b"ID3audio"
    assert not list(tmp_path.glob("*.part")) and audio.find_audio(tmp_path) == path
    with pytest.raises(ValueError, match="not an audio"):
        pf.download("https://cdn.example.org/page", tmp_path / "x",
                    opener=lambda request, timeout: _Response(b"<html>", "text/html"))


def test_rss_import_downloads_the_feed_audio_without_yt_dlp(tmp_path, monkeypatch):
    monkeypatch.setattr(lib, "podcast_root", lambda: tmp_path)
    audio_url = "https://api.spreaker.com/download/episode/1/a.mp3"
    ident = lib.import_podcast("bhaunchak", "Bhaunchak", "Older story", "https://www.spreaker.com/episode/1",
                               "hi", ["en"], audio_url, "https://www.spreaker.com/show/1/episodes/feed")
    work = tmp_path / "bhaunchak" / ident
    meta = json.loads((work / "episode.info.json").read_text())
    assert ident.startswith("rss-") and meta["audio_url"] == audio_url
    assert lib.info(work)["url"] == "https://www.spreaker.com/episode/1"  # the credit links the episode page
    with pytest.raises(ValueError, match="RSS feed"):
        lib.import_podcast("bhaunchak", "Bhaunchak", "x", "https://example.org/page", "hi", ["en"])
    with pytest.raises(ValueError, match="already exists"):
        lib.import_podcast("bhaunchak", "Bhaunchak", "x", "https://example.org/p", "hi", ["en"], audio_url)

    monkeypatch.setattr(lib.podcast_feed, "episodes", lambda url: {"episodes": [{"id": ident}, {"id": "rss-other"}]})
    assert [row["imported"] for row in lib.feed_episodes("https://example.org/feed")["episodes"]] == [True, False]

    seen = []
    monkeypatch.setattr(lib.audio, "prepare", lambda work, url, hosts, rebuild=False: seen.append(url))
    lib.queued(ident, "prepare", "bhaunchak")
    lib.run(ident, "prepare", "bhaunchak")
    assert seen == [audio_url]


def test_prepare_fetches_a_feed_file_directly(tmp_path, monkeypatch):
    (tmp_path / "transcript.labeled.txt").write_text("[00:00:01] A: already transcribed\n" * 40)

    def no_yt_dlp(*args, **kwargs):
        raise AssertionError("yt-dlp must not run for an RSS episode")

    fetched = []

    def download(url, work):
        fetched.append(url)
        (work / "episode.mp3").write_bytes(b"ID3")

    monkeypatch.setattr(audio.subprocess, "run", no_yt_dlp)
    monkeypatch.setattr(pf, "download", download)
    audio.prepare(tmp_path, "https://cdn.example.org/1.mp3", None)
    assert fetched == ["https://cdn.example.org/1.mp3"]


def test_youtube_prepare_keeps_the_episodes_own_metadata(tmp_path, monkeypatch):
    (tmp_path / "transcript.labeled.txt").write_text("[00:00:01] A: already transcribed\n" * 40)
    ours = {"title": "Zakir Khan", "show_title": "The Slow Interview", "language": "hi",
            "draft_languages": ["hi", "en"], "code": "zk", "guest": "Zakir Khan"}
    (tmp_path / "episode.info.json").write_text(json.dumps(ours))

    def yt_dlp(*args, **kwargs):  # writes its whole info dump over the file, as the real one does
        (tmp_path / "episode.info.json").write_text(json.dumps(
            {"id": "abcdefghijk", "title": "From Indore… | The Slow Interview", "channel": "Neelesh Misra",
             "language": "en", "formats": [{"url": "x"}] * 500, "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk"}))
        (tmp_path / "episode.m4a").write_bytes(b"m4a")

    monkeypatch.setattr(audio.subprocess, "run", yt_dlp)
    audio.prepare(tmp_path, "https://www.youtube.com/watch?v=abcdefghijk", None)
    meta = json.loads((tmp_path / "episode.info.json").read_text())
    assert {k: meta[k] for k in ours} == ours  # the episode's own fields win (title, language…)
    assert meta["channel"] == "Neelesh Misra" and "formats" not in meta
