#!/usr/bin/env bash
# Character expressions (Character Studio → Expressions): LivePortrait, MIT code + MIT weights, ~0.5 GB.
#   Code: github.com/KwaiVGI/LivePortrait (pinned commit). Weights: only the 5 human-model files from
#   huggingface.co/KwaiVGI/LivePortrait — NOT the bundled InsightFace models (non-commercial); ClipForge crops with YuNet.
# Runs in ComfyUI's venv (torch); nothing is installed into it. Every step skips what is already there.
set -euo pipefail
ROOT="${LIVEPORTRAIT_DIR:-$HOME/.local/share/liveportrait}"
COMMIT=9b294b3d0536135442ea73cb01e6cb3ca7029dd3
PY="${COMFYUI_DIR:-$HOME/.local/share/clipforge-comfy-benchmark}/venv/bin/python"
[ -x "$PY" ] || { echo "ComfyUI venv not found at $PY (set COMFYUI_DIR)"; exit 1; }
mkdir -p "$ROOT"
if [ ! -f "$ROOT/lp/src/live_portrait_wrapper.py" ]; then
  git clone https://github.com/KwaiVGI/LivePortrait "$ROOT/lp"
  git -C "$ROOT/lp" checkout -q "$COMMIT"
else
  echo "have LivePortrait code"
fi
HF=https://huggingface.co/KwaiVGI/LivePortrait/resolve/main/liveportrait
for file in base_models/appearance_feature_extractor.pth base_models/motion_extractor.pth \
            base_models/warping_module.pth base_models/spade_generator.pth \
            retargeting_models/stitching_retargeting_module.pth; do
  dest="$ROOT/weights/liveportrait/$file"
  if [ -s "$dest" ]; then echo "have $(basename "$dest")"; continue; fi
  mkdir -p "$(dirname "$dest")"
  curl -fL --retry 3 -o "$dest.part" "$HF/$file" && mv "$dest.part" "$dest"
done
echo "LivePortrait ready in $ROOT"
