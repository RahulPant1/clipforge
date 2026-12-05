"""Voice conversion (convert.py + revoice.convert): chunks cut in pauses, the right reference voice, a track at the
recording's length and loudness. The Chatterbox worker is faked (it pitch-shifts the chunk); ffmpeg is real."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models import Word
from app.pipeline import chatterbox, convert, revoice, tts

from .test_revoice import fakes, media  # noqa: F401  (fixture)

REAL_AVAILABLE = convert.available  # taken at import, before conftest switches conversion off for every test
pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def words(spans):
    return [Word(start=a, end=b, word=" w") for a, b in spans]


def test_chunks_cut_in_the_pauses_and_cover_everything():
    assert convert.chunks(words([(0.5, 3.0)]), 12.0) == [(0.0, 12.0)]  # short: one piece
    # speech with a long pause at ~14 s and short ones elsewhere: the cut goes in the long pause
    talk = words([(0.2, 5.0), (5.1, 9.8), (9.9, 13.5), (14.5, 18.0), (18.1, 23.0), (23.1, 30.0)])
    spans = convert.chunks(talk, 31.0, longest=20.0)
    assert spans[0] == (0.0, 14.0) and spans[-1][1] == 31.0
    assert all(b - a <= 20.0 for a, b in spans) and all(x[1] == y[0] for x, y in zip(spans, spans[1:], strict=False))
    # no pause long enough: the longest one; no words at all: a hard cut at `longest`
    tight = words([(i * 1.0, i * 1.0 + 0.95) for i in range(30)])
    assert all(b - a <= 20.0 for a, b in convert.chunks(tight, 30.0, longest=20.0))
    assert convert.chunks([], 45.0, longest=20.0) == [(0.0, 20.0), (20.0, 40.0), (40.0, 45.0)]


def test_the_reference_is_the_voice_versions_best_take_or_a_kokoro_reading(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    v = tts.create("Target", consent=True)
    recordings = tts.voice_dir(v["id"]) / "recordings"
    recordings.mkdir(parents=True)
    for name in ("rec_1.wav", "rec_2.wav"):
        (recordings / name).write_bytes(b"x")
    v.update(recordings=[{"file": "rec_1.wav", "use": True}, {"file": "rec_2.wav", "use": True}],
             builds=[{"version": 1, "prompt": "prompts/v1.pt", "best": "rec_2.wav"}])
    tts.save(v)
    assert convert.target_reference(v["id"]).name == "rec_2.wav"
    monkeypatch.setattr(chatterbox, "reference", lambda key: tmp_path / f"{key}.wav")
    assert convert.target_reference("kokoro:af_heart") == tmp_path / "af_heart.wav"
    with pytest.raises(ValueError):
        convert.target_reference("chatterbox:natural")  # a built-in voice has no reading to convert into
    with pytest.raises(KeyError):
        convert.target_reference("nobody")


@pytest.fixture
def worker(monkeypatch):
    """The Chatterbox worker faked: each chunk comes back at its length, quieter (the level is matched after)."""
    calls = []

    def run(job, work):
        calls.append(job)
        for item in job["items"]:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", item["src"], "-af", "volume=-12dB", "-ar", "24000",
                            item["out"]], check=True)
        return {"load_seconds": 1.0, "peak_vram_mib": 100}

    monkeypatch.setattr(convert, "available", lambda: None)
    monkeypatch.setattr(convert, "_run", run)
    monkeypatch.setattr(chatterbox, "reference", lambda key: Path(__file__))
    return calls


def duration(path, stream="a:0"):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()
    return float(out)


def test_revoice_convert_keeps_the_picture_length_and_level(tmp_path, fakes, worker, monkeypatch):  # noqa: F811
    monkeypatch.setattr(convert, "CHUNK_MAX", 2.5)
    monkeypatch.setattr(convert, "CHUNK_MIN", 0.5)
    m = revoice.create("take.mp4", media(tmp_path / "in.mp4", seconds=6.0), "")
    m = revoice.convert(m["id"], "kokoro:af_heart")
    d = revoice.folder(m["id"])
    assert m["convert_output"] == "converted.mp4" and m["convert_voice"] == "kokoro:af_heart"
    assert len(worker[0]["items"]) == m["convert_info"]["chunks"] >= 3  # chunked
    assert m["convert_info"]["gain_db"] == pytest.approx(12.0, abs=1.0)  # brought back to the recording's level
    assert duration(d / "converted.mp4", "v:0") == pytest.approx(6.0, abs=0.1)
    assert duration(d / "converted.wav") == pytest.approx(duration(d / m["source"]), abs=0.05)
    assert not list(d.glob(".convert-*"))  # the work folder is gone
    audio = revoice.create("note.m4a", media(tmp_path / "in.m4a", video=False))
    assert revoice.convert(audio["id"], "kokoro:af_heart")["convert_output"] == "converted.wav"


def test_convert_api(tmp_path, monkeypatch, fakes, worker):  # noqa: F811
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    from app.main import create_app

    from .conftest import SchemaFakeLLM

    with TestClient(create_app(start_worker=False, llm_factory=SchemaFakeLLM)) as c:
        rid = c.post("/api/revoice", files={"file": ("take.mp4", media(tmp_path / "in.mp4"), "video/mp4")}).json()["id"]
        assert c.post(f"/api/revoice/{rid}/convert", json={"voice": "nobody"}).status_code == 404
        r = c.post(f"/api/revoice/{rid}/convert", json={"voice": "kokoro:af_heart"})
        assert r.status_code == 200 and r.json()["convert_output"] == "converted.mp4"
        assert r.json()["convert_problem"] is None
        assert c.get(f"/api/revoice/{rid}/files/converted.mp4").status_code == 200
        monkeypatch.setattr(convert, "available", lambda: "Voice conversion needs the Chatterbox setup")
        r = c.post(f"/api/revoice/{rid}/convert", json={"voice": "kokoro:af_heart"})
        assert r.status_code == 409 and "Chatterbox" in r.json()["detail"]
    assert json.loads((revoice.folder(rid) / "meta.json").read_text())["convert_voice"] == "kokoro:af_heart"


def test_available_names_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(convert, "available", REAL_AVAILABLE)
    monkeypatch.setattr(chatterbox, "available", lambda: False)
    assert "setup_chatterbox" in convert.available()
    monkeypatch.setattr(chatterbox, "available", lambda: True)
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    assert "not downloaded" in convert.available()
    snap = tmp_path / "hub/models--ResembleAI--chatterbox/snapshots/abc"
    snap.mkdir(parents=True)
    (snap / "s3gen.safetensors").write_bytes(b"")
    assert convert.available() is None
