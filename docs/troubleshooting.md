# Troubleshooting

- **The ClipForge shortcut says "did not start" or "taking too long"** → the log is
  `\\wsl.localhost\Ubuntu\home\<you>\clipforge\backend\data\logs\server.log` (the message shows the exact
  path). Common causes: another program on port 8000 (stop it, or reinstall with `PORT=8001 bash
  scripts/install_desktop.sh`), or the screens failed to build after an update (`bash scripts/start.sh --build`
  shows why). `bash scripts/start.sh` in a WSL terminal shows the same output live.
- **ClipForge window shows "screens are not built yet"** → `bash scripts/start.sh --build`, then reload.
- **YouTube download recovery** → open the failed job’s **Source** step. **Use a local file** resumes the same
  job with its settings. For downloader or format errors, **Update downloader & retry** stages an official
  yt-dlp release, tests it against the URL, and activates it after verification. Use **Restore previous downloader**
  from the recovery panel to roll back. A YouTube rate limit puts uncached remote downloads on a ten-minute cooldown.
- **"n challenge solving failed" / missing formats** → update the downloader in the ClipForge environment with
  `python -m pip install --upgrade "yt-dlp[default]>=2026.11.24.232653.dev0"` and check `deno --version`.
- **"Sign in to confirm you're not a bot"** → `pip install -U "yt-dlp[default]"`, then export browser cookies to `cookies.txt` and set `YTDLP_COOKIES`.
- **`libcudnn` / `libcublas` not found** → reinstall the wheels (`pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"`),
  start via `scripts/start.sh` / `scripts/dev.sh`, or use `WHISPER_DEVICE=cpu`.
- **Transcribing fails with `401 … Repository Not Found` for `Systran/faster-whisper-*`** → your saved Hugging Face
  token is expired: `hf auth logout` (or log in again). Only happens when a Whisper model is downloaded for the first time.
- **Gemma returns no clips** → try a bigger model (`gemma3:12b`), or tune the prompt in `backend/app/pipeline/highlights.py`.
  With a thinking model, keep `SELECT_THINK` unset — without reasoning it picks clips that are too short.
- **"Gemma ran out of context"** → raise `OLLAMA_NUM_CTX` (needs more VRAM) or lower `WINDOW_SECONDS`.
- **Log says "caption font … is not installed"** → install the font, drop its `.ttf` into `backend/data/fonts/`,
  or set `CAPTION_FONT` to one you have.
- **No-speech clips all get "Highlight at m:ss" titles** → the model can't see images: use a vision model
  (`gemma4`, `gemma3:4b` or bigger) — the clips themselves still come from the loudness/motion peaks.
- **Shorts show "✂ no pauses"** → the speaker never paused longer than `MAX_PAUSE` (0.4 s + padding). In a noisy
  room, lower `SILENCE_DROP_DB` (e.g. 18) so quieter gaps count as pauses.
- **CUDA out of memory** → `WHISPER_MODEL=small`, smaller Gemma, close other GPU apps.
- **🗣 Your voice says "Voice engine not ready" / the TTS worker exits with 139 (segfault)** → the TTS env got a
  PyTorch build for CUDA 13.x, which crashes on CUDA start with some WSL drivers. Run `bash scripts/setup_tts.sh`
  again: it pins PyTorch 2.9 for CUDA 12.8. "GPU is busy" means a job is running — try again when it's done.
- **Your voice sounds off in Hinglish** → Qwen3-TTS has no Hindi; its 10 languages are English, Chinese, Japanese,
  Korean, German, French, Russian, Portuguese, Spanish and Italian.
