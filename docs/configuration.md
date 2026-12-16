# Configuration

Copy `backend/.env.example` → `backend/.env`. Every setting has a measured default: most people only need the
first table. Per-short and per-story choices (captions, music, quality…) are made in the app, not here.

## Settings you may want to change

| Variable | Default | Notes |
|---|---|---|
| `OLLAMA_URL` | `http://localhost:11434` | See below if Ollama runs on Windows |
| `GEMMA_MODEL` | `gemma3:4b` | Any Gemma tag in `ollama list` |
| `STORY_MODEL` | `qwen3:8b` | Story and dialogue writer (falls back to Gemma when not installed) |
| `WHISPER_MODEL` | `small` | `medium` is better for Hindi/Hinglish |
| `ENCODER` | `auto` | `auto` = NVIDIA GPU encoding (`h264_nvenc`) when a test encode works, else `libx264`; set either one to force it |
| `CONTENT_LANGUAGE` | `English` | e.g. `Hinglish`, `Hindi` |
| `CONTENT_VOICE` | friendly creator | Describe your tone |
| `BRAND_HANDLE` | – | e.g. `@rahul.builds` (CTAs + carousel footer) |
| `HINGLISH_DEFAULT` | `true` | New jobs: Hindi speech written in Latin letters (Hinglish); per job on the New job form |
| `CAPTION_PRESET` | `classic` | Caption look: `classic` (uses the `CAPTION_*` colours/font), `punch`, `clean`, `boxed`, `neon` or one of yours |
| `CAPTION_FONT` | `Arial` | Any installed font, e.g. `Montserrat ExtraBold`. On WSL, Windows fonts are picked up automatically (copied once into `data/fonts`) |
| `EXTRA_ASPECTS` | – | Feed versions for new shorts, e.g. `4:5,1:1` (per-short in the UI) |
| `MUSIC_DEFAULT` | – | A file in `data/sounds/music` for new shorts; ducked under the voice |
| `WATCH_DIR` | – | Folder to watch for new videos (off when unset); `WATCH_CLIPS`, `WATCH_MODE`, `WATCH_TOPIC` set the job |
| `LIBRARY_DIR` | `data/library` | Where the history folders and spreadsheet go |
| `YTDLP_COOKIES` | – | cookies.txt path if YouTube asks for bot check |
| `COMFYUI_DIR` / `LIVEPORTRAIT_DIR` / `KOKORO_DIR` / `CHATTERBOX_DIR` | `~/.local/share/…` | Where the optional local installs live |

## Advanced

Tuning knobs. The defaults come from measurements on real footage; change one only to fix a specific problem.

<details><summary>Clip selection and posts</summary>

| Variable | Default | Notes |
|---|---|---|
| `CONTENT_THINK` | unset | `false` = posts skip reasoning on thinking models (gemma4, qwen3): ~2.5× faster. `true` fails on gemma3 |
| `SELECT_THINK` | unset | Same for clip picking — leave unset: without reasoning gemma4 picks clips that are too short |
| `NO_SPEECH_MODE` | `true` | Videos under 30 words/min get clips from sound + picture peaks instead of failing |
| `NO_SPEECH_CLIP_SECONDS` | `30` | Length of no-speech clips (edges snap to nearby scene cuts) |
| `NO_SPEECH_VISION` | `true` | Gemma scores/titles keyframes (needs a vision model: gemma3 4b+, gemma4); skipped automatically otherwise |
| `VISION_THINK` | `false` | Reasoning while scoring keyframes (off ≈ 5 s per candidate on gemma4) |
| `JUDGE_ENABLED` | `true` | Check every candidate clip for missing setup/payoff, meaning, hook (~12 s per clip) |
| `SCENE_INDEX` | `auto` | Describe what's on screen per scene for clip selection: `auto` (skip talking heads), `on`, `off` |
| `COMFYUI_SAGE` | `video` | SageAttention in ComfyUI (`scripts/setup_comfyui_sage.sh`): `video` = video sessions when installed (talking shots 26-35 % faster), `auto` = every session, `on` / `off`. LTX motion never uses it |
| `COMFYUI_EXTRA_FLAGS` | – | More ComfyUI command-line flags for trials, e.g. `--fast-disk` |
| `CONTENT_PLATFORMS` | all four | JSON list, e.g. `["x","linkedin"]` |
| `CREDIT_SOURCE` | `false` | Add "Clip from …" line (needed for CC-BY videos) |
| `INSERTS_SUGGEST` | `true` | Gemma suggests stat cards for spoken numbers while writing posts (not shown until you pick **Show**) |
| `INSERTS_AUTO` | `false` | Show suggested stat cards without asking |
| `INSERTS_MAX` | `2` | Stat cards per short (at least 3 s apart) |

</details>

<details><summary>Shorts: cuts, framing, captions</summary>

| Variable | Default | Notes |
|---|---|---|
| `WHISPER_DEVICE` | `cuda` | `cpu` + `WHISPER_COMPUTE_TYPE=int8` without GPU |
| `TRANSCRIBE_WHILE_DOWNLOADING` | `true` | Links: Whisper transcribes an audio-only download while the video downloads (about 60 s saved on a 44-min video) |
| `MAX_CLIP_SECONDS` | `59` | Keep < 60 to avoid Content ID blocking |
| `JUMPCUT_ENABLED` | `true` | Remove silences + filler words |
| `MAX_PAUSE` | `0.4` | Pauses longer than this (s) are cut |
| `JUMPCUT_AUDIO` | `true` | Also find pauses in the audio (Whisper's word timings often run over them) |
| `SILENCE_DROP_DB` | `25` | A pause is this many dB under the speech level; lower it for noisy rooms |
| `JUMPCUT_CROSSFADE_MS` | `10` | Audio crossfade at each cut (avoids clicks); `0` = hard cuts |
| `JUMPCUT_ZOOM` | `false` | Punch in on every other jump-cut segment (per-short toggle in the UI) |
| `JUMPCUT_ZOOM_SCALE` | `1.05` | How far to punch in (1.05 = 5%) |
| `HOOK_OVERLAY` | `true` | Show the clip's hook as a title card at the top (per-short toggle in the UI) |
| `HOOK_SECONDS` | `3` | How long the hook title card stays on screen |
| `REFRAME_MODE` | `auto` | `auto` (two speakers → `TWO_SPEAKER_LAYOUT`, else track the face), `face`, `split` (stack two people), `speaker` (cut to whoever is talking) or `center` |
| `TWO_SPEAKER_LAYOUT` | `stack` | What `auto` does with two speakers: `stack` both, or `speaker` = follow the talker |
| `FACE_SMOOTHING` | `0.35` | Higher = faster camera pans |
| `FACE_DEADZONE` | `0.05` | Ignore small head moves (fraction of width) |
| `REFRAME_LEAD` | `0.15` | Lead room: shift the crop this share of its width toward where the speaker looks or moves (`0` = off) |
| `LEAD_HOLD` | `2.0` | Seconds a new look direction must last before the crop shifts (glances don't pan) |
| `REFRAME_NO_FACE` | `fit` | Shots without a face: `fit` (whole frame over a blurred copy) or `crop` (centre crop) |
| `CAPTION_STYLE` | `karaoke` | `karaoke` (word-by-word highlight), `simple` (whole line) or `none` |
| `CAPTION_POSITION` | `bottom` | `bottom` or `middle` (two-speaker stacks always use the seam) |
| `SHORTS_LOUDNESS_LUFS` | `-14` | Every short levelled to this loudness (peaks kept under about −1.5 dBTP); empty = keep the source's level |
| `CAPTION_EMOJI` | `false` | Colour emoji above caption lines (per-short toggle in the UI) |
| `SFX_DEFAULT` | `false` | Whoosh on cuts + pop on keywords for new shorts |
| `COVER_STYLE` | `cutout` | Reel cover: `cutout` (speaker cut out) or `frame` |
| `QUOTE_CARDS` | `true` | Make 1:1 and 4:5 quote card images next to each short |

</details>

<details><summary>Voices</summary>

| Variable | Default | Notes |
|---|---|---|
| `TTS_MODEL` | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | Voice cloning model (`…0.6B-Base` for less GPU memory) |
| `TTS_PYTHON` | – | Python of the TTS env (default `~/miniconda3/envs/clipforge-tts/bin/python`) |

</details>

<details><summary>Stories and explainers (the story form's Quality choice sets motion and talking per story)</summary>

| Variable | Default | Notes |
|---|---|---|
| `STORY_SECONDS` | `20` | Story length when neither the form nor the brief gives one |
| `IMAGE_MODEL` | `sdxl` | Stills: `sdxl` (Lightning, ~2 s) or `flux` (schnell, ~30 s, follows prompts better) |
| `IMAGE_UPSCALE` | `false` | Real-ESRGAN 2× stills (+8 s each) |
| `MOTION_ENGINE` | `ltx` | AI motion: `ltx` (LTX 2B, ~20 s per shot) or `wan` (Wan 2.2 5B, ~4 min, needs more RAM) |
| `TALK_ENGINE` | `s2v` | Speaking shots: `s2v` (Wan 2.2 S2V from the voice) or `mouth` (quick lips from the voice: LivePortrait, painted mouth without it) |
| `S2V_STEPS` | `6` | S2V quality vs time (20 = best, ~10 min per second of video; 8 is a little more detailed, 31 % slower) |
| `S2V_RESERVE_VRAM` | `0.5` | GB of video memory ComfyUI leaves free during talking shots. 0.5 makes them about twice as fast as 1.5 with identical frames; raise it only if a talking shot runs out of video memory (other GPU apps open) |
| `S2V_MIN_RAM_GB` | `11` | S2V needs at least this much WSL memory (`.wslconfig`); below it stories use quick lips |
| `CAST_IDENTITY` | `true` | Face adapter for human cast in story shots |
| `STORY_SOUNDS` | `true` | Action sounds (whisk, splash, door…) from each shot's action |
| `STORY_EXPRESSIONS` | `true` | Faces from each line's mood, warped onto the stills |
| `STORY_LOOKS` | `true` | Held props in characters' hands and states such as flour on a face, from the story's actions and lines |
| `STORY_REACTION_CAMERA` | `true` | Silent reaction shots with an expression get camera-only motion |
| `STORY_S2V_KEY_SHOTS` | `2` | Talking shots "Key lines only": how many speaking shots get S2V (the punchline, the opening speaker, emotional lines first) |
| `STORY_AUTOFIX` | `2` | Shots per story retaken automatically when a check fails (`0` = off) |
| `STORY_AUTOFIX_S2V` | `false` | Also retake voice-driven talking shots automatically (10-20 min each) |
| `EXPLAINER_MARKER_SOUND` | `true` | Quiet marker scratch while the whiteboard hand draws |

</details>

See [setup.md](setup.md) for where each optional install lives.
