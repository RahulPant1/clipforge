import tempfile
from pathlib import Path

import pytest

from app.config import settings as _settings
from app.models import Segment, Word

# Before ANY test module is imported: app/main.py builds `app = create_app()` at import, i.e. during collection,
# before fixtures run — with the real data folder that loaded the real jobs, started a worker and let startup
# recovery write real story records (2026-12-05). Every path a test could write to points at a throwaway folder.
_REAL_DATA = {name: getattr(_settings, name) for name in ("data_dir", "library_dir", "broll_dir", "watch_dir")}
_settings.data_dir = Path(tempfile.mkdtemp(prefix="clipforge-tests-"))
_settings.library_dir = _settings.broll_dir = _settings.watch_dir = None


def api_routes(app) -> list:
    """Every route of the app, inside the included area routers too (app.routes holds the routers themselves)."""
    def flat(routes):
        for route in routes:
            inner = getattr(route, "original_router", None)
            yield from flat(inner.routes) if inner is not None else [route]
    return list(flat(app.routes))


def make_segs(n: int = 30, seg_len: float = 8.0) -> list[Segment]:
    """Synthetic transcript: n segments of 4 words each."""
    segs = []
    for i in range(n):
        s = i * seg_len
        words = [Word(start=s + j * 2, end=s + j * 2 + 1.8, word=f" w{i}_{j}") for j in range(4)]
        text = " ".join(w.word.strip() for w in words)
        segs.append(Segment(start=s, end=s + seg_len - 0.2, text=text, words=words))
    return segs


@pytest.fixture(autouse=True, scope="session")
def _no_real_data(tmp_path_factory):
    """The whole session points at a throwaway data folder. Per-test monkeypatching alone was not enough:
    background threads (library writer, story/explainer queue) look the folder up when they WRITE, and one that
    outlived its test wrote into the real backend/data (2026-12-05: the library's history.json was replaced by
    test jobs, failed "A cake" stories appeared). After a test, the setting now falls back to this folder."""
    from app.config import settings

    settings.data_dir = tmp_path_factory.mktemp("session-data")
    settings.library_dir = settings.broll_dir = settings.watch_dir = None
    yield
    for name, value in _REAL_DATA.items():
        setattr(settings, name, value)


@pytest.fixture(autouse=True)
def _offline_defaults(monkeypatch, tmp_path):
    """Tests never download the face model (centre crop unless a test opts in) and never
    write to backend/data (history, jobs) — everything goes to a temp dir."""
    from app.config import settings

    monkeypatch.setattr(settings, "reframe_mode", "center")
    monkeypatch.setattr(settings, "scene_index", "off")  # no cut scan / vision calls on fake videos
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(settings, "hinglish_default", False)  # fake pipelines predate romanize=
    from app.pipeline import fonts

    monkeypatch.setattr(fonts, "WINDOWS_FONTS", tmp_path / "no-windows-fonts")  # never scan /mnt/c in tests
    from app.pipeline import reframe

    # covers / face pickers call the detector directly: never download YuNet in tests (Haar is built in)
    monkeypatch.setattr(reframe.FaceDetector, "_ensure_model", staticmethod(lambda model_dir: None))
    monkeypatch.setattr(reframe, "_detector", None)
    from app.pipeline import face_id  # never download SFace in tests: the cast check reports "unmeasured"

    monkeypatch.setattr(face_id, "_models", lambda: None)
    reframe._samples_cache.clear()
    from app.pipeline import cutout

    def _no_cutout(rgb):  # never download/run rembg in tests: covers fall back to the frame style
        raise RuntimeError("no cutout model in tests")

    monkeypatch.setattr(cutout, "_mask", _no_cutout)
    cutout._cache.clear()
    from app.pipeline import emoji

    def _no_download(dest):  # never fetch the emoji font in tests (test_emoji fakes the drawing)
        raise RuntimeError("no downloads in tests")

    monkeypatch.setattr(emoji, "_download", _no_download)
    monkeypatch.setattr(emoji, "SYSTEM_FONTS", [])
    from app.pipeline import orchestrator

    # never fetch a link's audio from YouTube in tests (ingest's transcribe-while-downloading): the overlapped path
    # falls back to the faked download + transcribe; test_ingest_cache fakes it to test the overlap itself
    def _no_audio(url, directory):
        raise RuntimeError("no downloads in tests")

    monkeypatch.setattr(orchestrator, "download_audio", _no_audio)
    # never start the real ComfyUI (GPU) in tests: an installed one made building a design character run the real
    # 2x upscaler. Setup checks see an empty install, as in CI; a test that needs a client asks for fake_comfy
    monkeypatch.setattr(settings, "comfyui_dir", tmp_path / "no-comfyui")
    from app.pipeline import comfy

    def _no_comfyui(**kwargs):
        raise RuntimeError("tests never start ComfyUI: use the fake_comfy fixture")

    monkeypatch.setattr(comfy, "server", _no_comfyui)
    from app.pipeline import convert, speakers

    # never run the Chatterbox env's voice workers in tests (installed on the dev machine, absent in CI)
    monkeypatch.setattr(speakers, "available", lambda: False)
    monkeypatch.setattr(convert, "available", lambda: "Voice conversion is off in tests")
    from app.pipeline import identity

    def _no_dinov2():  # never download DINOv2 in tests (test_identity fakes the session)
        raise RuntimeError("no DINOv2 in tests")

    monkeypatch.setattr(identity, "_load", _no_dinov2)


class FakeComfy:
    """Stands in for comfy.Comfy: uploads keep their bytes under their own name, run(graph) records the graph and
    returns reply(graph, **kwargs) (b"" by default). `servers` = the keyword arguments of each comfy.server()."""

    def __init__(self):
        self.uploads: dict[str, bytes] = {}
        self.runs: list = []
        self.servers: list[dict] = []
        self.reply = lambda graph, **kwargs: b""

    def upload(self, name, data, mime="image/png", timeout=60):
        self.uploads[name] = data
        return name

    def upload_image(self, picture, name):
        from io import BytesIO

        buffer = BytesIO()
        picture.save(buffer, format="PNG")
        return self.upload(name, buffer.getvalue())

    def upload_file(self, path, mime="application/octet-stream"):
        return self.upload(Path(path).name, b"")

    def run(self, graph, **kwargs):
        self.runs.append(graph)
        return self.reply(graph, **kwargs)


@pytest.fixture
def fake_comfy(monkeypatch):
    """comfy.server() yields one FakeComfy instead of starting ComfyUI."""
    from contextlib import contextmanager

    from app.pipeline import comfy

    client = FakeComfy()

    @contextmanager
    def server(**kwargs):
        client.servers.append(kwargs)
        yield client

    monkeypatch.setattr(comfy, "server", server)
    return client


@pytest.fixture
def segs():
    return make_segs()


class FakeLLM:
    def __init__(self, clips):
        self.clips = clips
        self.calls = 0
        self.unloaded = False

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        self.calls += 1
        return {"clips": self.clips}

    def unload(self):
        self.unloaded = True


CANNED = {
    "posts": {"posts": ["Most people ignore the 8th wonder of the world. Big mistake.",
                        "Start 5 years earlier and your final wealth can double.", "Would you start today?"],
              "hashtags": ["money", "#investing", "finance"]},
    "caption_hook": {"caption_hook": "POV: you just found the 8th wonder of the world",
                     "caption_body": "Start early.\nStay consistent.", "cta": "Save this for later 📌",
                     "hashtags": ["money", "investing", "money"], "cover_text": "Money doubles",
                     "carousel": [{"title": "Your money can double", "text": "Here is how"},
                                  {"title": "Start early", "text": "Five years earlier can double wealth"},
                                  {"title": "Follow for more", "text": "One money idea a day"}]},
    "pinned_comment": {"title": "The 8th wonder most people never use", "description": "Compound interest, simply.",
                       "hashtags": ["money"], "tags": ["compound interest", "investing"],
                       "pinned_comment": "When did you start investing?"},
    "takeaway": {"hook": "I almost ignored this 30-second clip.", "body": "It explained compounding.\n\nSimply.",
                 "takeaway": "Time beats timing.", "question": "When did you start?",
                 "hashtags": ["finance", "career"]},
}


class SchemaFakeLLM:
    """Answers content prompts with canned, schema-shaped JSON (keyed by a distinctive schema field)."""

    def __init__(self, fail_on: str | None = None):
        self.prompts: list[str] = []
        self.fail_on = fail_on

    def chat_json(self, prompt, schema, temperature=None, think=None):
        self.prompts.append(prompt)
        props = schema["properties"]
        for key, answer in CANNED.items():
            if key in props:
                if self.fail_on == key:
                    raise ConnectionError("boom")
                return answer
        raise AssertionError(f"unexpected schema {list(props)}")

    def unload(self):
        pass
