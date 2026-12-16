"""Daily Dose leads, fetched from THIS machine (python -m app.social.daily_dose --leads | --read URL).

The research agent's own web fetcher is often refused by Indian news sites (News18 and others block it), while a
plain request from the laptop gets through. scan() reads every RSS lead in daily_sources.json and lists the fresh
headlines, each marked with the approved publisher it links to (or "lead only": Google News items link through
news.google.com, so open the outlet's own article before citing it). read() prints one article's headline and body
text so its exact sentence can be quoted when WebFetch is blocked. A lead is never a source by itself.

Standard library only (urllib, ElementTree, html.parser); fetch is injectable so tests never touch the network.
"""
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")
MAX_BYTES = 4_000_000
IST = timezone(timedelta(hours=5, minutes=30))
ATOM = "{http://www.w3.org/2005/Atom}"


def fetch(url: str, timeout: float = 20) -> bytes:
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8"}
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https feed URLs)
        return response.read(MAX_BYTES)


def _when(text: str | None) -> datetime | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return moment if moment.tzinfo else moment.replace(tzinfo=IST)  # Indian feeds without a zone are IST


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def feed_items(raw: bytes) -> list[dict]:
    """RSS <item> or Atom <entry> → [{title, link, published (datetime|None), source_url}]."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return _feed_items_loose(raw.decode("utf-8", "ignore"))
    items = []
    for node in root.iter():
        if node.tag == "item":
            source = node.find("source")
            items.append({"title": _clean(node.findtext("title")), "link": (node.findtext("link") or "").strip(),
                          "published": _when(node.findtext("pubDate") or node.findtext(
                              "{http://purl.org/dc/elements/1.1/}date")),
                          "source_url": source.get("url", "") if source is not None else ""})
        elif node.tag == f"{ATOM}entry":
            link = node.find(f"{ATOM}link")
            items.append({"title": _clean(node.findtext(f"{ATOM}title")),
                          "link": link.get("href", "") if link is not None else "",
                          "published": _when(node.findtext(f"{ATOM}updated") or node.findtext(f"{ATOM}published")),
                          "source_url": ""})
    return [item for item in items if item["title"] and item["link"]]


def _feed_items_loose(text: str) -> list[dict]:
    """Feeds that are not well-formed XML (a stray & is common): pull the fields out of each <item> by pattern."""
    def field(block, name):
        found = re.search(rf"<{name}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{name}>", block, re.S | re.I)
        return found.group(1) if found else ""
    items = []
    for block in re.findall(r"<item[\s>].*?</item>", text, re.S | re.I):
        items.append({"title": _clean(field(block, "title")), "link": _clean(field(block, "link")),
                      "published": _when(_clean(field(block, "pubDate"))), "source_url": ""})
    return [item for item in items if item["title"] and item["link"]]


def scan(leads: list[dict], publisher, satire, hours: float = 36, now: datetime | None = None,
         fetch=fetch) -> list[dict]:
    """Each RSS lead → {name, lane, url, items | error}; items newer than `hours` (undated ones kept, last),
    each with `approved` = the publisher name its link (or Google News source) matches, else None."""
    now = now or datetime.now(UTC)
    since = now - timedelta(hours=hours)
    report = []
    for lead in leads:
        if not lead.get("rss"):
            continue
        row = {"name": lead["name"], "lane": lead.get("lane", ""), "url": lead["url"], "items": []}
        try:
            items = feed_items(fetch(lead["url"]))
        except Exception as exc:  # one dead feed must not stop the sweep
            row["error"] = f"{type(exc).__name__}: {exc}"[:160]
            report.append(row)
            continue
        if not items:
            row["error"] = "no items (not a feed any more?)"
        seen = set()
        for item in items:
            if item["published"] and item["published"] < since:
                continue
            key = re.sub(r"\W+", "", item["title"].lower())
            if key in seen:
                continue
            seen.add(key)
            where = item["link"] if "news.google." not in item["link"] else (item["source_url"] or item["link"])
            if where and not where.rstrip("/").count("/") > 2:
                where = where.rstrip("/") + "/"
            match = publisher(where)
            item["approved"] = match["name"] if match else None
            item["satire"] = bool(satire(where))
            row["items"].append(item)
        row["items"].sort(key=lambda i: i["published"] or datetime.min.replace(tzinfo=UTC), reverse=True)
        report.append(row)
    return report


def scan_text(report: list[dict], per_feed: int = 12) -> str:
    lines = []
    for row in report:
        head = f"== {row['name']} [{row['lane']}]"
        if row.get("error"):
            lines.append(f"{head}: FAILED {row['error']} ({row['url']})")
            continue
        lines.append(f"{head}: {len(row['items'])} fresh")
        for item in row["items"][:per_feed]:
            when = item["published"].astimezone(IST).strftime("%d %b %H:%M") if item["published"] else "undated"
            mark = ("SATIRE, never a source" if item["satire"] else
                    f"source: {item['approved']}" if item["approved"] else "lead only: open the outlet's article")
            link = item["link"]
            if "news.google." in link:  # the redirect is long and useless to a reader: name the outlet instead
                link = f"via {item['source_url'] or 'Google News'}: search the outlet for this headline"
            lines.append(f"  {when} · {item['title']}\n      {link}  ({mark})")
    return "\n".join(lines)


class _Article(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "figure"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.og_title, self.paragraphs, self.ld = "", "", [], []
        self._stack, self._buffer, self._in_title, self._in_ld = [], [], False, False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("property") == "og:title":
            self.og_title = attrs.get("content") or ""
        if tag == "script" and "ld+json" in (attrs.get("type") or ""):
            self._in_ld = True
            self._buffer = []
        if tag in self.SKIP:
            self._stack.append(tag)
        if tag == "title":
            self._in_title = True
        if tag == "p" and not self._stack:
            self._buffer = []

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            self._in_ld = False
            self.ld.append("".join(self._buffer))
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()
        if tag == "title":
            self._in_title = False
        if tag == "p" and not self._stack:
            text = _clean("".join(self._buffer))
            if len(text) > 40:
                self.paragraphs.append(text)
            self._buffer = []

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_ld or not self._stack:
            self._buffer.append(data)


def _ld_body(blocks: list[str]) -> str:
    """articleBody from the page's JSON-LD (most Indian outlets publish it), searched through lists and @graph."""
    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("articleBody"), str):
                return node["articleBody"]
            return next((found for value in node.values() if (found := walk(value))), "")
        if isinstance(node, list):
            return next((found for value in node if (found := walk(value))), "")
        return ""
    for block in blocks:
        try:
            body = walk(json.loads(block.strip()))
        except ValueError:
            continue
        if body:
            return _clean(body)
    return ""


def read(url: str, publisher, satire, fetch=fetch) -> dict:
    """One article → {title, text, publisher, satire}: JSON-LD articleBody when the page has it, else its <p> text."""
    page = _Article()
    page.feed(fetch(url).decode("utf-8", "ignore"))
    body = _ld_body(page.ld)
    text = body if len(body) > 200 else "\n\n".join(dict.fromkeys(page.paragraphs))
    match = publisher(url)
    return {"title": _clean(page.og_title or page.title), "text": text,
            "publisher": match["name"] if match else None, "satire": bool(satire(url))}


def read_text(article: dict, url: str, limit: int = 8000) -> str:
    status = ("SATIRE: never a source" if article["satire"] else
              f"approved source: {article['publisher']}" if article["publisher"] else
              "NOT an approved publisher: a lead only, find the story on an approved outlet")
    text = article["text"] or "(no article text found: the page may load it by script; try the outlet's AMP page)"
    if len(text) > limit:
        text = text[:limit] + " …"
    return f"{article['title']}\n{url}\n({status})\n\n{text}"
