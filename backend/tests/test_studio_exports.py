"""Studio exports: thumbnail variations (frames × title styles, landscape thumbnails at 1280x720) and Send to Shorts
(an export → a video job with the script's own words, chapters and source credits). TTS faked, ffmpeg real."""
import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import settings
from app.create import script_short, studio
from app.models import Clip, Post, ScriptShortRequest, StudioPublishOptions
from app.pipeline import content, cover
from app.voice import tts

from .test_revoice import fakes, media  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture
def landscape_cut(tmp_path, monkeypatch, fakes):  # noqa: F811
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(settings, "broll_dir", tmp_path / "footage")
    settings.broll_dir.mkdir()
    media(settings.broll_dir / "a.mp4", seconds=1)
    media(settings.broll_dir / "b.mp4", seconds=1)
    voice = tts.create("Studio", consent=True)
    voice["builds"] = [{"version": 1, "prompt": "test.pt"}]
    tts.save(voice)
    assets = [item["id"] for item in script_short.assets()]
    request = ScriptShortRequest(text="Satellites send the time. Your phone listens. Then it works out where it is.",
                                 voice=voice["id"], assets=assets, aspect="landscape", caption_style="none")
    take = script_short.preview(request)
    cut = request.model_copy(update={"preview_id": take["id"], "scene_starts": [0, 2]})
    _, _, token = script_short.preview_cut(cut)
    return cut, token


def size(path):
    with Image.open(path) as image:
        return image.size


def test_landscape_exports_get_a_youtube_thumbnail_and_choices_to_compare(landscape_cut, tmp_path):
    cut, token = landscape_cut
    published = script_short.create(cut.model_copy(update={"cut_token": token, "title": "How GPS works",
                                                           "publish": StudioPublishOptions(
                                                               title="How GPS works", cover_text="Where am I?",
                                                               sources="https://example.org/gps")}))
    folder = script_short.root() / published["id"]
    assert size(folder / "thumbnail.jpg") == cover.LANDSCAPE  # was a 1080x1920 portrait cover
    assert published["aspect"] == "landscape" and published["scene_times"][0] == 0.0
    assert len(published["scene_times"]) == 2 and published["sources"] == "https://example.org/gps"

    options = studio.thumbnail_options(folder / "short.mp4", "Where am I?", tmp_path / "thumbs", frames=2, samples=4)
    assert {option["style"] for option in options} == set(cover.STYLES["landscape"])
    assert len({option["t"] for option in options}) == 2 and all(size(tmp_path / "thumbs" / o["name"]) ==
                                                                 cover.LANDSCAPE for o in options)

    from app.main import create_app

    with TestClient(create_app(start_worker=False)) as c:
        assert c.post("/api/script-shorts/thumbnails", json={"cut_token": "ab" * 32}).status_code == 409
        found = c.post("/api/script-shorts/thumbnails", json={"cut_token": token, "text": "Where am I?"}).json()
        assert found["options"] and c.get(found["options"][0]["url"]).headers["content-type"] == "image/jpeg"
        assert c.get(f"/api/script-shorts/thumbnails/{found['id']}/..%2Fx.jpg").status_code == 404
        before = (folder / "thumbnail.jpg").read_bytes()
        r = c.post(f"/api/script-shorts/{published['id']}/thumbnail", json={"cover_time": 1.5, "cover_style": "clean"})
        assert r.status_code == 200 and r.json()["style"] == "clean"
        assert (folder / "thumbnail.jpg").read_bytes() != before
        from zipfile import ZipFile

        with ZipFile(folder / "youtube-package.zip") as archive:
            assert archive.read("thumbnail.jpg") == (folder / "thumbnail.jpg").read_bytes()


def test_portrait_thumbnail_styles_and_a_cutout_with_nobody_falls_back(tmp_path):
    frame = (Image.new("RGB", (1080, 1920), (40, 90, 160)))
    import cv2
    import numpy as np

    frame = cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2BGR)
    assert cover.render_thumbnail(frame, None, "Hello", "auto", tmp_path / "a.jpg", False) == "bottom"
    assert cover.render_thumbnail(frame, None, "Hello", "cutout", tmp_path / "b.jpg", False) == "bottom"  # nobody
    assert cover.render_thumbnail(frame, None, "Hello", "left", tmp_path / "c.jpg", False) == "bottom"  # not portrait
    assert size(tmp_path / "a.jpg") == (1080, 1920)
    assert cover.render_thumbnail(frame, None, "Hello", "auto", tmp_path / "d.jpg", True) == "left"
    assert size(tmp_path / "d.jpg") == (1280, 720)


def test_send_to_shorts_makes_a_job_with_the_scripts_words_and_context(landscape_cut):
    cut, token = landscape_cut
    published = script_short.create(cut.model_copy(update={"cut_token": token, "title": "How GPS works",
                                                           "publish": StudioPublishOptions(
                                                               title="How GPS works",
                                                               sources="https://example.org/gps")}))
    portrait = script_short.create(cut.model_copy(update={"aspect": "portrait", "cut_token": None,
                                                          "scene_starts": None}))
    from app.main import create_app

    with TestClient(create_app(start_worker=False)) as c:
        assert c.post("/api/script-shorts/0123456789/to-shorts", json={}).status_code == 404
        assert c.post(f"/api/script-shorts/{portrait['id']}/to-shorts", json={}).status_code == 409  # fits already
        r = c.post(f"/api/script-shorts/{published['id']}/to-shorts", json={"num_clips": 2})
        assert r.status_code == 201
        job = r.json()
        assert job["title"] == "How GPS works" and job["channel"] == "ClipForge Studio" and job["num_clips"] == 2
        folder = settings.data_dir / "jobs" / job["id"]
    source = folder / "source.mp4"
    assert source.stat().st_ino == (script_short.root() / published["id"] / "short.mp4").stat().st_ino  # linked
    segments = json.loads((folder / "transcript.json").read_text())
    assert [seg["text"] for seg in segments] == ["Satellites send the time.", "Your phone listens.",
                                                 "Then it works out where it is."]
    assert all(seg["words"] and seg["words"][0]["word"].startswith(" ") for seg in segments)
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["own"] and meta["sources"] == "https://example.org/gps" and meta["studio_export"] == published["id"]
    assert [c["title"] for c in meta["chapters"]] == ["Satellites send the time.", "Then it works out where it is."]

    # posts: the sources go under the YouTube description; your own video is not credited as "Clip from"
    clip = Clip(index=1, start=0, end=2, title="GPS", hook="GPS", score=8)
    ctx = content.context_for(clip, [], meta)
    post = content.assemble_youtube({"title": "GPS", "description": "How it works", "hashtags": []}, "explain", ctx)
    assert isinstance(post, Post) and "Sources\nhttps://example.org/gps" in post.text and "Clip from" not in post.text
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                              "csv=p=0", str(source)]))
    assert segments[-1]["end"] <= duration + 0.1
