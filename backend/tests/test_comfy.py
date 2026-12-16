"""ComfyUI client (comfy.py): graphs built in code, every graph the app builds checked against ComfyUI's node list
(tests/comfy_nodes.json), and run() following progress/errors over the websocket or by polling. No ComfyUI
process: the HTTP session and the websocket are faked."""
import json

import pytest

from app.config import settings
from app.create import animate, talking, visuals
from app.pipeline import comfy

NODES = comfy.load_nodes()


def test_a_graph_numbers_nodes_and_links_outputs():
    g = comfy.Graph()
    checkpoint = g.add("CheckpointLoaderSimple", ckpt_name="x.safetensors")
    text = g.add("CLIPTextEncode", clip=checkpoint[1], text="hi")
    saved = g.save("SaveImage", images=g.add("VAEDecode", samples=text, vae=checkpoint[2]), filename_prefix="t")
    prompt = g.to_prompt()
    assert list(prompt) == ["1", "2", "3", "4"] and g.output == saved.id == "4"
    assert prompt["2"]["inputs"]["clip"] == ["1", 1] and prompt["3"]["inputs"]["samples"] == ["2", 0]  # Node = out 0
    assert g.feeds(g.saved, "images")["class_type"] == "VAEDecode"
    assert g.of("CLIPTextEncode")[0]["inputs"]["text"] == "hi"
    prompt["1"]["inputs"]["ckpt_name"] = "changed"
    assert g.nodes["1"]["inputs"]["ckpt_name"] == "x.safetensors"  # to_prompt() is a copy
    raw = comfy.Graph.from_prompt({"7": {"class_type": "SaveImage", "inputs": {}}}, "7")
    assert raw.add("LoadImage", image="a.png").id == "8" and raw.output == "7"  # never reuses an id


def _every_graph(tmp_path):
    """The graphs the app sends: stills (SDXL/FLUX, img2img, face + outfit adapters, upscale), the face repaint,
    the 2x upscale, LTX (refine / no refine / no upscale), Wan, S2V (with and without the distill LoRA)."""
    graphs = {}
    for model in ("sdxl", "flux"):
        for reference in (None, "ref.png"):
            for identity, outfit in ((None, None), ("id.png", None), ("id.png", "o.png")):
                for upscale in (False, True):
                    graphs[f"still {model} {reference} {identity} {outfit} {upscale}"] = visuals._workflow(
                        "a kitchen", 7, reference=reference, identity=identity, outfit=outfit, model=model,
                        upscale=upscale)
    graphs["face"] = visuals._face_graph("face.png", "id.png", "Asha", 3)
    graphs["hires"] = visuals.hires_graph("sheet.png")
    for upscale, refine in ((True, True), (True, False), (False, False)):
        graphs[f"ltx {upscale} {refine}"] = animate.ltx_graph("s.png", "moves", 5, 49, (384, 672), upscale=upscale,
                                                               refine=refine)
    graphs["wan"] = animate.wan_graph("s.png", "moves", 5, 49, (480, 832))
    graphs["s2v"] = talking.graph("s.png", "v.wav", "talks", 3, 49, (480, 832))
    return graphs


def test_every_graph_the_app_builds_fits_comfyuis_nodes(monkeypatch, tmp_path):
    """After a ComfyUI update: `python -m app.pipeline.comfy --snapshot`, then this test names what broke."""
    folder = tmp_path / "ComfyUI/models/ipadapter"
    folder.mkdir(parents=True)
    (folder / visuals.OUTFIT_ADAPTER).write_bytes(b"x")  # the outfit chain is built only when its model is there
    monkeypatch.setattr(settings, "comfyui_dir", tmp_path)
    monkeypatch.setattr(settings, "cast_outfit_weight", 0.8)
    graphs = _every_graph(tmp_path)
    assert len(graphs) == 31 and any(len(g.of("IPAdapterAdvanced")) == 2 for g in graphs.values())
    problems = {name: comfy.check(g.to_prompt(), NODES, g.output) for name, g in graphs.items()}
    assert {name: found for name, found in problems.items() if found} == {}
    monkeypatch.setattr(settings, "s2v_lora", "")
    plain = talking.graph("s.png", "v.wav", "talks", 3, 49, (480, 832))
    assert comfy.check(plain.to_prompt(), NODES, plain.output) == []


def test_check_names_each_kind_of_mistake():
    g = comfy.Graph()
    checkpoint = g.add("CheckpointLoaderSimple", ckpt_name="not-installed.safetensors")
    latent = g.add("EmptyLatentImage", width="768", height=1024)  # a string width, no batch_size
    g.add("KSampler", model=checkpoint[1], positive=checkpoint[0], negative=checkpoint[0], latent_image=latent,
          seed=1, steps=4, cfg=1, sampler_name="euler", scheduler="sgm_uniform", denoise=1, wobble=2)
    g.add("VAEDecode", samples=["99", 0], vae=checkpoint[5])
    g.add("NoSuchNode")
    problems = "\n".join(comfy.check(g.to_prompt(), NODES, output="2"))
    for expected in ("'not-installed.safetensors' is not one of", "width: wants INT", "missing input batch_size",
                     "model: wants MODEL, gets CLIP", "unknown input wobble", "links to missing node 99",
                     "has no output 5", "ComfyUI has no such node", "node 2 is not a save node"):
        assert expected in problems, expected


def test_the_node_list_keeps_choices_types_and_save_nodes():
    assert "euler" in NODES["KSampler"]["required"]["sampler_name"]
    assert NODES["LoadImage"]["required"]["image"] == []  # an upload: any name
    assert NODES["SaveVideo"]["output_node"] and "mp4" in NODES["SaveVideo"]["required"]["format"]
    raw = {"X": {"input": {"required": {"a": ["INT", {"default": 1}], "b": [["p", "q"]],
                                        "c": ["COMBO", {"options": ["r"]}], "d": ["IMAGE"],
                                        "e": ["COMFY_DYNAMICCOMBO_V3", {"options": [{"key": "mp4", "inputs": {}}]}],
                                        "f": ["IMAGE", {"image_upload": True}]}},
                 "output": ["IMAGE", ["s", "t"]], "output_node": True}}
    assert comfy.trim(raw)["X"] == {"required": {"a": "INT", "b": ["p", "q"], "c": ["r"], "d": "IMAGE",
                                                 "e": ["mp4"], "f": []},
                                    "optional": {}, "output": ["IMAGE", "COMBO"], "output_node": True}


# ---------------------------------------------------------------------------------------------- run()

class Response:
    def __init__(self, data=None, *, status=200, content=b""):
        self.data, self.status_code, self.content = data, status, content
        self.ok = status < 400
        self.text = json.dumps(data) if data is not None else ""

    def json(self):
        return self.data

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)

    def iter_content(self, size):
        yield self.content

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Session:
    """ComfyUI's HTTP side: /prompt queues, /history answers after `ready_after` calls, /view returns the file."""

    def __init__(self, record=None, ready_after=0, refuse=False):
        self.record = record or {"status": {"completed": True, "messages": []},
                                 "outputs": {"2": {"images": [{"filename": "out.png", "type": "output"}]}}}
        self.ready_after, self.refuse, self.calls = ready_after, refuse, []

    def post(self, url, json=None, timeout=None, files=None):
        self.calls.append(("post", url.rsplit("/", 1)[-1], json))
        if url.endswith("/prompt"):
            return Response({"error": "bad node"}, status=400) if self.refuse else Response({"prompt_id": "p1"})
        return Response({})

    def get(self, url, params=None, timeout=None, stream=False):
        self.calls.append(("get", url.rsplit("/", 1)[-1], params))
        if "/history/" in url:
            self.ready_after -= 1
            return Response({"p1": self.record} if self.ready_after < 0 else {})
        return Response(content=b"PNGDATA")


class Listener:
    def __init__(self, messages):
        self.messages, self.closed = list(messages), False

    def recv(self, timeout=None):
        if not self.messages:
            raise TimeoutError
        return json.dumps(self.messages.pop(0))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True


def _graph():
    g = comfy.Graph()
    first = g.add("KSampler")
    g.save("SaveImage", images=g.add("KSampler", latent_image=first))
    return g  # samplers "1" and "2", the save node "3"


def _client(monkeypatch, session, listener):
    from contextlib import nullcontext

    client = comfy.Comfy(session, "http://comfy")
    monkeypatch.setattr(client, "_listen", lambda job: listener if listener is not None else nullcontext(None))
    return client


def test_run_reports_sampler_steps_from_the_websocket(monkeypatch):
    graph = _graph()
    session = Session(record={"status": {"completed": True, "messages": []},
                              "outputs": {"3": {"images": [{"filename": "out.png"}]}}})
    events = [{"type": "status", "data": {}},
              {"type": "progress", "data": {"prompt_id": "p1", "node": "1", "value": 2, "max": 4}},
              {"type": "progress", "data": {"prompt_id": "other", "node": "1", "value": 4, "max": 4}},  # not ours
              {"type": "progress", "data": {"prompt_id": "p1", "node": "1", "value": 4, "max": 4}},
              {"type": "progress", "data": {"prompt_id": "p1", "node": "2", "value": 2, "max": 2}},
              {"type": "executing", "data": {"prompt_id": "p1", "node": None}}]
    listener = Listener(events)
    seen = []
    data = _client(monkeypatch, session, listener).run(graph, progress=lambda f, text: seen.append((f, text)))
    assert data == b"PNGDATA" and listener.closed
    assert [round(f, 2) for f, _ in seen] == [0.25, 0.5, 1.0]  # two sampler passes share the bar
    assert seen[-1] == (1.0, "step 2 of 2, pass 2 of 2")
    queued = next(call for call in session.calls if call[1] == "prompt")[2]
    assert queued["prompt"] == graph.to_prompt() and queued["client_id"]  # progress events are routed to us


def test_an_error_on_the_websocket_raises_at_once_and_out_of_memory_is_its_own_error(monkeypatch):
    error = {"type": "execution_error", "data": {"prompt_id": "p1", "node_type": "KSampler",
                                                  "exception_message": "CUDA out of memory. Tried to allocate"}}
    with pytest.raises(comfy.OutOfMemory):
        _client(monkeypatch, Session(ready_after=99), Listener([error])).run(_graph())
    error["data"]["exception_message"] = "shape mismatch"
    with pytest.raises(RuntimeError, match="failed at KSampler: shape mismatch"):
        _client(monkeypatch, Session(ready_after=99), Listener([error])).run(_graph())


def test_without_a_websocket_it_polls_history(monkeypatch):
    monkeypatch.setattr(comfy, "POLL_SECONDS", 0.001)
    record = {"status": {"completed": True, "messages": []}, "outputs": {"3": {"images": [{"filename": "a"}]}}}
    session = Session(record=record, ready_after=3)
    assert _client(monkeypatch, session, None).run(_graph()) == b"PNGDATA"
    assert sum(1 for call in session.calls if call[1] == "p1") == 4
    failed = {"status": {"completed": False, "messages": [["execution_error", {"node_type": "VAEDecode",
                                                                                 "exception_message": "bad"}]]}}
    with pytest.raises(RuntimeError, match="failed at VAEDecode"):
        _client(monkeypatch, Session(record=failed), None).run(_graph())


def test_a_refused_workflow_and_a_timeout(monkeypatch):
    with pytest.raises(RuntimeError, match="refused the workflow"):
        _client(monkeypatch, Session(refuse=True), None).run(_graph())
    monkeypatch.setattr(comfy, "POLL_SECONDS", 0.001)
    session = Session(ready_after=10**9)
    with pytest.raises(TimeoutError):
        _client(monkeypatch, session, None).run(_graph(), timeout=0.05)
    assert ("post", "interrupt", None) in session.calls  # the GPU work is stopped, not left running
    with pytest.raises(ValueError, match="no save node"):
        comfy.Comfy(Session(), "http://comfy").run(comfy.Graph())


def test_flags_add_sage_attention_when_installed_and_extra_flags(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "comfyui_dir", tmp_path)
    monkeypatch.setattr(settings, "comfyui_sage", "off")
    assert comfy._flags(False, True) == ["--enable-dynamic-vram", "--reserve-vram", "1.5", "--cache-none"]
    assert comfy._flags(False, True, 0.5) == ["--enable-dynamic-vram", "--reserve-vram", "0.5", "--cache-none"]
    package = tmp_path / "venv/lib/python3.12/site-packages/sageattention"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    assert comfy._flags(False, False) == []  # off
    monkeypatch.setattr(settings, "comfyui_sage", "video")  # the default: video sessions only
    assert comfy._flags(False, False) == [] and comfy._flags(False, True)[-1] == "--use-sage-attention"
    monkeypatch.setattr(settings, "comfyui_sage", "auto")
    assert comfy._flags(False, False) == ["--use-sage-attention"]  # auto: installed → on
    monkeypatch.setattr(settings, "comfyui_sage", "off")
    monkeypatch.setattr(settings, "comfyui_extra_flags", "--fast-disk  --fast")
    assert comfy._flags(True, False) == ["--disable-dynamic-vram", "--lowvram", "--reserve-vram", "1.5",
                                         "--fast-disk", "--fast"]
