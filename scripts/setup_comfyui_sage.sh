#!/usr/bin/env bash
# SageAttention 1.0.6 (BSD-3, ~20 KB, pure Triton) into ComfyUI's venv. COMFYUI_SAGE=auto (or on) then starts
# ComfyUI with --use-sage-attention. Default off: LTX never uses it, Wan S2V does but is not measured yet.
set -euo pipefail
ROOT="${COMFYUI_DIR:-$HOME/.local/share/clipforge-comfy-benchmark}"
PY="$ROOT/venv/bin/python"
[ -x "$PY" ] || { echo "ComfyUI venv not found at $ROOT/venv (set COMFYUI_DIR)"; exit 1; }
if "$PY" -c "import sageattention" 2>/dev/null; then echo "sageattention already installed"; exit 0; fi
"$PY" -c "import triton" || { echo "triton missing in ComfyUI's venv"; exit 1; }
# --no-deps: torch and triton come from ComfyUI's own install and must not be replaced
uv pip install --python "$PY" --no-deps "sageattention==1.0.6"
"$PY" -c "import sageattention; print('sageattention', sageattention.__file__)"
