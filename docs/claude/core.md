# Core: shared by every part

Settings, the job store and the one-GPU-job lock, the Activity queue, Stop, readiness, live events, the UI server, Ollama and ComfyUI clients, fonts, brand kit, model registry, timings.

Module notes (moved from CLAUDE.md on 2026-12-07; keep them current when you change a module):

```
backend/                FastAPI + pipeline (Python 3.11, conda env "clipforge")
  app/config.py         All settings (pydantic-settings, overridable via backend/.env)
  app/models.py         Pydantic models: Segment, Word, Clip, Job, JobStatus, Stage
  app/jobs.py           File-backed JobStore (data/jobs/<id>/job.json, update_clip for atomic edits;
                        every save/delete bumps `version` → changes(since, timeout) feeds SSE)
                        + single Worker thread with task kinds: run | produce | render
                        annotate(id, **fields) = bookkeeping IN PLACE (timings): a Retry/Produce that read the job
                        just before keeps its queue_job(expected=) identity (a CI race: retry 409 after timings saved)
  app/quality.py        check_export() uses the existing guarded file handlers in jobs, stories, explainers,
                        studio and revoice. POST to the media URL plus /quality. One CPU scan at a time,
                        120 s FFmpeg timeout. Check stream presence, decode, peaks, black and frozen frames,
                        and ASS or SRT caption estimates. OutputControls.jsx shows advisory results.
  app/ui.py             the built UI (frontend/dist, settings.ui_dir) served on / (index.html no-cache, 503 page with
                        the build command when missing) + /assets — after the areas, never an /api path. scripts/
                        start.sh = the app way to run (no reload/Vite): builds dist when frontend sources are newer,
                        execs uvicorn on 127.0.0.1:8000 (pid data/server.pid, log data/logs/server.log when no tty or
                        CLIPFORGE_LOG=1), --stop (TERM, then the process group: ComfyUI/workers) --status --build.
                        scripts/install_desktop.sh → %LOCALAPPDATA%\ClipForge (scripts/desktop/*.ps1 with distro/repo/
                        port filled in, icons by make_icon.py) + shortcuts: ClipForge (desktop + Start menu) starts
                        wsl.exe hidden (it stays alive with uvicorn, so WSL keeps the distro up), waits for /api/health,
                        opens msedge --app with its OWN --user-data-dir (edge-profile/: a main Edge left without windows swallowed
                        the launch); Stop ClipForge asks when Activity has items or planned renders. Windows
                        scripts use 127.0.0.1: PowerShell to "localhost" tries ::1 first and hangs (mirrored mode)
  app/main.py           composition root: create_app(pipeline=, llm_factory=, start_worker=) builds JobStore, Worker,
                        Library, Watcher, the one background Queue + job classes → api.deps.Services, then mounts
                        AREAS (one router per area, in order = matching order). `app` is built on FIRST ACCESS
                        (module __getattr__; uvicorn app.main:app works), never at import
  app/api/              one module per area, `router(s: Services) -> APIRouter`, routes = closures over `s`:
                        system brand voices activity studio stories explainers characters revoice jobs transcript
                        clips content dub discover. deps.py = Services (store/worker/library/llm_factory/job classes
                        + shared helpers: gpu_work, gemma_review, with_gemma, editable, clip_of, source_of, segs_of,
                        mark_stale, source_for), SAFE_NAME, data_url, voice_or_404. A helper used by ONE area stays
                        in that module; two or more → deps. New area = new module + add it to main.AREAS
                        (test_api_layout: every module mounted, no route shadowed by an earlier router). FastAPI
                        0.165 keeps included routers as objects in app.routes: tests use conftest.api_routes(app)
  app/parts.py          the four PARTS clips | create | voice | social (+ shared core). data/parts.json {"off": [...]}, no
                        file = all on, ≥ 1 stays on. Off = hidden in the UI; GET /api/activity drops its attention items
                        (KIND_PART) and scheduled edits, GET /api/system/check its readiness checks (AREA_PART; "machine"
                        always); Watcher.scan (clips) and StoryJobs.due (create) skip while off. Running/queued work stays
                        in Activity (it holds the GPU, can be stopped). GET/PUT /api/parts (api/system.py).
                        UI: frontend/src/parts.js (screen ids, PART_SCREENS = each part's rail, partFor(): a screen's part,
                        shared screens keep the current one). /api/parts provides labels and descriptions. Home.jsx
                        and Projects.jsx share recent.js useProjects() for the searchable dashboard. Recovery.jsx
                        stores per-editor text snapshots in localStorage and offers manual restore and discard.
                        Home shows SVG tiles with shortcuts, status and "Needs you" badges from attention.part. App.jsx
                        lazy-loads feature screens inside a Suspense and error boundary. Home, Podcast Stories,
                        Daily Dose and Medium drafts keep CSS alongside their components. App.jsx
                        `part` state (null = Home). A new screen = an entry in PART_SCREENS + a route in App.jsx
  app/activity.py       ONE background Queue (single thread, FIFO across kinds) shared by StoryJobs, ExplainerJobs,
                        StudioDraftJobs, StoryboardJobs, podcast stages, character_studio.Tasks (each class
                        still owns its records/endpoints; default = a private Queue, so tests construct them alone).
                        activity() = video jobs (Worker/JobStore, its own thread) + queue entries (position, state) +
                        per-kind details (progress, message, open target) → GET /api/activity → Activity.jsx (rail
                        "Activity" with a count badge, polled every 4 s). Video and background queues progress
                        independently. jobs.GpuLock tracks blocked cancel.current() task keys for waiting_for_gpu.
                        Podcast entries open the exact show and episode and show the latest stage message.
                        Hardware.jsx polls /api/system/gpu while Activity is visible and estimates time from
                        progress samples. Video estimates reset per stage and GPU waits reset all samples for that task.
                        attention() = "Needs you": failed jobs/stories/explainers, video jobs in review (+ the clip
                        judge's verdict counts, no model call), shorts with render_error, stories whose checks still
                        fail (story_fix.needs_you), failed edits. Key = kind:id:hash(what is wrong) → POST
                        /api/activity/dismiss hides it until the problem changes (data/attention_dismissed.json);
                        amber rail badge
  app/cancel.py         Stop: cancel.scope(kind:id) around each task (activity.Queue run(), Worker._run); request() flags it;
                        checkpoint() in every progress callback (Worker report/_narrate, StoryJobs, ExplainerJobs) and
                        comfy._follow (→ /interrupt) raises Cancelled — a BaseException ON PURPOSE (like asyncio's) so the
                        pipelines' `except Exception` fallbacks (S2V → LTX…) don't swallow it; runners catch it explicitly.
                        Queue.submit(on_cancel=) = stoppable: cancel() of a waiting entry skips it + on_cancel records it at
                        once; Worker.stop(): waiting item marked skip (run → failed, else status restored). Records get
                        stopped=True (error/edit_error "Stopped by you."); attention() leaves them out; a stopped story
                        edit keeps last_edit + resume journal (Try again). POST /api/activity/stop {kind, id} → removed |
                        stopping. UI: StopButton (Activity.jsx) in Activity rows, Workspace, StoryStudio/Editor, Explainers.
                        useFinishNotifications(): opt-in browser Notification when an item seen ≥ 60 s leaves Activity
                        (needs you = an attention item with its id), only while the tab is hidden/unfocused
  app/readiness.py      gpu() reads utilization and used/total VRAM from the first nvidia-smi row.
                        "Ready to run?": checks(busy) → [{id, area machine|video|voice|story, label, state ok|warn|fail|off,
                        detail, fix}] from nvidia-smi, /proc/meminfo, disk, ffmpeg, Ollama /api/tags (gemma + story model),
                        kokoro/chatterbox/tts env, comfy/LTX/S2V/parallax/LivePortrait setup — files only, ~0.7 s, a broken
                        check reports warn. GET /api/system/check → Ready.jsx (rail) + ReadyNotice(areas) above the
                        Stories / explainer / New job forms
  app/events.py         SSE: job_events() → snapshot, then job/deleted events (coalesced, MIN_GAP), : ping
                        (GET /api/events = all jobs, /api/jobs/{id}/events = one). App.jsx: EventSource;
                        polls only while the stream is down
  app/files.py          atomic_output(dest): write to a temp dir beside dest, rename on success → a failed write/encode
                        never replaces the previous file (job.json, short_N.mp4/.srt, library links)
  app/diagnostics.py    "Report a problem" (ReportProblem.jsx on failures + every story): GET /api/diagnostics/{kind}/{id}
                        (job|story|explainer|revoice|character|person|system) → zip: the record's own *.json (no
                        transcript/waveform/signals, no media or photos), log lines naming it + tracebacks, the latest
                        log, machine.json (commit, GPU, RAM/swap, disk, ffmpeg, features, settings with secrets
                        blanked). create_app → install_log(): data/logs/clipforge.log (rotating 2 MB × 3)
  app/pipeline/         only the shared helpers below (2026-12-08); each part's code is in app/<part>/
    llm.py              OllamaClient (chat_json with schema, unload, health) + LLM Protocol
    comfy.py            the ONLY ComfyUI code: Graph (g.add(type, **inputs) → Node, node[i] = output i, g.save() marks
                        the returned file; numbered for you — tests read graph.of(type) / graph.feeds(node, input),
                        never node numbers), server(low_memory, custom_nodes, video) → Comfy client (upload_image/
                        upload_file/run). run() follows the websocket: progress(fraction, "step 4 of 7, pass 1 of 2")
                        across a graph's sampler passes, execution errors at once (OutOfMemory → low-memory retry),
                        /history polling as fallback, /interrupt on timeout. check() vs tests/comfy_nodes.json
                        (`python -m app.pipeline.comfy --snapshot` after a ComfyUI update): test_comfy runs it on
                        every graph the app builds. animate_many/speak_many step= → Stories "Shot 3 talking · step 2
                        of 6". Rebuilt 2026-12-05: all 267 graph variants identical to the hand-numbered dicts.
                        --cache-none (video) kept: two paired LTX runs, models kept vs not, no difference (≈32 s/shot)
    fonts.py            makes CAPTION_FONT real for libass: system font, else copied once from Windows fonts
                        into data/fonts (passed as fontsdir=); warns instead of silently substituting
    brand.py            Brand kit (data/brand_kit.json + data/brand/logo.png, 🎨 screen): render asks watermark() (logo
                        top-left/right at TOP_Y=120, shown from the end of the hook card to the last word),
                        end_card_seconds() (≤ end_seconds, never past max_clip_seconds; < 1 s → none) → freeze_tail()
                        (tpad clone + blur/darken, before captions) + end_card_png() overlay + apad; overlay_graph()
                        switches render to -filter_complex (-map [v] -map 0:a?). accent()/handle()/pop_colour() feed covers, quote
                        cards, carousels, post CTAs (fallback CAROUSEL_ACCENT/BRAND_HANDLE); accent_captions → preset
                        active colour. `rev` bumps on burned-in changes; clip.brand_rev → "re-render" hint (never stale).
                        No kit file = off: shorts render exactly as before. Per short: options.watermark / end_card
    model_registry.py   app/model_registry.json: every model/tool, version, measured VRAM, licence + licence_checked
                        (true only with a licence_source). `python -m app.model_registry --check` lists entries blocking
                        monetized use (non-commercial, unknown or unchecked; --app = only what the app runs) and the
                        "conditional" ones with their conditions. All 40 read 2026-12-05 (sources per entry). Blocking
                        in the app: rembg u2net_human_seg (trained on the NON-COMMERCIAL Supervisely Person set: covers,
                        character sheets, outfit refs) and Demucs weights (unstated, optional). Conditional: LTX (free
                        < USD 10M revenue), SDXL-Lightning (OpenRAIL++ use rules), CLIP-ViT-H (card: deployed use out
                        of scope), IPAdapter_plus nodes (GPL-3.0 if bundled). Add an entry with every new model
    timing.py           where a video job's time goes: Worker._run records each task (ContextVar clock), phase(name)
                        blocks in ingest/prepare/produce/run_pipeline (an inner phase counts once), Ollama's
                        total/load durations as "included" notes → timings.json {kind: {total_s, phases, other_s,
                        included, ok}} + Job.timings → Workspace "Time taken". No recording = no-op (CLI, tests)
  tests/                pytest; FakeLLM in conftest; real-ffmpeg render test
frontend/               React 18 + Vite (JSX, no TS). /api proxied to :8000
scripts/setup_wsl.sh    one-time setup;  scripts/dev.sh  runs API + UI (dev);  scripts/env.sh  shared env
                        (both dev.sh and start.sh source it: conda without ~/.bashrc, nvm, Deno, CUDA libs)
README.md               short user overview; docs/ = guide (per Projects card), setup tiers, configuration,
                        troubleshooting, development. New user-facing features go in docs/guide.md
```
