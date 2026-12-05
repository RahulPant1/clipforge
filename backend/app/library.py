"""History of every video ClipForge worked on, kept OUTSIDE the job folders so it survives deleting a job.

    library/                                   (LIBRARY_DIR, default backend/data/library)
      ClipForge history.xlsx                   sheets "Videos" + "Shorts": filters, frozen header, links
      history.json                             the record the spreadsheet is built from
      2026-11-20 Jeff Su - How I Manage My Time [3a3c4e1b19]/
        info.md                                video metadata + the shorts made from it
        Short 1 - <title>.mp4                  hard link to the job's short_1.mp4 (no extra disk space)
        Short 1 - cover.jpg / captions.srt / posts.md / carousel N.png

Library sync refreshes hard links after a re-render. Deleting the job leaves the library files in place.
A LIBRARY_DIR on another drive (/mnt/c/...) uses copies and refreshes them when the job files change.

Deleted jobs stay in history.json / the spreadsheet, marked "deleted". Kept current by a debounced thread fed from
every JobStore save (`Library.touch`). Rebuild by hand: `python -m app.library`.
"""
import argparse
import json
import logging
import os
import re
import shutil
import threading
import time
from datetime import UTC, date, datetime
from pathlib import Path

from .config import settings
from .files import atomic_output
from .models import Job, JobStatus

FEED_SUFFIX = {"4:5": ".45", "1:1": ".11"}  # = render.ASPECTS (not imported: keeps the library light)

log = logging.getLogger(__name__)

XLSX = "ClipForge history.xlsx"
RECORD = "history.json"
INFO = "info.md"
DEBOUNCE = 2.0  # s of quiet after the last save before writing (edits come in bursts)
PLATFORMS = ("youtube", "instagram", "x", "linkedin")
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')  # not allowed in Windows file names


def library_dir() -> Path:
    return Path(settings.library_dir) if settings.library_dir else settings.data_dir / "library"


def windows_path(path: Path) -> str | None:
    """How Explorer reaches this folder: /mnt/c/x → C:\\x, else \\\\wsl.localhost\\<distro>\\… (None off WSL)."""
    p = str(path)
    m = re.match(r"^/mnt/([a-z])(/.*)?$", p)
    if m:
        return f"{m[1].upper()}:" + (m[2] or "/").replace("/", "\\")
    distro = os.environ.get("WSL_DISTRO_NAME")
    return f"\\\\wsl.localhost\\{distro}" + p.replace("/", "\\") if distro else None


def safe_name(text, limit: int = 80) -> str:
    """Windows-safe file/folder name part (WSL folders are browsed from Explorer)."""
    s = " ".join(_BAD.sub(" ", str(text or "")).split())
    if len(s) > limit:  # cut at a word, and drop a dangling " -" / "|" left at the end
        s = s[:limit + 1].rsplit(" ", 1)[0] if " " in s[:limit] else s[:limit]
    return s.rstrip(" .-–—|,;") or "untitled"


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def mmss(seconds) -> str:
    if seconds is None:
        return ""
    s = int(float(seconds))  # floor, like moment_url: "0:42" and its link jump to the same second
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def moment_url(url: str, start: float) -> str:
    """The source video at this short's moment (YouTube `t=`); other sources get the plain URL."""
    if not url or not re.search(r"youtube\.com|youtu\.be", url):
        return url
    return f"{url}{'&' if '?' in url else '?'}t={int(start)}s"


_YT_ID = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/|/v/)([\w-]{11})")


def video_key(url: str) -> str:
    """Same video, whatever the link looks like: YouTube by its 11-char id (watch?v=, youtu.be/, /shorts/, …),
    anything else by the URL without query/fragment."""
    url = (url or "").strip()
    m = _YT_ID.search(url)
    if m:
        return f"yt:{m[1]}"
    return re.sub(r"[?#].*$", "", url).rstrip("/").lower()


def folder_name(job: Job, meta: dict) -> str:
    day = f"{job.created_at.astimezone():%Y-%m-%d}"
    title = safe_name(meta.get("title") or Path(job.source).stem or job.source, 80)
    channel = meta.get("channel")
    return f"{day} {safe_name(channel, 40)} - {title} [{job.id}]" if channel else f"{day} {title} [{job.id}]"


def _place(src: Path, dst: Path) -> None:
    """Hard link src at dst (copy across drives); leave it if it's already the same file / an up-to-date copy."""
    if dst.exists():
        s, d = src.stat(), dst.stat()
        if (s.st_ino, s.st_dev) == (d.st_ino, d.st_dev) or (
            s.st_dev != d.st_dev and s.st_size == d.st_size and s.st_mtime_ns == d.st_mtime_ns
        ):
            return
    with atomic_output(dst) as staged:
        try:
            os.link(src, staged)
        except OSError:
            shutil.copy2(src, staged)


class Library:
    def __init__(self, store, root: Path | None = None, fetch_meta: bool = True):
        # the folder is fixed when the library is made: a thread that outlives a settings change (a test ending)
        # must keep writing where it read
        self.store, self._root, self.fetch_meta = store, root or library_dir(), fetch_meta
        self._pending: set[str] = set()
        self._dirty = False  # spreadsheet still to (re)write, e.g. it was open in Excel last time
        self._lock, self._flush_lock = threading.Lock(), threading.Lock()
        self._wake, self._last = threading.Event(), 0.0

    @property
    def root(self) -> Path:
        return self._root

    # ---------------------------------------------------------------- feeding

    def touch(self, job_id: str) -> None:
        """Called after every JobStore save/delete (cheap: the work happens later, on the thread)."""
        with self._lock:
            self._pending.add(job_id)
            self._last = time.monotonic()
        self._wake.set()

    def start(self) -> None:
        for job in self.store.list():  # catch up on everything (jobs from before the library existed too)
            self.touch(job.id)
        threading.Thread(target=self._loop, daemon=True, name="library").start()

    def _loop(self) -> None:
        while True:
            self._wake.wait()
            while time.monotonic() - self._last < DEBOUNCE:
                time.sleep(0.5)
            self._wake.clear()
            try:
                self.flush()
            except Exception:  # the history must never take the app down
                log.exception("library: update failed")

    # ---------------------------------------------------------------- "worked on this before?"

    def lookup(self, url: str) -> list[dict]:
        """Every earlier job for this video, newest first — live jobs from the store, deleted ones from the history."""
        key = video_key(url)
        if not key or not url.startswith(("http://", "https://")):
            return []
        out: dict[str, dict] = {}
        for job in self.store.list():
            if video_key(job.source) == key:
                made = [c for c in job.clips if c.file]
                out[job.id] = {
                    "id": job.id, "processed": job.created_at.isoformat(), "status": job.status.value,
                    "topic": job.topic, "candidates": len(job.clips), "shorts": [c.title for c in made],
                    "posted": sum(p.status == "posted" for c in made for p in c.content.values()),
                    "exists": True, "folder": None}
        for rec in _read_json(self.root / RECORD).values():
            m = rec.get("meta", {})
            if video_key(m.get("url") or rec.get("source", "")) != key:
                continue
            if rec["id"] in out:
                out[rec["id"]]["folder"] = rec.get("folder")
                out[rec["id"]]["title"] = m.get("title")
                continue
            out[rec["id"]] = {
                "id": rec["id"], "processed": rec.get("processed"), "status": rec.get("status"),
                "topic": rec.get("topic", ""), "candidates": rec.get("candidates", 0),
                "shorts": [s["title"] for s in rec.get("shorts", [])],
                "posted": sum(v == "posted" for s in rec.get("shorts", []) for v in s.get("status", {}).values()),
                "exists": False, "folder": rec.get("folder"), "title": m.get("title"),
                "folder_kept": bool(rec.get("folder")) and (self.root / rec["folder"]).is_dir()}
        return sorted(out.values(), key=lambda r: r.get("processed") or "", reverse=True)

    # ---------------------------------------------------------------- syncing

    def flush(self) -> bool:
        """Bring every touched job's folder + record up to date, then rewrite the spreadsheet if anything changed.
        Returns False if the spreadsheet couldn't be written (open in Excel) — it's retried on the next flush."""
        with self._flush_lock:
            with self._lock:
                ids, self._pending = self._pending, set()
            root = self.root
            records = _read_json(root / RECORD)
            changed = False
            for job_id in sorted(ids):
                job = self.store.get(job_id)
                if job is None:
                    rec = records.get(job_id)
                    if rec and not rec.get("deleted_at"):
                        rec["deleted_at"], rec["status"] = datetime.now(UTC).isoformat(), "deleted"
                        self._write_info(rec)
                        changed = True
                elif job.status not in (JobStatus.queued, JobStatus.running):  # busy: synced when it finishes
                    try:
                        records[job_id] = self._sync(job, records.get(job_id))
                        changed = True
                    except Exception:
                        log.exception("library: couldn't record job %s", job_id)
            if not (changed or self._dirty or not (root / XLSX).exists()):
                return True
            root.mkdir(parents=True, exist_ok=True)
            if changed:
                tmp = root / f".{RECORD}.tmp"
                tmp.write_text(json.dumps(records, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
                os.replace(tmp, root / RECORD)
            self._dirty = not write_xlsx(list(records.values()), root / XLSX)
            return not self._dirty

    def _meta(self, job: Job, job_dir: Path) -> dict:
        from .pipeline.download import META_VERSION, fetch_meta

        meta = _read_json(job_dir / "meta.json")
        if self.fetch_meta and job.source.startswith("http") and meta.get("meta_version", 1) < META_VERSION:
            try:  # job from before full metadata: fetch it once (no download)
                fetched = fetch_meta(job.source)
                meta = {**meta, **{k: v for k, v in fetched.items() if v not in ("", None, [])}}
            except Exception as e:
                log.warning("library: no metadata for %s (%s)", job.source, e)
                meta = {**meta, "meta_version": META_VERSION, "meta_error": str(e)[:200]}  # don't retry forever
            (job_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False))
        return meta

    def _sync(self, job: Job, prev: dict | None) -> dict:
        job_dir = self.store.dir(job.id)
        meta = self._meta(job, job_dir)
        heard = _read_json(job_dir / "transcript_info.json")
        name = folder_name(job, meta)
        folder = self.root / name
        if prev and prev.get("folder") and prev["folder"] != name and (self.root / prev["folder"]).is_dir() \
                and not folder.exists():
            os.rename(self.root / prev["folder"], folder)  # title/channel became known: keep the same folder
        folder.mkdir(parents=True, exist_ok=True)

        files: dict[str, Path] = {}  # library name -> job file
        shorts = []
        for c in job.clips:
            if not c.file or not (job_dir / c.file).exists():
                continue
            base = f"Short {c.index}"
            video = f"{base} - {safe_name(c.title, 60)}.mp4"
            files[video] = job_dir / c.file
            for a in c.formats:  # feed versions: "Short 1 - <title> (4x5).mp4"
                feed = job_dir / f"short_{c.index}{FEED_SUFFIX.get(a, '')}.mp4"
                if a in FEED_SUFFIX and feed.exists():
                    files[f"{base} - {safe_name(c.title, 60)} ({a.replace(':', 'x')}).mp4"] = feed
            for src, dst in [(c.cover, f"{base} - cover.jpg"), (f"short_{c.index}.srt", f"{base} - captions.srt"),
                             (f"short_{c.index}.posts.md", f"{base} - posts.md"),
                             (f"short_{c.index}.quote.png", f"{base} - quote card 1x1.png"),
                             (f"short_{c.index}.quote45.png", f"{base} - quote card 4x5.png")]:
                if src and (job_dir / src).exists():
                    files[dst] = job_dir / src
            ig = c.content.get("instagram")
            for k, png in enumerate(ig.carousel if ig else [], 1):
                if (job_dir / png).exists():
                    files[f"{base} - carousel {k}.png"] = job_dir / png
            yt = c.content.get("youtube")
            shorts.append({
                "index": c.index, "title": c.title, "hook": c.hook, "start": round(c.start, 2),
                "end": round(c.end, 2), "length": c.out_duration or round(c.end - c.start, 1), "score": c.score,
                "relevance": c.relevance, "keywords": c.keywords, "reframe": c.reframe,
                "status": {p: c.content[p].status for p in PLATFORMS if p in c.content},
                "links": {p: c.content[p].url for p in PLATFORMS if p in c.content and c.content[p].url},
                "posted_at": {p: c.content[p].posted_at.isoformat() for p in PLATFORMS
                              if p in c.content and c.content[p].posted_at},
                "youtube_title": (yt.title or "") if yt else "", "file": video,
            })
        for dst, src in files.items():
            _place(src, folder / dst)
        for old in set((prev or {}).get("files", [])) - set(files):  # renamed title / deleted short: only ours
            (folder / old).unlink(missing_ok=True)

        duration = meta.get("duration") or heard.get("duration")
        if not duration:  # an archived source keeps its duration in the archive record
            from .pipeline.source_archive import RECORD

            try:
                duration = json.loads((job_dir / RECORD).read_text(encoding="utf-8")).get("duration")
            except (OSError, ValueError):
                duration = None
        if not duration and (job_dir / "source.mp4").exists():
            from .pipeline.nospeech import probe_duration

            duration = round(probe_duration(job_dir / "source.mp4"), 1) or None
        rec = {
            "id": job.id, "processed": job.created_at.isoformat(), "updated": job.updated_at.isoformat(),
            "status": job.status.value, "error": job.error, "topic": job.topic, "source": job.source,
            "mode": job.mode.value, "candidates": len(job.clips), "duration": duration,
            "language": heard.get("language") or meta.get("language") or "",
            "no_speech": (job_dir / "signals.json").exists(), "meta": meta, "folder": name,
            "files": sorted(files), "shorts": shorts, "deleted_at": None,
        }
        self._write_info(rec)
        return rec

    def _write_info(self, rec: dict) -> None:
        folder = self.root / rec["folder"]
        if folder.is_dir():
            (folder / INFO).write_text(info_md(rec), encoding="utf-8")


# ------------------------------------------------------------------ outputs

def info_md(rec: dict) -> str:
    m = rec.get("meta", {})
    url = m.get("url") or rec.get("source", "")
    lines = [f"# {m.get('title') or rec.get('source')}", ""]
    rows = [("Channel", m.get("channel")), ("Channel page", m.get("channel_url")), ("Video", url),
            ("Uploaded", m.get("upload_date")), ("Length", mmss(rec.get("duration"))),
            ("Views", f"{m['views']:,}" if m.get("views") else ""),
            ("Likes", f"{m['likes']:,}" if m.get("likes") else ""),
            ("Language", rec.get("language")), ("Category", ", ".join(m.get("categories") or [])),
            ("Tags", ", ".join(m.get("tags") or [])),
            ("Processed", rec["processed"][:16].replace("T", " ") + " UTC"), ("Topic", rec.get("topic")),
            ("Status", rec.get("status") + (f" — {rec['error']}" if rec.get("error") else "")),
            ("Deleted from ClipForge", (rec.get("deleted_at") or "")[:10]), ("ClipForge job", rec["id"])]
    lines += [f"- **{k}:** {v}" for k, v in rows if v]
    lines += ["", f"## Shorts ({len(rec['shorts'])} made from {rec.get('candidates', 0)} candidates)", ""]
    if rec["shorts"]:
        lines += ["| # | Title | From | Length | Score | YouTube | Instagram | X | LinkedIn | File |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for s in rec["shorts"]:
            st = s.get("status", {})
            at = f"[{mmss(s['start'])}–{mmss(s['end'])}]({moment_url(url, s['start'])})"
            links = s.get("links", {})
            cells = [f"[{st.get(p)}]({links[p]})" if links.get(p) else st.get(p, "—") for p in PLATFORMS]
            lines.append(f"| {s['index']} | {s['title']} | {at} | {s['length']:.0f}s | {s['score']} | "
                         + " | ".join(cells) + f" | {s['file']} |")
    if m.get("description"):
        lines += ["", "## Video description", "", m["description"]]
    return "\n".join(lines) + "\n"


def _day(iso: str | None):
    try:
        return datetime.fromisoformat(iso).astimezone().date() if iso else None
    except ValueError:
        return None


def _upload(s: str | None):
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


VIDEO_COLS = [("Processed", 12), ("Channel", 22), ("Video", 52), ("Uploaded", 12), ("Length", 9), ("Views", 12),
              ("Language", 9), ("Category", 18), ("Topic", 18), ("Status", 10), ("Candidates", 11), ("Shorts", 8),
              ("Posted", 8), ("Folder", 44), ("Job ID", 12), ("URL", 44), ("Tags", 50)]
SHORT_COLS = [("Processed", 12), ("Channel", 22), ("Video", 40), ("Short", 7), ("Title", 44), ("Hook", 34),
              ("From", 9), ("To", 9), ("Length (s)", 10), ("Score", 7), ("Keywords", 30), ("YouTube", 10),
              ("Instagram", 10), ("X", 9), ("LinkedIn", 10), ("YouTube title", 40), ("File", 44), ("Job ID", 12)]


def write_xlsx(records: list[dict], path: Path) -> bool:
    """Both sheets, newest first. False if the file is locked (open in Excel on Windows) — nothing is lost."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    videos = wb.active
    videos.title = "Videos"
    shorts = wb.create_sheet("Shorts")
    link = Font(color="0563C1", underline="single")
    for ws, cols in ((videos, VIDEO_COLS), (shorts, SHORT_COLS)):
        ws.append([c for c, _ in cols])
        for i, (_, width) in enumerate(cols, 1):
            ws.column_dimensions[get_column_letter(i)].width = width
            cell = ws.cell(row=1, column=i)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="2F3B52")
            cell.alignment = Alignment(vertical="center")
        ws.freeze_panes = "A2"

    def put(ws, row: list, links: dict[int, str], dates=(), grey=False):
        ws.append(row)
        r = ws.max_row
        for col, target in links.items():
            if target:
                ws.cell(row=r, column=col).hyperlink = target
                ws.cell(row=r, column=col).font = link
        for col in dates:
            ws.cell(row=r, column=col).number_format = "yyyy-mm-dd"
        if grey:
            for c in ws[r]:
                c.font = Font(color="999999", strike=c.column in (3, 5) and ws is shorts)

    for rec in sorted(records, key=lambda r: r.get("processed", ""), reverse=True):
        m = rec.get("meta", {})
        url = m.get("url") or (rec["source"] if rec.get("source", "").startswith("http") else "")
        title = m.get("title") or rec.get("source", "")
        posted = sum(v == "posted" for s in rec["shorts"] for v in s.get("status", {}).values())
        gone = bool(rec.get("deleted_at"))
        folder = f"{rec['folder']}/"
        put(videos, [_day(rec.get("processed")), m.get("channel", ""), title, _upload(m.get("upload_date")),
                     mmss(rec.get("duration")), m.get("views"), rec.get("language", ""),
                     ", ".join(m.get("categories") or []), rec.get("topic", ""), rec.get("status", ""),
                     rec.get("candidates", 0), len(rec["shorts"]), posted, rec["folder"], rec["id"], url,
                     ", ".join(m.get("tags") or [])],
            {3: url, 14: folder, 16: url}, dates=(1, 4), grey=gone)
        for s in rec["shorts"]:
            st = s.get("status", {})
            put(shorts, [_day(rec.get("processed")), m.get("channel", ""), title, s["index"], s["title"], s["hook"],
                         mmss(s["start"]), mmss(s["end"]), s["length"], s["score"], ", ".join(s.get("keywords") or []),
                         *(st.get(p, "") for p in PLATFORMS), s.get("youtube_title", ""), s["file"], rec["id"]],
                {3: url, 7: moment_url(url, s["start"]), 17: folder + s["file"],
                 **{12 + k: s.get("links", {}).get(p) for k, p in enumerate(PLATFORMS)}}, dates=(1,), grey=gone)
    for ws in (videos, shorts):
        ws.auto_filter.ref = ws.dimensions
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        wb.save(tmp)
        os.replace(tmp, path)
        return True
    except PermissionError:
        log.warning("library: %s is open (Excel?) — will update it when it's closed", path.name)
        tmp.unlink(missing_ok=True)
        return False


def _seconds(text: str) -> float | None:
    parts = text.strip().split(":")
    try:
        value = 0.0
        for part in parts:
            value = value * 60 + float(part)
        return value
    except ValueError:
        return None


def record_from_info(folder: Path) -> dict | None:
    """Rebuild a history record from a library folder's info.md (the folder outlives history.json). Hooks,
    keywords and YouTube titles are not in info.md, so they come back empty."""
    try:
        text = (folder / INFO).read_text(encoding="utf-8")
    except OSError:
        return None
    rows = dict(re.findall(r"^- \*\*([^*]+):\*\* (.*)$", text, re.M))
    ident = rows.get("ClipForge job") or (re.search(r"\[([a-f0-9]{10})\]$", folder.name) or [None, None])[1]
    if not ident:
        return None
    title = re.match(r"# (.*)", text)
    description = text.split("## Video description\n\n", 1)[1].strip() if "## Video description" in text else ""
    url = rows.get("Video", "")
    meta = {"title": title[1].strip() if title else "", "channel": rows.get("Channel", ""),
            "channel_url": rows.get("Channel page", ""), "url": url, "upload_date": rows.get("Uploaded", ""),
            "views": int(rows["Views"].replace(",", "")) if rows.get("Views", "").replace(",", "").isdigit() else None,
            "likes": int(rows["Likes"].replace(",", "")) if rows.get("Likes", "").replace(",", "").isdigit() else None,
            "categories": [c for c in rows.get("Category", "").split(", ") if c],
            "tags": [t for t in rows.get("Tags", "").split(", ") if t], "description": description}
    status, _, error = rows.get("Status", "").partition(" — ")
    processed = rows.get("Processed", "").replace(" UTC", "").replace(" ", "T")
    shorts = []
    for line in re.findall(r"^\| (\d+) \| (.*)$", text, re.M):
        cells = [cell.strip() for cell in line[1].split(" | ")]
        if len(cells) < 9:
            continue
        span = re.match(r"\[([\d:]+)–([\d:]+)\]\(([^)]*)\)", cells[1])
        statuses, links = {}, {}
        for platform, cell in zip(PLATFORMS, cells[4:8], strict=True):
            linked = re.match(r"\[([^\]]+)\]\(([^)]+)\)", cell)
            if linked:
                statuses[platform], links[platform] = linked[1], linked[2]
            elif cell != "—":
                statuses[platform] = cell
        shorts.append({"index": int(line[0]), "title": cells[0], "hook": "",
                       "start": _seconds(span[1]) if span else 0.0, "end": _seconds(span[2]) if span else 0.0,
                       "length": float(cells[2].rstrip("s") or 0),
                       "score": float(cells[3]) if re.fullmatch(r"[\d.]+", cells[3]) else None, "relevance": None,
                       "keywords": [], "reframe": None, "status": statuses, "links": links, "posted_at": {},
                       "youtube_title": "", "file": cells[8].rstrip(" |")})
    made = re.search(r"## Shorts \((\d+) made from (\d+) candidates\)", text)
    files = sorted(path.name for path in folder.iterdir() if path.is_file() and path.name != INFO)
    return {"id": ident, "processed": (processed + ":00+00:00") if len(processed) == 16 else processed,
            "updated": None, "status": status or "done", "error": error or None, "topic": rows.get("Topic"),
            "source": url, "mode": "review", "candidates": int(made[2]) if made else len(shorts),
            "duration": _seconds(rows["Length"]) if rows.get("Length") else None,
            "language": rows.get("Language", ""), "no_speech": False, "meta": meta, "folder": folder.name,
            "files": files, "shorts": shorts, "deleted_at": rows.get("Deleted from ClipForge"), "recovered": True}


def recover(root: Path, known: set[str], skip=lambda rec: False) -> dict[str, dict]:
    """Records for library folders whose job is missing from history.json (`known` ids)."""
    found = {}
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        if folder.is_dir():
            rec = record_from_info(folder)
            if rec and rec["id"] not in known and not skip(rec):
                found[rec["id"]] = rec
    return found


def main() -> None:
    ap = argparse.ArgumentParser(description="Rebuild the ClipForge history (library folders + spreadsheet).")
    ap.add_argument("--no-fetch", action="store_true", help="don't look up missing YouTube metadata")
    ap.add_argument("--recover", action="store_true",
                    help="add every library folder missing from history.json back from its info.md")
    args = ap.parse_args()
    from .jobs import default_store

    lib = Library(default_store(), fetch_meta=not args.no_fetch)
    if args.recover:
        records = _read_json(lib.root / RECORD)
        found = recover(lib.root, set(records))
        for rec in found.values():
            if rec["id"] not in {job.id for job in lib.store.list()} and not rec["deleted_at"]:
                rec["deleted_at"], rec["status"] = datetime.now(UTC).isoformat(), "deleted"  # job folder is gone
        records.update(found)
        lib.root.mkdir(parents=True, exist_ok=True)
        with atomic_output(lib.root / RECORD) as staged:
            staged.write_text(json.dumps(records, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        print(f"recovered {len(found)} video(s) from info.md")
        lib._dirty = True
    for job in lib.store.list():
        lib.touch(job.id)
    ok = lib.flush()
    print(f"{lib.root / XLSX}{'' if ok else ' (locked — close it in Excel and run again)'}")


if __name__ == "__main__":
    main()
