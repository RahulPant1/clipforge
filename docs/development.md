# Development

```bash
cd backend && python -m pytest -q && ruff check app tests tts
cd frontend && npm run build
```
VS Code: open the folder via **Remote - WSL**; launch configs for API and CLI debugging are included (GPU Whisper
works there too — the app loads cuBLAS from the pip wheel itself).
See `CLAUDE.md` for architecture, conventions and the roadmap.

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
python -m app.eval --print-prompt > my_prompt.txt          # edit it; keep {n} {min_s} {max_s} {transcript}
python -m app.eval <job_id> --prompt default --prompt my_prompt.txt
python -m app.eval <job_id> --model gemma4:e4b-it-q4_K_M --model qwen3.5:4b --think on --think off --repeat 2
python -m app.eval <job_id> --topic "salary negotiation"   # default: the job's topic; --topic "" for none
python -m app.eval <job_id> --scenes off --scenes on --repeat 3  # with/without what's on screen (needs scenes.json)
```
The clip judge has its own: `python -m app.judge_eval <job> [<job> ...]` judges each clip as picked plus damaged
copies (opening sentences dropped, ending cut early) and reports how often the damage is caught and how close the
suggested fix lands to the real boundary.

Every combination runs and `data/evals/<timestamp>/report.md` gets a table: time, usable picks, too-short /
invalid counts, median length, average score, how many of **your approved clips** each variant found, and
agreement with the first (baseline) variant — then each variant's clips. Your picks came from the original
run's candidates, so they favour that setup; use `--repeat` to see run-to-run noise. Needs Ollama; don't run
it while a job is selecting clips.

For offline evidence experiments, run `python -m app.evidence_eval manifest.json --jobs data/jobs --cache /tmp/clipforge-signals`
from `backend/`. Each manifest entry supplies `job`, `name`, `profile`, `range` and `references` (start/end
pairs in source seconds). The evaluator compares the same recorded candidate windows before and after an
audio/visual evidence boost. It reports top-five reference matches, overlap rejections, boundary error and elapsed time.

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

Open the draft under **Projects → Script drafts** to choose a voice, generate assets, review, and export.
The adapter returns local paths and status metadata to the connected client.

## Experiments and trials

These are standalone research workflows, not part of the app.

### Optional LTX image-to-video trial

The standalone trial targets [LTX-Video 0.9.8 2B distilled FP8](https://github.com/Lightricks/LTX-Video#models)
using the upstream Python runner in an isolated environment. It uses local copies of the FP8 checkpoint,
spatial upscaler, and the PixArt T5 encoder and tokenizer. Install the upstream Q8 kernels in that environment
before running inference. The SDXL image workflow in ClipForge continues to use ComfyUI.

Run the file preflight first. It does not import Torch, launch a model, or download weights.

```bash
bash scripts/ltx_trial.sh --check /path/to/LTX-Video /path/to/ltx-venv/bin/python \
  /path/to/weights /path/to/pixart-snapshot /path/to/scene.png /path/to/trials \
  "Water pours into the pot from the right. Keep the camera and pot still."
```

After the continuity comparison and when the GPU is idle, change `--check` to `--run`. The runner
generates one 384×640, 57-frame shot with a fixed seed. It records elapsed time and peak process RSS
in `time.txt` and samples GPU-wide memory in `gpu.csv` if NVIDIA tooling is available.
Compare motion and subject stability against the same still with pan and zoom and against a suitable
B-roll shot. Import a usable MP4 into ClipForge's local B-roll folder. RTX 4060 compatibility and
visual quality require that trial.

### Reopen the local video-quality pilot (pilot workstation only)

On the existing workstation, run `bash scripts/dev.sh` from the repository root. `scripts/start.sh` is the
no-reload way the desktop shortcut runs it: the API serves `frontend/dist` itself (`app/ui.py`: only `/` and
`/assets`). Both source `scripts/env.sh` (conda env, nvm, Deno, CUDA wheel libraries).
Open **Projects → Script drafts → The Spare Key · Quality pilot**, then select **Finish**.
Select a scene and open **Compare footage takes** to audition its alternative footage.
Choose **Use this take** to save that replacement in the draft while keeping its narration and timing.

The pilot includes a kitchen wide shot, a speaking close-up and a silent reaction. It was built before
per-line voices and pauses existed, so it runs 4.1 seconds with one voice (`af_bella`) for both siblings
and no pauses between lines. Its speaking close-ups were lip-synced to a different, 2.8-second take of the
sister's line, so mouth movement and words do not line up in the pilot.
Watch the [pilot first cut](../backend/data/animation/the-spare-key/quality/pilot-first-cut.mp4)
or the [cut with the enhanced wide shot](../backend/data/animation/the-spare-key/quality/pilot-enhanced-wide.mp4).
These videos and the saved draft are local data on the pilot workstation (the videos were no longer on disk
when this page was written, 2026-12-04).

The [standalone local shot workflow](../scripts/spare_key/README.md#local-shot-direction)
generates and compares two LTX 2B takes, optionally enhances the reviewed take, and exports a
frame-accurate trim. The [wider reaction comparison](../backend/data/animation/the-spare-key/quality/wider-kitchen/compare-takes.mp4)
and [selected insert](../backend/data/animation/the-spare-key/quality/wider-kitchen/take-B-frames-8-35.mp4)
are available for review. [The timed full-cut test](../scripts/spare_key/README.md#full-cut-test) places
that insert in a copy of the 13-second two-voice scene. The timing and the held last frame pass, but the
insert's face does not match the adjacent close-ups. In-app trimming and enhancement are follow-ups.
Local lip-sync trials remain experimental, and LTX image-to-video runs only in these standalone scripts.
This local workflow requires no hosted API key.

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
