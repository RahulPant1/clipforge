import pytest

from app.config import settings
from app.models import Segment
from app.pipeline import orchestrator, transcript_edit
from app.pipeline.ingest_cache import source_cache_usage
from tests.conftest import FakeLLM


def test_jobs_share_download_and_raw_transcript_but_keep_edits(tmp_path, monkeypatch):
    downloads, transcriptions = [], []

    def fetch(url, directory, report):
        downloads.append(url)
        path = directory / "source.mp4"
        path.write_bytes(b"video")
        return path

    def transcribe(video, directory, report):
        transcriptions.append(video)
        return [Segment(start=0, end=2, text="original")]

    monkeypatch.setattr(orchestrator, "download", fetch)
    monkeypatch.setattr(orchestrator, "transcribe", transcribe)
    monkeypatch.setattr(orchestrator, "probe_duration", lambda _: 2)

    def ingest(url, name):
        return orchestrator.ingest(url, tmp_path / name, lambda *args: None, FakeLLM([]))

    first, _, _ = ingest("https://youtu.be/lriCkWIHEHs", "first")
    transcript_edit.save(first.parent, [Segment(start=0, end=2, text="edited")])
    second, segs, _ = ingest("https://www.youtube.com/watch?v=lriCkWIHEHs", "second")
    assert first.samefile(second)
    assert segs[0].text == "original"
    assert len(downloads) == len(transcriptions) == 1
    assert source_cache_usage()["reclaimable_bytes"] == 0

    monkeypatch.setattr(settings, "whisper_language", "fr")
    third, _, _ = ingest("https://youtu.be/lriCkWIHEHs", "third")
    assert third.samefile(first)
    assert len(downloads) == 1 and len(transcriptions) == 2
    for path in (first, second, third):
        path.unlink()
    assert source_cache_usage()["reclaimable_bytes"] == len(b"video")


def test_local_source_reuse_keeps_original_independent(tmp_path):
    from app.pipeline.ingest_cache import source_for

    user_file = tmp_path / "input.mp4"
    user_file.write_bytes(b"original")
    dirs = [tmp_path / name for name in ("first", "second")]
    for directory in dirs:
        directory.mkdir()
    def no_download(*args):
        raise AssertionError("local files should never be downloaded")

    first, second = [source_for(str(user_file), directory, no_download) for directory in dirs]
    user_file.write_bytes(b"modified")
    assert first.samefile(second)
    assert second.read_bytes() == b"original"


def test_transcript_cache_respects_model_override_without_redownloading(tmp_path, monkeypatch):
    source = tmp_path / "input.mp4"
    source.write_bytes(b"same source")
    calls = []

    def transcribe(video, directory, report, *, whisper_model=None):
        selected = whisper_model or settings.whisper_model
        calls.append(selected)
        return [Segment(start=0, end=2, text=selected)]

    monkeypatch.setattr(settings, "whisper_model", "small")
    monkeypatch.setattr(orchestrator, "transcribe", transcribe)
    monkeypatch.setattr(orchestrator, "probe_duration", lambda _: 2)

    def ingest(name, model=None):
        return orchestrator.ingest(str(source), tmp_path / name, lambda *args: None, FakeLLM([]),
                                   whisper_model=model)

    default_video, default, _ = ingest("default")
    turbo_video, turbo, _ = ingest("turbo", "large-v3-turbo")
    _, cached, _ = ingest("turbo-again", "large-v3-turbo")
    assert calls == ["small", "large-v3-turbo"]
    assert [default[0].text, turbo[0].text, cached[0].text] == ["small", "large-v3-turbo", "large-v3-turbo"]
    assert default_video.samefile(turbo_video)


def test_turbo_prefers_complete_local_weights():
    from app.pipeline.transcribe import model_location

    directory = settings.data_dir / "models" / "whisper" / "large-v3-turbo"
    directory.mkdir(parents=True)
    assert model_location("large-v3-turbo") == "large-v3-turbo"
    for name in ("model.bin", "config.json", "tokenizer.json"):
        (directory / name).touch()
    assert model_location("large-v3-turbo") == str(directory.resolve())
    assert model_location("small") == "small"


def test_youtube_rate_limit_does_not_block_existing_local_source(tmp_path, monkeypatch):
    from app.pipeline import downloader_runtime
    from app.pipeline.download import DownloadFailure, _failure, download

    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    assert _failure("HTTP Error 429: Too Many Requests").kind == "rate_limit"
    assert downloader_runtime.retry_after() > 0
    url = "https://www.youtube.com/watch?v=Q1vHmuUXOYw"
    with pytest.raises(DownloadFailure, match="cooling down"):
        download(url, tmp_path)
    ready = tmp_path / "source.mp4"
    ready.write_bytes(b"local cache")
    assert download(url, tmp_path) == ready
    assert _failure("Requested format is not available").kind == "downloader"
    assert _failure("Sign in to confirm you are not a bot").kind == "access"


def test_whisper_hears_the_audio_while_the_video_downloads(tmp_path, monkeypatch):
    import threading

    order, released = [], threading.Event()

    def fetch(url, directory, report):  # the video: still downloading while Whisper runs
        assert released.wait(5)
        order.append("video done")
        path = directory / "source.mp4"
        path.write_bytes(b"video")
        return path

    def audio(url, directory):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "audio.m4a").write_bytes(b"audio")
        return directory / "audio.m4a"

    def transcribe(media, directory, report):
        order.append(f"whisper on {media.name}")
        report(0.5, "Transcribing")
        released.set()
        return [Segment(start=0, end=2, text="heard early")]

    messages = []
    monkeypatch.setattr(orchestrator, "download", fetch)
    monkeypatch.setattr(orchestrator, "download_audio", audio)
    monkeypatch.setattr(orchestrator, "transcribe", transcribe)
    monkeypatch.setattr(orchestrator, "probe_duration", lambda _: 2)
    job = tmp_path / "job"
    video, segs, _ = orchestrator.ingest("https://youtu.be/lriCkWIHEHs", job,
                                         lambda stage, p, m: messages.append(m), FakeLLM([]))
    assert order == ["whisper on audio.m4a", "video done"] and segs[0].text == "heard early"
    assert video.read_bytes() == b"video" and not (job / ".early-transcript").exists()
    assert any("video 0% downloaded" in m for m in messages)
    # the next job for the same video: the cached video's transcript, no download, no Whisper
    order.clear()
    _, again, _ = orchestrator.ingest("https://youtu.be/lriCkWIHEHs", tmp_path / "job2", lambda *a: None, FakeLLM([]))
    assert order == [] and again[0].text == "heard early"


def test_a_failed_audio_download_falls_back_to_whisper_on_the_video(tmp_path, monkeypatch):
    heard = []
    monkeypatch.setattr(orchestrator, "download", lambda url, d, r: (d / "source.mp4").write_bytes(b"v") and
                        d / "source.mp4")
    monkeypatch.setattr(orchestrator, "transcribe", lambda media, d, r: heard.append(media.name) or [
        Segment(start=0, end=1, text="from the video")])
    monkeypatch.setattr(orchestrator, "probe_duration", lambda _: 1)
    _, segs, _ = orchestrator.ingest("https://youtu.be/abcdefghijk", tmp_path / "job", lambda *a: None, FakeLLM([]))
    assert heard == ["source.mp4"] and segs[0].text == "from the video"  # conftest blocks the audio download
