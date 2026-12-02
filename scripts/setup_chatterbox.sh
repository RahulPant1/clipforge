#!/usr/bin/env bash
# Chatterbox narration presets (Resemble AI, MIT; retired research since Aug 2026; PerTh watermark in its audio).
# Own env: chatterbox-tts 0.1.7 pins torch 2.6 (cu124) and transformers 5.2, which clash with clipforge-tts.
# ~6 GB env + ~3.3 GB weights (ResembleAI/chatterbox, downloaded on first use into the Hugging Face cache).
set -euo pipefail
DIR="${CHATTERBOX_DIR:-$HOME/.local/share/clipforge-chatterbox}"
command -v uv >/dev/null || { echo "Install uv first: https://docs.astral.sh/uv/"; exit 1; }
mkdir -p "$DIR"
[ -x "$DIR/venv/bin/python" ] || uv venv -q --python 3.11 "$DIR/venv"
uv pip install --python "$DIR/venv/bin/python" "chatterbox-tts==0.1.7" "setuptools<81"  # perth needs pkg_resources
"$DIR/venv/bin/python" -c "import torch, perth; assert torch.cuda.is_available(); print('Chatterbox env ready', torch.__version__)"
