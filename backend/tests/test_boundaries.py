"""Part boundaries (CLAUDE.md "The parts"): each part lives in its own folder under app/, may use the core and the
shared pipeline modules it lists here, and is imported by nothing outside it except its own API areas. A new
dependency fails this test on purpose: add it below only when the part really needs it (or move the shared code
to the core)."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

# part folder → what it may import besides itself and the core (app.config/files/models/...); + its API areas
PARTS = {
    "social": {
        "uses": {"app.pipeline.audience", "app.pipeline.brand", "app.pipeline.carousel", "app.pipeline.cast",
                 "app.pipeline.composite", "app.pipeline.content", "app.pipeline.emoji", "app.pipeline.expressions",
                 "app.pipeline.face_id", "app.pipeline.history", "app.pipeline.voice"},
        "api": {"app.api.showcase", "app.api.release_watch"},
    },
}
CORE = {"app", "app.config", "app.files", "app.models", "app.jobs", "app.activity", "app.cancel", "app.timing",
        "app.diagnostics", "app.parts"}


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
    assert "app.pipeline.carousel" in social["app.social.release_watch"]
    assert "app.social.showcase" in social["app.social.drawn_faces"]  # a lazy import inside a function
    assert "app.social.showcase" in social["app.api.showcase"]


def test_each_part_imports_only_itself_the_core_and_what_it_lists():
    modules = all_modules()
    for part, rule in PARTS.items():
        prefix = f"app.{part}"
        for name, used in modules.items():
            if not name.startswith(prefix):
                continue
            extra = {m for m in used if not m.startswith(prefix) and m not in CORE and m not in rule["uses"]}
            assert not extra, f"{name} imports {sorted(extra)}: not in PARTS[{part!r}]['uses']"


def test_nothing_outside_a_part_imports_it_except_its_api_areas():
    modules = all_modules()
    for part, rule in PARTS.items():
        prefix = f"app.{part}"
        for name, used in modules.items():
            if name.startswith(prefix) or name in rule["api"]:
                continue
            leaked = sorted(m for m in used if m == prefix or m.startswith(prefix + "."))
            assert not leaked, f"{name} imports {leaked}: only {sorted(rule['api'])} may use the {part} part"
