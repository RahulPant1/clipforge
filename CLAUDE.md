# CLAUDE.md — ClipForge

Context for Claude Code. Read this first, then the notes of the part you are working on.

For Teen Taal episode extraction and bilingual editing, follow the [shared workflow](docs/teen-taal.md).
It uses the same saved episode files in Claude Code and Codex. The extractor reads the full transcript once.
Later stages use item slices, uncovered ranges, or editorial packets.

## What this is
A local AI content studio on one laptop (HP Omen, RTX 4060 Laptop 8 GB VRAM, 16 GB RAM, WSL2 Ubuntu). No cloud APIs
in the app. Started as "long video → YouTube Shorts" (yt-dlp → faster-whisper → Gemma via Ollama → FFmpeg) and grew
into four parts that share one core, one install and ONE GPU queue.

## The parts (read the notes before changing a module)
Module notes, measurements and part-specific rules live in each part's notes file. **Before changing a module, read
its part's notes**; keep them current when you change behaviour (one entry per module, same style). Each part has
its own folder, backend/app/<part>/, with its notes as the CLAUDE.md there; backend/app/pipeline/ keeps only the
shared core helpers (llm, comfy, fonts, brand, timing). tests/test_boundaries.py checks that a part imports only the
core and the modules it lists, and that other code imports only its "public" modules (the rest is reached through
its API areas). A new module goes in its part's folder.

| Part | Notes | Modules |
|---|---|---|
| Core | docs/claude/core.md | app/config, models, jobs (JobStore, Worker, GPU_LOCK), main (create_app, AREAS), parts (on/off + UI parts), api/*, ui, activity (the one background Queue), cancel, readiness, events (SSE), files, diagnostics, cli, studio_mcp, model_registry; app/pipeline/: llm, comfy, fonts, brand, timing |
| Clips | backend/app/clips/CLAUDE.md | app/clips/: job lifecycle; discover, batch, download, transcribe, ingest_cache, transcript_edit, hinglish, vocabulary, highlights, nospeech, scenes, judge, learn, jumpcut, captions, presets, reframe, render, levels, autopilot, orchestrator, content, fit, audience, post_language, content_plan, voice (brand voice), history, carousel, hooks, cover, cutout, quote, emoji, numbers, inserts, insert_render, sfx, waveform, export, source_archive, capture (browser recordings), downloader_runtime (yt-dlp updates); library, watch, eval, judge_eval, evidence_eval |
| Create | backend/app/create/CLAUDE.md | app/create/: idea (Make a video from an idea), story, story_job, story_fix, coverage, shots, cast, composite, looks, characters, character_studio, expressions, lips, mouth, talking, animate, parallax, identity, face_id, textcheck, series, foley, ambient_bed, shot_qa, caption_layout, explainer, explainer_jobs, whiteboard, diagrams; script_short, studio, studio_jobs, storyboard, storyboard_jobs, visuals, broll, broll_plan, themes, music, script_graphics, narration_review |
| Voice | backend/app/voice/CLAUDE.md | app/voice/: tts (Voice Library, own env), kokoro, chatterbox, dub, revoice, convert, speakers, ambience (Demucs stem) |
| Social | backend/app/social/CLAUDE.md | app/social/: showcase (Daily tool post), release_watch, daily_dose (India news carousel), medium_article, drawn_faces (screen/sticker host faces), medium_drafts (your Medium stories/poems, docs/medium), teen_taal + teen_taal_audio (Teen Taal episodes → stories, letters, anecdotes; docs/teen-taal.md), podcast_feed (other shows from their RSS feeds), podcast_run (unattended stage runner via the claude CLI) |

History of what was built (with the measurements behind each choice) and every open roadmap item:
docs/claude/roadmap.md. Open items there are `[ ]` lines; the most important open one: the S2V memory / talking-shot
speed work in "Animated story quality roadmap".

Other layout: frontend/ (React 18 + Vite, JSX; App.jsx + parts.js = Home tiles and a rail per part, components/ per
screen, api.js, util.js), backend/tests/
(pytest, FakeLLM in conftest), backend/workers/ + backend/tts/ (model workers run in their OWN envs: ComfyUI venv,
Chatterbox, clipforge-tts), scripts/ (setup_*.sh per optional part, dev.sh, start.sh, env.sh, install_desktop.sh),
backend/benchmarks/ (story_e2e, regression, briefs.json), docs/ (guide.md = user guide: new user-facing features go
there; setup, configuration, troubleshooting, development).

## Commands
- Run both: `bash scripts/dev.sh` → UI http://localhost:5173, API docs http://localhost:8000/docs
- Run as an app: `bash scripts/start.sh` → http://localhost:8000 (or the desktop shortcut: `bash scripts/install_desktop.sh`)
- Tests: `cd backend && python -m pytest -q`
- Tests never touch backend/data: conftest points data_dir/library_dir/broll_dir/watch_dir at a throwaway folder
  AT IMPORT (app/main.py used to run `app = create_app()` when imported — during collection, before any fixture —
  and that app loaded real jobs and let startup recovery write real story records; `app` is now built lazily, the
  redirect stays as a second guard); the session fixture then uses its own
  folder (background threads that outlive a test write there), Library fixes its folder at construction. A leak since 2026-11-23 had
  replaced library/history.json with test jobs; `python -m app.clips.library --recover` rebuilds missing videos from
  each folder's info.md (hooks/keywords/YouTube titles are not in info.md)
- Tests as CI sees them (no local models): `E=$(mktemp -d); COMFYUI_DIR=$E KOKORO_DIR=$E CHATTERBOX_DIR=$E
  LIVEPORTRAIT_DIR=$E python -m pytest -q`. A test whose result depends on what is installed
  (Kokoro voices, the face adapter → two-shots, FLUX) must pin it with monkeypatch
- Lint: `cd backend && ruff check app tests tts` (`--fix` to autofix)
- After updating ComfyUI or its custom nodes: `cd backend && python -m app.pipeline.comfy --snapshot` then pytest
  (test_comfy names any graph that no longer fits)
- CLI: `cd backend && python -m app.cli "<url>" --clips 3`
- Frontend build check: `cd frontend && npm run build`
- CI: `.github/workflows/ci.yml` runs ruff + pytest (with ffmpeg/fontconfig, no GPU/Ollama) and the frontend build and browser smoke tests on push/PR

## Rules / conventions
- **One GPU job at a time.** Worker is single-threaded on purpose; don't add parallel workers.
  Whisper is deleted after transcription and Gemma is unloaded (`keep_alive: 0`) after selection.
- Heavy imports (`faster_whisper`, `yt_dlp`) stay lazy inside functions so tests/API start without GPU.
- Every pipeline step takes an `on_progress(p: float 0..1, msg: str)` callback.
- LLM calls go through the `LLM` protocol so tests use `FakeLLM` — never call Ollama in tests.
- One bad Gemma window must not fail the job (log + skip). Validate every model field.
- File serving only allows names matching `^[\w.\-]+$` (path traversal guard) — keep it.
- Add/adjust tests with every pipeline change; keep `pytest` and `ruff` green.
- Anything burned in (hook card, captions, carousel PNGs) goes through `fonts.strip_emoji()`: libass/Pillow draw
  colour emoji as empty boxes. Titles and post copy keep emoji.
- Indic scripts (Hindi etc.): caption fonts have no Devanagari → boxes. Every burned-in text picks its font through
  `fonts.font_for(text, family)` (Nirmala UI from Windows, else Noto Sans <Script>, Mangal…); Pillow loads it with
  `fonts.pil_font()` (right face inside .ttc). Fixed Latin UI text ("swipe →") keeps the default font.
- New model or tool → an entry in app/model_registry.json (licence + source). Check what is already on the machine
  (Ollama, ComfyUI models, HF cache, conda envs, Windows) before downloading anything.
- A new API area = a new module in app/api/ + main.AREAS (test_api_layout). A helper used by one area stays there.
- Saved records outlive code: when an option or field is removed, loaders must ignore it (e.g.
  story_job.saved_options()), never crash on older files.

## Environment notes
- Ollama may run in WSL or on Windows. If on Windows, WSL reaches it at `localhost` only with
  mirrored networking (`.wslconfig: networkingMode=mirrored`); otherwise set `OLLAMA_URL=http://<windows-ip>:11434`
  and start Ollama with `OLLAMA_HOST=0.0.0.0`.
- faster-whisper GPU needs cuBLAS (+ cuDNN 9, currently unused by ctranslate2 4.9) — pip wheels. `dev.sh` sets
  LD_LIBRARY_PATH; `transcribe.preload_cuda_wheels()` loads cuBLAS by path so VS Code / CLI work without it.
- Caption fonts: WSL's fontconfig doesn't see Windows fonts. Scanning /mnt/c/Windows/Fonts per render costs
  ~10 s, so fonts.py indexes it once (cache: data/fonts/windows_fonts.tsv) and copies just the needed family.
- NVENC: `ENCODER=h264_nvenc` only if `ffmpeg -encoders | grep nvenc` shows it.
- Thinking models (gemma4): `think` is per phase — `CONTENT_THINK=false` (~2.5x faster posts, no quality loss
  measured), `SELECT_THINK` unset (gemma4 without reasoning ignores the 20-59 s rule). Only sent when set;
  Ollama returns 400 "does not support thinking" if `true` is sent to e.g. gemma3.
