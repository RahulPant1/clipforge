# ✂ ClipForge: local AI video studio

[![CI](https://github.com/RahulPant1/clipforge/actions/workflows/ci.yml/badge.svg)](https://github.com/RahulPant1/clipforge/actions/workflows/ci.yml)

Turn long videos into captioned Shorts with ready-to-post copy. You can also make narrated shorts, animated stories
and whiteboard explainers, and research and write social posts. The video work runs **offline on one gaming
laptop**: no API keys, no per-minute fees, and your videos never leave your machine. The Social research and
writing flows are the exception: they run as agents in Claude Code (or Codex) next to the app.

## What you can make

The app opens on **Home**, with a tile for each part: **Clips**, **Create**, **Voice** and **Social**. What you can
make (the [user guide](docs/guide.md#what-do-you-want-to-make) starts with a "What do you want to make?" table):

| Card | You give it | You get | Needs |
|---|---|---|---|
| **Make shorts from a video** | A YouTube link, upload, recording, playlist or topic search | 9:16 shorts (plus 4:5 and 1:1) with face-tracked framing, animated captions, covers, and posts for YouTube, Instagram, X and LinkedIn | Basic |
| **Re-voice a recording** | Your narration (audio or video, up to 3 min) | The same timing, spoken in a saved voice | Voice |
| **From an idea** (Create) | One line about the video you want | A recommendation (animated story, whiteboard explainer or narrated short) with the reason, and that screen opened with your brief filled in | Basic |
| **Narrated short** | A script or a brief | A narrated short or landscape explainer from your footage or generated images, with music and a YouTube package | Basic, plus Images for generated images |
| **Make an animated story** | A brief and up to 4 characters | An animated dialogue short with talking characters, sound effects and music | Images and animation |
| **Create a character** | A description, or photos of someone who agreed | A reusable animated character with expressions and a talking test clip | Images and animation |
| **Make a whiteboard explainer** | A topic or a script | A hand-drawn whiteboard video with narration and YouTube chapters | Basic |
| **Release Watch** (Social) | `/release-watch` in Claude Code | GPU Uncle's daily one-pager on an AI release, every fact quoted from the maker | Basic |
| **Daily Dose** (Social) | `/daily-dose` in Claude Code | A daily Instagram carousel of Indian news and fun facts, told by a desi cast, facts checked against approved sources | Basic |
| **Podcast Stories** (Social) | A Teen Taal (or other podcast) episode link | A transcript, an index of every story and letter, and reviewed Hindi and English drafts, written by agents following [docs/teen-taal.md](docs/teen-taal.md) | Basic, plus Claude Code or Codex |
| **Medium drafts** (Social) | Your own stories and poems | A place to read, edit and copy them for Medium | Basic |

**Study notes from a video** turns any video into study notes: a summary, chapters, timestamped notes and a quiz.

Rough times on an RTX 4060 laptop:
- A whiteboard explainer of 20–30 s takes about a minute.
- A character from a description takes 1–2 minutes.
- An animated story takes 5–10 minutes with quick painted mouths, and about 1–2 hours for 20 s with voice-driven
  talking characters (about 13 minutes per talking shot). The story form shows an estimate before you start.

## Quick start

```bash
git clone https://github.com/RahulPant1/clipforge.git && cd clipforge
bash scripts/setup_wsl.sh      # basic install: ffmpeg, Python and Node packages, pulls Gemma
bash scripts/install_desktop.sh   # a ClipForge shortcut on the Windows desktop and Start menu
```

Double-click **ClipForge**. It starts the app in WSL and opens it in its own window. Open **Clips → Make shorts from a
video** and paste a link. Without the shortcut: `bash scripts/start.sh` and open http://localhost:8000.
For development (live reload): `bash scripts/dev.sh` and http://localhost:5173.

The **Voice** and **Images and animation** tiers, and extras such as character expressions, are separate installs.
See [docs/setup.md](docs/setup.md). Each one only adds features; nothing else depends on it.

## Requirements
- WSL2 Ubuntu (or Linux) with an NVIDIA GPU. 8 GB of VRAM is enough; CPU works, slowly.
- Miniconda, Node 18+, FFmpeg with libass (`setup_wsl.sh` installs FFmpeg).
- [Ollama](https://ollama.com) with a Gemma model. Stories also use `qwen3:8b`, and fall back to Gemma without it.
- Talking characters in stories need about 11 GB of WSL memory.
- Optional, for the Social research and writing flows: [Claude Code](https://claude.com/claude-code) (or Codex).

## Documentation

| Read | For |
|---|---|
| [User guide](docs/guide.md) | Every feature, step by step, in the order the app shows them |
| [Setup](docs/setup.md) | Install tiers, voice cloning, ComfyUI and models, optional extras, Ollama on Windows |
| [Configuration](docs/configuration.md) | Every `backend/.env` setting |
| [Troubleshooting](docs/troubleshooting.md) | YouTube download errors, GPU and CUDA problems, fonts, voice engine |
| [Development](docs/development.md) | Tests, clip-selection evals, CI, Local Studio MCP, standalone trials |
| [CLAUDE.md](CLAUDE.md) | Architecture overview and conventions |
| `backend/app/<part>/CLAUDE.md` | Notes per part ([clips](backend/app/clips/CLAUDE.md), [create](backend/app/create/CLAUDE.md), [voice](backend/app/voice/CLAUDE.md), [social](backend/app/social/CLAUDE.md)) |
| [docs/claude/](docs/claude/) | Core notes and the roadmap |
| [docs/teen-taal.md](docs/teen-taal.md) | The Podcast Stories workflow: extraction, review and handoff between agents |

## License
[Apache License 2.0](LICENSE) for ClipForge's own code (copyright notice in [NOTICE](NOTICE)). Models and tools it
runs keep their own terms, notably:
- Gemma (Gemma Terms of Use)
- Whisper and faster-whisper (MIT)
- yt-dlp (Unlicense)
- FFmpeg (LGPL/GPL, used as a separate program)

`python -m app.model_registry --check` (in `backend/`) lists every model with its licence.

## Responsible use
- Only process videos you own or have rights to, such as your own channel, client content or Creative Commons
  videos. Downloading from YouTube may be restricted by its Terms of Service.
- Clone only voices and build characters only from photos of people who agreed.
- Mark realistic AI voices and people as altered or synthetic when you upload.
