# Setup

ClipForge runs on one machine: WSL2 Ubuntu (or Linux) with an NVIDIA GPU. Install the basic tier first; add the
others only for the tools you want. Each optional install has its own environment, so a broken extra never breaks
the rest.

## Requirements
- WSL2 Ubuntu (or Linux) with an NVIDIA GPU (CPU works, slowly)
- Miniconda, Node 18+ (via NVM), FFmpeg with libass — the distro package is fine. Tested with FFmpeg 4.4
  (Ubuntu 22.04), 8.0/8.0.1 (Ubuntu 26.04), 8.1 and 9.0
- [Ollama](https://ollama.com) with a Gemma model (`gemma3:4b` default). Thinking models like `gemma4` work too —
  set `CONTENT_THINK=false` for ~2.5× faster post writing
- Downloaded once on first use (no account needed): the YuNet face model, the speaker cut-out model for covers
  (~170 MB, runs on the CPU) and, if you turn on emoji, the Noto Color Emoji font (~11 MB)
- For stories: the `qwen3:8b` writer model (`ollama pull qwen3:8b`). Without it, stories are written by Gemma.

## Tiers at a glance

| Tier | What it unlocks | How |
|---|---|---|
| **Basic** | Shorts from a video, posts, study notes, whiteboard explainers (with Kokoro voices) | `bash scripts/setup_wsl.sh`, plus Kokoro below |
| **Voice** | Your own cloned voices, replace or re-voice speech | `bash scripts/setup_tts.sh` |
| **Images and animation** | Narrated short images, animated stories, Character Studio | ComfyUI install below |
| **Extras** | Expressive narration, character expressions, human cast faces, generated music, source ambience | One script or install each, below |

## Basic

```bash
git clone https://github.com/RahulPant1/clipforge.git && cd clipforge
bash scripts/setup_wsl.sh      # ffmpeg, deno, conda env "clipforge", pip/npm deps, backend/.env, pulls Gemma
bash scripts/install_desktop.sh   # ClipForge + Stop ClipForge shortcuts in Windows
```
Settings live in `backend/.env`; see [configuration.md](configuration.md).

### Opening ClipForge

- **Desktop shortcut** (`scripts/install_desktop.sh`, run inside WSL): **ClipForge** on the desktop and in the Start
  menu starts the server in WSL, hidden, and opens ClipForge in its own Edge window (http://127.0.0.1:8000). It
  takes about 6 s, and about a minute after an update, when the screens are rebuilt. If it is already running, the
  shortcut only opens the window. Closing the window leaves the server running, so jobs and planned story renders
  carry on. **Stop ClipForge** (Start menu) stops it. If something is still running or a render is planned, it
  asks first. The launcher files are in `%LOCALAPPDATA%\ClipForge`. Run the script again after moving the repo
  (`--remove` takes everything away; `PORT=8001` uses another port).
- **Terminal:** `bash scripts/start.sh` (the same server: builds the screens when the sources changed, then serves
  them and the API on :8000). `--status` shows what is running, `--stop` stops it.
- **Development:** `bash scripts/dev.sh` runs the API and Vite on IPv4 loopback only. Open http://127.0.0.1:5173 for live reload.

The app window uses its own Edge profile (`%LOCALAPPDATA%\ClipForge\edge-profile`), separate from your browsing:
desktop notifications and other permissions are asked for again there, even if you allowed them on localhost:5173.

### Kokoro narration voices (CPU)
Kokoro gives five English narration presets that run on the CPU. Install `kokoro-onnx==0.6.1` in a `venv` under
`~/.local/share/clipforge-kokoro` and place the
[Kokoro v1.0 ONNX model and voice bank](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0)
(`kokoro-v1.0.onnx` and `voices-v1.0.bin`) next to that `venv`. Set `KOKORO_DIR` to use a different directory.

## Voice cloning (Voice Library)
One-time: `bash scripts/setup_tts.sh` (its own conda env, ~10 GB with PyTorch; the 1.7B model, ~4 GB, downloads on
the first build). Then **Voice Library** in the rail → **+ New voice** (name, description, consent):
1. **Record** 6–10 takes of 5–15 s in different moods (1–2 minutes in all): quiet room, mic 15–20 cm away, your
   normal voice. Read the suggested lines or upload audio; long takes are split at sentence ends.
2. **Check** each take: fix words Whisper misheard (the voice uses them), untick noisy ones. Quality is scored
   from clarity, Whisper's confidence and length.
3. **Build a version** (~30-50 s once the model is there): the voice averaged over every take; takes that don't
   sound like the rest are left out; the best take sets the pace and tone. Each build is kept (v1, v2, …) with a
   test sample.
4. **Try it / compare**: type anything and hear it in any version; **Compare** plays the same line in two versions.
   Sounds off → add or replace takes and build again.

**Cloning vs fine-tuning:** a build makes a *reference voice prompt* (an averaged speaker embedding plus one
reference take) that is cached and reused — the Qwen3-TTS model is not trained or modified. Real fine-tuning of the
1.7B model needs ~14 GB of GPU memory, which an 8 GB card doesn't have.

It runs only when you ask (one process per build or line, then the GPU is free again) and takes ~4.5 GB of GPU
memory. Measured on an RTX 4060 laptop: ~2 s to make 1 s of speech, plus ~20 s to load the model each time.
Clone only your own voice, and mark realistic AI voice-overs as altered/synthetic when you upload to YouTube.

## Images and animation (ComfyUI)

Storyboard images, stories, characters, motion and talking shots run in a separate local ComfyUI install.
ClipForge starts its own offline, loopback-only ComfyUI process and closes it before another GPU job.

- By default ClipForge looks in `~/.local/share/clipforge-comfy-benchmark` for `ComfyUI/main.py`, `venv/bin/python`
  with ComfyUI and CUDA PyTorch installed, and `ComfyUI/models/checkpoints/sdxl_lightning_4step.safetensors`.
  Set `COMFYUI_DIR` in `backend/.env` for a different install with the same layout.
- The other models (FLUX schnell, LTX 2B, Wan 2.2 S2V, Real-ESRGAN, Depth Anything and others) are listed with
  their versions, licences and the setting that points to each in
  [`backend/app/model_registry.json`](../backend/app/model_registry.json). Each feature reports what is missing
  instead of failing.
- Talking shots (Wan 2.2 S2V) need about 11 GB of WSL memory (`memory=` in `%UserProfile%\.wslconfig`); with less,
  stories use quick lips from the voice (LivePortrait) instead.

## Extras

| Extra | Install |
|---|---|
| Expressive narration (Chatterbox presets, cloned cast voices) | `bash scripts/setup_chatterbox.sh` |
| Character expressions and talking lips (LivePortrait) | `bash scripts/setup_liveportrait.sh` (~0.5 GB of weights) |
| Human cast keep their face and outfit in stories (IP-Adapter) | `bash scripts/setup_cast_identity.sh` |
| Generated background music (ACE-Step) | A compatible launcher at `~/.local/share/ace-step/ace-step`, or set `ACE_STEP_LAUNCHER` |
| Keep the original room sound under a new voice (Demucs) | See below |

### Optional source ambience

Install [Demucs](https://github.com/facebookresearch/demucs#installation) in a separate Python environment.
Set `DEMUCS_EXECUTABLE` in `backend/.env` to the full path to its `demucs` command if it is outside the backend's
`PATH`, then restart the backend. Enable **Keep source ambience** in the narration panel or the short's voice
settings. The first preview or export may download model weights. Separation runs locally on CPU and caches the
result for that clip range. Adjust **Ambience level** to control the mix and listen for residual dialogue.

## Ollama on Windows, app in WSL
Either enable mirrored networking (`%UserProfile%\.wslconfig` → `[wsl2]` `networkingMode=mirrored`, then `wsl --shutdown`),
or run Ollama with `OLLAMA_HOST=0.0.0.0` and set `OLLAMA_URL=http://<windows-ip>:11434`.

## Check licences

`cd backend && python -m app.model_registry --check` lists every model and tool and flags the ones whose licence has
not been checked for monetized use.
