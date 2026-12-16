# Development

```bash
cd backend && python -m pytest -q && ruff check app tests tts
cd frontend && npm run build
npx playwright install chromium --only-shell
npm run test:smoke
```

The browser smoke tests use mocked API responses and run without local models.
VS Code: open the folder via **Remote - WSL**; launch configs for API and CLI debugging are included (GPU Whisper
works there too — the app loads cuBLAS from the pip wheel itself).
See `CLAUDE.md` for architecture and conventions, `docs/claude/` for per-part notes and the roadmap.

## API layout
`backend/app/main.py` is the composition root: `create_app()` builds the long-lived objects (job store, worker,
library, watched folder, the one background queue and the job classes) into `api.deps.Services` and mounts one router
per area from `backend/app/api/` (jobs, transcript, clips, content, dub, voices, revoice, studio, stories,
explainers, characters, discover, brand, activity, system). To add an endpoint, put it in its area's module; a helper
two areas need goes into `deps.py`. A new area is a new module plus an entry in `main.AREAS`;
`tests/test_api_layout.py` fails if it is not mounted or if a route is shadowed by an earlier router.
`app.main.app` is built on first access, so importing the module (as tests do) creates nothing.

## ComfyUI graphs
Image and video models (SDXL, FLUX, LTX, Wan, S2V, Real-ESRGAN) run in ComfyUI's own process and environment;
`backend/app/pipeline/comfy.py` is the only code that talks to it. Graphs are built in Python with
`comfy.Graph`: `g.add("KSampler", model=checkpoint, ...)` returns a node, `node[1]` is its second output, and
`g.save(...)` marks the node whose file comes back. `comfy.server()` starts ComfyUI and yields a client whose
`run(graph, progress=...)` follows the work over ComfyUI's websocket (per-step progress, errors as they happen)
and falls back to polling. Tests use the `fake_comfy` fixture instead of a real server.

`tests/test_comfy.py` checks every graph the app builds against ComfyUI's node list in
`backend/tests/comfy_nodes.json` (node names, inputs, link types, allowed values). After updating ComfyUI or
its custom nodes, refresh the list and run the tests; any graph that no longer fits is named:

```bash
cd backend && python -m app.pipeline.comfy --snapshot && python -m pytest -q tests/test_comfy.py
```

## Tuning clip selection (prompt eval)
Every job saves `candidates.json`: each pick Gemma made and what happened to it (kept, too short, invalid,
lost to an overlapping better pick), plus per-chunk timings. To compare models, prompts or thinking on the
**same transcript**:
```bash
cd backend
python -m app.clips.eval --print-prompt > my_prompt.txt          # edit it; keep {n} {min_s} {max_s} {transcript}
python -m app.clips.eval <job_id> --prompt default --prompt my_prompt.txt
python -m app.clips.eval <job_id> --model gemma4:e4b-it-q4_K_M --model qwen3.5:4b --think on --think off --repeat 2
python -m app.clips.eval <job_id> --topic "salary negotiation"   # default: the job's topic; --topic "" for none
python -m app.clips.eval <job_id> --scenes off --scenes on --repeat 3  # with/without what's on screen (needs scenes.json)
```
The clip judge has its own: `python -m app.clips.judge_eval <job> [<job> ...]` judges each clip as picked plus damaged
copies (opening sentences dropped, ending cut early) and reports how often the damage is caught and how close the
suggested fix lands to the real boundary.

Every combination runs and `data/evals/<timestamp>/report.md` gets a table: time, usable picks, too-short /
invalid counts, median length, average score, how many of **your approved clips** each variant found, and
agreement with the first (baseline) variant — then each variant's clips. Your picks came from the original
run's candidates, so they favour that setup; use `--repeat` to see run-to-run noise. Needs Ollama; don't run
it while a job is selecting clips.

For offline evidence experiments, run `python -m app.clips.evidence_eval manifest.json --jobs data/jobs --cache /tmp/clipforge-signals`
from `backend/`. Each manifest entry supplies `job`, `name`, `profile`, `range` and `references` (start/end
pairs in source seconds). The evaluator compares the same recorded candidate windows before and after an
audio/visual evidence boost. It reports top-five reference matches, overlap rejections, boundary error and elapsed time.

## Pre-commit hook
[`.githooks/pre-commit`](../.githooks/pre-commit) runs before each commit, in about 15 s: `ruff` on the staged backend
Python files, then only the tests named after the changed modules (`app/social/daily_dose.py` →
`tests/test_daily_dose.py`, `teen_taal_library.py` → `test_teen_taal_library.py` or `test_teen_taal.py`) plus
`test_boundaries.py`, with no local models (the CI settings). Turn it on once per clone with
`git config core.hooksPath .githooks`; skip it for one commit with `git commit --no-verify`. CI still runs everything.

## Continuous integration
Every push and pull request runs [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) on GitHub's Ubuntu runner:
`ruff` + `pytest` for the backend and `npm run build` for the frontend. It needs no GPU or Ollama — the LLM is
faked in tests — but it does install FFmpeg, fontconfig and DejaVu fonts, so the tests that render real video
(vertical crop, captions, jump cuts, A/V sync) actually run instead of skipping. Skipped tests are listed in the log.

## FFmpeg compatibility note
FFmpeg 8.0 and 8.0.1 have a bug where the `aselect` audio filter does nothing (fixed upstream after 8.0.1).
ClipForge therefore cuts audio with `atrim` + `concat` instead, with every cut snapped to the video frame grid,
so jump cuts stay in sync on every FFmpeg version. If you change the jump-cut filters, don't reintroduce
`aselect` — CI would catch it on its FFmpeg 8.0.1.

## Local Studio MCP

Start ClipForge as usual. In the ClipForge Python environment, install the optional adapter dependency from
`backend/` with `python -m pip install -r requirements-mcp.txt`. Configure the MCP client's stdio command to run
`python -m app.studio_mcp` with its working directory set to `backend/`. If the client cannot set a working
directory, set its `PYTHONPATH` to the absolute `backend/` path and use the environment's absolute Python path.
The adapter connects to the running API on `127.0.0.1:8000`. Set `CLIPFORGE_MCP_PORT` for a different local port.

- `create_studio_draft` accepts a brief and optional source notes, then returns a job ID immediately.
- `studio_job_status` polls that ID and returns the draft ID when the script and storyboard are ready.
  The job continues in ClipForge if the MCP client disconnects.
- `list_studio_outputs` returns the saved draft path and any subsequent exports linked to it.

Open the draft under **Create → Script drafts** to choose a voice, generate assets, review, and export.
The adapter returns local paths and status metadata to the connected client.

## Retired experiments

Finished trials and pilots were removed on 2026-12-07 to keep the repository small. Their results are recorded in
docs/claude/roadmap.md, and the code is in git history (restore any of it with `git checkout 16f891e -- <path>`):
- `scripts/ltx_trial.sh`: the standalone LTX trial (LTX now runs in the app through ComfyUI, `animate.py`)
- `scripts/spare_key/`: The Spare Key pilot (shot direction, Wav2Lip / MuseTalk proofs, full-cut test)
- `scripts/walkies/`: the canvas-drawn Walkies scene
- `scripts/cast/`: the 3D Blender cast renderer (superseded by the design characters)
- `backend/app/pipeline/lipsync.py` + `backend/workers/lipsync_worker.py`: MuseTalk lip-sync (superseded by
  `talking.py` S2V and `lips.py`)
- `backend/benchmarks/`: `ipadapter_trial`, `s2v_trial`, `wide_motion_trial`, `image_model_compare`,
  `voice_delivery_compare`, `story_llm_compare` (one-off comparisons; `story_e2e.py` and `regression.py` stay)

## Sharing a test build

Share a pinned Git revision or a source ZIP from that revision. Include the setup scripts, example settings,
frontend lockfile, license and one short sample video you have permission to distribute. Have testers create
their own local data and model folders. Leave your `backend/.env`, cookies, voice recordings, generated media,
downloaded model weights and dependency folders out of the handoff.

The current setup is for a tester comfortable with Ubuntu in WSL2 or with Linux. They need Miniconda, Node
and a reachable Ollama instance. A machine without a compatible NVIDIA GPU should set `WHISPER_DEVICE=cpu`
and `WHISPER_COMPUTE_TYPE=int8` in its own `backend/.env`. The existing `ENCODER=libx264` default works on CPU.
Use a local video upload for the first smoke test. Local voice generation, scene image generation and generated
music each have separate setup requirements, so include only the extras the tester needs for their task.

CLI only:
```bash
cd backend && conda activate clipforge
python -m app.cli "https://www.youtube.com/watch?v=VIDEO" --clips 5
python -m app.cli "https://www.youtube.com/watch?v=VIDEO" --clips 3 --topic "salary negotiation"
```
