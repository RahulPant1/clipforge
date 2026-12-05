"""Single-process background queue for per-draft storyboard image generation."""
import json
import logging
import re
from threading import Lock
from uuid import uuid4

from ..files import atomic_output
from ..models import Shot, VisualPrompt
from . import script_short, shots, visuals

log = logging.getLogger(__name__)
_PENDING = {"queued", "running"}


class StoryboardJobs:
    def __init__(self, queue=None):
        from ..activity import Queue

        self._queue = queue or Queue()  # create_app passes the one shared queue (activity.py)
        self._lock = Lock()
        self._active = set()

    def _path(self, draft_id):
        if not re.fullmatch(r"[0-9a-f]{10}", draft_id):
            raise KeyError(draft_id)
        return script_short.root() / "_image_jobs" / f"{draft_id}.json"

    def _write(self, path, record):
        path.parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(path) as staged:
            staged.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    def get(self, draft_id):
        with self._lock:
            path = self._path(draft_id)
            if not path.is_file():
                return None
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["status"] in _PENDING and path not in self._active:
                for item in record["scenes"]:
                    if item["status"] in _PENDING:
                        item.update(status="failed", error="ClipForge restarted. Retry the unfinished scenes.")
                record["status"] = "failed"
                self._write(path, record)
            return record

    def submit(self, draft_id, indexes, run):
        path = self._path(draft_id)
        draft = next((item for item in script_short.drafts() if item["id"] == draft_id), None)
        if draft is None:
            raise KeyError(draft_id)
        scenes = draft.get("storyboard", [])
        if not indexes or len(set(indexes)) != len(indexes) or any(not 0 <= idx < len(scenes) for idx in indexes):
            raise ValueError("Choose distinct scenes from this draft")
        reference = draft.get("visual_reference", "").strip() if draft.get("reference_image") else ""
        anchor = f"Visual continuity: {reference}. Scene: " if reference else ""
        reference_image = draft.get("reference_image") if draft.get("reference_conditioning") else None
        if reference_image:
            visuals.image_path(reference_image)
        seed = draft.get("reference_comparison_seed")
        def request(index):
            scene_seed = (seed + index) % (2**32) if seed is not None else None
            shot = scenes[index].get("shot")
            if shot and shot.get("cast"):  # a cast shot: the characters' fixed traits + their portrait
                return shots.visual_prompt(Shot.model_validate(shot), aspect=draft.get("aspect", "portrait"),
                                           seed=scene_seed, reference_image=reference_image)
            return VisualPrompt(prompt=anchor + scenes[index]["prompt"].strip(), reference_image=reference_image,
                                aspect=draft.get("aspect", "portrait"), seed=scene_seed)

        requested = [request(index) for index in indexes]
        specs = [Shot.model_validate(scenes[index]["shot"]) if scenes[index].get("shot") else None
                 for index in indexes]
        with self._lock:
            if path in self._active or len(self._active) >= 8:
                raise RuntimeError("Storyboard generation is already queued or its queue is full.")
            previous = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}  # keep its sets
            record = {"id": uuid4().hex, "status": "queued", "sets": (previous or {}).get("sets", {}), "scenes": [
                {"index": index, "line": scenes[index]["line"], "prompt": scenes[index]["prompt"], "status": "queued"}
                for index in indexes
            ]}
            self._write(path, record)
            self._active.add(path)
            self._queue.submit(self._process, path, record, requested, run, specs, kind="storyboard",
                               ident=draft_id, label=f"{draft.get('title') or 'Draft'}: {len(indexes)} image(s)")
            return json.loads(json.dumps(record))

    def _process(self, path, record, requested, run, specs=None):
        def progress(index, result):
            # Best-of-N already mirrored a still that turned the wrong way (shots.judge).
            mirrored = bool(result and (result.get("checks") or {}).get("mirrored"))
            with self._lock:
                scene = record["scenes"][index]
                if result is None:
                    scene["status"] = "running"
                elif result.get("id"):
                    extra = {"mirrored": True} if mirrored else {}
                    if "passed" in result:
                        extra.update(checks_passed=result["passed"], attempts=len(result.get("attempts", [])))
                    scene.update(status="ready", image_id=result["id"], **extra)
                else:
                    scene.update(status="failed", error=result["error"])
                self._write(path, record)

        def generate():
            from . import composite

            with self._lock:
                record["status"] = "running"
                self._write(path, record)
            specs_ = specs or [None] * len(requested)
            # design characters: composed from their own sheet on one shared set per location — the same pipeline as
            # Stories, so a character is identical in every scene (text-to-image redrew them per scene)
            designed = [k for k, spec in enumerate(specs_) if spec is not None and composite.is_design_shot(spec)]
            rest = [k for k in range(len(requested)) if k not in designed]
            results: list = [None] * len(requested)
            if designed:
                for k in designed:
                    progress(k, None)
                sets = record.setdefault("sets", {})
                made = composite.shot_images([specs_[k] for k in designed], [requested[k].prompt for k in designed],
                                             aspect=requested[designed[0]].aspect,
                                             seed=requested[designed[0]].seed or 0, sets=sets)
                for k, item in zip(designed, made, strict=True):
                    results[k] = item
                    progress(k, item)
            if rest:
                sub, sub_specs = [requested[k] for k in rest], [specs_[k] for k in rest]

                def forward(j, result):
                    progress(rest[j], result)

                if any(spec is not None for spec in sub_specs):  # cast shots: best-of-N on face + eyeline
                    made = shots.best_of(sub, sub_specs, progress=forward)
                else:
                    made = visuals.generate(sub, progress=forward)
                for k, item in zip(rest, made or [], strict=False):
                    results[k] = item
            return results

        message = "An earlier scene failed. Retry these scenes when ready."
        try:
            run(generate)
        except Exception as error:
            log.exception("Storyboard background generation failed")
            message = getattr(error, "detail", None) or str(error) or "Image generation failed."
        finally:
            with self._lock:
                try:
                    for scene in record["scenes"]:
                        if scene["status"] in _PENDING:
                            scene.update(status="failed", error=message)
                    complete = all(scene["status"] == "ready" for scene in record["scenes"])
                    record["status"] = "ready" if complete else "failed"
                    self._write(path, record)
                finally:
                    self._active.discard(path)
