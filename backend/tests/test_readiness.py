"""Ready to run?: each machine fact turns into ok / warn / fail with what to do; a broken check never hides the rest."""
from fastapi.testclient import TestClient

from app import readiness
from app.config import settings
from app.create import talking
from app.pipeline import comfy
from app.voice import kokoro


def by_id(items):
    return {item["id"]: item for item in items}


def test_a_busy_gpu_low_disk_and_missing_models(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(readiness, "gpu", lambda: {"name": "RTX", "total_gb": 8.0, "used_gb": 4.0})
    monkeypatch.setattr(readiness, "meminfo", lambda: {"MemTotal": 14, "MemAvailable": 2, "SwapTotal": 4,
                                                       "SwapFree": 1})
    monkeypatch.setattr(readiness, "ollama_models", lambda: ["llama3:latest"])
    monkeypatch.setattr(settings, "gemma_model", "gemma4:e4b")
    monkeypatch.setattr(settings, "story_model", "qwen3:8b")
    monkeypatch.setattr(readiness.shutil, "disk_usage", lambda path: type("U", (), {"free": 3 * 2**30})())
    items = by_id(readiness.checks())
    assert items["gpu"]["state"] == "warn" and "4.0 of 8.0 GB free" in items["gpu"]["detail"]
    assert items["ram"]["state"] == "warn" and "3.0 GB in swap" in items["ram"]["detail"]
    assert items["disk"]["state"] == "fail" and items["disk"]["fix"]
    assert items["gemma"]["state"] == "fail" and items["gemma"]["fix"] == "ollama pull gemma4:e4b"
    assert items["story_model"]["state"] == "warn" and "gemma4:e4b" in items["story_model"]["detail"]
    assert readiness.summary(list(items.values()))["ready"] is False
    busy = by_id(readiness.checks(busy=True))  # ClipForge itself holds the GPU: expected, not a warning
    assert busy["gpu"]["state"] == "ok" and busy["ram"]["state"] == "ok"


def test_no_ollama_no_gpu_and_a_story_setup_that_falls_back(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(readiness, "gpu", lambda: None)
    monkeypatch.setattr(readiness, "ollama_models", lambda: None)
    monkeypatch.setattr(comfy, "status", lambda: {"available": True, "setup": None})
    monkeypatch.setattr(talking, "setup", lambda: "S2V needs about 11 GB of WSL memory (this machine has 8.0 GB): "
                                                  "raise memory= in .wslconfig")
    monkeypatch.setattr(kokoro, "available", lambda: False)
    items = by_id(readiness.checks())
    assert items["gpu"]["state"] == "fail" and items["ollama"]["state"] == "fail" and "gemma" not in items
    assert items["s2v"]["state"] == "warn" and "quick lips" in items["s2v"]["detail"]
    assert ".wslconfig" in items["s2v"]["fix"]
    assert items["kokoro"]["state"] == "fail"
    assert {item["area"] for item in items.values()} <= set(readiness.AREAS)


def test_without_comfyui_the_story_checks_stop_at_images(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(comfy, "status", lambda: {"available": False, "setup": "Local images need ComfyUI"})

    def broken():
        raise RuntimeError("nvidia-smi exploded")

    monkeypatch.setattr(readiness, "gpu", broken)
    items = readiness.checks()
    ids = [item["id"] for item in items]
    assert "comfyui" in ids and "s2v" not in ids and "ltx" not in ids
    assert any(item["id"] == "check" and "exploded" in item["detail"] for item in items)  # reported, not raised
    assert "kokoro" in ids


def test_check_api(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(readiness, "ollama_models", lambda: None)
    from app.main import create_app

    with TestClient(create_app(start_worker=False)) as c:
        body = c.get("/api/system/check").json()
    assert body["ready"] is False and body["fail"] >= 1 and body["checks"]
