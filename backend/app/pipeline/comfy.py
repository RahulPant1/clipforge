"""ComfyUI: the engine ClipForge's image and video models run in (SDXL, FLUX, LTX, Wan S2V, Real-ESRGAN).

ClipForge never imports torch. It starts ComfyUI's own process (its own venv: no library clashes), sends it a
graph, follows it and reads back the file; the process exits afterwards, so the GPU is free for Whisper / TTS.
ComfyUI's memory handling (dynamic VRAM, offloading, GGUF models) is what makes the 14B S2V model fit in 8 GB.

  Graph     a workflow built in code: `g.add("KSampler", model=ckpt, ...)` returns a Node; `node[i]` is its i-th
            output (a Node alone = output 0). Ids are numbered for you; `g.save(...)` marks the node whose file
            comes back, so callers never pass node numbers around.
  server()  ComfyUI on a free port with throwaway folders and the memory flags for the work → a Comfy client.
  Comfy     upload_image() / upload_file() → the name a LoadImage/LoadAudio node takes; run(graph) → the bytes
            the save node wrote. run() follows ComfyUI's websocket: progress(fraction, text) per sampler step, and
            an execution error as soon as it happens. /history polling is the fallback when the socket is down.
            A timeout interrupts the graph on the GPU before raising.
  check()   a graph against ComfyUI's node list (tests/comfy_nodes.json): unknown nodes, missing or unknown
            inputs, links of the wrong type, values outside a node's list. pytest runs it on every graph the app
            builds, so a renamed node after a ComfyUI update shows up in seconds instead of mid-story.
            `python -m app.pipeline.comfy --snapshot` refreshes the list after updating ComfyUI or its custom nodes.
"""
import copy
import json
import logging
import os
import socket
import subprocess
import time
import uuid
from contextlib import ExitStack, contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from .. import cancel
from ..config import settings

log = logging.getLogger(__name__)

POLL_SECONDS = 0.25  # /history polling when the websocket is down
SOCKET_POLL_SECONDS = 5.0  # with the websocket: a /history check now and then in case a message was missed
MAX_FILE_BYTES = 24 * 2**20  # a 2x Real-ESRGAN still is ~6-9 MB; videos pass their own limit
SAMPLERS = ("KSampler", "KSamplerAdvanced", "SamplerCustom", "SamplerCustomAdvanced")
NODES_FILE = Path(__file__).resolve().parents[2] / "tests/comfy_nodes.json"


class OutOfMemory(RuntimeError):
    """The GPU ran out of memory: callers may retry in ComfyUI's low-memory mode."""


# ---------------------------------------------------------------------------------------------------- graphs

class Node:
    __slots__ = ("id", "class_type")

    def __init__(self, ident: str, class_type: str):
        self.id, self.class_type = ident, class_type

    def __getitem__(self, index: int) -> list:
        return [self.id, index]


class Graph:
    def __init__(self):
        self.nodes: dict[str, dict] = {}
        self.output: str | None = None

    @classmethod
    def from_prompt(cls, prompt: dict, output: str) -> "Graph":
        """A workflow written as an API-format dict elsewhere (benchmarks, ComfyUI's "Export (API)")."""
        graph = cls()
        graph.nodes, graph.output = copy.deepcopy(prompt), output
        return graph

    def add(self, class_type: str, **inputs) -> Node:
        node = Node(str(1 + max((int(key) for key in self.nodes if key.isdigit()), default=0)), class_type)
        self.nodes[node.id] = {"class_type": class_type,
                               "inputs": {name: value[0] if isinstance(value, Node) else value
                                          for name, value in inputs.items()}}
        return node

    def save(self, class_type: str, **inputs) -> Node:
        """Add the node whose file run() returns (SaveImage / SaveVideo)."""
        node = self.add(class_type, **inputs)
        self.output = node.id
        return node

    def to_prompt(self) -> dict:
        return copy.deepcopy(self.nodes)

    def of(self, class_type: str) -> list[dict]:
        """The nodes of one type, in the order they were added (tests read settings off them)."""
        return [node for node in self.nodes.values() if node["class_type"] == class_type]

    def feeds(self, node: dict, name: str) -> dict | None:
        """The node linked into `node`'s input `name` (None for a plain value)."""
        value = node["inputs"].get(name)
        return self.nodes.get(value[0]) if isinstance(value, list) else None

    @property
    def saved(self) -> dict:
        return self.nodes[self.output]


# ---------------------------------------------------------------------------------------------------- the server

def status() -> dict:
    root = settings.comfyui_dir.expanduser()
    ready = all(path.is_file() for path in (
        root / "venv/bin/python", root / "ComfyUI/main.py",
        root / "ComfyUI/models/checkpoints" / settings.comfyui_checkpoint,
    ))
    return {"available": ready, "setup": None if ready else
            "Local images need ComfyUI, CUDA PyTorch and the SDXL Lightning four-step checkpoint. See README."}


def _flags(low_memory: bool, video: bool, reserve_vram: float | None = None) -> list[str]:
    reserve = f"{reserve_vram:g}" if reserve_vram is not None else "1.5"
    if low_memory:
        flags = ["--disable-dynamic-vram", "--lowvram", "--reserve-vram", reserve]
    elif video:  # the LTX trials: dynamic VRAM, 1.5 GB headroom, nothing cached in RAM
        flags = ["--enable-dynamic-vram", "--reserve-vram", reserve, "--cache-none"]
    else:
        flags = []
    if sage_attention(video):
        flags.append("--use-sage-attention")
    return flags + settings.comfyui_extra_flags.split()


def sage_attention(video: bool = False) -> bool:
    """SageAttention for ComfyUI's attention layers (COMFYUI_SAGE): video = video sessions when the package is in
    its venv, auto = every session when it is there, on / off."""
    if settings.comfyui_sage in ("on", "off"):
        return settings.comfyui_sage == "on"
    if settings.comfyui_sage == "video" and not video:
        return False
    venv = settings.comfyui_dir.expanduser() / "venv/lib"
    return any(venv.glob("python3*/site-packages/sageattention/__init__.py"))


@contextmanager
def server(low_memory: bool = False, custom_nodes: bool = False, video: bool = False,
           reserve_vram: float | None = None):
    """Start an owned ComfyUI process (offline, its own folders) and yield a Comfy client; it exits afterwards.
    reserve_vram: GB of VRAM ComfyUI leaves free (default 1.5; S2V uses settings.s2v_reserve_vram)."""
    setup = status()["setup"]
    if setup:
        raise ValueError(setup)
    directory = settings.comfyui_dir.expanduser().resolve()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(prefix="clipforge-comfy-") as temporary, requests.Session() as session:
        session.trust_env = False
        work = Path(temporary)
        for name in ("output", "temp", "user", "input"):
            (work / name).mkdir()
        log_path = work / "server.log"
        environment = os.environ.copy()
        # The ClipForge launcher exports Whisper's CUDA wheel libraries. ComfyUI uses its own PyTorch CUDA stack.
        if "LD_LIBRARY_PATH" in environment:
            environment["LD_LIBRARY_PATH"] = ":".join(
                path for path in environment["LD_LIBRARY_PATH"].split(":")
                if path and not any(f"/nvidia/{library}/lib" in path for library in ("cublas", "cudnn"))
            )
        with log_path.open("wb") as log_file:
            try:
                process = subprocess.Popen([
                    str(directory / "venv/bin/python"), "main.py", "--listen", "127.0.0.1",
                    "--port", str(port), "--offline",
                    *([] if custom_nodes else ["--disable-all-custom-nodes"]),
                    "--output-directory", str(work / "output"), "--temp-directory", str(work / "temp"),
                    "--user-directory", str(work / "user"), "--input-directory", str(work / "input"),
                    *_flags(low_memory, video, reserve_vram),
                ], cwd=directory / "ComfyUI", env=environment, stdin=subprocess.DEVNULL, stdout=log_file,
                    stderr=log_file)
            except OSError as error:
                raise RuntimeError("Could not launch local ComfyUI") from error
            try:
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("ComfyUI exited during startup")
                    try:
                        response = session.get(base + "/system_stats", timeout=1)
                        response.raise_for_status()
                        if not any(device.get("type") == "cuda" for device in response.json().get("devices", [])):
                            raise RuntimeError("ComfyUI did not detect a CUDA GPU")
                        break
                    except requests.RequestException:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("Local ComfyUI did not start within 60 seconds")
                yield Comfy(session, base)
            except (RuntimeError, requests.RequestException, ValueError):
                logging.warning("Local ComfyUI diagnostic: %s", log_path.read_text(errors="replace")[-3000:])
                raise
            finally:
                # Exit the owned process before returning the GPU reservation, including after a timeout.
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


# ---------------------------------------------------------------------------------------------------- the client

def execution_error(status: dict) -> RuntimeError:
    """The error ComfyUI reported for a run ({"messages": [[kind, detail], ...]} of /history)."""
    for kind, detail in status.get("messages", []):
        if kind == "execution_error":
            message = " ".join(str(detail.get("exception_message") or "Unknown error").split())[:260]
            error_type = str(detail.get("exception_type", ""))
            if "out of memory" in message.lower() or "outofmemory" in error_type.lower():
                return OutOfMemory("GPU memory is full. Close GPU-heavy apps and retry the remaining images.")
            return RuntimeError(f"ComfyUI failed at {detail.get('node_type') or 'a workflow node'}: {message}")
    return RuntimeError("ComfyUI stopped before it finished.")


class _Progress:
    """ComfyUI progress events → one fraction for the whole graph: its sampler passes share the bar (they are
    nearly all of the time); a graph without a sampler (the upscaler) reports its node's own value/max."""

    def __init__(self, graph: Graph, report):
        self.report = report
        self.samplers = [ident for ident, node in graph.nodes.items() if node["class_type"] in SAMPLERS]
        self.seen: list[str] = []
        self.last = 0.0

    def step(self, node: str, value: int, maximum: int) -> None:
        if not self.report or not maximum:
            return
        if self.samplers:
            if node not in self.samplers:
                return
            if node not in self.seen:
                self.seen.append(node)
            done = len(self.seen) - 1
            fraction = (done + value / maximum) / len(self.samplers)
            text = f"step {value} of {maximum}" + (
                f", pass {done + 1} of {len(self.samplers)}" if len(self.samplers) > 1 else "")
        else:
            fraction, text = value / maximum, f"{round(100 * value / maximum)} %"
        now = time.monotonic()
        if value == maximum or now - self.last >= 0.5:  # tiled upscalers send hundreds of events
            self.last = now
            self.report(min(1.0, fraction), text)


class Comfy:
    def __init__(self, session: requests.Session, base: str):
        self.session, self.base = session, base

    # uploads: ComfyUI keeps every input file (images and audio) under /upload/image

    def upload(self, name: str, data: bytes, mime: str = "image/png", timeout: float = 60) -> str:
        stored = self.session.post(self.base + "/upload/image", timeout=timeout, files={"image": (name, data, mime)})
        stored.raise_for_status()
        result = stored.json()
        return "/".join(part for part in (result.get("subfolder"), result["name"]) if part)

    def upload_image(self, picture, name: str) -> str:
        """A PIL image, as PNG."""
        buffer = BytesIO()
        picture.save(buffer, format="PNG")
        return self.upload(name, buffer.getvalue())

    def upload_file(self, path: Path, mime: str = "application/octet-stream") -> str:
        return self.upload(path.name, Path(path).read_bytes(), mime)

    def interrupt(self) -> None:
        try:
            self.session.post(self.base + "/interrupt", timeout=5)
        except requests.RequestException:
            pass  # the server is shut down after a failure anyway

    def run(self, graph: Graph, *, timeout: float = 180, limit: int | None = None, progress=None) -> bytes:
        """Queue `graph`, follow it, return the file its save node wrote (PNG, or MP4 for SaveVideo).
        progress(fraction 0..1, text) is called per sampler step when the websocket is up."""
        if graph.output is None:
            raise ValueError("The graph has no save node")
        client = uuid.uuid4().hex
        with self._listen(client) as listener:
            response = self.session.post(self.base + "/prompt", json={"prompt": graph.to_prompt(),
                                                                      "client_id": client}, timeout=15)
            if not response.ok:
                raise RuntimeError(f"ComfyUI refused the workflow: {response.text[:300]}")
            job = response.json()["prompt_id"]
            record = self._follow(job, listener, _Progress(graph, progress), time.monotonic() + timeout, timeout)
        if not record["status"]["completed"]:
            raise execution_error(record["status"])
        found = record["outputs"][graph.output]["images"][0]
        with self.session.get(self.base + "/view", params=found, timeout=15, stream=True) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_content(64 * 1024):
                data.extend(chunk)
                if len(data) > (limit or MAX_FILE_BYTES):
                    raise RuntimeError("ComfyUI returned an oversized file")
        return bytes(data)

    @contextmanager
    def _listen(self, client: str):
        """The websocket for this run, opened BEFORE the prompt is queued (no early message is missed), closed
        afterwards; None when it cannot open (old ComfyUI, no websockets package): run() then polls /history."""
        with ExitStack() as stack:
            try:
                from websockets.sync.client import connect

                url = self.base.replace("http://", "ws://", 1) + f"/ws?clientId={client}"
                listener = stack.enter_context(connect(url, open_timeout=5, max_size=2**24, proxy=None))
            except Exception as error:
                log.debug("ComfyUI websocket unavailable (%s): polling /history", error)
                listener = None
            yield listener

    def _history(self, job: str) -> dict | None:
        try:
            response = self.session.get(self.base + f"/history/{job}", timeout=5)
        except requests.Timeout:
            return None  # ComfyUI can be briefly unresponsive while paging model weights
        response.raise_for_status()
        return response.json().get(job)

    def _follow(self, job: str, listener, tracker: _Progress, deadline: float, timeout: float) -> dict:
        finished = False
        next_poll = time.monotonic() + (SOCKET_POLL_SECONDS if listener else 0)
        while time.monotonic() < deadline:
            if cancel.requested():  # Stop pressed: free the GPU now, then let the task record it
                self.interrupt()
                raise cancel.Cancelled()
            if listener is not None and not finished:
                try:
                    message = listener.recv(timeout=min(1.0, max(0.05, deadline - time.monotonic())))
                except TimeoutError:
                    message = None
                except Exception as error:  # the socket dropped: carry on by polling
                    log.debug("ComfyUI websocket closed (%s): polling /history", error)
                    listener, message = None, None
                if isinstance(message, str):
                    event = json.loads(message)
                    data = event.get("data") or {}
                    if data.get("prompt_id", job) == job:
                        kind = event.get("type")
                        if kind == "progress":
                            tracker.step(str(data.get("node")), int(data.get("value", 0)), int(data.get("max", 0)))
                        elif kind == "execution_error":
                            raise execution_error({"messages": [["execution_error", data]]})
                        elif kind in ("execution_success", "execution_interrupted") or (
                                kind == "executing" and data.get("node") is None):
                            finished = True
                            next_poll = 0
            elif listener is None or finished:
                time.sleep(POLL_SECONDS if not finished else 0.05)
            if time.monotonic() >= next_poll:
                record = self._history(job)
                if record:
                    return record
                next_poll = time.monotonic() + (SOCKET_POLL_SECONDS if listener is not None and not finished
                                                else POLL_SECONDS)
        self.interrupt()  # stop the GPU work before the server is shut down
        raise TimeoutError(f"ComfyUI did not finish within {timeout / 60:.0f} min")


# ---------------------------------------------------------------------------------------------------- checking

VALUE_TYPES = {"INT": (int,), "FLOAT": (int, float), "STRING": (str,), "BOOLEAN": (bool,)}


def _compatible(given: str, wanted: str) -> bool:
    if "*" in (given, wanted):
        return True
    return bool(set(given.split(",")) & set(wanted.split(",")))


def check(prompt: dict, nodes: dict, output: str | None = None) -> list[str]:
    """Problems with an API-format graph against a node list (load_nodes()); [] = ComfyUI would accept it."""
    problems = []
    if output is not None and not (output in prompt and nodes.get(prompt[output]["class_type"], {}).get("output_node")):
        problems.append(f"node {output} is not a save node")
    for ident, node in prompt.items():
        name = f"{ident} {node['class_type']}"
        spec = nodes.get(node["class_type"])
        if spec is None:
            problems.append(f"{name}: ComfyUI has no such node")
            continue
        declared = {**spec["required"], **spec.get("optional", {})}
        problems += [f"{name}: missing input {key}" for key in spec["required"] if key not in node["inputs"]]
        for key, value in node["inputs"].items():
            if key not in declared:
                problems.append(f"{name}: unknown input {key}")
                continue
            kind = declared[key]
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int):
                source = prompt.get(value[0])
                outputs = nodes.get(source["class_type"], {}).get("output", []) if source else []
                if source is None:
                    problems.append(f"{name}.{key}: links to missing node {value[0]}")
                elif value[1] >= len(outputs):
                    problems.append(f"{name}.{key}: {source['class_type']} has no output {value[1]}")
                elif not _compatible(outputs[value[1]], "COMBO" if isinstance(kind, list) else kind):
                    problems.append(f"{name}.{key}: wants {kind if isinstance(kind, str) else 'a choice'}, "
                                    f"gets {outputs[value[1]]}")
            elif isinstance(kind, list):
                if kind and value not in kind:
                    problems.append(f"{name}.{key}: {value!r} is not one of ComfyUI's choices")
            elif kind in VALUE_TYPES:
                if isinstance(value, bool) != (kind == "BOOLEAN") or not isinstance(value, VALUE_TYPES[kind]):
                    problems.append(f"{name}.{key}: wants {kind}, gets {value!r}")
            elif kind.isupper() and kind != "COMBO":
                problems.append(f"{name}.{key}: wants a {kind} link, gets {value!r}")
    return problems


def load_nodes(path: Path = NODES_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _kind(spec: list) -> str | list:
    """object_info's input spec → a type name or a list of choices ([] = any value: uploads, dynamic lists)."""
    first = spec[0]
    options = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
    if options.get("image_upload") or options.get("audio_upload") or options.get("video_upload"):
        return []
    if isinstance(first, list):
        return first
    if first == "COMBO":
        return list(options.get("options") or [])
    if "DYNAMICCOMBO" in first:  # SaveVideo's format/codec: [{"key": "mp4", "inputs": {...}}, ...]
        return [choice["key"] if isinstance(choice, dict) else choice for choice in options.get("options") or []]
    return first


def trim(object_info: dict) -> dict:
    """ComfyUI's /object_info → what check() needs (input types/choices, output types, output nodes)."""
    trimmed = {}
    for name, info in sorted(object_info.items()):
        inputs = info.get("input") or {}
        trimmed[name] = {
            "required": {key: _kind(spec) for key, spec in (inputs.get("required") or {}).items()},
            "optional": {key: _kind(spec) for key, spec in (inputs.get("optional") or {}).items()},
            "output": [out if isinstance(out, str) else "COMBO" for out in info.get("output") or []],
            "output_node": bool(info.get("output_node")),
        }
    return trimmed


def snapshot(path: Path = NODES_FILE) -> int:
    """Save the installed ComfyUI's node list (custom nodes included) for check(); returns the node count."""
    with server(custom_nodes=True) as comfy:
        response = comfy.session.get(comfy.base + "/object_info", timeout=60)
        response.raise_for_status()
        nodes = trim(response.json())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(nodes, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    return len(nodes)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="ComfyUI helpers")
    parser.add_argument("--snapshot", action="store_true", help=f"save the node list to {NODES_FILE}")
    if parser.parse_args().snapshot:
        print(f"{snapshot()} nodes → {NODES_FILE}")
