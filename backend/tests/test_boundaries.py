"""Part boundaries (CLAUDE.md "The parts"): each part lives in its own folder under app/ and may use the core and the
modules it lists here ("uses"). Outside the part, its own API areas ("api") and the core's wiring (WIRING: main
starts the job runners, jobs' Worker runs Clips' tasks, cli runs the Clips pipeline, readiness / diagnostics probe
what is installed) may import any of its modules; any other code only the ones it lists as "public" (what other
parts build on: Clips' transcript / caption / post helpers, Create's cast and checks, Voice's speech engines). A new
dependency fails this test on purpose: add it below only when the part really needs it (or move the shared code to
the core)."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

# part folder → what it may import besides itself and CORE; its API areas; the modules any other code may import
PARTS = {
    "clips": {
        # render lays in B-roll and the Replace-voice track (+ ambience); Autopilot and levels check shots
        "uses": {"app.create.broll", "app.create.caption_layout", "app.create.shot_qa", "app.voice.ambience",
                 "app.voice.dub"},
        # deps: the areas' shared loaders (job, clip, library); system: Free space, presets, fonts, ingest cache
        "api": {"app.api.jobs", "app.api.clips", "app.api.content", "app.api.transcript", "app.api.discover",
                "app.api.brand", "app.api.dub", "app.api.deps", "app.api.system"},
        # Clips came first: its transcript, caption, picture and post helpers are what the other parts build on
        "public": {f"app.clips.{m}" for m in (
            "audience", "captions", "capture", "carousel", "content", "cover", "cutout", "emoji", "hinglish",
            "history", "judge", "jumpcut", "presets", "reframe", "scenes", "sfx", "transcribe", "transcript_edit",
            "voice")},
    },
    "create": {
        # Script → Short and the explainers draw captions, brand and B-roll like clips do; broll_plan cuts on scenes
        "uses": {"app.clips.captions", "app.clips.cover", "app.clips.cutout", "app.clips.emoji",
                 "app.clips.hinglish", "app.clips.presets", "app.clips.reframe", "app.clips.scenes",
                 "app.clips.sfx", "app.voice.chatterbox", "app.voice.dub", "app.voice.kokoro", "app.voice.tts"},
        "api": {"app.api.stories", "app.api.studio", "app.api.explainers", "app.api.characters",
                "app.api.activity"},  # activity: GET /api/create/recommend (idea.py)
        # cast..face_id: Social's hosts; broll, caption_layout, shot_qa: Clips (B-roll, Autopilot, levels) and
        # Voice's convert; narration_review: Voice's dub
        "public": {"app.create.cast", "app.create.composite", "app.create.expressions", "app.create.face_id",
                   "app.create.poses",
                   "app.create.broll", "app.create.caption_layout", "app.create.shot_qa",
                   "app.create.narration_review"},
    },
    "voice": {
        # dub lays the new speech over a clip's words and scenes; revoice reads browser recordings; convert checks
        # takes with shot_qa; tts preloads transcribe's CUDA wheels
        "uses": {"app.clips.capture", "app.clips.judge", "app.clips.jumpcut", "app.clips.scenes",
                 "app.clips.transcribe", "app.create.narration_review", "app.create.shot_qa"},
        "api": {"app.api.voices", "app.api.dub", "app.api.revoice"},
        # speakers: Social's Teen Taal labels each line with the nearest host voice
        "public": {"app.voice.tts", "app.voice.kokoro", "app.voice.chatterbox", "app.voice.dub", "app.voice.ambience",
                   "app.voice.speakers"},
    },
    "social": {
        "uses": {"app.clips.audience", "app.clips.carousel", "app.clips.content", "app.clips.emoji",
                 "app.clips.history", "app.clips.voice", "app.create.cast", "app.create.composite",
                 "app.create.expressions", "app.create.face_id", "app.create.poses",
                 "app.clips.transcribe", "app.voice.speakers"},  # Teen Taal: Whisper passes, voice hints
        "api": {"app.api.showcase", "app.api.release_watch", "app.api.teen_taal", "app.api.daily_dose",
                "app.api.medium_drafts"},
    },
}
# the core (CLAUDE.md table): app-level modules + the shared model/ComfyUI/font/brand/timing helpers in app/pipeline
CORE = {"app", "app.config", "app.files", "app.models", "app.jobs", "app.activity", "app.cancel", "app.pipeline.timing",
        "app.diagnostics", "app.parts", "app.model_registry", "app.pipeline.llm", "app.pipeline.comfy",
        "app.pipeline.fonts", "app.pipeline.brand"}
WIRING = {"app.main", "app.jobs", "app.cli", "app.readiness", "app.diagnostics"}

def module_name(path: Path) -> str:
    rel = path.relative_to(APP.parent).with_suffix("")
    parts = rel.parts[:-1] if rel.name == "__init__" else rel.parts
    return ".".join(parts)


def imports(path: Path) -> set[str]:
    """Every app.* module a file imports (top level and inside functions), relative imports resolved."""
    name = module_name(path)
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names if alias.name.startswith("app")}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[:len(base) - node.level + 1]
                target = ".".join(base + ([node.module] if node.module else []))
            else:
                target = node.module or ""
            if not target.startswith("app"):
                continue
            for alias in node.names:  # "from ..pipeline import carousel" imports the module app.pipeline.carousel
                candidate = f"{target}.{alias.name}"
                is_module = (APP.parent / Path(*candidate.split("."))).with_suffix(".py").is_file() or \
                    (APP.parent / Path(*candidate.split("."))).is_dir()
                found.add(candidate if is_module else target)
    return found


def all_modules() -> dict[str, set[str]]:
    return {module_name(path): imports(path) for path in APP.rglob("*.py")}


def test_the_import_resolver_sees_relative_and_lazy_imports():
    social = all_modules()
    assert "app.clips.carousel" in social["app.social.release_watch"]
    assert "app.social.showcase" in social["app.social.drawn_faces"]  # a lazy import inside a function
    assert "app.social.showcase" in social["app.api.showcase"]
    assert "app.voice.kokoro" in social["app.create.story_job"]  # lazy, inside a function
    assert "app.voice.dub" in social["app.create.script_short"]  # a parenthesised multi-line import
    assert "app.create.story_job" in social["app.main"]


def test_each_part_imports_only_itself_the_core_and_what_it_lists():
    modules = all_modules()
    for part, rule in PARTS.items():
        prefix = f"app.{part}"
        for name, used in modules.items():
            if not name.startswith(prefix):
                continue
            extra = {m for m in used if not m.startswith(prefix) and m not in CORE and m not in rule["uses"]}
            assert not extra, f"{name} imports {sorted(extra)}: not in PARTS[{part!r}]['uses']"


def test_nothing_outside_a_part_imports_it_except_its_api_areas_and_public_modules():
    modules = all_modules()
    for part, rule in PARTS.items():
        prefix = f"app.{part}"
        public = rule.get("public", set())
        for name, used in modules.items():
            if name.startswith(prefix) or name in rule["api"] or name in WIRING:
                continue
            leaked = sorted(m for m in used if (m == prefix or m.startswith(prefix + ".")) and m not in public)
            assert not leaked, f"{name} imports {leaked}: only {sorted(rule['api'])} may use the {part} part " \
                               f"beyond {sorted(public) or 'nothing'}"
