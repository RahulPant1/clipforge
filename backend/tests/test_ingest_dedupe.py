"""dedupe_sources: identical source videos share one inode, different ones are untouched."""
from app.config import settings
from app.pipeline import ingest_cache


def test_dedupe_links_identical_sources_only(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    for job, body in (("a", b"same video"), ("b", b"same video"), ("c", b"other vide"), ("d", b"x")):
        (tmp_path / "jobs" / job).mkdir(parents=True)
        (tmp_path / "jobs" / job / "source.mp4").write_bytes(body)
    result = ingest_cache.dedupe_sources()
    assert result == {"groups": 1, "linked": 1, "saved_bytes": 10}
    inode = {job: (tmp_path / "jobs" / job / "source.mp4").stat().st_ino for job in "abcd"}
    assert inode["a"] == inode["b"] and inode["c"] != inode["a"]  # same size, different bytes: kept apart
    assert (tmp_path / "jobs/b/source.mp4").read_bytes() == b"same video"
    assert ingest_cache.dedupe_sources()["linked"] == 0  # idempotent
