"""Share source media and unedited transcripts while keeping job files independent."""
import hashlib
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from ..config import settings
from ..files import atomic_output
from ..library import video_key
from .vocabulary import hotwords


def _key(*values) -> str:
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def _cached(kind: str, key: str, build: Callable[[Path], None]) -> Path:
    root = settings.data_dir / "cache" / kind
    target = root / key
    if not target.is_dir():
        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".build-", dir=root) as temp:
            staged = Path(temp) / "entry"
            staged.mkdir()
            build(staged)
            try:
                staged.rename(target)
            except OSError:
                if not target.is_dir():
                    raise
    return target


def _digest(source: Path) -> str:
    with source.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _copy(source: Path, destination: Path, *, link: bool = False) -> None:
    if destination.exists() and source.samefile(destination):
        return
    with atomic_output(destination) as staged:
        if link:
            try:
                os.link(source, staged)
                return
            except OSError:
                pass
        shutil.copyfile(source, staged)


def source_for(source: str, job_dir: Path, fetch: Callable[[str, Path], Path]) -> Path:
    local = Path(source)
    video = job_dir / "source.mp4"
    meta = job_dir / "meta.json"
    if local.is_file() or (video.is_file() and not source.startswith(("http://", "https://"))):
        original = video if video.is_file() else local
        entry = _cached("sources", _key("local-v1", _digest(original)),
                        lambda staged: _copy(original, staged / "source.mp4", link=original == video))
        _copy(entry / "source.mp4", video, link=True)
        if not meta.exists():
            meta.write_text(json.dumps({"title": local.stem, "channel": "", "url": ""}), encoding="utf-8")
    elif not video.is_file():

        def download(staged: Path) -> None:
            result = fetch(source, staged)
            if result.stat().st_size == 0:
                raise RuntimeError("The downloaded source video is empty")

        entry = _cached("sources", _download_key(source), download)
        if (entry / meta.name).is_file():
            _copy(entry / meta.name, meta)
        _copy(entry / video.name, video, link=True)
    return video


def _download_key(url: str) -> str:
    host = urlsplit(url).hostname
    identity = video_key(url) if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"} else ""
    if not identity.startswith("yt:"):
        identity = url
    cookies = settings.ytdlp_cookies
    cookie_profile = _digest(cookies) if cookies and cookies.is_file() else None
    return _key("download-v1", identity, settings.max_height, cookie_profile)


def source_cached(url: str) -> bool:
    """This link's video is already in the shared cache (no download needed)."""
    return (settings.data_dir / "cache" / "sources" / _download_key(url)).is_dir()


def restore_transcript(video: Path, job_dir: Path, build: Callable[[Path], None], *,
                       whisper_model: str | None = None) -> None:
    """Copy raw transcript data into the job before any romanization or manual edits."""
    if (job_dir / "transcript.json").is_file():
        return
    key = _key("whisper-v1", _digest(video), whisper_model or settings.whisper_model, settings.whisper_device,
               settings.whisper_compute_type, settings.whisper_language, settings.whisper_initial_prompt, hotwords())
    entry = _cached("transcripts", key, build)
    for name in ("transcript_info.json", "transcript.json"):
        if (entry / name).is_file():
            _copy(entry / name, job_dir / name)


def source_cache_usage() -> dict:
    root = settings.data_dir / "cache" / "sources"
    total = reclaimable = 0
    for source in root.glob("*/source.mp4"):
        try:
            info = source.stat()
        except FileNotFoundError:
            continue
        total += info.st_size
        if info.st_nlink == 1:
            reclaimable += info.st_size
    return {"dir": str(root.resolve()), "bytes": total, "reclaimable_bytes": reclaimable}


def dedupe_sources() -> dict:
    """Hard-link byte-identical source.mp4 files (jobs made before the shared cache, or a video downloaded
    twice) to one copy. Same bytes, same path for every job, so nothing changes for the app; a job reading the
    old file keeps its open inode. Only files of equal size are hashed. → {"groups", "linked", "saved_bytes"}."""
    from collections import defaultdict

    data = settings.data_dir
    candidates = [*data.glob("jobs/*/source.mp4"), *data.glob("cache/sources/*/source.mp4")]
    by_size: dict[int, list[Path]] = defaultdict(list)
    for path in candidates:
        try:
            by_size[path.stat().st_size].append(path)
        except FileNotFoundError:
            continue
    groups = linked = saved = 0
    for size, paths in by_size.items():
        if len({path.stat().st_ino for path in paths}) < 2:
            continue
        by_hash: dict[str, list[Path]] = defaultdict(list)
        for path in paths:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(8 << 20), b""):
                    digest.update(chunk)
            by_hash[digest.hexdigest()].append(path)
        for same in by_hash.values():
            keep = min(same, key=lambda path: path.stat().st_mtime)
            others = [path for path in same if path.stat().st_ino != keep.stat().st_ino]
            if not others:
                continue
            groups += 1
            for path in others:
                temporary = path.with_name(f".{path.name}.dedupe")
                os.link(keep, temporary)
                os.replace(temporary, path)  # atomic: the path always names a complete copy
                linked += 1
                saved += size
    return {"groups": groups, "linked": linked, "saved_bytes": saved}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Shared source/transcript cache maintenance")
    parser.add_argument("--dedupe", action="store_true", help="hard-link identical source videos to one copy")
    args = parser.parse_args()
    if args.dedupe:
        print(json.dumps(dedupe_sources()))
    print(json.dumps(source_cache_usage()))
