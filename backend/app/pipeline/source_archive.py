"""Drop the source video of finished YouTube jobs and get it back on demand (disk use, nothing lost).

archive(): a job that is done, came from a YouTube link and owns its source.mp4 alone (no other job or cache
entry shares the inode — removing a shared link frees nothing) gets source_archive.json {url, bytes, duration,
archived_at} and loses source.mp4. Everything else stays: the link (job.source), transcript, clips, renders,
covers, posts, waveform.json. ensure() re-downloads through the same ingest_cache.source_for + download path a
new job uses (same max height / cookies settings), then removes the record; the transcript cache is untouched,
so clip times (source seconds) stay valid as long as YouTube still serves the same video.

Callers that need the picture call ensure() first: produce / render_one (worker, with progress), the "restore"
worker task (Restore source video button). Interactive endpoints answer 409 with RESTORE_HINT while archived.
    python -m app.pipeline.source_archive            # dry run: what would go and the bytes
    python -m app.pipeline.source_archive --apply
"""
import json
import logging
import time
from pathlib import Path

from ..library import video_key

log = logging.getLogger(__name__)

RECORD = "source_archive.json"
RESTORE_HINT = "The source video was removed to save space. Use “Restore source video” to download it again."


def record(job_dir: Path) -> dict | None:
    """The archive record while the source is gone (a present source.mp4 always wins)."""
    if (job_dir / "source.mp4").is_file():
        return None
    try:
        return json.loads((job_dir / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def eligible(job, job_dir: Path) -> str | None:
    """None when archive() may drop this job's source, else why not."""
    from ..models import JobStatus

    if job.status != JobStatus.done:
        return "not finished"
    if not job.source.startswith(("http://", "https://")) or not video_key(job.source):
        return "not a YouTube link (an upload could not be fetched again)"
    source = job_dir / "source.mp4"
    if not source.is_file():
        return "no source video"
    if source.stat().st_nlink - len(_cache_links(source)) > 1:
        return "shared with another job (removing it frees nothing)"
    return None


def _cache_links(source: Path) -> list[Path]:
    """Copies of this exact file in the shared ingest cache (same inode): a restore puts one there."""
    from ..config import settings

    inode = source.stat().st_ino
    found = []
    for cached in (settings.data_dir / "cache" / "sources").glob("*/source.mp4"):
        try:
            if cached.stat().st_ino == inode:
                found.append(cached)
        except FileNotFoundError:
            continue
    return found


def archive(job, job_dir: Path) -> int:
    """Drop the source video; returns the bytes freed."""
    from .nospeech import probe_duration

    source = job_dir / "source.mp4"
    size = source.stat().st_size
    try:
        duration = round(probe_duration(source), 1)
    except Exception:  # duration is only for History; never block the archive on ffprobe
        duration = None
    payload = {"url": job.source, "bytes": size, "duration": duration, "archived_at": time.time()}
    (job_dir / RECORD).write_text(json.dumps(payload), encoding="utf-8")
    for cached in _cache_links(source):  # only this job used it, or eligible() would have refused
        cached.unlink()
    source.unlink()
    return size


def ensure(job_dir: Path, report=None) -> Path:
    """source.mp4, re-downloaded first if it was archived. Raises FileNotFoundError when it is missing for
    another reason (nothing to restore from)."""
    source = job_dir / "source.mp4"
    if source.is_file():
        return source
    saved = record(job_dir)
    if not saved:
        raise FileNotFoundError(f"{source} is missing and was not archived")
    from .download import download
    from .ingest_cache import source_for

    progress = (lambda p, m: report(p, m)) if report else (lambda p, m: None)
    progress(0.0, "Getting source video again (it was removed to save space)")
    video = source_for(saved["url"], job_dir, lambda url, staged: download(url, staged, progress))
    (job_dir / RECORD).unlink(missing_ok=True)
    return video


def main(argv=None) -> int:
    import argparse

    from ..jobs import default_store

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="delete (default: list only)")
    parser.add_argument("--port", type=int, default=8000, help="ClipForge API port (used when the server runs)")
    args = parser.parse_args(argv)
    try:  # a running server keeps jobs in memory: archive through it so it knows
        import requests

        response = requests.post(f"http://127.0.0.1:{args.port}/api/maintenance/archive-sources",
                                 params={"apply": str(args.apply).lower()}, timeout=120)
        response.raise_for_status()
        result = response.json()
        for item in result["jobs"]:
            verb = "removed" if item["archived"] else ("keep   " if item["kept_because"] else "remove ")
            print(f"{verb} {item['id']}  {item['bytes'] / 1e6:7.0f} MB  {item['kept_because'] or item['source']}")
        print(f"{'freed' if args.apply else 'would free'} {result['freed_bytes'] / 1e9:.2f} GB (via the server)")
        return 0
    except requests.ConnectionError:
        pass  # server not running: work on the files directly (it reads the records when it starts)
    store = default_store()
    freed = 0
    for job in store.list():
        job_dir = store.dir(job.id)
        reason = eligible(job, job_dir)
        size = (job_dir / "source.mp4").stat().st_size if (job_dir / "source.mp4").is_file() else 0
        if reason:
            print(f"keep    {job.id}  {size / 1e6:7.0f} MB  {reason}")
            continue
        if args.apply:
            freed += archive(job, job_dir)
            store.update(job.id, source_archived=True)
        else:
            freed += size
        print(f"{'removed' if args.apply else 'remove '} {job.id}  {size / 1e6:7.0f} MB  {job.source}")
    print(f"{'freed' if args.apply else 'would free'} {freed / 1e9:.2f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
