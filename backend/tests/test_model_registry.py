import json

import pytest

from app import model_registry


def test_registry_is_valid_and_flags_what_blocks_monetized_use(capsys):
    models = model_registry.load()
    ids = {m["id"] for m in models}
    assert {"faster-whisper-small", "ltxv-2b-0.9.8-distilled-fp8", "wav2lip-gan", "kokoro-v1.0-onnx"} <= ids
    blocked = {m["id"] for m in model_registry.blocking(models)}
    assert "wav2lip-gan" in blocked  # known non-commercial
    assert all(m["licence_checked"] or m["id"] in blocked for m in models)
    assert model_registry.main(["--check"]) == 1 and "block monetized use" in capsys.readouterr().out


def test_registry_rejects_bad_entries(tmp_path):
    bad = tmp_path / "registry.json"
    bad.write_text(json.dumps({"models": [{"id": "x", "role": "", "where": "", "version": None, "licence": "MIT",
                                           "licence_checked": True, "commercial": "yes", "vram_peak_mib": 0,
                                           "in_app": True}]}))
    with pytest.raises(ValueError, match="licence_source"):
        model_registry.load(bad)


def test_conditional_licences_carry_their_conditions(tmp_path):
    models = model_registry.load()
    assert {m["id"] for m in model_registry.conditional(models)} >= {"ltxv-2b-0.9.8-distilled-fp8"}
    assert "rembg-u2net-human-seg" in {m["id"] for m in model_registry.blocking(models, in_app_only=True)}
    bad = tmp_path / "registry.json"
    bad.write_text(json.dumps({"models": [{"id": "x", "role": "", "where": "", "version": None, "licence": "custom",
                                           "licence_checked": True, "licence_source": "page",
                                           "commercial": "conditional", "vram_peak_mib": 0, "in_app": True}]}))
    with pytest.raises(ValueError, match="conditions"):
        model_registry.load(bad)
