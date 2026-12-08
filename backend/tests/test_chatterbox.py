"""Chatterbox presets: interface like kokoro.py, worker job contents, and Script → Short dispatch (no model run)."""
import json
import subprocess

import pytest

from app.config import settings
from app.pipeline import script_short
from app.voice import chatterbox


@pytest.fixture
def installed(monkeypatch, tmp_path):
    python = tmp_path / "chatterbox/venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("")
    monkeypatch.setattr(settings, "chatterbox_dir", tmp_path / "chatterbox")
    return python


def test_presets_need_the_env(monkeypatch, tmp_path, installed):
    monkeypatch.setattr(chatterbox, "_kokoro_presets", lambda: {"af_heart": ("Heart · expressive", 0.5, 0.5)})
    assert [voice["id"] for voice in chatterbox.voices()] == ["chatterbox:natural", "chatterbox:lively",
                                                              "chatterbox:af_heart"]
    assert chatterbox.is_preset("chatterbox:natural") and not chatterbox.is_preset("kokoro:af_heart")
    with pytest.raises(ValueError, match="available Chatterbox voice"):
        chatterbox.fingerprint("chatterbox:shouty")
    monkeypatch.setattr(settings, "chatterbox_dir", tmp_path / "missing")
    assert chatterbox.voices() == []
    with pytest.raises(ValueError, match="unavailable"):
        chatterbox.fingerprint("chatterbox:natural")


def test_speak_sends_one_job_with_the_preset_settings(monkeypatch, tmp_path, installed):
    seen = {}

    def run(command, **kwargs):
        seen["job"] = json.loads((tmp_path / "chatterbox-job.json").read_text())
        seen["env"] = kwargs["env"]
        return subprocess.CompletedProcess(command, 0, stdout='CHATTERBOX_DONE {"load_seconds": 9}\n', stderr="")

    monkeypatch.setattr(chatterbox.subprocess, "run", run)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/whisper/cublas")
    chatterbox.speak("chatterbox:lively", ["Hi.", "Bye."], tmp_path, ["voice-0.wav", "voice-1.wav"])
    assert [(line["name"], line["exaggeration"]) for line in seen["job"]["lines"]] == [
        ("voice-0.wav", 0.7), ("voice-1.wav", 0.7)]
    assert "LD_LIBRARY_PATH" not in seen["env"] and seen["env"]["HF_HUB_DISABLE_IMPLICIT_TOKEN"] == "1"
    monkeypatch.setattr(chatterbox.subprocess, "run",
                        lambda command, **kw: subprocess.CompletedProcess(command, 1, "", "CUDA error: boom"))
    with pytest.raises(RuntimeError, match="CUDA error: boom"):
        chatterbox.speak("chatterbox:natural", ["Hi."], tmp_path, ["voice-0.wav"])


def test_script_short_dispatches_mixed_engines(monkeypatch, tmp_path, installed):
    from app.models import ScriptNarrationRequest

    calls = []
    monkeypatch.setattr(script_short.kokoro, "speak", lambda v, lines, work, names: calls.append(("kokoro", names)))
    monkeypatch.setattr(script_short.chatterbox, "speak",
                        lambda v, lines, work, names: calls.append(("chatterbox", names)))
    request = ScriptNarrationRequest(text="One. Two. Three.", voice="kokoro:af_heart")
    script_short._speak(request, ["One.", "Two.", "Three."], tmp_path, ["a.wav", "b.wav", "c.wav"], None,
                        ["kokoro:af_heart", "chatterbox:natural", "chatterbox:natural"], [None, None, None])
    assert calls == [("kokoro", ["a.wav"]), ("chatterbox", ["b.wav", "c.wav"])]  # one load per engine
    assert script_short._identity("chatterbox:natural", None)[1] is None


def test_expressive_kokoro_preset_clones_a_cached_kokoro_reading(monkeypatch, tmp_path, installed):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(chatterbox, "_kokoro_presets", lambda: {"am_michael": ("Michael · expressive", 0.5, 0.5)})
    readings = []

    def kokoro_speak(voice, lines, work, names):
        readings.append(voice)
        (work / names[0]).write_bytes(b"RIFF")

    from app.voice import kokoro

    monkeypatch.setattr(kokoro, "speak", kokoro_speak)
    jobs = []

    def run(command, **kwargs):
        jobs.append(json.loads((tmp_path / "chatterbox-job.json").read_text()))
        return subprocess.CompletedProcess(command, 0, stdout="CHATTERBOX_DONE {}\n", stderr="")

    monkeypatch.setattr(chatterbox.subprocess, "run", run)
    chatterbox.speak("chatterbox:am_michael", ["Hi."], tmp_path, ["a.wav"])
    chatterbox.speak("chatterbox:am_michael", ["Again."], tmp_path, ["b.wav"])
    assert readings == ["kokoro:am_michael"]  # the reference is made once
    assert jobs[0]["voice"].endswith("chatterbox_refs/am_michael.wav") and jobs[1]["voice"] == jobs[0]["voice"]
