#!/usr/bin/env bash
# Optional one-shot LTX trial. Preflight is the default and opens no GPU context.
set -euo pipefail

mode=${1:-}
if [[ $# -ne 8 || ( "$mode" != "--check" && "$mode" != "--run" ) ]]; then
  echo "Usage: $0 --check|--run LTX_REPO LTX_PYTHON WEIGHTS_DIR TEXT_ENCODER_DIR IMAGE OUTPUT_DIR PROMPT" >&2
  exit 2
fi
repo="$(realpath -m "$2")"
python="$(realpath -ms "$3")"
weights="$(realpath -m "$4")"
encoder="$(realpath -m "$5")"
image="$(realpath -m "$6")"
output="$(realpath -m "$7")"
prompt="$8"
config="$repo/configs/ltxv-2b-0.9.8-distilled-fp8.yaml"
for file in "$python" "$repo/inference.py" "$config" "$image" "$encoder/text_encoder/config.json" "$encoder/tokenizer/spiece.model" \
  "$weights/ltxv-2b-0.9.8-distilled-fp8.safetensors" "$weights/ltxv-spatial-upscaler-0.9.8.safetensors"; do
  if [[ ! -s "$file" ]]; then
    echo "Missing local trial input: $file" >&2
    exit 1
  fi
done
if ! compgen -G "$encoder/text_encoder/*.safetensors" >/dev/null &&
   ! compgen -G "$encoder/text_encoder/*.bin" >/dev/null; then
  echo "Missing text encoder weights in $encoder/text_encoder" >&2
  exit 1
fi
echo "LTX-Video 2B distilled FP8 · 384×640 · 57 frames at 24 fps"
if [[ "$mode" == "--check" ]]; then
  echo "Input files are present. GPU compatibility requires a later trial."
  exit 0
fi
[[ -n "$prompt" ]] || { echo "Enter a motion prompt." >&2; exit 2; }
mkdir -p "$output"
trial="$(mktemp -d "$output/ltx-XXXXXX")"
"$python" - "$config" "$trial/config.yaml" "$weights" "$encoder" <<'PY'
import sys
from pathlib import Path
import yaml

source, destination, weights, encoder = map(Path, sys.argv[1:])
config = yaml.safe_load(source.read_text())
for key in ("checkpoint_path", "spatial_upscaler_model_path"):
    config[key] = str(weights / config[key])
config.update(text_encoder_model_name_or_path=str(encoder), prompt_enhancement_words_threshold=0)
destination.write_text(yaml.safe_dump(config))
PY
if command -v nvidia-smi >/dev/null; then
  nvidia-smi --query-gpu=timestamp,memory.used,memory.total --format=csv -l 1 > "$trial/gpu.csv" &
  sampler=$!
  trap 'kill "$sampler" 2>/dev/null || true' EXIT
fi
cd "$repo"
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 /usr/bin/time -v -o "$trial/time.txt" \
  "$python" inference.py --pipeline_config "$trial/config.yaml" --conditioning_media_paths "$image" \
  --conditioning_start_frames 0 --height 640 --width 384 --num_frames 57 --frame_rate 24 \
  --offload_to_cpu True --seed 171198 --output_path "$trial" --prompt "$prompt" 2>&1 | tee "$trial/inference.log"
echo "Trial outputs: $trial"
