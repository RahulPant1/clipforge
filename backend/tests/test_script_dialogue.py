"""Script → Short dialogue: per-line voices, pauses between lines, and footage that holds its last frame instead of
restarting. The voice engines and Whisper are faked; ffmpeg is real."""
import json
import math
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from app.config import settings
from app.models import ScriptNarrationRequest, ScriptShortRequest, Shot
from app.pipeline import caption_layout, script_short, shot_qa
from app.voice import dub, kokoro, tts

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")

TEXT = "You kept the key. I thought you'd want to come home. I do."
BROTHER = "kokoro:am_michael"


def tone(path, seconds, freq):
    t = np.arange(int(dub.SR * seconds)) / dub.SR
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(dub.SR), "-ac", "1", "-i", "-", str(path)],
                   input=(0.3 * np.sin(2 * np.pi * freq * t)).astype("<f4").tobytes(), check=True)


@pytest.fixture
def engines(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "data_dir", Path("data"))
    calls = []

    def saved_speak(vid, texts, language=None, out_dir=None, names=None, version=None):
        calls.append(("saved", list(texts)))
        for name in names:
            tone(out_dir / name, 0.8, 1000)

    def kokoro_speak(voice, lines, work, names):
        calls.append((voice, list(lines)))
        for name in names:
            tone(work / name, 0.8, 300)

    monkeypatch.setattr(tts, "speak", saved_speak)
    heard = {"text": "x", "words": [{"start": 0.05, "end": 0.7, "word": " w"}]}
    monkeypatch.setattr(tts, "transcribe_many", lambda paths: [heard for _ in paths])
    monkeypatch.setattr(tts, "prompt_for", lambda v, version=None: v)
    monkeypatch.setattr(kokoro, "speak", kokoro_speak)
    monkeypatch.setattr(kokoro, "fingerprint", lambda voice: (1, 1))
    voice = tts.create("Sister", consent=True)
    voice["builds"] = [{"version": 1, "prompt": "test.pt"}]
    tts.save(voice)
    return voice["id"], calls


def samples(ident):
    with wave.open(str(script_short.preview_file(ident)), "rb") as stream:
        assert stream.getsampwidth() == 2
        return stream.getframerate(), np.frombuffer(stream.readframes(stream.getnframes()), "<i2")


def test_dialogue_voices_and_pauses(engines):
    sister, calls = engines
    plain = ScriptNarrationRequest(text=TEXT, voice=sister)
    assert script_short._narration_settings(plain)[0] == script_short._narration_settings(
        plain.model_copy(update={"pauses": {0: 0}}))[0]  # zero pauses keep the single-voice identifier

    request = ScriptNarrationRequest(text=TEXT, voice=sister, line_voices={0: BROTHER, 2: BROTHER, 9: BROTHER},
                                     pauses={0: 0.5, 1: 0.4, 2: 1.0})
    assert script_short._narration_settings(request)[0] != script_short._narration_settings(plain)[0]
    preview = script_short.preview(request)
    # One load per voice, each with all of its lines.
    assert sorted(calls) == sorted([(BROTHER, ["You kept the key.", "I do."]),
                                    ("saved", ["I thought you'd want to come home."])])
    lines = preview["lines"]
    assert [t for line in lines for t in (line["start"], line["end"])] == pytest.approx([0.5, 1.3, 1.7, 2.5, 3.5, 4.3])
    assert preview["duration"] == pytest.approx(4.3)
    assert [line.get("voice") for line in lines] == [BROTHER, None, BROTHER]
    assert [line.get("pause") for line in lines] == [0.5, 0.4, 1.0]
    rate, audio = samples(preview["id"])
    assert not audio[: int(0.49 * rate)].any() and not audio[int(2.51 * rate): int(3.49 * rate)].any()
    assert np.abs(audio[int(0.6 * rate): int(1.2 * rate)]).max() > 1000

    # Giving line 2 back to the sister only re-records that line; the others are reused at their new places.
    calls.clear()
    changed = request.model_copy(update={"line_voices": {0: BROTHER}, "previous_id": preview["id"]})
    second = script_short.preview(changed)
    assert calls == [("saved", ["I do."])]
    assert second["reused_lines"] == 2 and second["lines"][2].get("voice") is None

    # A retake uses that line's own voice and keeps the pause in front of the next line.
    calls.clear()
    retaken = script_short.retake(preview["id"], 0, request)
    assert calls == [(BROTHER, ["You kept the key."])]
    assert [line["start"] for line in retaken["lines"]] == pytest.approx([0.5, 1.7, 3.5])
    with pytest.raises(ValueError, match="Pauses"):
        ScriptNarrationRequest(text=TEXT, voice=sister, pauses={1: 6})
    with pytest.raises(ValueError, match="no longer available"):
        script_short._narration_settings(request.model_copy(update={"line_voices": {1: "missing0000"}}))


def test_lead_in_stays_in_the_first_scene(engines):
    sister, _ = engines
    preview = script_short.preview(ScriptNarrationRequest(text=TEXT, voice=sister, pauses={0: 1.0}))
    narration = script_short._preview_metadata(preview["id"])
    assert script_short._scene_frames(narration, 2, [0, 2]) == [0, round(narration["lines"][2]["start"] * 24),
                                                               math.ceil(narration["duration"] * 24)]


def clip(path, *colors, seconds=0.25):
    inputs = [arg for color in colors for arg in ("-f", "lavfi", "-i", f"color=c={color}:s=160x90:r=24:d={seconds}")]
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
                    "".join(f"[{i}:v]" for i in range(len(colors))) + f"concat=n={len(colors)}:v=1[v]",
                    "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)


def test_short_footage_holds_its_last_frame(engines, tmp_path, monkeypatch):
    sister, _ = engines
    library = tmp_path / "footage"
    (library / "Generated").mkdir(parents=True)
    monkeypatch.setattr(settings, "broll_dir", library)
    clip(library / "take.mp4", "red", "green")  # 0.5 s, ends green
    assert script_short._fill_mode(library / "take.mp4", 10) == "fits"
    assert script_short._fill_mode(library / "take.mp4", 12 + 48) == "hold"
    assert script_short._fill_mode(library / "take.mp4", 12 + 49) == "loop"
    shutil.copy(library / "take.mp4", library / "Generated" / "AI image abc (pan and zoom).mp4")
    assert script_short._fill_mode(library / "Generated" / "AI image abc (pan and zoom).mp4", 30) == "loop"

    ids = {asset["name"]: asset["id"] for asset in script_short.assets()}
    request = ScriptShortRequest(text="You kept the key.", voice=sister, assets=[ids["take.mp4"]],
                                 caption_style="none", pauses={0: 0.4})
    request.preview_id = script_short.preview(request)["id"]
    video = tmp_path / "cut.mp4"
    video.write_bytes(script_short.preview_cut(request)[0])
    pixel = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1.0", "-i", str(video), "-frames:v", "1",
                            "-vf", "crop=2:2:0:0,format=rgb24", "-f", "rawvideo", "-"],
                           capture_output=True, check=True).stdout
    assert pixel[1] > 100 and pixel[0] < 100  # still the final green frame at 1.0 s, not a restart in red


def test_exports_are_normalised_for_upload(engines, tmp_path, monkeypatch):
    sister, _ = engines

    def quiet(voice, lines, work, names):
        for name in names:
            t = np.arange(int(dub.SR * 0.8)) / dub.SR
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(dub.SR), "-ac", "1", "-i", "-",
                            str(work / name)],
                           input=(0.06 * np.sin(2 * np.pi * 440 * t)).astype("<f4").tobytes(), check=True)

    monkeypatch.setattr(kokoro, "speak", quiet)
    library = tmp_path / "footage"
    library.mkdir()
    monkeypatch.setattr(settings, "broll_dir", library)
    clip(library / "take.mp4", "red", "green", seconds=1.0)
    asset = script_short.assets()[0]["id"]
    request = ScriptShortRequest(text="You kept the key. I do.", voice=BROTHER, assets=[asset, asset],
                                 caption_style="none")
    request.preview_id = script_short.preview(request)["id"]
    before, _ = shot_qa.loudness(script_short.preview_file(request.preview_id))
    video = tmp_path / "cut.mp4"
    raw, starts, token = script_short.preview_cut(request)
    video.write_bytes(raw)
    integrated, peak = shot_qa.loudness(video)
    report = script_short.check_cut(request.model_copy(update={"cut_token": token}))
    assert [shot["start"] for shot in report["shots"]] == pytest.approx(starts[:-1], abs=0.01)
    assert {check["name"]: check["passed"] for check in report["overall"]} == {"loudness": True, "true_peak": True}
    with pytest.raises(ValueError, match="full cut first"):
        script_short.check_cut(request)  # no token
    with pytest.raises(ValueError, match="full cut first"):
        script_short.check_cut(request.model_copy(update={"cut_token": token, "music_gain_db": -6}))  # stale
    assert before < -25 and integrated == pytest.approx(-14, abs=1.5) and peak <= -1
    scene = tmp_path / "scene.mp4"
    scene.write_bytes(script_short.preview_scene(request.model_copy(update={"scene_starts": [0, 1]}), 1))
    assert shot_qa.loudness(scene)[0] == pytest.approx(integrated, abs=1.5)  # same gain as the full cut

    duration = script_short._preview_metadata(request.preview_id)["duration"]
    assert shot_qa.probe(video)[3] == pytest.approx(duration, abs=0.07)  # levelling adds no length
    monkeypatch.setattr(settings, "script_loudness_lufs", None)
    assert script_short._level_voice(tmp_path) == "voice.wav"  # off: the recording is mixed as it is


def test_check_cut_endpoint_needs_a_played_cut(engines):
    from fastapi.testclient import TestClient

    from app.main import create_app

    from .conftest import SchemaFakeLLM

    with TestClient(create_app(start_worker=False, llm_factory=SchemaFakeLLM)) as client:
        response = client.post("/api/script-shorts/check-cut",
                               json={"text": TEXT, "voice": engines[0], "assets": ["0" * 24]})
    assert response.status_code == 409 and "full cut first" in response.json()["detail"]


def test_captions_move_off_faces_per_scene(engines, tmp_path, monkeypatch):
    library = tmp_path / "footage"
    library.mkdir()
    monkeypatch.setattr(settings, "broll_dir", library)
    clip(library / "take.mp4", "red", "green", seconds=1.0)
    asset = script_short.assets()[0]["id"]
    close_up = (0.35, 0.15, 0.65, 0.75)  # a face reaching down into the bottom caption band
    monkeypatch.setattr(caption_layout, "scene_faces",
                        lambda video, sample_fps=2: [close_up] if video.name == "scene-1.mp4" else [])
    request = ScriptShortRequest(text="You kept the key. I do.", voice=BROTHER, assets=[asset, asset],
                                 aspect="landscape", caption_style="simple")
    request.preview_id = script_short.preview(request)["id"]
    _, _, token = script_short.preview_cut(request)
    cached, _ = script_short._read_cut(token)
    layout = json.loads((cached / "caption_layout.json").read_text())
    assert [item["position"] for item in layout] == ["bottom", "low"]
    report = script_short.check_cut(request.model_copy(update={"cut_token": token}))
    assert len(report["shots"]) == 2 and {shot["kind"] for shot in report["shots"]} == {"any"}
    planned = request.model_copy(update={"shots": [
        Shot(kind="establishing", render="pan_zoom"), Shot(kind="reaction", cast=["asha"], render="ltx")]})
    assert script_short._cut_key(planned) != token  # shots choose the room tone, so they are part of the cut
    _, _, planned_token = script_short.preview_cut(planned)
    planned = planned.model_copy(update={"cut_token": planned_token})
    assert [shot["kind"] for shot in script_short.check_cut(planned)["shots"]] == ["establishing", "ai_reaction"]

    monkeypatch.setattr(settings, "script_captions_avoid_faces", False)
    assert script_short._cut_key(request) != token  # the setting is part of the cached cut


def test_story_shorts_get_room_tone_in_the_pauses(engines, tmp_path, monkeypatch):
    library = tmp_path / "footage"
    library.mkdir()
    monkeypatch.setattr(settings, "broll_dir", library)
    clip(library / "take.mp4", "red", "green", seconds=1.0)
    asset = script_short.assets()[0]["id"]
    base = dict(text="You kept the key. I do.", voice=BROTHER, assets=[asset, asset], caption_style="none",
                pauses={1: 1.5}, scene_starts=[0, 1])

    def quiet_level(request):
        request.preview_id = script_short.preview(request)["id"]
        video, starts, _ = script_short.preview_cut(request)
        path = tmp_path / f"{request.preview_id}.mp4"
        path.write_bytes(video)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", "48000",
                              "-"], capture_output=True, check=True).stdout
        audio = np.frombuffer(raw, "<i2") / 32768
        gap = audio[int((starts[1] - 1.2) * 48000):int((starts[1] - 0.3) * 48000)]  # inside the 1.5 s pause
        return 20 * np.log10(np.sqrt(np.mean(gap ** 2)) + 1e-12)

    narrator = quiet_level(ScriptShortRequest(**base))
    story = quiet_level(ScriptShortRequest(**base, shots=[Shot(kind="wide", location="a rainy street"),
                                                          Shot(kind="wide", location="a rainy street")]))
    assert narrator < -70 and -45 < story < -30  # silence before, rain bed now


def test_hindi_lines_can_be_captioned_in_hinglish(engines, tmp_path, monkeypatch):
    library = tmp_path / "footage"
    library.mkdir()
    monkeypatch.setattr(settings, "broll_dir", library)
    clip(library / "take.mp4", "red", seconds=1.0)
    asset = script_short.assets()[0]["id"]
    request = ScriptShortRequest(text="अरे बेटा, फ़ोन रखो।", voice="kokoro:hf_beta", assets=[asset],
                                 caption_style="simple")
    request.preview_id = script_short.preview(request)["id"]
    _, _, token = script_short.preview_cut(request)
    assert script_short._cut_key(request) == script_short._cut_key(
        request.model_copy(update={"caption_script": "as_written"}))  # older cuts keep their cache key
    latin = request.model_copy(update={"caption_script": "latin"})
    assert script_short._cut_key(latin) != token
    _, _, latin_token = script_short.preview_cut(latin)
    native = (script_short._read_cut(token)[0] / "captions.srt").read_text()
    hinglish = (script_short._read_cut(latin_token)[0] / "captions.srt").read_text()
    assert "बेटा" in native and "beta" in hinglish.lower() and "बेटा" not in hinglish
    assert "phone" in hinglish.lower()
    spelled = latin.model_copy(update={"caption_spellings": {"बेटा": "Bheta"}})
    assert script_short._cut_key(spelled) != latin_token
