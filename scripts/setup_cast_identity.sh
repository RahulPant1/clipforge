#!/usr/bin/env bash
# Cast identity for Script → Short (face adapter on human cast portraits). About 3.7 GB of downloads.
#   ComfyUI_IPAdapter_plus nodes (GPL-3.0), IP-Adapter plus-face SDXL (Apache-2.0 Hugging Face tag),
#   OpenCLIP ViT-H-14 image encoder (licence not yet checked: see backend/app/model_registry.json).
# Without these files ClipForge generates cast shots from the prompt only.
set -euo pipefail
COMFY="${COMFYUI_DIR:-$HOME/.local/share/clipforge-comfy-benchmark}/ComfyUI"
[ -f "$COMFY/main.py" ] || { echo "ComfyUI not found at $COMFY (set COMFYUI_DIR)"; exit 1; }
NODES="$COMFY/custom_nodes/ComfyUI_IPAdapter_plus"
if [ ! -d "$NODES" ]; then
  git clone --depth 1 https://github.com/cubiq/ComfyUI_IPAdapter_plus "$NODES"
fi
HF=https://huggingface.co/h94/IP-Adapter/resolve/main
fetch() {  # url destination
  [ -s "$2" ] && { echo "have $(basename "$2")"; return; }
  mkdir -p "$(dirname "$2")"
  curl -fL --retry 3 -o "$2.part" "$1" && mv "$2.part" "$2"
}
fetch "$HF/sdxl_models/ip-adapter-plus-face_sdxl_vit-h.safetensors" \
      "$COMFY/models/ipadapter/ip-adapter-plus-face_sdxl_vit-h.safetensors"
fetch "$HF/models/image_encoder/model.safetensors" \
      "$COMFY/models/clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
echo "Cast identity ready. Turn it off with CAST_IDENTITY=false in backend/.env"
