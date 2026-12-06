# Sourced by dev.sh and start.sh: the conda env, Node (nvm), Deno and the CUDA libraries ClipForge needs.
# Works from a non-interactive shell too (wsl.exe -- bash start.sh skips ~/.bashrc, so conda may not be on PATH).

# conda's and nvm's scripts reference unset variables — relax `set -u` while loading them
set +u
if ! command -v conda >/dev/null 2>&1; then
  for base in "${CONDA_ROOT:-}" "$HOME/miniconda3" "$HOME/miniforge3" "$HOME/anaconda3"; do
    if [ -n "$base" ] && [ -f "$base/etc/profile.d/conda.sh" ]; then
      . "$base/etc/profile.d/conda.sh"
      break
    fi
  done
fi
eval "$(conda shell.bash hook)"
conda activate "${ENV_NAME:-clipforge}"
if [ -s "$HOME/.nvm/nvm.sh" ]; then
  . "$HOME/.nvm/nvm.sh"
  nvm use --lts >/dev/null 2>&1 || nvm use default >/dev/null 2>&1 || true  # any Node 18+ works
fi
set -u
export PATH="$HOME/.deno/bin:$PATH"

# cuBLAS/cuDNN from pip wheels for faster-whisper on GPU
# (namespace packages in newer wheels: __file__ is None, so use __path__)
LIBS=$(python -c 'import nvidia.cublas.lib as b, nvidia.cudnn.lib as d; print(list(b.__path__)[0] + ":" + list(d.__path__)[0])' 2>/dev/null || true)
if [ -n "$LIBS" ]; then  # (an if, not &&: a false last test would make `source env.sh` fail under set -e)
  export LD_LIBRARY_PATH="$LIBS:${LD_LIBRARY_PATH:-}"
fi
