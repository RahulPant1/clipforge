# CLAUDE.md — ClipForge

Context for Claude Code. Read this before making changes.

## What this is
Local AI "long video → YouTube Shorts" generator. Everything runs on one laptop
(HP Omen, RTX GPU, 16 GB RAM, WSL2 Ubuntu). No cloud APIs.

Pipeline: **yt-dlp** (download) → **faster-whisper** (GPU transcript, word timestamps)
→ **Gemma via Ollama** (picks best moments, JSON-schema output) → **Gemma** again (Content Studio:
platform-native posts for YouTube / Instagram / X / LinkedIn) → **FFmpeg** (jump cuts, face-tracked 9:16, captions).

## Layout
```
backend/                FastAPI + pipeline (Python 3.11, conda env "clipforge")
  app/config.py         All settings (pydantic-settings, overridable via backend/.env)
  app/models.py         Pydantic models: Segment, Word, Clip, Job, JobStatus, Stage
  app/jobs.py           File-backed JobStore (data/jobs/<id>/job.json, update_clip for atomic edits;
                        every save/delete bumps `version` → changes(since, timeout) feeds SSE)
                        + single Worker thread with task kinds: run | produce | render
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
  app/create.py         "Start from an idea": recommend(brief, members) = rules, no model → story (names a cast member
                        or STORY words) | explainer (EXPLAIN words) | studio, + why + named cast. GET /api/create/
                        recommend → IdeaStart.jsx → the screen opens with seed {brief, cast} (App clears it on navigate).
                        Projects home = three groups: from a video / from an idea / your assets (direct links kept).
                        Story Quality = story_job.PRESETS fast|balanced|best (StoryJobRequest.quality overrides motion/
                        talking/draft; Custom in the form shows them). docs/configuration.md: 17 common + Advanced
  app/activity.py       ONE background Queue (single thread, FIFO across kinds) shared by StoryJobs, ExplainerJobs,
                        StudioDraftJobs, StoryboardJobs, character_studio.Tasks (create_app passes it; each class
                        still owns its records/endpoints; default = a private Queue, so tests construct them alone).
                        activity() = video jobs (Worker/JobStore, its own thread) + queue entries (position, state) +
                        per-kind details (progress, message, open target) → GET /api/activity → Activity.jsx (rail
                        "Activity" with a count badge, polled every 4 s; Open jumps to the story/job/draft).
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
  app/readiness.py      "Ready to run?": checks(busy) → [{id, area machine|video|voice|story, label, state ok|warn|fail|off,
                        detail, fix}] from nvidia-smi, /proc/meminfo, disk, ffmpeg, Ollama /api/tags (gemma + story model),
                        kokoro/chatterbox/tts env, comfy/LTX/S2V/parallax/LivePortrait setup — files only, ~0.7 s, a broken
                        check reports warn. GET /api/system/check → Ready.jsx (rail) + ReadyNotice(areas) above the
                        Stories / explainer / New job forms
  app/events.py         SSE: job_events() → snapshot, then job/deleted events (coalesced, MIN_GAP), : ping
                        (GET /api/events = all jobs, /api/jobs/{id}/events = one). App.jsx: EventSource;
                        polls only while the stream is down
  app/library.py        history outside the job folders (LIBRARY_DIR, default data/library): per video a readable
                        "<date> <channel> - <title> [<id>]" folder (shorts/covers/srt/posts as hard links, info.md) +
                        "ClipForge history.xlsx" (Videos + Shorts sheets) from history.json. Debounced thread fed by
                        JobStore.listeners (Library.touch); busy jobs wait; deleted jobs stay (marked); old jobs get
                        full metadata once via download.fetch_meta (no download). `python -m app.library` rebuilds
                        Library.lookup(url) / GET /api/library/lookup: earlier jobs for the same video (video_key = YouTube
                        id, any link form) → "worked on this before" notice on the New job form
  app/watch.py          WATCH_DIR (off by default): Watcher scans every WATCH_INTERVAL s; a video whose size+mtime held
                        still over two scans is copied into a new job (WATCH_CLIPS/MODE/TOPIC); data/watched.json
                        remembers what was taken (a changed file is taken again). Never moves/deletes your files
  app/files.py          atomic_output(dest): write to a temp dir beside dest, rename on success → a failed write/encode
                        never replaces the previous file (job.json, short_N.mp4/.srt, library links)
  app/diagnostics.py    "Report a problem" (ReportProblem.jsx on failures + every story): GET /api/diagnostics/{kind}/{id}
                        (job|story|explainer|revoice|character|person|system) → zip: the record's own *.json (no
                        transcript/waveform/signals, no media or photos), log lines naming it + tracebacks, the latest
                        log, machine.json (commit, GPU, RAM/swap, disk, ffmpeg, features, settings with secrets
                        blanked). create_app → install_log(): data/logs/clipforge.log (rotating 2 MB × 3)
  app/cli.py            `python -m app.cli <url|file> --clips N`
  app/eval.py           `python -m app.eval <job> --model A --model B --prompt f.txt --think on/off` → data/evals/
                        (compares selection variants on one transcript; summarize() is pure + tested)
  app/pipeline/
    discover.py         New job → Find videos: search() = yt-dlp search (no API key, ~2 s), long-form only
                        (min/max minutes, no live), cc=True → YouTube's Creative Commons filter (sp=EgIwAQ==).
                        score(id, topic) = video details + own-language captions as json3 (no download, ~3 s; UI runs 4
                        at once): topic hits (word stems; Hindi captions via to_latin + consonant skeleton()) → 0-100
                        (density/peak minute/coverage), top moments with timestamps, licence, language. Results flag
                        videos already done (library.lookup). Tests fake `_extract`/`_fetch`: never hit YouTube
                        Optional smart search (Gemma, UI checkbox): POST /discover/expand → expand_queries() (topic +
                        3 angles, one Hinglish) → search_many() round-robin merge (found_by); POST /discover/judge →
                        judge() rates the top 6 by keyword score 1-10 from ~1 min of captions per moment (best moment,
                        why). Both take GPU_LOCK like hooks (409 while a job runs → UI falls back to plain search)
    batch.py            New job → Batch: expand(text) = links → videos (playlists/channels listed flat via
                        discover._extract, channel → /videos; private/live skipped; same video once; MAX_VIDEOS=50).
                        POST /batch/expand (+ done count) → tick → POST /jobs/batch = one job each, queued in order.
                        Find videos: tick "batch" on results → "Queue N as a batch" hands them to this tab
    download.py         yt-dlp, cookies support, progress hook; meta.json = video_meta() (channel, upload date,
                        views, tags, …; meta_version 2); transcribe writes transcript_info.json (spoken language)
    transcribe.py       faster-whisper, caches transcript.json, frees VRAM after; preloads cuBLAS from the pip wheel
    ingest_cache.py     shared cache in data/cache: sources/<key> (YouTube id or URL + max_height + cookies digest, or
                        sha256 of a local file) hard-linked into the job as source.mp4; transcripts/<key> (video digest +
                        Whisper settings + hotwords) COPIED in, so caption edits / Hinglish stay per job.
                        source_cache_usage() → History sidebar "reclaimable" (st_nlink == 1). Clear: delete data/cache.
                        `python -m app.pipeline.ingest_cache --dedupe` hard-links byte-identical source.mp4 (jobs from
                        before the cache, a video fetched twice) to one copy (size groups → sha256, atomic replace)
    transcript_edit.py  caption fixes: set_word(seg, i), replace_all(find, replace) (phrases merge into one word,
                        each occurrence keeps its own trailing punctuation), rebuild seg.text; transcript.json atomic
    hinglish.py         Devanagari → Hinglish (Latin) per word, timings kept: rule-based map + schwa deletion
                        (jab, kismat, samajhna), long vowels doubled only in one-syllable words (baat, aap). Job.hinglish
                        (NewJob checkbox, HINGLISH_DEFAULT) → prepare(romanize=True) right after transcribe, so selection,
                        captions, .srt and posts all read Latin. Original kept in transcript.native.json;
                        POST /jobs/{id}/script {hinglish} switches either way (marks shorts stale)
                        caption_word(word, spellings): English words in Devanagari keep their English spelling
                        (the story's caption_spellings from to_hindi's english_words, then LOANWORDS; words that are
                        also Hindi — पास, बस, सर — left out) → Script/Story captions with caption_script "latin"
    vocabulary.py       names/terms (data/vocabulary.json, all jobs) → faster-whisper `hotwords` for new transcripts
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
    highlights.py       windows → prompt → snap → fit_duration → dedupe  (prompt + keywords live here)
                        snap/fit_duration prefer sentence ends from word punctuation (sentence_bounds, ±SNAP_REACH);
                        Whisper segment edges are only the fallback — they end mid-sentence on real footage
                        optional job.topic → FOCUS block + TOPIC_SCHEMA (relevance 1-10): < MIN_RELEVANCE dropped
                        (off_topic), rest ranked by score + relevance (`rank()`, also used by nospeech + Pick sort)
    nospeech.py         < 30 wpm over the whole video (words_per_minute(segs, duration)): analyse() (one ffmpeg pass of 64x36 grey frames → motion + scene cuts, mono PCM →
                        loudness; cached signals.json) → excitement() → peak_windows() (payoff 65% in, snap to
                        cuts) → keyframes → vision Gemma (score/title/hook/description, mostly_text → capped)
    scenes.py           scene index for SPEECH videos (prepare, after transcribe, before selection; same Gemma load):
                        frame_signals cuts + face_share (16 frames) → SCENE_INDEX auto skips talking heads
                        (< SCENE_SKIP_CUTS_PER_MIN and ≥ SCENE_SKIP_FACE_SHARE; calibrated on 6 real jobs: talking heads
                        0.2-1.15 cuts/min with faces in 14-16/16, the screen tutorial 11.7/min with 6/16) → spans() (merge
                        < SCENE_MIN, split > SCENE_SPAN, ≤ SCENE_MAX) → one keyframe each → vision Gemma {description,
                        kind} (< 1 s/scene warm on gemma4; GIVE_UP after 4 straight failures) → scenes.json (cached).
                        highlights.build_prompt(scenes=) puts "  ↳ on screen (kind): …" under the transcript line being
                        spoken (not talking_head) + SCENE_NOTE. NO [start-end] on scene lines: with them Gemma used scene
                        edges as clip edges (7/18 picks too short). windows() counts their chars; a tail window shorter
                        than TAIL_MIN × max clip is merged into / balanced with the one before (a 12 s tail gave only
                        5-11 s picks). Eval on the screen tutorial (3 runs each): too-short 3/27 vs 2/24, clips cover
                        2.4 vs 2.0 on-screen scenes — a small lean to visual moments, not a proven win yet.
                        Trace: candidates.json scene_index + scenes. Never fails prepare.
                        GET /jobs/{id}/scenes → Transcript step rows (search covers them). eval: --scenes on/off
    judge.py            clip judge + gap detector, after selection (prepare, same Gemma load; JUDGE_ENABLED) and on
                        POST /clips/{i}/review (GPU_LOCK). rule_checks (no model): mid-sentence start/end (a pause ≥
                        PAUSE counts as a boundary — Whisper leaves segment ends bare), "three reasons" with fewer
                        counted, "this/it/so…" opener = hint only. Gemma picks NUMBERED sentences (B1.. before, A1..
                        after) it needs → fix = those sentence edges (≤ max clip), + hook/faithful/value/clear yes/no.
                        verdict() is a rule: not faithful / no hook+value → reject; opening/ending/list issue → trim
                        with a fix, else needs_context; else ready. Rejected pre-approved picks swap with the best
                        spare (rebalance); auto mode applies trims (apply_fixes). clip.review keeps the judged span
                        (UI: "outdated" after a trim). Measured (app.judge_eval, damaged copies of real clips): free-
                        text quotes/times never worked; numbered picks with reasoning OFF flagged 88 % of clean clips;
                        reasoning ON (JUDGE_THINK unset) catches 100 % of cut openings/endings, ~12 s/clip. Clean picks
                        get flagged ~65 % — on reading them, mostly real mid-sentence cuts by selection.
                        Validation before rendering: a refused fix records need_seconds; validate(clips, num_clips) →
                        possible (ready + trim, verdicts on the CURRENT span only — current()), need range, kind ok |
                        fewer | longer | none + text, approved_flagged. GET /jobs/{id}/validation; POST /produce 409s
                        while approved clips are needs_context/reject unless {"confirm": true}. Recommends only — the
                        Pick step panel's "Approve only the complete ones" / "Apply all fixes" are buttons you press.
                        With a scene index (mode described), review() also gets for_prompt() scenes as "↳ on screen"
                        notes in THE CLIP + SCREEN_NOTE (prepare and Check again); without one the prompt is unchanged
    dub.py              🎙 Replace voice per clip: dub_N.json (DubScript: voice/version, lines = judge.sentences of the
                        clip — original text + SOURCE start, editable text, generated file, Whisper word timings) →
                        generate() = only stale lines (text/voice/version changed) or `only` in ONE tts.speak load +
                        transcribe_many → assemble() lays lines out (layout(): original start, or later behind the
                        previous line, ≤ EARLY sooner when it needs room, may run LATE into the next; atempo ≤
                        MAX_RATE 1.35; else cut with a fade, fit too_long + over seconds) → dub_N.wav (48 kHz mono,
                        clip span; span stored → re-laid out after a trim, no GPU). Measured: the cloned voice needed
                        34 s for 28.8 s of fast speech — fixed slots + 1.2x cut every line. render: options.dub +
                        track → dub track as the voice input (sfx.audio_graph voice_src), segments() = new words for
                        captions/.srt/stat cards/sfx, no jump cuts, no strikes. Original audio is muted by default;
                        ambience.py optionally separates and caches a non-vocal stem. API /clips/{i}/dub (GET draft|saved, PUT, POST generate under
                        gpu_work, DELETE → option off + stale). DubEditor.jsx in the Shorts step; 🤖 AI voice badge
    revoice.py          🔁 Re-voice a recording (Phase 3, text-based): data/revoice/<id>/ source.<ext> (audio or video ≤
                        MAX_SECONDS 180, generation runs in the request) → Whisper words → dub.DubScript (clip=1,
                        0 → duration) → dub.generate/assemble UNCHANGED → revoiced.mp4 (video stream copied, else
                        libx264) or revoiced.wav. Keeps timing/pauses, NOT intonation. Measured on a synthetic
                        narration: all lines fit at 1.0x, result vs target voice 0.987, vs the original narrator
                        0.942 (≈ the two-different-voices level). API /api/revoice…, RevoicePanel.jsx in Voice Library
                        convert() = "🎭 Keep my delivery": convert.py voice conversion of the whole recording →
                        converted.wav (+ converted.mp4, picture copied); words/sentence edits do not apply
    convert.py          voice conversion (31b): ChatterboxVC (MIT, PerTh watermark) in the Chatterbox env via
                        workers/convert_worker.py — weights already cached for Chatterbox TTS, NO download. Target =
                        a Voice Library version's best take (target_reference; ≤ 10 s used) or a Kokoro preset's
                        cached reading. chunks() ≤ CHUNK_MAX 20 s cut in the middle of the latest pause ≥ GOOD_GAP
                        between Whisper words (seams in silence); each chunk returned at its exact length → joined →
                        level matched to the recording (±, alimiter) → 48 kHz mono. available() = env + s3gen weights
                        (409 with the reason otherwise). Trial (synthetic voices only: expressive Chatterbox lines →
                        two Kokoro voices): Whisper read 6/6 lines back word for word, lengths identical, pitch
                        contour r 0.93-0.96 on 5/6 lines but range narrower (~4.7 → 2-3.7 st), similarity to the
                        target 0.83-0.92 vs 0.57-0.77 before; 0.9 s per 3-4 s line, 3.2 GB VRAM, 3 s load. Through
                        the app: 52 s video in 24 s (3 chunks, 7 s load), 160/160 words matched, word starts median
                        0 ms / p90 40 ms from the original. Not tested on a real person's voice yet
    speakers.py         who said each dub line, BY VOICE (Chatterbox VoiceEncoder 256-d, workers/speaker_worker.py,
                        CPU, ve.safetensors already cached): embed(source, spans) → cluster() (average linkage, merge
                        ≥ SAME 0.81; lines < MIN_SECONDS 1 s join a group only ≥ SHORT_SAME 0.86) → name_voices()
                        (the face label most of a group's lines got, else "Speaker N") → suggest() merges with the face
                        turns (a face label wins on its line). Calibrated on 5 Kokoro voices + Chatterbox × 6 lines:
                        same voice median 0.88 / different 0.61; lines ≥ 1 s separated 96.5 % (balanced), all 84 %.
                        A synthetic 3-voice conversation: 9/9 lines ≥ 1 s right, the two "Yes." lines left out, 6 s.
                        POST /clips/{i}/dub/speaker-suggestions returns sources {line: face|voice}; without faces it
                        no longer 422s when the voice analysis is available. Real rooms (noise, crosstalk) not tested
    learn.py            learning mode (Job.purpose "learn", or POST /jobs/{id}/learn on any job with a video → worker
                        kind "learn", status restored): ingest() (shared with prepare) → scene index → map over
                        selection windows (notes + concepts at snapped line starts) → reduce by NUMBERS (P/N/C refs):
                        summary, chapters (first 0:00, ≥ 10 s apart, < 3 → one per part), key concepts, quiz (answer
                        index checked, tied to a note), hands-on, next steps → learn.json + notes.md (YouTube ?t=
                        links). A failed part is skipped; a failed reduce keeps per-part notes. ~70 s per 10 min
    jumpcut.py          silence/filler removal: plan_cuts() → keep intervals + words remapped to output time;
                        `removed=` (clip.removed, struck words) is cut too, even with jump cuts off
    captions.py         karaoke ASS (per-word colours from a preset, pop-in) or one plain line per chunk (simple)
                        + SRT export (still written for YouTube upload; no longer used for burn-in)
    presets.py          CaptionPreset looks: font fallback list (first one fonts.font_available() finds),
                        colours, outline/box, case, words/line; placement(position); data/caption_presets.json
    fonts.py            makes CAPTION_FONT real for libass: system font, else copied once from Windows fonts
                        into data/fonts (passed as fontsdir=); warns instead of silently substituting
    reframe.py          face tracking: sample faces (YuNet, Haar fallback) → smooth (deadzone, snap on cuts)
                        + lead room (head turn from landmarks / movement) → per-frame crop x → ffmpeg sendcmd
                        file driving `crop@track`.
                        two_speakers() → split_panels(): static 9:8 crop per speaker, split+vstack ("split" mode)
                        or speaker_activity() (aligned mouth-minus-eye thumbnail change) → active_speaker_path()
                        (offline turns, cut at turn start) → same sendcmd crop ("speaker" mode)
                        no_face_spans(): shots (split at scene cuts) with faces in < FACE_MIN_COVERAGE of samples are shown
                        whole over a blurred copy (fit_graph, overlaid on the crop branch with enable=between(t,…));
                        no face anywhere → mode "fit". REFRAME_NO_FACE=crop restores centre crop. Covers do the same.
                        options.follow (x of a face from people()) → pick_face tracks only that person (FOLLOW_RADIUS,
                        holds when they're out of frame) in "face" mode, whatever the framing says except "center"
                        reframe="manual" + options.crop_keys (CropKey: SOURCE t, centre x, pan) → manual_path() (a key
                        holds until the next = cut; pan=True glides from the previous) → same sendcmd crop, no face
                        detection. No key inside the clip → auto. GET /clips/{i}/crop: sizes, crop width per format,
                        tracked_path() (last render's .crop.cmd) → CropEditor.jsx (modal; cropAt/seedKeys/upsertKey
                        in util.js mirror manual_path)
    content.py          Content Studio: ANGLES (creative styles per platform), RULES, SCHEMAS, PROMPT,
                        plain() strips markdown/LaTeX Gemma writes (**bold**, $\rightarrow$) from every field,
                        assemblers enforcing platform limits, generate_post/generate_all, posts.md writer
    brand.py            Brand kit (data/brand_kit.json + data/brand/logo.png, 🎨 screen): render asks watermark() (logo
                        top-left/right at TOP_Y=120, shown from the end of the hook card to the last word),
                        end_card_seconds() (≤ end_seconds, never past max_clip_seconds; < 1 s → none) → freeze_tail()
                        (tpad clone + blur/darken, before captions) + end_card_png() overlay + apad; overlay_graph()
                        switches render to -filter_complex (-map [v] -map 0:a?). accent()/handle()/pop_colour() feed covers, quote
                        cards, carousels, post CTAs (fallback CAROUSEL_ACCENT/BRAND_HANDLE); accent_captions → preset
                        active colour. `rev` bumps on burned-in changes; clip.brand_rev → "re-render" hint (never stale).
                        No kit file = off: shorts render exactly as before. Per short: options.watermark / end_card
    sfx.py              Sound design: events(plan, keywords) = whoosh on cuts (removed gap ≥ WHOOSH_MIN_GAP, ≥ 2.5 s
                        apart) + pop on keyword words (≥ 2 s apart, ≤ 6), all OUTPUT time → write_track() pre-mixes
                        them into short_N.sfx.wav (one extra input). Music = data/sounds/music/<file> (-stream_loop,
                        trimmed/faded, loudnorm to MUSIC_LUFS -30, sidechaincompress keyed by the voice ≈ 7-10 dB duck). audio_graph()
                        moves audio into -filter_complex → [aout]; every branch aformat'ed to 48 kHz stereo fltp
                        (sidechaincompress refuses mixed formats). Starter whoosh/pop.wav made by numpy; drop your own
                        (same names, any format) to replace. options.sfx / options.music; SFX_DEFAULT / MUSIC_DEFAULT
    fit.py              where a clip fits: score() = RULES per platform (youtube/instagram/x/linkedin, 1-10 + reasons) from
                        facts(): length, wpm, hook (short / ? / number), judge verdict (current span only), numbers, on-screen
                        share (scenes.json kinds), WORK/LESSON words (LinkedIn), OPINION/LISTING (X), quotable sentence,
                        SWEAR (LinkedIn −3), no-speech. Live: GET /api/jobs/{id}/fit (never stored). explain() = one
                        Gemma call per clip {platform: {fit, why}} (validated, plain(), ≤ WHY_MAX) → Clip.fit
                        (PlatformFit, span-stamped; trim → outdated, rules only); final = mean of rule and model.
                        POST /api/jobs/{id}/fit {clips} (gemma_review; default = approved clips). POST_FIT_MIN (0 = off):
                        produce → generate_all(skip=fit.skip()) leaves those posts out; PostEditor "Write it anyway".
                        FitPanel.jsx (Pick: badges, Why?, Ask Gemma) + FitBadges in Posts; tests: test_platform_fit. Library shorts by caption:
                        hiring/interview clips → LinkedIn 7-8, opinion/list clips → X 8-9, a Hindi ad → LinkedIn 4; the
                        "selling" clip got LinkedIn 2 for its swearing. Gemma: 3.4 s/clip warm, reasons specific
    audience.py         audiences per platform (data/audiences.json, Brand → Audiences, GET/PUT /api/audiences): active, who,
                        wants, notes (≤ 300 chars). block() → content PROMPT {audience_block} ("Your reader on this platform…
                        Speak TO them: never claim to be one of them" — without that line Gemma wrote "As a final-year
                        student…"); generate_all skips inactive platforms; fit.rules(audiences) +1 (+2 for ≥ 3 words) when
                        clip words match who/wants (stem(): suffix strip + 6 letters; STOP / SHORT_STOP keep "first",
                        "people" out, "job" in); fit.score marks inactive (never best); fit.explain prompt gets the profile.
                        Real check (Emma Grede clip, LinkedIn, "final-year engineering students / first job"): fit 6 → 8,
                        the post opens on their interview situation. No profile = the prompts and scores as before
    post_language.py    posts' language per job (Job.post_language auto|english|hinglish|hindi; New job "Posts in", Posts
                        step switch, GET/PUT /api/jobs/{id}/post-language): auto = transcript_info.json language: hi/ur →
                        Hinglish (Hindi when the transcript stays Devanagari), en → CONTENT_LANGUAGE, others by name.
                        INSTRUCTIONS per language in the prompt's Language line; finish() romanises any Devanagari in a
                        Hinglish post (hinglish.to_latin); Post.language → "in English" chip when it differs. norm_tags
                        keeps combining marks (नौकरी was cut to नकर). Existing posts are never rewritten by a switch.
                        hindi_share() (common Hindi words, none that are English too: "the" was counted) < HINGLISH_MIN
                        0.10 → generate_post writes once more with RETRY_NOTE, keeps the more Hinglish one. Full trial
                        (2026-12-06, English-speech podcast): one X post came back plain English (0 %); with the stronger
                        instruction 12/12 real posts 11-38 % (mean ~0.27)
    content_plan.py     whole-video plan (rules on fit.py, no model): make(approved clips) → per platform the clips with fit
                        ≥ GOOD 7 (an active platform with none gets its best ≥ OKAY 5), best first ("post first"); angle
                        = one of content.ANGLES from Facts (list → X thread / IG listicle / LinkedIn framework|mistakes,
                        number → stat_hook / number / data_insight, lesson, opinion → hot_take / contrarian / challenge,
                        on-screen → POV), next-best when one is taken on that platform; extras (carousel, quote card);
                        post missing|planned|other_angle; left_out with why; summary. fit.ORDINAL: a list needs two
                        DIFFERENT ordinals ("my first job… the first day" is not one). GET /api/jobs/{id}/plan;
                        POST .../content/{platform} {angle} writes in that angle (generate_post(angle=); else history).
                        ContentPlan.jsx at the top of Posts ("Write it this way"); tests: test_content_plan
    showcase.py         daily tool post (Projects → Daily tool post, Showcase.jsx, api/showcase.py): app/showcase_starter.json
                        = features (each tied to a docs/guide.md heading → guide_section() = the ONLY facts the model
                        reads), models (model_registry entries; in_app + commercial yes|conditional only: rembg/demucs/
                        retired never featured; facts = role/licence/conditions with code pointers stripped, link = the
                        registry licence_source page), tiers (install commands, each word for word in docs/setup.md —
                        test_showcase) and category moods. next_up(): queued, features first, least recently featured
                        category. write(): one Gemma call (schema, limits cut by _fit, no hype words, voice + audience
                        blocks, own ContentHistory openers in data/showcase/history.json). host_image(): the design's 2x
                        sheet matte, upper 55 %, LivePortrait expression (expressions.warp; YuNet must find the face,
                        else neutral) cached in data/showcase/hosts. render() = 6 slides on carousel.py helpers; caption
                        = model hook/body + facts lines + link only when set + ≤ 5 tags. State data/showcase/catalog.json,
                        files posts/<id>/. Real run 2026-12-07 (Zara host): first post 77 s (Gemma load), then ~8 s
    release_watch.py    Release Watch (Projects → Release Watch, ReleaseWatch.jsx, api/release_watch.py): GPU Uncle's
                        daily AI release one-pager. Research is OUTSIDE the app: Claude Code (.claude/skills/release-
                        watch) or Codex (AGENTS.md) follow docs/release-watch-research.md and write ONE JSON item into
                        data/release_watch/inbox/<id>.json. check(): sources must match app/release_sources.json
                        prefixes (official maker pages only), every stat / detail point / laptop verdict has source +
                        VERBATIM evidence and each number it shows is in that quote; numbers in quote/why/hype/asides/
                        caption must be in some quote; lengths refused, never cut; same title = already covered.
                        unsupported(): a rounded number with a unit ("1M", "35 billion") counts within ROUNDING 5 % of
                        a quoted one; "~3B" for "3.8B" does not. `python -m app.pipeline.release_watch --status |
                        --covered | --backlog | --sources | --shortlist FILE | --check FILE | --review FILE`. Page 1 = the series wireframe (2026-12-07 review): own headline (≤ 48,
                        never "New model alert") + model pill → host WITHOUT a box (mint burst, waist hidden behind the
                        3 number cards, PROPS emoji beside him) + bubble → 3 stats → "The clever bit" (DIAGRAMS drawn by
                        rule, fixed words, "illustration") → Why care? → Hype check (colour = level) | GPU check (navy:
                        need_gb() big = vram_gb stated by the maker, else ceil(params_b TOTAL × bits/8 × OVERHEAD 1.2),
                        labelled an estimate; chips for TIERS 8/12/16/24/48 GB filled when it fits; weights "api" = API
                        ONLY; bits 8/4 need a BITS word (GGUF, FP8…) in some quote; "N GB" card sizes / the computed
                        need are allowed in his lines with the unit only, _drop_gb) → sources + signature. Comic style: cream/navy/yellow/coral/mint,
                        outline 3 / shadow 6, halftone, Impact (data/fonts) else Lato Black. Detail pages: numbered
                        points + source path, host panel + bubble (page aside / signature). Host faces = REACTIONS →
                        expressions.PRESETS or showcase.HOST_FACES (suspicious, unimpressed, confused, sleepy = the
                        worker's "eyes" control). caption = hook/body + gpu_summary() line + sources + ≤ 5 tags. State
                        data/release_watch/state.json, series.json (name, host, tagline, signature, gpu_test)
                        RUN FLOW (user's rules, 2026-12-07): ≤ 1 post a day, ideally every 1-3 days; the user picks the
                        story and approves the facts. cadence() / --status → next research | post_waiting (an item
                        queued/rendered: post or skip it first) | done_today; the agent stops on the last two unless
                        told otherwise. history.json = every post marked posted (_remember on publish / "not posted
                        after all", backfilled from state.json), never deleted with the inbox file; check(history=)
                        refuses the same title (same_title: letters+digits only) or the same main official page
                        (same_url of sources[0]); same maker posted ≤ SAME_MAKER_DAYS ago = warning. Shortlist: agent
                        sweeps every LANES entry (llm agents image_video voice_music embedding_vision local_tools
                        platform), scores by the doc's rubric (0-SCORE_MAX 14), keeps 2-6 → --shortlist FILE
                        (check_candidate: official url, lane, score, ≤ 14 days old, not posted/inboxed/dropped) →
                        candidates.json backlog (score order) → AskUserQuestion (Codex: asks and waits); a candidate whose
                        title reaches the inbox = taken; Drop in the UI. review() / --review FILE = each fact beside
                        its verbatim quote + link, then the voice lines → shown to the user for approval before the
                        hand-over; also "Check facts" per inbox item. UI: cadence banner, Backlog, Posted
    medium_article.py   Release Watch → Medium article (Medium's AI policy: disclose AI help at the start, mostly-AI
                        writing not distributed / not paywalled, AI images captioned): NO model text. Facts = the item's
                        verbatim evidence quotes (distinct source+quote, stat value+label as bold leads, linked); research
                        sentences (points, why, hype, asides, caption) never reused. User writes title + take (≥ MIN_TAKE
                        150 words) + optional run/doubts/try; app adds DISCLOSURE (first paragraph), gpu_summary(), sources,
                        IMAGE_CAPTION for page_1 when drawn. share() = your words vs app headings/labels (quotes and notes
                        apart); copied() = 8-word run from ai_text(); repeats() = take vs earlier takes (3-gram Jaccard >
                        0.35). posts/<id>/medium.json; GET/PUT /api/release-watch/{id}/medium, medium.md; HTML for the
                        clipboard (picture added by hand: Medium can't fetch localhost). MediumArticle in ReleaseWatch.jsx
    voice.py            brand voice: your posts per platform (data/brand_voice.json, all jobs) → voice_block()
                        few-shot examples in PROMPT (≤5 per platform, borrows 2 from others if none); notes → Voice:
    tts.py              🗣 Voice Library (Qwen3-TTS reference cloning, NO training — never call a build "training"):
                        data/voices/<id>/ voice.json (name, description, consent_at, created/updated, builds, dirty) +
                        recordings/rec_N.wav (24 kHz mono, -20 LUFS, trimmed; takes > 20 s split at sentence ends) +
                        prompts/vN.pt + samples/vN.wav. create() needs consent. Every build = a new VERSION (prompt +
                        test sample in ONE worker load; MAX_VERSIONS kept); edits only set dirty. compare() = one
                        load, a prompt per item. migrate(): old voices (prompt.pt, maybe built=None after an edit)
                        → v1. Outliers: each take vs the mean of the OTHER takes; left out when > OUTLIER_GAP 0.015
                        below the profile median (measured: own takes 0.98-0.99, a foreign take 0.948, two different
                        voices 0.945 — a fixed 0.75 cut-off never fired). build = averaged embedding of the kept takes
                        + the best take's audio codes/words as the delivery reference (ICL);
                        speak = generate_voice_clone(voice_clone_prompt=[item]). Runs in its OWN env (clipforge-tts,
                        Python 3.12, scripts/setup_tts.sh) via backend/tts/qwen_worker.py — one process per build/
                        speak, exits → VRAM free; never imported by ClipForge. API /api/voices… (gpu_work: GPU_LOCK +
                        Gemma unloaded, 409 busy); VoiceLab.jsx. Tests fake run_worker / transcribe_many
    history.py          variety engine: least-recently-used angle rotation + recent openers to avoid
                        (persisted in data/content_history.json across jobs)
    carousel.py         Instagram carousel PNGs (1080x1350, Pillow)
    hooks.py            title/hook variants on demand (STYLES: question, bold_claim, number, …) → clip.variants
    cover.py            reel cover short_N.cover.jpg: candidates() scores sampled frames (sharpness × face size ×
                        frontal, never in struck words) → crop 9:16 on the face → text in the IG grid band (240-1680).
                        COVER_STYLE / clip.cover_style "cutout" (default): best frame WITH a face → speaker cut out
                        (white stroke + accent glow) on a blurred brand-tinted frame, text above; no person → frame style
                        YouTube thumbnails for Studio exports: render_thumbnail(style) over STYLES, draw_landscape()
                        1280x720 (title left / bottom / clean) — see the Studio roadmap "Thumbnail variations"
    cutout.py           rembg u2net_human_seg on CPU (~0.6 s, 168 MB in ~/.rembg once; birefnet was killed for memory,
                        isnet kept mic stands/text). Needs a face (face-less frames cut out text cards), keeps ±0.45
                        frame heights around it (touching podcast panels), rejects boxy masks (MAX_FILL). Cached per
                        frame so cover + quote cards cut once. Tests stub `_mask` (conftest): never run rembg in tests
    quote.py            quote cards short_N.quote.png (1:1, X) + .quote45.png (4:5, LinkedIn/IG): pick_quote() = a
                        sentence said in the clip (keywords/hook/number, 6-24 words, struck words excluded — never model
                        text); quote_custom keeps your own line. Credits the source video, not a person
    emoji.py            colour emoji as PNG overlays (libass is monochrome): Noto Color Emoji (OFL) in data/emoji
                        (system font, else downloaded once; no font → no emoji, render unchanged) → png(e, px) cached.
                        caption_events(): one per caption line — typed into the transcript first, else MAP / data/
                        emoji_map.json word (keywords first), ≥ SPACING apart, ≤ MAX; hook_emoji() above the hook card
                        (top layout only). render.place_emoji() mirrors the ASS placement (margins, measured wrap);
                        overlays go after captions/hook, before logo/end card. options.emoji / CAPTION_EMOJI. Tests:
                        conftest blocks _download; test_emoji_crop fakes font_path/_render
    numbers.py          spoken numbers → Num (value, decimals, prefix ₹$€£, suffix % x K M " lakh" " crore", grouping
                        western|indian): digits, English/Hinglish number words, Devanagari digits, magnitudes; skips
                        years, ranges (both halves), fractions, clock times, ordinals, bare numbers < 10. Display keeps
                        how it was said ("2.5 lakh"); Num.text(v) formats count-up frames the same way. find() glues
                        Whisper's space-less pieces first (" 99" ".99" "%" → 99.99%); indices stay on the real words
    inserts.py          motion-graphics cards (template stat_counter). clip.inserts = Insert (SOURCE t, value/prefix/
                        suffix from numbers.py — never model text, label, position auto|upper|lower, approved, custom).
                        candidates() (struck words excluded, unit/size/keyword score) + rule_label(); schedule() =
                        approved only → timing() in OUTPUT time via plan.remap (LEAD before the number, holds to the
                        sentence end, INSERT_MIN/MAX_SECONDS; trimmed-out / struck → none), ≤ INSERTS_MAX, ≥ GAP apart.
                        placement(): above the bottom captions (under middle ones), top in split; box scales with h.
                        suggest(): Gemma sees candidates by id → {id, worth 1-10, label}; < INSERT_MIN_WORTH dropped,
                        number stripped from the label (without_number), label_ok() = every word said in that sentence
                        else rule_label; Gemma failing → rule picks (score ≥ 3). merge() keeps approved/custom cards.
                        produce writing stage (same Gemma load as posts) for clips without inserts_checked
                        (INSERTS_SUGGEST; INSERTS_AUTO approves + marks a rendered short stale); POST
                        /clips/{i}/inserts/suggest (GPU_LOCK, 409, never approves). Transcript word edits drop
                        suggestions on the changed words (forget_changed in mark_stale)
    insert_render.py    InsertSpec (JSON contract, also for a future Blender renderer) → InsertRenderer protocol →
                        RGBA PNG frames cached in inserts/short_N/<hash>/ (hash = spec + renderer name/version; pruned
                        per render). PillowRenderer.stat_counter: count-up (ease-out) + label on a dark card, brand
                        accent, pop-in/fade, held frames hard-linked. render.py: frames input (-framerate) → setpts
                        shift → overlay enable=between (after captions/hook, before emoji/logo); caption emoji hidden
                        while a card shows; pop sfx at its start; a failing card → short without it + render_error.
                        Approved inserts are burned in (edit → stale). Tests fake the renderer (RENDERERS["pillow"])
: loudness 0-100 at 20/s from one chunked ffmpeg PCM pass → waveform.json
    shot_qa.py          automatic shot checks: identity (SSIM to the reference, last frame >= 0.8), motion band per
                        shot kind (frozen / chaotic), scdet jumps inside a shot, eyeline (median YuNet head turn, not
                        gaze), face share under the caption band (caption_band() mirrors presets.placement), loudness
                        + true peak. score_cut(boundaries) → per-shot + overall JSON; `python -m app.pipeline.shot_qa`.
                        Unmeasurable checks report passed None and never fail. Thresholds from the Spare Key review
    caption_layout.py   Script → Short captions off faces: each rendered scene sampled at 2 fps (YuNet, faces ≥ 8 %
                        of the height) → first position in CANDIDATES (bottom → low (landscape only) → top → middle)
                        covering ≤ CAPTION_FACE_MAX of every face, else the least covered. "top"/"low" are internal
                        presets.placement values (not UI options). build_ass(placements=) = a style per moved span;
                        caption_layout.json in the cut → Check shots uses those bands. Landscape captions are scaled
                        √(608/1920) like feed versions. SCRIPT_CAPTIONS_AVOID_FACES. Spare Key close-up: 17.6 % → 1.8 %
                        known= (stories): face boxes from the composed still join the detected ones — YuNet saw Tiko's
                        cartoon face in 1 of 7 frames of Cake Chaos shot 5 and the captions sat on his chin. Kept out
                        of the cut key when None, so older cuts keep their cache
    cast.py             cast bible: app/cast_starter.json = 12 original characters (6 human "photo", 6 animated) with
                        fixed descriptions, Kokoro voice, seed; your characters/edits → data/cast.json. build() = one
                        ComfyUI session: portrait (seed) + full body (seed+1000) on grey → images (first = canonical
                        reference). shot_prompt(ids, action) = style + action + each description word for word;
                        reference(ids) = first portrait for img2img. CLI --build/--sheet/--list. Measured: 24 refs in
                        80 s, but portrait vs full body of the SAME character drift (face, clothing colour, Bolt's
                        whole design): text + seed alone don't hold identity → image-conditioned identity is next
    shots.py            shot spec (plan phase 1): models.Shot = kind (establishing|wide|two_shot|over_shoulder|close_up|
                        reaction|insert), cast ids, speaker (in cast), look (camera|screen_left|screen_right), location,
                        action, render (still|pan_zoom|ltx|footage|lip_sync), reference_image (approved keyframe).
                        StoryboardScene.shot (None = older draft → from_scene() = untyped insert). prompt() = framing +
                        look + action + location inside cast.shot_prompt(); storyboard_jobs uses it for cast shots
                        (+ the portrait as reference). qa_inputs() → score_cut kinds/looks/keyframe references
                        (ScriptShortRequest.shots, excluded from the cut key). check() = unknown cast, empty close-ups,
                        same-side eyelines on a cut between different characters. API /api/cast, /shots/check
    story.py            brief + cast ids → Gemma dialogue (one sentence per line, speaker = cast id) + shot list. write()
                        checks each draft: missing_beats() (the writer model lists the brief's events + ending and
                        whether they happen) and repeats() (a line said twice) → rewrite with that feedback, ≤ 3
                        drafts, keeps the best (Rhyme Time skipped its ending and looped a line); then
                        repaired by rule: lines split with script_lines (indices match narration), eyelines by side
                        (first speaker screen-left looking right), ONE human face per shot (two → over_shoulder of
                        the line's speaker), scene_starts sorted from line 0, ≤ STORY_WORDS. LENGTH: target_seconds()
                        (form seconds | "about N seconds" in the brief | STORY_SECONDS 20); budget() → lines/words in
                        the prompt; estimate_seconds() = Σ(0.70 + 0.157 × words) per line + pauses + lead-in (39
                        Kokoro lines, rmse 0.14 s; "The Cake That Wasn't": 19 short lines = 29 s when asked for 20);
                        a draft over by > 15 % (≥ 3 s) or under by > SHORT_SLACK 1.5 s is rewritten ("add exactly N
                        more lines"; qwen3:8b follows line counts, not word counts: WORDS_PER_LINE 4 = what it writes).
                        Cake drafts went 14.8-17.3 s → 20.1 s for 20 (2026-12-07). TIME: story_job.estimate()
                        (GET /api/stories/estimate, shown under Make the story): rest ~330 s + S2V 413 s per second
                        of talking footage at 8 steps × steps/8 (Cake Chaos / Bolt-Miso / test clip, 12 GB WSL),
                        footage = (seconds − lead-in) × 0.8, LTX 30 s/shot; low/high = ×0.8/×1.3. history() takes
                        medians from timings.json (s2v_s, s2v_footage_s, s2v_steps, ram_gb recorded by _speak).
                        → text, line_voices (cast
                        Kokoro voices), pauses (0.3 s on a speaker change), scene_starts, shots, shots.check problems.
                        POST /api/script-shorts/story. benchmarks/story_e2e.py runs brief → short → Check shots
    face_id.py          cast check for shot QA: YuNet alignCrop + OpenCV SFace (Apache-2.0, data/models, fetched once).
                        cast_match(video, start, end, portraits) → best similarity per human in the shot; passes at
                        CAST_MATCH 0.5 (generated characters reach 0.495 against each other; OpenCV's 0.363 passed a
                        two-shot with Asha's face on both people). shots.portraits(shot); conftest stubs _models
    parallax.py         depth parallax motion ("parallax" SceneMotion): workers/depth_worker.py (Depth Anything V2
                        Small, Apache-2.0 — Base/Large are NC) runs in ComfyUI's venv on CPU (~7 s incl. load) →
                        <still>.depth.png cached; render() = cv2.remap dolly (scale ∝ nearness) + sideways orbit
                        (near and far slide apart) on a cosine cycle, so B-roll loops seamlessly; 192 frames in
                        ~2.4 s. visuals.save falls back to a slow push when depth is unavailable
    kokoro.py           Kokoro presets (CPU, kokoro_onnx in its own venv): 5 English + 4 Hindi (hf_alpha, hf_beta, hm_omega,
                        hm_psi; already in voices-v1.0.bin, added 2026-12-06). language_for(): a Hindi voice reads a
                        Devanagari line with "hi" phonemes and a Latin-letter line with en-us (worker takes a language per
                        item). Whisper read-back of "Arre beta, phone rakho aur khana khao": Devanagari + hi → "are beta
                        phon rakho aur khana khaan"; Latin + hi → garbled ("ina bhi tahi…", espeak spells it)
                        STORIES: story.to_hindi() AFTER write(): Gemma (translator=) rewrites the Hindi-voiced cast's
                        lines in Devanagari (gender from the cast descriptions, other lines as context, one sentence
                        each, "Name:" stripped; a line without Devanagari stays English). Asking the writer itself
                        failed: qwen3:8b ignored it 3 drafts in a row or wrote "क्या बर्बर बर्बर…"; qwen3:8b as
                        translator was word for word ("इंतजार करो" for "Wait"), wrong gender. gemma4 3 s warm.
                        Expressive mode keeps Hindi voices on Kokoro (Chatterbox clones speak English only).
                        The prompt marks each line "Name (to Other)" + Indian address rules (younger → आप to elders):
                        the first real draft (2026-12-06) had Munna say "तू … भूलता" to Dadi; after: आप + feminine
                        verbs. Labels the model copies back ("मुन्ना (दादी से): …") are stripped (_one_sentence).
                        story.same_place(): a shot location "same"/"" = the shot before's (qwen wrote "same" → a
                        second set was drawn). Draft "The Reminder App": 12 min, one set, every check passed, 26.5 s
                        for 20 asked (Hindi lines run longer than their English drafts)
                        Starter cast 2026-12-06: Dadi, Chintu, Munna, Sheru, Mithu (design, Hindi voices; data/cast.json)
    chatterbox.py       expressive narration presets (Chatterbox, MIT, retired research, PerTh watermark): own env
                        (CHATTERBOX_DIR, scripts/setup_chatterbox.sh; torch 2.6 cu124 + transformers 5.2 clash with
                        clipforge-tts; setuptools < 81 for perth). chatterbox:natural / :lively (built-in voice) and
                        chatterbox:<kokoro key> = clone of a cached Kokoro reading (reference()), so dialogue keeps
                        each cast member's voice. Same interface as kokoro.py; _speak/_identity dispatch by prefix
    source_archive.py   finished YouTube jobs can drop source.mp4 (disk): `python -m app.pipeline.source_archive [--apply]`
                        (goes through POST /api/maintenance/archive-sources when the server runs — JobStore keeps jobs
                        in memory). Eligible: done + YouTube link + file not shared with another job (a cache link of
                        its own goes too). Keeps the link, transcript, clips, renders, posts, waveform.json; writes
                        source_archive.json {url, bytes, duration} = the truth (JobStore._load derives
                        Job.source_archived). ensure() re-downloads via ingest_cache.source_for: worker produce/render
                        do it first (Stage.downloading), POST /jobs/{id}/source/restore = worker task "restore"
                        (SourceArchived.jsx button); interactive endpoints 409 with RESTORE_HINT. Real restore: 20 MB
                        in 9.2 s, same size and duration as before
    foley.py            action sounds for stories: match(action) = verb rules ("whisks" → whir, "squints at the whisk"
                        → nothing), ≤ PER_SHOT per shot → cues_for() in OUTPUT time (LEAD after the shot start, never on a
                        line's first syllable, ≥ MIN_GAP, ≤ MAX_CUES, DUCK_DB under speech). Sounds: Kenney CC0 packs in
                        data/sounds/sfx (rpg/impact/interface, License.txt each) + numpy whir/puff/splash + sfx.py whoosh/pop.
                        mix_into() adds them to the room-tone bed (silent bed when room tone is off), peak ≤ PEAK_DBFS.
                        ScriptShortRequest.sound_cues (part of the cut key); story.json sound_cues + sound_off; edit op
                        "sound" {shot, cue, on} = re-cut only; on for a non-rule cue = added by hand (Shot.sounds, first,
                        "+ Add a sound" = foley.CHOOSABLE via GET /api/stories). A coverage continuation (same action as
                        the shot before) plays its rule sounds once. STORY_SOUNDS. Cake Chaos copy: -15.1 LUFS, -5.0 dBTP
    ambient_bed.py      room tone under story shorts (requests with shot specs; SCRIPT_ROOM_TONE): kind_for(location) →
                        room | rain | city | outdoors, numpy-shaped noise (swells, droplets) at -50 / -44 / -42 / -37 dBFS
                        RMS, crossfaded on scene boundaries, seeded → mixed as the ambience input; kinds join the cut key
    animate.py          AI motion = image-to-video from a checked still ("ai-motion" SceneMotion, POST .../broll under
                        gpu_work; story_e2e --motion ltx|wan): LTX 2B (default, ~20 s per 2.7 s shot, end guide 0.3,
                        upscaler + refine, 256x448 → 720x1280) or Wan 2.2 5B GGUF (MOTION_ENGINE=wan, ~225 s/shot,
                        WSL RAM down to 131 MiB — raise .wslconfig memory first). Clips are cast-checked and re-rendered
                        with a new seed (attempts); AI motion clips HOLD their last frame, never loop (_fill_mode)
    explainer.py        whiteboard explainer (the wa1 format, CPU only): story model plans a beat per narration line
                        (heading, 1-3 emoji icons, optional code) → Pillow frames (heading writes on, icons wipe in,
                        code types, drawn marker pen) → MP4 with the levelled narration. python -m app.pipeline.explainer
                        Measured: 33 s DNS explainer in 30 s end to end, -15.9 LUFS
    whiteboard.py       hand-drawn explainer: a generated hand (data/whiteboard/hand.png, tip anchor) draws every beat
                        stroke by stroke (skeleton paths + order_map reveal), handwriting in Patrick Hand, emoji icons
                        outlined then coloured, code with red keywords. explainer.make(renderer=whiteboard.render).
                        explainer_jobs.py: draft_script(topic) + background jobs; API /api/explainers…
                        Section edits: each explainer keeps plan.json (beats, lines, spans, voice, preview id),
                        voice.wav and segments/ (one video per section, key = beat + previous beat + frame count;
                        joined by stream copy, sections timed from their own first frame so moved ones are reused).
                        apply_edit {section, line?, heading/keyword/icons/code/diagram?}: a line is re-recorded with
                        previous_id (one sentence, else 400); plan.json/voice.wav change only after the new mp4 is in.
                        POST /api/explainers/{id}/edit (GPU lock only for a line); ExplainerStudio "Edit sections"
                        BOARDS (2026-12-06): beat.continues = adds to the board before (the reference keeps one board per
                        idea); boards() groups (≤ BOARD_MAX 3; code/diagram and the last beat get their own);
                        layout_board(): heading once, a slot per beat (side by side 16:9, stacked 9:16) = ≤ 2 icons +
                        the beat's heading as a small label; earlier items drawn finished (Board.frame base=), a fade
                        only between boards; section keys add the board + the board before only for grouped beats (old
                        explainers keep their cache). The planner gives each line a BOARD NUMBER (required);
                        plan() sets continues when it equals the line before's. A continues=true boolean was never set
                        by qwen3:8b (0/3 runs); board numbers grouped 4/4 runs (3 + 3 + 2 lines). Chapters skip
                        continuing beats; edit field continues ("Add to the board before")
    diagrams.py         concept diagrams for whiteboard beats (instead of icons): flow (boxes + arrows, vertical on a
                        portrait board), list, table (≤ 4 × 3, pastel header), compare (two titled columns). The planner
                        writes {type, items|columns/rows|left/right} (PROMPT: only steps/parts/comparisons/values, ≤ every
                        other line); validate() trims labels, drops undrawable ones and ANY number the script never says.
                        Each box/arrow/row = one Element (compound(): outline then label), labels share one size
                        (group_size, wrap to two lines), wobbly marker lines, fills fade in after the outline
    lipsync.py          [MuseTalk REMOVED 2026-12-03: superseded by talking.py (S2V); the Stories checkbox is gone, the code
                        stays and setup() reports it missing] opt-in lip-sync (story_e2e --lipsync): MuseTalk 1.5 (MIT)
                        via workers/lipsync_worker.py in the Chatterbox env (+ cv2, torchvision 0.21; MUSETALK_DIR). Crop =
                        the YuNet face box + 8 % chin margin STRETCHED to 256 px (MuseTalk's own preprocessing); the first
                        trial's padded square blurred/darkened the mouth. Mouth/jaw ellipse blended back, unsharp-masked.
                        sync_scene() lip-syncs to that scene's slice of the narration (video-only B-roll). ~26 s per 2-3 s
                        shot, 5.1 GB. Sync accuracy NOT measured properly yet (crude darkness/loudness r 0.33 vs 0.32)
    story_fix.py        story autopilot: after a make and after "final" (StoryJobs._fixed, same GPU turn), shots failing
                        a check a retake changes get ONE retake via edit "regenerate" (motion/jumps/identity → motion;
                        cast/eyeline → image), ≤ STORY_AUTOFIX (2) shots; kept only if the story's failed-check count
                        drops, else story.json/check.json/short.mp4/contact/timings are restored from .before-fix and
                        the rejected still discarded. S2V shots skipped (STORY_AUTOFIX_S2V), drafts retake stills
                        only. needs_you() = what is left (plain text, tried?, one edit + rough minutes; captions over a
                        face on close-up/reaction/over-shoulder → "make it wider") → summary()["needs_you"] →
                        StoryEditor NeedsYou panel + Activity. Older stories get it at startup (_recover backfill).
                        Real check.json files: captions over an S2V face is the only failure seen so far
    story_job.py        the Story flow as ONE function + background queue: make(brief, cast, out, StoryOptions, progress)
                        = write (template + series "previously") → narration FIRST (real line times) → coverage.cover
                        → _stills (best_of; design characters via composite.py with the story's/series' sets) →
                        _motion (animate, LTX default) → _talk (mouth.py for animated speakers, opt-in lip-sync for
                        humans) → score (series theme / template music / suggested) → _finish (Script → Short cut,
                        Check shots, stills relinked, contact sheet) into data/stories/<id>/. story.json keeps every
                        shot's state (images, motion, assets, talk, revisions, prompts, sets, preview_id, music,
                        lines with times, version). edit(out, change) = one change re-makes only what it touches:
                        line (re-record, other takes reused, mouths re-timed) | regenerate {what: image|motion} |
                        shot (re-frame) | cut | delete | add | remove_line (other takes reused, a shot left without
                        a line goes, turn pauses re-set); story.json/stills written only at the end, so a failed
                        edit leaves the story as it was. StoryJobs: one at a time under gpu_work(wait=True), job.json
                        progress; status "editing" during an edit (restart → done + edit_error); a restart mid-make →
                        failed. API /api/stories (POST 202, GET list/one, POST {id}/edit 202, files/{name});
                        StoryStudio.jsx + StoryEditor.jsx ("Stories" in the rail). benchmarks/story_e2e.py = thin CLI
                        TALKING "key" (StoryOptions.talking, edit op talking mode key): S2V only on key_shots() ≤
                        STORY_S2V_KEY_SHOTS (last line's shot, first speaking shot, mood ≠ neutral, longest) —
                        shot_talking(planned, plan, i) decides per shot (s2v | mouth | None); switching re-makes
                        only shots whose mode changes. PLANNED edits: StoryJobs.schedule(id, change, at) →
                        <story>/scheduled.json (NOT job.json: a running edit rewrites job.json); get()/list() attach
                        it as "scheduled"; start_clock() (lifespan) → due() every 30 s queues it once (also after a
                        restart), runner = gpu_work set in create_app. PUT/DELETE /api/stories/{id}/schedule;
                        Activity "Planned"; StoryEditor PlanFinal ("Plan it", default 23:00). CAPTIONS: Hindi
                        stories captioned in Hinglish by default (caption_script(), edit op captions = re-cut only)
                        RESUME: edit() journals every finished S2V / LTX shot in resume.json (key = still, revision,
                        prompt, voice span / length, steps; the clip must still be on disk) as it lands; the same edit
                        run again (record last_edit → POST {id}/edit/retry, "Try again" in StoryEditor) renders only
                        the missing shots. "final" revisions are deterministic (story.json unchanged on failure), so a
                        retry hits the journal; a new revision never matches. Cleared when the edit lands
    coverage.py         shot coverage: an AI clip is ≤ ~3 s (frames_for caps) and a longer scene held its last frame
                        ("Tiny Wings" froze 6 s). cover() splits scenes over footage_seconds(motion) at line starts:
                        speaker changes → close-up of the new speaker; same speaker continues → listener reaction,
                        then a two-shot; one character → close/wide alternating. Same location/action; ≤ MAX_SHOTS
                        sync_speakers() (after opening/closing): every line plays over its own speaker talking or a silent
                        reaction of someone else — "The Cake Race" (2026-12-04) had Bolt's reaction cover Miso's line AND
                        his own reply. story_job.camera_only(): EVERY silent reaction + (painted-mouth mode) a speaker with no
                        mouth mark (Bolt) get parallax: LTX moved listeners' mouths and drew Bolt a toothy mouth
    mouth.py            talking mouths for ANIMATED speakers (CPU): YuNet mouth corners per frame (frontal only: turn
                        ≤ MAX_TURN, mouth below the nose — a profile put "corners" on Zara's cheek), interpolated, ≥
                        TRACK_MIN of frames or the shot is left alone; envelope() = narration loudness inside the
                        speaker's OWN lines (gates), fast attack/slower release, shut 2 frames after a line;
                        open_mouth() = jaw/lower lip remapped down (OPEN_MAX × mouth width) + dark interior with a teeth
                        hint; opens only near real detections (near_found). Clip held to the scene length first.
                        DESIGN characters: CastMember.mouth = [x, y, width] marked once on the portrait
                        (cast_starter.json); composite.compose() reports where it lands in the still (mirroring, two-
                        shots, crowding), story.json mouth_marks; track_patch() follows that patch frame to frame
                        (Tiko, Rook's beak: no face for YuNet) and snaps to YuNet's mouth whenever a frontal face is
                        near (the patch alone drifted to Zara's nose under LTX motion). Run 3: 4/4 speaking shots
    lips.py             QUICK LIPS (talking "mouth" mode, drafts, non-key shots of "key"): LivePortrait on every frame of
                        the motion clip (workers/talk_worker.py, ComfyUI's venv, same install as expressions.py): the
                        frame's own keypoints, LIP keypoints (6 12 14 17 19 20) reset to the still's (frame 0) so the
                        motion model's own mouth moves are undone, then mouth_open = OPEN_MAX 80 × mouth.envelope (the
                        speaker's lines only) + a blink every 2.5-4.5 s → expressions.paste (mask × change gate). Crop =
                        expressions.face_in_still mapped to the clip + mouth.track_patch shift (design mark), else YuNet
                        boxes per frame (human cast: before this they had no talking mouth at all). One worker run per
                        story, batches of 4 (~2.5 GB; 8 = 4.1 GB), ~0.3 s/frame. story_job._talk: lips.key (clip + voice
                        slice + gates + VERSION) → a shot whose key is unchanged keeps its lips (line edits re-run _talk
                        on every shot); worker failure / not installed → _paint (mouth.flap_scene). Replaced the painted
                        mouth after the Reminder App review (2026-12-07): its slot read as a bar under the lips, a 1-2 px
                        line crossed the face (fixed in mouth.open_mouth too), Dadi's mark sat on her chin under LTX's
                        own moving mouth. Trial (data/story-tests/lips-trial): own lips on Munna, Dadi, Tiko's muzzle,
                        Zara; lip-sync proxy (mouth darkness vs voice) r 0.80-0.85 vs −0.08-0.62 raw LTX; Reminder App
                        re-cut 8 shots + Cake Surprise 8 shots in ~2.4 min each, checks as before (Tiko's face is now
                        found by YuNet, so 2 caption overlaps that were "unmeasured" are now measured). Through the API
                        (data/story-tests/lips-trial/results.json): cake draft 9 shots / 387 frames in ~90 s, human cast
                        (Asha + Daniel, face detector) 10 shots / 434 frames ~2.5 min, cake final (LTX) 9 shots ~2.5 min;
                        every check passed (the final's 2 identity flags = Tiko's LTX head turns, 0.83)
    talking.py          voice-driven speaking shots: Wan 2.2 S2V 14B (Q3_K_S GGUF + 4-step lightx2v LoRA at S2V_STEPS 6,
                        cfg 1) in ComfyUI — lips, head, blinks, paws from the voice. Trial (benchmarks/s2v_trial.py, data/
                        story-tests/talking-trial): the painted mouth was 0-42 ms from the voice yet read as out of sync
                        (LTX's own mouth moved too); S2V 20 steps 986 s / 8 steps 341 s / 4 steps 210 s for 1.55 s
                        (4 steps: Zara's mouth barely moved); JoyVASA 30 s but Tiko's muzzle stayed shut. Peak 5.4 GB GPU,
                        10.6 GB RAM → setup() refuses below S2V_MIN_RAM_GB (WSL memory=12GB). voice_for() = the scene's
                        narration with OTHER characters' lines silenced. story_job: talking_mode() (StoryOptions.talking
                        auto|s2v|mouth), _speak() for shots with a speaker, a failed S2V shot → LTX + painted mouth;
                        line/cut edits re-render the S2V shots whose voice changed. TALK_ENGINE=mouth turns it off.
                        Edit op "talking" {mode: s2v|mouth} re-makes every speaking shot in the other mode (stills
                        + silent shots kept; talking_mode() refuses S2V it can't run). StoryEditor TalkingSwitch
                        S2V_TEXT_ENCODER Q3_K_M (3.06 GB) when present, else Wan's Q5 (the Q5 + 14B swapped in 12 GB).
                        Opening wide shots play over coverage.ESTABLISH_SECONDS of silence (pauses[0]) and
                        coverage.opening() cuts to the first speaker's close-up at line 0: scene_starts [0, 0, ...]
                        (script_short allows the first two scenes to share line 0 only after a lead-in)
    identity.py         is it still the same (design) character? DINOv2-small ONNX (Apache-2.0, 88 MB data/models, CPU via
                        onnxruntime — ClipForge has no torch): CLS cosine of each character's crop in sampled frames vs
                        the same crop of the still (composite boxes, mapped through the 3:4 → 9:16 cover crop, to_cover).
                        Calibrated: still vs own encode 1.00, S2V close-ups 0.94-0.96, another animated girl vs Zara
                        0.738, Zara vs Tiko 0.33 — BUT head turns alone scored 0.78-0.82 and freckles / changed goggles
                        still 0.93-0.96: a guard against a changed character, not a judge of fine drift. story_job.
                        _check_identity(): < IDENTITY_MIN 0.75 → one re-render (new seed), the closer take kept;
                        < IDENTITY_CHECK 0.85 → summary "identity_check" flags
    textcheck.py        invented text in a clip (S2V's fake subtitles): PP-OCRv4 text DETECTION (Apache-2.0, det model from
                        the rapidocr-onnxruntime 1.4.4 wheel, data/models/ppocr-v4-det.onnx — the package is not installed:
                        it would replace OpenCV 5 with opencv-python 4) on onnxruntime; RapidOCR's preprocessing; only
                        long thin lines (LINE_ASPECT 5) that the still does not have. new_text(clip, still) → share
    series.py           series = data/series/<id>.json (cast, template, logline, sets, music, episodes). previously()
                        = logline + last PREVIOUSLY episodes' dialogue → writer ("never repeat a plot");
                        add_episode() keeps the FIRST set per place and the first theme (30 s ACE-Step) for every later
                        episode. templates() = app/story_templates.json formats (dialogue, comedy, fable, pov,
                        explainer, bedtime, ad): guidance into story._prompt, look "camera" for talk-to-viewer formats,
                        pause, cast range (API 400 outside it), music prompt. API /api/story-templates, /api/series
    composite.py        DESIGN characters (cast_starter "design": true, style animated3d: Tiko, Zara, Captain Basil,
                        Momo, Rook, Grandma Ines): one full-body sheet on flat grey (FLUX when installed) → colour-key
                        matte() (rembg's human model fails on animals/robots; sheet modelled per row from the left/right
                        edges so the generator's floor band is background; threshold 3× the sheet's edge noise, 10-32 —
                        a fixed 32 lost pastel Momo; contact shadow and sheet seen between the legs dropped, pale face
                        markings kept) → head_crop() (head mass centre, not extremes: Basil's spyglass) → portrait =
                        the head square CUT from the (2x) sheet, no redraw (portrait_from). Shots are composed, never redrawn: ONE set per
                        location for the whole story (FLUX when installed; set_prompt() = environment art, interior/
                        exterior from ambient_bed.kind_for, cast names stripped — at CFG 1 "no people" ADDED people and
                        the character style drew figures; best-of 3 with rembg finding nobody, EMPTY_MAX); close kinds
                        see a CLOSE_ZOOM slice shifted by eyeline with DEPTH_BLUR (set_view) +
                        cut-out placed by LAYOUT[kind] (facing = look; two-shots face each other, sized by
                        CastMember.height, never overlapping) + contact shadow → SDXL pass at HARMONIZE 0.3 →
                        animate.py moves it. Close-ups = a crop of the SAME 2x sheet the wides use (images[2], made by
                        visuals.upscale_existing: Real-ESRGAN x4 → half, no redraw; build_hires(), also at the end of
                        build_designs). Portraits (images[1], thumbnails + mouth marks) are crops of that sheet too: the
                        old img2img 0.3 portrait made close-ups less cute ("Rhyme Time") and aged/roughened photo-made
                        characters (2026-12-04; `python -m app.pipeline.composite --recrop-portraits` re-crops old ones,
                        old files kept). Mattes cached per sheet (_matte_of). story_job routes all-design
                        shots here, and so does Content Studio: storyboard_jobs sends scenes whose shot cast is all
                        design characters to shot_images (sets kept in the draft's image-job record across generations);
                        ScriptVisuals.jsx "Characters in this scene" picker (≤ 2, framing wide/close-up/two-shot, the
                        scene prompt = place + action). Checked through the app: Zara identical in a close-up and a
                        two-shot on one shared bakery set
                        PROPS (Shot.props, ≤ 2): the writer lists objects per shot; story.grounded() keeps one only if
                        an object word is said in the brief/lines/action, fill_props() adds a story prop to a shot whose
                        action names it; coverage shots inherit them. shot_images draws each prop ONCE per story (FLUX,
                        same generate call as the sets) on chroma green (blue for green objects: grey-sheet matte lost a
                        white bowl) → prop_matte (matte minus screen-dominant pixels + despill) → planned["props"]
                        cache → _place_props: feet line between/beside characters in body shots, foreground bottom on
                        the look side in close shots. Trial (props-trial): same bowl in every shot, 149 s of stills
                        HELD props (Shot.held, looks.held): in front of the holder's body at hand height (HELD_*),
                        toward their facing side; states painted on the cut-out BEFORE placing (looks.paint, mirrored
                        with the piece). compose(faces=) → ident → face box (looks.face_box from the mouth mark) →
                        shot_images item "faces" → story.json faces → story_job.known_faces() (identity.to_cover to
                        the 9:16 cut) → ScriptShortRequest.known_faces → caption_layout.plan(known=)
    looks.py            what the story says ON a character and IN their hands, by RULE (no model): state_in(clause) →
                        (flour|mud|paint[_colour]|frosting|chocolate|sauce|jam|soot|wet|snow, face|body) — "pours flour
                        into the bowl" is on no one; held(shot) = HOLD_WORDS verb + a prop's object word within
                        HOLD_REACH → its holder (named before the verb, else the only one). assign() (story_job after
                        expressions, STORY_LOOKS): a state starts at the first shot whose action or LINE puts it on
                        someone ("your nose" in a two-hander = the other one, "my/I'm" = the speaker) and carries
                        forward until an action cleans it (CLEAN_WORDS, clean from the next shot); hand-set looks kept. A state first named where it
                        is wiped off was on them since their first shot / last clean; "Tiko's face" = Tiko; brief_states()
                        when no line/action says one. story.same_props: one phrase per object (same object words);
                        show_ending() re-applies the brief's ending after coverage (holder in the last 2 shots; brief's
                        last sentence when check_brief gives no object; check_brief's ending = {event, object,
                        in_last_lines}, all required: an optional top-level ending_object was skipped and its NAME
                        written as the event on every cake draft, 0/9 → 9/9 grounded; story._field drops echoed names), then fill_props again ("Cake Surprise" 2026-12-07)
                        paint(): seeded per character+state (same marks every shot), only inside the alpha, face =
                        face_box() from the mouth mark (the head square took in Tiko's scarf), eyes excluded (YuNet
                        eyes at 0.62× their distance — cartoon eyes are big; else estimated from the mouth mark),
                        marks at the FACE_SPOTS/BODY_SPOTS that contrast most with the substance (flour vanished on
                        Tiko's white muzzle). Checked by eye on the draft-trial kitchen set: held bowl in the paws,
                        flour / paint / chocolate readable, wet subtle. Shot editor: "On them" per character
                        (CHOOSABLE), "Put down" for a held prop; edit op shot {held, states}
    characters.py       Character Studio, from photos (consent REQUIRED, data/people/<id>/): check_photo, white_balance,
                        describe (vision Gemma), variants = FLUX design_draft → SDXL img2img at DIAL + face/outfit
                        adapters, choose → clean_sheet (rembg) → composite.finish_designs; from_description; delete
                        removes photos, takes and the character. character_studio.py: talking test clip (S2V) +
                        likeness(photo, face_box, take) per take (variants → variant["likeness"]; CharacterStudio shows
                        "face N% · hair differ"): "look" = DINOv2 of the two face crops (take: matte on grey, YuNet face
                        else the head square's face part), "face" = SFace (often None on cartoons), colours = ΔE (Lab
                        median) of skin / hair band / top under the chin (sheet pixels skipped). Stand-in trial
                        (2026-12-05; cast portraits Vikram/Mei/Daniel + the Asha stand-in as "photos", generated people,
                        never a real photo; ~3 min per person): every photo's OWN takes ranked first on look (own
                        0.57-0.78, best other person 0.37-0.61: Mei vs asha-toon 0.61, Vikram vs Daniel's bearded takes
                        0.49), the "most like the photo" take scored highest every time, own colours mostly ΔE < 25
                        (UI flags > 30; asha-toon's top 70 = the known outfit drift). Absolute look is not comparable
                        between people: it compares one person's takes. describe() also returns "holding" (what the
                        photo's hands hold) → person["holding"] → a warning in the studio (the object is not masked)
                        Tasks (background queue, data/characters/tasks). API /api/characters…, /api/people…
    expressions.py      character expressions (Character Studio panel): LivePortrait (MIT code + weights, LIVEPORTRAIT_DIR,
                        scripts/setup_liveportrait.sh) WARPS the design portrait's own pixels from edited face keypoints
                        (its own smile/wink/eyebrow/gaze/lip controls; PRESETS × strength 0.5-1.5) — never redrawn, so
                        eye colour, goggles, glasses stay the design's. face_box = YuNet, else the mouth mark (Tiko) →
                        workers/expression_worker.py in ComfyUI's venv (LD_LIBRARY_PATH dropped: ClipForge's CUDA 12
                        wheels broke its cuDNN) → paste() = LivePortrait's mask × gate() (only where the expression
                        changed the face vs a neutral round trip: untouched lashes/hair keep the sharp original) →
                        data/characters/expressions/<id>/<name>.png, sheet "expressions" + expressions_portrait (UI
                        flags sets made from an older portrait). ~11 s per character (8 expressions), 1.2 GB VRAM.
                        happy/laugh/surprised clear on every character (Tiko too); wink a half-squint on big cartoon
                        eyes; sad/cross SUBTLE. No InsightFace (non-commercial).
                        STORIES: the writer gives each line a mood (story.MOODS, enum; checked on 3 briefs with qwen3:8b:
                        mostly neutral, the emotional lines plausible — "I've got a plan." wink, "I was guarding." angry);
                        story.assign_expressions() AFTER coverage: the speaker makes the line's face, reaction shots
                        react (REACTION), hand-picked faces kept → Shot.expressions. story_job._stills keeps the composed
                        still in base_images and _faces() warps every face in one worker run (face_in_still: YuNet in
                        the composite box, else the mouth mark; < MIN_FACE_PX left alone; speaker = mouth closed,
                        edit_for(speaking=True): S2V / the painted mouth move the lips). Failure → design faces +
                        planned["expression_note"]. Edit op "expression" {shot, cast, name} = same still, new face →
                        motion + talk of that shot only (~2 min for an LTX reaction shot). _with_faces() adds
                        motion_words() to the LTX / S2V prompt: without it LTX's refine closed Tiko's laugh ("silent,
                        listening") within frames; with it he smiles through the shot, but a wide-open laugh softens to
                        a grin and the head-shake blurs the first second. Measured on the Cake Chaos copy
                        (data/story-tests/foley-test, shot 8). So story_job.camera_only(): a silent REACTION shot with
                        an expression gets depth parallax (visuals.save, CPU, push if no depth) instead of LTX, render
                        "pan_zoom" so Check shots uses the reaction band; the face stays exactly the warped one (same
                        edit: 34 s, no GPU, vs 103 s). Speaking shots keep S2V/LTX. STORY_EXPRESSIONS,
                        STORY_REACTION_CAMERA
    model_registry.py   app/model_registry.json: every model/tool, version, measured VRAM, licence + licence_checked
                        (true only with a licence_source). `python -m app.model_registry --check` lists entries blocking
                        monetized use (non-commercial, unknown or unchecked; --app = only what the app runs) and the
                        "conditional" ones with their conditions. All 40 read 2026-12-05 (sources per entry). Blocking
                        in the app: rembg u2net_human_seg (trained on the NON-COMMERCIAL Supervisely Person set: covers,
                        character sheets, outfit refs) and Demucs weights (unstated, optional). Conditional: LTX (free
                        < USD 10M revenue), SDXL-Lightning (OpenRAIL++ use rules), CLIP-ViT-H (card: deployed use out
                        of scope), IPAdapter_plus nodes (GPL-3.0 if bundled). Add an entry with every new model
    export.py           export pack zip (shorts, srt, posts, carousels, titles.csv)
    render.py           plan_cuts + plan_reframe → captions → ffmpeg
                        (fps → sendcmd+crop@track → select → scale/pad → ass; audio: asplit/atrim/concat) + thumbnail
                        Feed versions (ASPECTS): options.aspects / EXTRA_ASPECTS "4:5" → short_N.45.mp4, "1:1" → .11.mp4,
                        same cut plan + sfx track, own _encode(): plan_reframe(size=) (wider crop, 2:1 split panels;
                        face samples cached so detection runs once), captions/hook/end card/logo get height= (PlayResY,
                        margins scaled, text_scale √(h/1920)). A failed feed version never fails the short: left out
                        of clip.formats + render_error. Export pack feed/, library "(4x5)", Publish links, Shorts tabs
                        ENCODER auto (default): video_encoder() = h264_nvenc when a 0.2 s test encode works (once per
                        process), else libx264; an NVENC encode that fails (no free session while S2V runs) is
                        redone with libx264. This machine's .env already forces h264_nvenc
    autopilot.py        auto mode = the autopilot (run_pipeline): prepare asks 2×N candidates → choose() approves the best
                        N COMPLETE (judge ready/trim, trims applied; needs_context/reject never) → fewer when fewer
                        are complete; none → NeedsReview (Worker: job → review, clips kept, not failed) → produce →
                        check_and_fix(): per rendered short loudness/true peak + captions over a face (faces at 2 fps,
                        BOTH positions scored from one scan) → one re-render with the captions moved only when the
                        other position is clear (kept if not worse, else the first version re-rendered) → clip.checks,
                        autopilot.json → Job.autopilot {asked, approved, trimmed, fixed, needs_you} → Workspace banner
                        + Activity "Needs you". No verdicts (judge off / no-speech) → prepare's top N as before.
                        Library shorts (27): bottom captions covered 11 % of a face on 3, middle worse on all 3
                        Speed (auto mode only): judging goes best first and stops at N complete (review_all(enough=);
                        the rest stay unjudged — same choice); the model stays loaded from selection to the posts
                        (prepare(keep_loaded=), run_pipeline unloads on every way out)
    levels.py           every rendered short (render._encode, feed versions + previews too) → SHORTS_LOUDNESS_LUFS
                        -14: EBU R128 measure, then volume=<gain>dB + alimiter (-2.5 dBFS ≈ -1.5 dBTP after AAC) on
                        the AUDIO only (video stream copied, bit-identical), boost ≤ MAX_BOOST 12 dB, left alone
                        within 0.7 dB with safe peaks. Library shorts were -26 to -7 LUFS, peaks to +0.6 dBTP
    orchestrator.py     prepare() → [review in UI] → produce(); render_one(); run_pipeline() = auto mode (autopilot).
                        `Steps` dataclass makes phases injectable (tests use fakes). produce() makes covers in a
                        thread while the model writes posts (renders are done: nobody else uses the face detector)
                        ingest(): a link not yet cached → _overlapped(): the video downloads in a thread while Whisper
                        transcribes download_audio() (ba[ext=m4a] = the stream merged into source.mp4); the
                        transcript then fills the cache entry keyed by the VIDEO digest. 44-min trial: 168 s vs 228 s,
                        7048/7048 words, identical times. Audio path failing → Whisper on the video as before.
                        TRANSCRIBE_WHILE_DOWNLOADING; conftest blocks download_audio (a test once reached YouTube)
    timing.py           where a video job's time goes: Worker._run records each task (ContextVar clock), phase(name)
                        blocks in ingest/prepare/produce/run_pipeline (an inner phase counts once), Ollama's
                        total/load durations as "included" notes → timings.json {kind: {total_s, phases, other_s,
                        included, ok}} + Job.timings → Workspace "Time taken". No recording = no-op (CLI, tests)
  tests/                pytest; FakeLLM in conftest; real-ffmpeg render test
frontend/               React 18 + Vite (JSX, no TS). /api proxied to :8000
  src/components/Workspace.jsx   6-step stepper: Source → Transcript → Pick clips → Shorts → Posts → Publish
  src/components/steps/*.jsx     one file per step; PostEditor.jsx = per-platform editor (used by Posts)
  src/components/InsertEditor.jsx  stat cards per short (Shorts step): PATCH clip {inserts} with the whole list
  src/components/steps/LearnStep.jsx  📚 study notes: click-to-seek, quiz, copy chapters for YouTube, notes.md
  src/util.js                    stepStates()/defaultStep() decide which steps unlock and where a job opens;
                                 timeline maths (timelineWindow/snapTime/moveEdge/waveBars) for Timeline.jsx
scripts/setup_wsl.sh    one-time setup;  scripts/dev.sh  runs API + UI (dev);  scripts/env.sh  shared env
                        (both dev.sh and start.sh source it: conda without ~/.bashrc, nvm, Deno, CUDA libs)
README.md               short user overview; docs/ = guide (per Projects card), setup tiers, configuration,
                        troubleshooting, development. New user-facing features go in docs/guide.md
```

## Commands
- Run both: `bash scripts/dev.sh` → UI http://localhost:5173, API docs http://localhost:8000/docs
- Run as an app: `bash scripts/start.sh` → http://localhost:8000 (or the desktop shortcut: `bash scripts/install_desktop.sh`)
- Tests: `cd backend && python -m pytest -q`
- Tests never touch backend/data: conftest points data_dir/library_dir/broll_dir/watch_dir at a throwaway folder
  AT IMPORT (app/main.py used to run `app = create_app()` when imported — during collection, before any fixture —
  and that app loaded real jobs and let startup recovery write real story records; `app` is now built lazily, the
  redirect stays as a second guard); the session fixture then uses its own
  folder (background threads that outlive a test write there), Library fixes its folder at construction. A leak since 2026-11-23 had
  replaced library/history.json with test jobs; `python -m app.library --recover` rebuilds missing videos from
  each folder's info.md (hooks/keywords/YouTube titles are not in info.md)
- Tests as CI sees them (no local models): `E=$(mktemp -d); COMFYUI_DIR=$E KOKORO_DIR=$E CHATTERBOX_DIR=$E
  LIVEPORTRAIT_DIR=$E MUSETALK_DIR=$E python -m pytest -q`. A test whose result depends on what is installed
  (Kokoro voices, the face adapter → two-shots, FLUX) must pin it with monkeypatch
- Lint: `cd backend && ruff check app tests tts` (`--fix` to autofix)
- After updating ComfyUI or its custom nodes: `cd backend && python -m app.pipeline.comfy --snapshot` then pytest
  (test_comfy names any graph that no longer fits)
- CLI: `cd backend && python -m app.cli "<url>" --clips 3`
- Frontend build check: `cd frontend && npm run build`
- CI: `.github/workflows/ci.yml` runs ruff + pytest (with ffmpeg/fontconfig, no GPU/Ollama) and the frontend build on push/PR

## Job lifecycle (review mode = default)
```
queued → running(prepare: download, transcribe, select 2×N candidates) → review
review: PATCH clips (trim/title/keywords/approve), POST clips (custom from transcript)
POST /produce → running(writing posts for approved clips w/o posts, rendering missing/stale) → done
done: PATCH clip options → stale → POST /clips/{i}/render ; PATCH/POST posts ; status draft→approved→posted
publish: PATCH post {status, url}: posted_at set on → posted (cleared when it goes back); pasting a live url marks it
         posted. History links each posted status to its url. Publish step: per-short file links, one copy button per
         upload-form field (YouTube title/description/tags/pinned comment, one per X thread post)
```
- Edits are refused (409) while queued/running — the worker writes clips at the end and would overwrite.
- Never save a job snapshot taken before slow work (Gemma calls): write through `store.update_clip()` on the
  job as it is now. "New angle" saves while still holding `GPU_LOCK`, and the worker reads the job only
  after acquiring `GPU_LOCK`, so neither can overwrite the other. Deleting a busy job → 409.
- produce() never overwrites existing posts (hand edits survive); only renders clips with no file or `stale`.
- A failed produce/render restores the previous status (review/done) with `error` — never loses edits.
- Server restart mid-produce → job returns to `review` (clips kept); mid-prepare → `failed`. Jobs still waiting
  (queued, no clips — a batch) stay queued: create_app re-submits `store.waiting()` oldest first.
- A waiting job (queued, no clips) can be deleted = removed from the queue; the worker skips a job that's gone.
- `failed` → POST /retry → queued: same folder, so a finished download/transcript is reused (uploads re-run
  from their saved source.mp4; 409 if it's gone). Body `{"topic": ...}` changes the topic first ("" = none).
- Jobs carry `title`/`channel` (batch/Find list → create; else meta.json on the first progress report after
  download; older jobs read meta.json on load, in memory). The Jobs list and workspace header show them.
- UI cache-busting: rendered files are requested with `?v=<clip.version>`.
- Live updates: always save through JobStore (update/update_clip/delete) — that's what wakes the SSE streams;
  a job.json written any other way never reaches the UI. With the stream open, actions don't refetch the list
  (an older fetch could overwrite a newer event).

## Rules / conventions
- **One GPU job at a time.** Worker is single-threaded on purpose; don't add parallel workers.
  Whisper is deleted after transcription and Gemma is unloaded (`keep_alive: 0`) after selection.
- **Clips must be ≤ 59 s** (`max_clip_seconds`). Shorts 1–3 min with any Content ID claim are blocked globally.
- Heavy imports (`faster_whisper`, `yt_dlp`) stay lazy inside functions so tests/API start without GPU.
- Every pipeline step takes an `on_progress(p: float 0..1, msg: str)` callback.
- LLM calls go through the `LLM` protocol so tests use `FakeLLM` — never call Ollama in tests.
- One bad Gemma window must not fail the job (log + skip). Validate every model field.
- Job artifacts live in `backend/data/jobs/<id>/` : source.mp4, transcript.json, candidates.json,
  signals.json (no-speech jobs only — also how the API knows a job is no-speech), waveform.json (Pick timeline), short_N.{mp4,srt,jpg}, job.json.
- File serving only allows names matching `^[\w.\-]+$` (path traversal guard) — keep it.
- Add/adjust tests with every pipeline change; keep `pytest` and `ruff` green.
- **Timelines:** clip.start/end are SOURCE seconds. After jump cuts, captions use OUTPUT time —
  always go through `CutPlan.remap()`; never time captions from source words directly.
- Pauses: Whisper word timings often run straight over pauses (cut_seconds was 0 on real footage), so
  render passes `audio_silences()` (clip-relative quiet runs: speech p90 − SILENCE_DROP_DB, capped at SILENCE_MAX_DB)
  into `plan_cuts(silences=)`, which subtracts them minus pause_padding each side. Needs ~25 dB voice-to-room SNR.
- Jump cuts: `plan_cuts` snaps every cut to the 1/fps frame grid (`snap_to_frames`). Video: `select` with
  half-frame-offset bounds (`video_select_expr`, exactly N frames per segment) + `setpts=N/FPS/TB` after `fps=`.
  Audio: `asplit` → `atrim` → `acrossfade` (or `concat`) on the SAME keeps (`audio_cut_graph`). Crossfades borrow
  `d` from the removed gap after each keep, so output length and A/V sync are unchanged. **Never use `aselect`**: it is a
  silent no-op in FFmpeg 8.0/8.0.1 (Ubuntu 26.04), leaving audio uncut and out of sync. Guarded by
  test_jumpcut_shortens_output_and_keeps_av_in_sync — verified on FFmpeg 4.4, 8.0, 8.0.1, 8.1 and 9.0.
- Anything burned into the mp4 (timing, options, hook, keywords) marks a rendered clip `stale` when edited
  (`burned_in()` in edit_clip); title doesn't.
- Selection changes: run `python -m app.eval <job>` before/after and compare (select_highlights takes
  `prompt=`, `think=` and fills `trace=`; prepare() writes the trace to candidates.json).
- Two-speaker "split": captions (`build_ass(middle=)`, both styles) sit on the seam (y=960) and the
  hook card is bottom-anchored just above it (`build_hook_ass(seam=)`), so neither covers a face.
- Active speaker: compare thumbnails only after alignment (`patch_change`, ±PATCH_MARGIN px) — raw diffs made a
  swaying silent face look like talking. Tune with SPEAKER_* settings; turns < SPEAKER_MIN_TURN are ignored.
- Lead room: `head_turn()` = (nose x − eye midpoint) / eye distance, + = turned toward image-right (checked on real
  footage both ways). `lead_directions()` is −1/0/+1 per sample with a hold; `smooth()` eases the lead offset
  separately from the face position, so a head turn pans even inside the deadzone. Haar has no landmarks → no
  look lead (movement only). Split panels never lead to within 0.6 face heights of the other face's centre.
- Punch-in zoom (`zoom_graph`) runs AFTER select+setpts and scale/pad (output time, enable bounds from each keep's
  frame count) and BEFORE captions, so text never zooms. Only applied when there are cuts.
- **Reframe runs BEFORE jump-cut select** in the filter chain, so its keyframes are source-relative
  (clip.start = 0). If you move it after select, keyframes must be remapped with CutPlan.remap().
- YuNet model downloads once to data/models from media.githubusercontent.com (github.com/raw gives an
  LFS pointer). Any failure → Haar cascade → if <30% of samples have faces → centre crop. Never crash a job.
- **Content Studio:** produce() renders first (each finished short is published to the job via `on_clip`), then
  writes posts (Gemma under `model_lock` = GPU_LOCK), then covers. Only INSERTS_AUTO stat cards run before rendering
  (they're burned in). The Worker's real-produce path holds GPU_LOCK only around Gemma, not the whole render.
  Queueing goes through `JobStore.queue_job(allowed, expected=job)` → QueueConflict (409) on a duplicate/raced request.
  `GPU_LOCK` (jobs.py) serialises jobs and the "new angle" endpoint (409 if busy). Each platform is
  independent: one failing must not drop the others. Never let prompts invent facts — keep the guardrail line. Brand-voice examples are
  about other topics: voice_block() tells the model to copy the voice only, never their facts/phrases — keep that too.
- To add a creative angle: add one entry to `ANGLES[platform]` (label, instruction). To add a platform:
  ANGLES + RULES + SCHEMAS + an `assemble_<platform>` + NAMES + UI tab in PostsPanel.jsx.
- No-speech clips get `options=RenderOptions(jumpcut=False, caption_style="none")` (Whisper hallucinates words on
  music) and `clip.visual` (vision description), which `clip_text()` hands to Content Studio instead of speech.
  Vision is per candidate and may fail (no vision model, bad JSON) → signal score + "Highlight at m:ss". Numbering
  matches dedupe(): sorted by start, index 1..n. LLM.chat_json takes `images=` (bytes; base64 in OllamaClient);
  `capabilities()` (Ollama /api/show) skips vision for text-only models.
- Whisper drops "um/uh" unless prompted; `whisper_initial_prompt` contains fillers on purpose.
- ASS colours are `&HAABBGGRR` (BGR order!). Canvas is PlayRes 1080x1920. `\c` ignores the AA byte and every
  override carries to later words in the line, so `_colour()` emits `\1a&HAA&\c…&` for EVERY word.
- Anything burned in (hook card, captions, carousel PNGs) goes through `fonts.strip_emoji()`: libass/Pillow draw
  colour emoji as empty boxes. Titles and post copy keep emoji.
- Indic scripts (Hindi etc.): caption fonts have no Devanagari → boxes. Every burned-in text picks its font through
  `fonts.font_for(text, family)` (Nirmala UI from Windows, else Noto Sans <Script>, Mangal…); Pillow loads it with
  `fonts.pil_font()` (right face inside .ttc). Fixed Latin UI text ("swipe →") keeps the default font.
- transcript.json is the one source for captions, .srt, posts and the UI: caption fixes edit it (never words copied
  elsewhere). Word edits mark rendered shorts covering the change `stale` (api.deps.Services.mark_stale). Words keep Whisper's
  leading space. Edits need the job editable (409 while busy).
- Text-based cutting: `clip.removed` = struck word ranges in SOURCE seconds (survive trims; ranges outside the clip
  are ignored). A word is struck when its MIDDLE is inside a range (`is_struck`, same rule in CaptionEditor.jsx).
  `_struck_gaps` widens each range over the pause up to the neighbouring kept words (± pause_padding), so a strike
  joins like a jump cut. Struck words are dropped from captions/.srt and from `clip_text()` (posts). Burned in → stale.
- Hook variants (`POST /clips/{i}/hooks`) take GPU_LOCK like "new angle" (409 if busy) and save onto the job as it
  is now; first call after Gemma unloaded waits for the model load (~2 min measured cold, ~3 s warm).
- Covers are made after every render (`orchestrator.cover_for`, never fails a render) and on `POST /clips/{i}/cover`
  {text, t, auto}; text = clip.cover_text → Instagram cover_text → hook. `?v=<clip.cover_version>` busts the cache.
- Tests never download YuNet: conftest stubs `FaceDetector._ensure_model` (Haar) and resets `reframe._detector`.
- Instagram allows 5 hashtags per caption (since Dec 2025): `assemble_instagram` caps at `IG_MAX_HASHTAGS`, counting
  any the model wrote inline.
- candidates.json outcomes: kept | overlap (lost to a higher-scored clip on the same moment) | ranked_out (fine, but
  more candidates than asked for) | too_short | off_topic (topic jobs: relevance < MIN_RELEVANCE) | invalid.
- Sources that fit in a Short (≤ max_clip_seconds, e.g. a 30 s ad): if every Gemma pick is too short, the whole video
  is the clip (`whole_video_clip`, best pick's title/hook; candidates.json "whole_video": true).
- Topics: the Worker passes `topic=` (and `romanize=True`) to prepare/run ONLY when set, so step callables written without
  it still work. A topic with no matches fails the job with "No moments about …" (retry with another topic).
  No-speech jobs only rank by relevance (vision), never drop: their pool comes from signal peaks.
- Captions have no "top" position on purpose: tracked faces sit in the upper half (tested: covered the eyes) and
  the hook card owns the top. The hook card uses the preset's font.

## Environment notes
- Ollama may run in WSL or on Windows. If on Windows, WSL reaches it at `localhost` only with
  mirrored networking (`.wslconfig: networkingMode=mirrored`); otherwise set `OLLAMA_URL=http://<windows-ip>:11434`
  and start Ollama with `OLLAMA_HOST=0.0.0.0`.
- faster-whisper GPU needs cuBLAS (+ cuDNN 9, currently unused by ctranslate2 4.9) — pip wheels. `dev.sh` sets
  LD_LIBRARY_PATH; `transcribe.preload_cuda_wheels()` loads cuBLAS by path so VS Code / CLI work without it.
- Caption fonts: WSL's fontconfig doesn't see Windows fonts. Scanning /mnt/c/Windows/Fonts per render costs
  ~10 s, so fonts.py indexes it once (cache: data/fonts/windows_fonts.tsv) and copies just the needed family.
- yt-dlp needs Deno (JS runtime) + `yt-dlp-ejs` (challenge solver, comes with `yt-dlp[default]` in requirements).
  The 2026.11.24 nightly fixed the player JavaScript crash seen on three NASA videos with the October build.
  See the minimum build in requirements when updating an existing environment.
- Download recovery classifies YouTube rate limits, access errors, and downloader failures. Failed downloads
  can resume with a local file on the same job. The updater tests a staged package before activating it;
  the previous downloader remains available for rollback.
  Bot check → export cookies.txt from browser, set `YTDLP_COOKIES` in backend/.env.
- TTS env (clipforge-tts): qwen-tts pulls torch 2.15+cu132, which SEGFAULTS on CUDA init with this WSL driver
  (592.82) → setup_tts.sh pins torch/torchaudio 2.9 cu128. The worker drops LD_LIBRARY_PATH (ClipForge's CUDA 12
  Whisper wheels must not leak in). Full fine-tuning (finetuning/sft_12hz.py) is all-parameter AdamW: 1.7B needs
  ~14 GB → not on 8 GB; the user chose cloning without training anyway.
- NVENC: `ENCODER=h264_nvenc` only if `ffmpeg -encoders | grep nvenc` shows it.
- Thinking models (gemma4): `think` is per phase — `CONTENT_THINK=false` (~2.5x faster posts, no quality loss
  measured), `SELECT_THINK` unset (gemma4 without reasoning ignores the 20-59 s rule). Only sent when set;
  Ollama returns 400 "does not support thinking" if `true` is sent to e.g. gemma3.
- Highlights context budget: one 10-min window ≈ 6.6k prompt tokens (timestamps tokenise at ~2.6 chars/token),
  and thinking needs ~1.2-1.8k more, so `windows()` also caps chunks at half of `num_ctx`
  (`transcript_char_budget()`). Asked-per-window scales with the request (`clips_per_window()`) so review
  mode really gets 2×N candidates. `done_reason=length` from Ollama → clear "ran out of context" error.

## Done
- [x] v0.1 pipeline, API, UI, CLI
- [x] v0.2 jump cuts (silence + filler removal) and animated karaoke captions with Gemma keywords
- [x] v0.3 face-tracking reframe (virtual cameraman: deadzone, smooth pan, snap on scene cuts)
- [x] v0.4 Content Studio: per-platform posts with rotating creative angles, IG carousels, "new angle",
      export pack
- [x] v0.5 Review pipeline UI: 6-step workspace, approve/trim/add clips, per-clip render options +
      single re-render, inline post editing, draft/approved/posted publish checklist
- [x] v0.6 First real end-to-end run (gemma4 + Whisper on RTX 4060) and hardening:
      - Jobs: DELETE of a busy job → 409; worker thread survives any task error; "new angle" no longer
        overwrites concurrent edits or gets overwritten by a queued produce; failed jobs → POST /retry
        (reuses download/transcript) + Retry button
      - Gemma: candidates scale with the request (real 2×N in review mode); transcript windows capped to half
        of num_ctx so thinking fits; "ran out of context" error; per-phase think (CONTENT_THINK/SELECT_THINK);
        Ollama error text surfaced
      - Content: X hashtags no longer duplicated when the model already wrote them
      - Setup/dev: dev.sh fixed (nvm under `set -u`, no-LTS Node, CUDA lib path from namespace wheels,
        `--timeout-graceful-shutdown` so reload can't hang on stalled video streams); cuBLAS preloaded in-app
        (VS Code / CLI); `yt-dlp[default]` for the YouTube challenge solver; caption fonts from Windows on WSL
      - UI: delete disabled while busy, long errors wrap/clamp, failed stage marked ✕, Publish fits phone width

- [x] **Render and job reliability:** ClipForge publishes shorts as they finish, then generates posts and covers.
      Failed encodes preserve existing exports. Atomic job saves, startup recovery and queue claims protect job
      state. New jobs share cached source media and raw transcripts while keeping their own edits.
- [x] **29. Voice Library:** Qwen3-TTS reference cloning from several recordings, saved voice versions and
      sample playback (`tts.py`). Measured: 1.7B Base peak 4.5 GB VRAM, ~2 s to generate 1 s of speech,
      model load ~20 s warm. On a synthetic test voice, Whisper heard the exact words and speaker similarity
      was 0.99. Hindi is outside its supported languages.
- [x] **31. Replace voice on one short:** start from the clip transcript, edit and regenerate individual
      lines, listen to the assembled voice track, and render captions from the generated speech. The current
      timing mode fits speech to the picture and flags lines that get cut. The dub replaces the source audio.
      Shorts can already mix a separate local music track and duck it under the new voice (`dub.py`, `sfx.py`).
- [x] **31a. Re-voice an uploaded recording:** import audio or video up to 180 seconds, re-speak its transcript
      in a Voice Library voice, and export with the original picture when the input is video (`revoice.py`).
- [x] **Record a video source:** capture screen or webcam plus microphone in the browser, preview it, and
      send it to New Job or Voice Library. Normalize browser containers on import with FFmpeg.
- [x] **Sentence pickups:** synthesize one or up to 20 edited sentences in a shared model load and replace
      just those audio windows in one export. Reject replacements that would require excessive speedup.
- [x] **Script → Short:** enter a script, choose a saved voice version, and order up to six local B-roll assets.
      Render a captioned 720×1280 MP4 plus SRT, with up to 60 seconds of generated narration.
- [x] **Script → Short narration preview and scene timing:** listen before rendering and reuse the exact take.
      Optionally start each subsequent B-roll scene at a selected script line.
- [x] **Script → Short drafts and line retakes:** save and reopen scripts, selected voices, scene choices
      and narration previews locally. Regenerate one line, preserve other audio, and shift later captions
      and scene timing to the new take.
- [x] **Gemma B-roll plans for Script → Short:** describe shortlisted footage from cached thumbnails and
      propose a reviewable scene sequence tied to narration line timings.
- [x] **Generated narration checks:** compare expected spoken text with raw Whisper output, flag likely
      mismatches, and request a review-only Gemma suggestion for a flagged line.
      This uses text-based synthesis at the source timing. The model supplies its own delivery.
- [x] **Narrate selected clips in my voice:** Pick clips applies one saved voice version to approved shorts.
      Keep the transcript wording or ask for a narration rewrite. Review and edit lines, preview the first line
      against the source picture, then generate and activate each selected dub. Create shorts & posts uses the
      activated dubs and captions timed to the generated speech.
- [x] **Background batch narration:** a Worker task continues while the tab is closed. Job events publish per-short
      progress; the retry action only requeues failed shorts. Backend restarts leave interrupted items retryable.
- [x] **Shared model loads and script checks:** one Qwen load and one Whisper alignment load per narration batch.
      The two real v2 baseline excerpts took 72.0 s together vs 121.2 s in separate runs on the RTX 4060.
      The editor flags likely mid-sentence starts and unfinished lines before queueing.
- [x] **Suggested fixes for flagged lines:** nearby transcript and adjacent draft lines inform one proposed
      rewrite. The script changes only on acceptance, and a proposal based on older wording cannot overwrite
      a newer line. A live local Gemma trial completed the tutorial's cut-off line by removing a trailing
      connector and keeping the complete statement.
- [x] **Narration duration controls:** fixed video duration, natural voice pacing, and Smart fitting are
      available in batch narration and per short. Review approximate duration and tempo before generation,
      and optionally set a maximum export duration for Smart mode.
- [x] **Voice pace calibration and batch duration overrides:** completed narration lines calibrate timing
      estimates per saved voice version. A short can override the batch's mode or limit, including on retry.
- [x] **Batch duration review:** see estimated runtimes and speed adjustments before queueing, and request
      a shorter draft for the longest line when the narration is over budget.
- [x] **Pronunciation, speaker assignments, and pace samples:** reusable spoken aliases preserve caption
      spelling. Assign saved voices to manually identified speakers or individual lines. Generate three
      pace samples for a voice version from the Voice Library.
- [x] **Narration comparison and suggested speaker labels:** compare source audio with the generated take
      at the same script line. The A/B panel shows voice and timing details. Review left/right labels
      suggested from visible speaking turns before saving them. Select several script rows to apply
      one speaker label in a single edit.
- [x] **Natural pacing for narration:** an opt-in mode keeps generated speech at full length and slows the picture
      uniformly if it needs more time. The existing source-timing mode remains the default.
- [x] **Retain source ambience:** optional CPU Demucs separation caches the non-vocal stem for a clip range and
      mixes it at low volume beneath the dub. Set `DEMUCS_EXECUTABLE` when Demucs is outside the backend path.
- [x] **Export preview, scene-aware pacing, and ambience level:** render a sample at 360×640 with
      the export settings. Scene-aware pacing retimes indexed cuts around narration cues and applies the same
      timing to separated ambience. The ambience level can be set for the batch or the individual short.
- [x] **Selectable preview range and manual scene anchors:** preview any output start for up to 10 seconds.
      Pair source and narration positions in the Shorts editor. Retiming uses valid manual anchors first and
      fits automatic cuts between them.
- [x] **Preview from a narration line:** open a short export preview around a generated line's output time.
- [x] **Manual local B-roll:** choose up to 12 MP4 cutaways per short and set separate output ranges. Cutaways
      run below captions and branding while preserving the original or dubbed audio mix. Legacy single
      placements remain usable.

## Roadmap (pick up here)
0. [x] Jump-cut polish: 10 ms audio crossfades at cut points (`JUMPCUT_CROSSFADE_MS`); optional 5% punch-in
       on alternate segments (`JUMPCUT_ZOOM` / per-clip `options.zoom`, `zoom_graph`).
1. [x] **Two-speaker layouts** — stacked (`split`; auto when 2 far-apart faces in ≥60% of samples; captions +
       hook on the seam) and follow-the-talker (`speaker`, or auto with TWO_SPEAKER_LAYOUT=speaker).
       [ ] still open: per-speaker tracking for moving cameras / edits that alternate two-shot and close-ups
       (those fall back to face); audio-based tie-break when both mouths move (crosstalk).
1b.[x] Reframe "lead room": crop shifts `REFRAME_LEAD` × crop width toward where the speaker looks (YuNet landmarks)
       or moves (track slope); held `LEAD_HOLD` s so glances don't pan. Also per speaker in split/speaker modes.
2. [x] **Hook overlay** — `clip.hook` as a boxed title card for the first `HOOK_SECONDS` (own `short_N.hook.ass`,
       burned in after captions; per-clip `options.hook`).
3. [x] **No-speech mode** — < 30 wpm → `nospeech.py`: ffmpeg + numpy signals (no librosa/PySceneDetect),
       peak windows snapped to scene cuts, 4 keyframes per candidate to vision Gemma (`images=`).
       [ ] still open: audio-event cues (cheering/laughter/explosions) and beat-synced cut points for music.
4. [x] Caption presets (`presets.py`: classic = CAPTION_* settings, punch/clean/boxed/neon, custom JSON; per-clip
       `options.caption_preset` / `caption_position` bottom|middle; chips with live CSS previews in ShortsStep).
   [x] Emoji per line: PNG overlays from Noto Color Emoji (emoji.py, = item 18).
5. [x] **Re-render / edit** — UI to nudge start/end ±seconds and re-render a single clip (shipped in v0.5).
6. [x] **SSE progress** instead of polling (`/api/events` for the UI, `/api/jobs/{id}/events` per job).
6b.[x] Pick step timeline: waveform (`waveform.py`, cached waveform.json) with drag handles (snap to sentence edges +
       playhead, Alt = free), drag the clip to move it, click to seek; keys A / [ ] / J K (⇧ 1 s) / I O / Space.
7. [x] **Prompt eval** — every job saves `candidates.json` (each pick + outcome: kept/overlap/too_short/invalid);
       `python -m app.eval` compares models × prompts × think on one transcript → report.md + results.json.
8. [x] Content: brand-voice profile (🎙 Brand voice screen: paste up to 5 posts per platform, or take your hand-edited /
       posted ones → few-shot examples in PROMPT; voice notes replace CONTENT_VOICE).
8b.[x] Where this fits (fit.py, 2026-12-05). Next, in order: [x] audience profiles per platform (audience.py,
       2026-12-06), [x] whole-video content plan (content_plan.py, 2026-12-06),
       [ ] manual analytics (paste views/likes → tune fit). Calendar (9) stays low priority.
9. [ ] Content: weekly posting calendar view (spread shorts + posts across days/platforms, .ics export).
10. [x] Whisper detects the spoken language when no language is forced, and optional romanization turns
        Devanagari captions into Latin-script Hinglish.
        [x] Content: per-job post language from the detected language, Hinglish/Hindi prompts (post_language.py).
        [ ] Bilingual captions and reliable spoken Hindi/Hinglish cloning are separate open features.
11. [ ] Auto-publish to own channels (YouTube Data API upload + scheduled publish).

From the review against OpusClip / Vizard / Submagic / Descript / CapCut (Nov 2026). Suggested order: A → C → B → E → K.
Keep it local: no cloud stock/B-roll/TTS APIs.
12. [x] A. Caption editor + custom vocabulary: fix mis-heard words (flows into captions + .srt, marks shorts stale),
        replace-all across the transcript, names/terms passed to Whisper (`hotwords`) for future jobs.
13. [x] C. Prompt-based clipping: optional "topic" on a new job ("salary negotiation") steers the selection prompt.
14. [x] B. Text-based cutting (Descript-style): strike words in the transcript to remove them — extra removed
        ranges into `plan_cuts` (same keep-interval engine as jump cuts).
15. [x] E. Sound design: whoosh on cuts, pop on keywords, background music auto-ducked under speech
        (ffmpeg sidechaincompress) from a local sound folder.
16. [x] K. Reel/Shorts cover image: `cover_text` (already generated) on the best frame (Pillow).
17. [x] D. Reframe override: pick which face to follow (Shorts step); crop keyframes dragged by hand (✋ Adjust crop).
18. [x] F. Colour emoji as PNG overlays (libass is monochrome) + optional auto-emoji per caption line (= roadmap 4).
19. [x] G. Select local B-roll and place it in the short. Optional suggestions rank MP4 file and folder names
        in `BROLL_DIR` (default `data/broll`) using the title, hook, keywords, narration, and indexed scene
        descriptions. The user previews and explicitly attaches a match.
        [x] Add, edit and remove multiple non-overlapping placements per short.
        [ ] Index footage by visual content for libraries with generic filenames.
20. [x] H. Brand kit: logo watermark, end card with CTA, brand colour (covers/quotes/carousels/captions).
21. [x] I. Multi-aspect export: 1:1 and 4:5 alongside 9:16 (own face-tracked crop, captions re-placed).
22. [x] L. Several title/hook variants to choose from.
23. [x] N. Batch: several links / a playlist / a channel / Find-videos picks as a queue of jobs; watched folder.
24. [x] Motion-graphics inserts (stat_counter). [x] phases 1-2: numbers.py, inserts.py, insert_render.py (Pillow),
        render overlay, Clip.inserts via PATCH. [x] 3: Gemma picks + labels (checked on real jobs with gemma4: skips
        ages / "ten years later", keeps 70% / 99%; ~1 s per clip warm). [x] 4: InsertEditor.jsx in the Shorts step
        (count-up preview, label, Show/Suggested, Auto/Top/Low, ±0.2 s, your own card; statText() in util.js mirrors
        numbers.fmt). [ ] later: optional Blender renderer (item 25).
(M = Hinglish/bilingual captions → item 10; O = calendar + auto-publish → items 9 and 11.)

For a later discussion (not planned yet):
25. [ ] Motion graphics with Blender: a BlenderRenderer for 3D / richer card templates behind the same InsertRenderer
        protocol (Windows blender.exe via wslpath; check headless GPU first; templates pinned to one Blender version).
26. [~] Desktop app. [x] Cheap version (2026-12-06, app/ui.py + scripts/start.sh + install_desktop.sh): cold start
        6 s, Stop 4 s + notice. [ ] later: the installable app below. Cheap version first: FastAPI serves frontend/dist (no Vite) + a Windows shortcut that starts the
        backend in WSL and opens `msedge --app=http://localhost:8000`. Installable app for others = Windows-native
        backend (no WSL), installer with GPU check, first-run model downloads, yt-dlp self-update, then a Tauri shell.
27. [x] Optional local ComfyUI image generation under GPU_LOCK using SDXL Lightning. Generate and review images,
        save them as MP4 B-roll with optional pan and zoom, or draft a script and storyboard with Gemma, generate
        its images and create a captioned, line-aligned short with a saved voice.
    - [x] Retry unfinished image batches with lower GPU memory usage, recover the active workspace after reload,
          and offer local Kokoro narration presets alongside trained voices.
    - [x] Prepared a standalone LTX 2B FP8 single-shot trial with local file preflight and timing and memory logs.
    - [x] Ran a shared-model ComfyUI trial with LTX 2B FP8 and FP8 T5 on the RTX 4060. Native nodes and
      dynamic VRAM produced a 448×256, 57-frame DroneAI Lab flyover at 24 fps. The second successful run
      took 23.1 s including startup (13.04 s in ComfyUI), with 7,379 MiB peak GPU-wide memory and
      2,042 MiB minimum available WSL RAM. The first attempt with static offload hit the RAM watchdog.
    - [x] Repeated the 448×256 shared-model test with an overlay-free DroneAI frame and a pan/zoom comparison.
      The 2.375 s result took 26 s including startup and peaked at 7,395 MiB of GPU-wide memory.
    - [ ] Higher resolution, the standalone runner, cover backgrounds and upscaling remain follow-ups.
30. [x] Clip judge + gap detector (judge.py, app.judge_eval), learning mode v1 (learn.py), scene thumbnails
        (scenes/scene_K.jpg, made on request for older indexes). [ ] later: Q&A over a video (BM25 over transcript
        chunks first), search by meaning only if word search falls short (small CPU embedding model).
28. [x] Scene index (from the "Video Intelligence v1" review, Nov 2026) — built, see scenes.py. Slim scope only: scene cuts for every video
        (nospeech.analyse already finds them) → ≤ 1 keyframe per scene / ~20-30 s → vision Gemma description →
        scenes.json (start, end, frame, description, transcript text). Main use: scene lines in the SELECTION prompt
        so visual payoffs (demos, screens, before/after) get picked; then descriptions in transcript search, B-roll
        matching (G), cover / shown-whole hints. Auto-skip vision for single-camera talking heads (few cuts/min, face
        in most samples) so it costs nothing there. ~5 s per frame on gemma4 → ~10-20 min per hour of video
        (estimate). Prove with app.eval on a tutorial-style video before keeping it. Embedding search and video
        Q&A are outside scene index v1 (see item 30). Contact sheet = optional debug view.

### UI roadmap

- [x] **Create entry:** start with a video, re-voice a recording, or make a short from a script.
      Keep study notes as a separate task. Move technical job controls into Advanced settings.
- [x] **One next action after approval:** offer Keep original audio or Use a saved voice in one action
      bar, then show the relevant narration review or export action.
- [x] **Desktop editing workspace:** Projects, Voice Library, and Brand navigation with a collapsible rail.
      Script → Short has a portrait monitor, a scene strip, and one export action. Video jobs group source review,
      short editing, and delivery. Voice and Learn use focused views.
- [x] **Shared source-review player:** use one media element for Source, Transcript and Pick clips, with
      candidate playback, timing and approvals beside it.
- [x] **Compact Projects home and background storyboards:** collapse saved project lists initially, surface the
      latest draft and jobs needing attention, and persist per-scene generation progress with failure-only retries.

### Voice roadmap

- [x] **Initial narration baseline:** saved voice v2 rendered two 13-second real source excerpts (tutorial and
      interview). Synthesis and line timing took 59.7 s and 61.5 s. Whisper read back the tutorial script
      unchanged and differed on one interview word (`lie` / `live`). Export audio and video durations differed
      by less than 0.05 s. The short test windows ended mid-thought. Read-back tests leave delivery and the
      original transcript's accuracy open for listening and review.
- [x] **Initial Whisper Turbo comparison:** two 35-second English interview excerpts ran on the RTX 4060
      with `int8_float16` and the same decoding settings. Small took 1.53 s and 1.33 s, Turbo took 1.15 s
      and 1.48 s after loading. Peak whole-GPU usage was 1,401 MiB and 2,096 MiB. Turbo produced the more
      plausible phrase “role in question” where Small produced “rolling question.” Keep Small as the default
      pending broader accuracy checks.
- [x] **Broader YouTube evaluation:** seven excerpts included an official Stanford transcript check,
      tutorial, interviews, actual Hindi and Hinglish speech, and a music-only interval. Both models matched
      all 20 Stanford reference words after excluding fillers and produced no words on the music interval.
      The Hindi example took 15.89 s with Small and 2.83 s with Turbo. Turbo used about 500 MiB more peak
      whole-GPU memory in this run. Model name and default language settings were kept unchanged.
- [x] **Reference-scored Hinglish evaluation:** scored eight published CoSHE-500 clips (678 reference words).
      With automatic language selection, WER fell from 88.8% (Small) to 68.1% (Turbo). With Hindi forced,
      WER was 93.1% and 66.5%, respectively. Mixed-script scoring kept Devanagari marks and did not
      transliterate. The sample favors an optional Turbo mode for mixed-language jobs, with manual review.
- [x] **Per-job transcription model:** New job, batch, upload, study notes and CLI can select Small or Turbo for
      the source transcript. The Worker preserves the choice across restarts and model choices use different
      transcript cache keys. Turbo can load from `data/models/whisper/large-v3-turbo` inside the ignored local
      data folder. The configured server default on this machine is Small.
- [x] **Full end-to-end trial (2026-12-06, data/story-tests/full-trial-2026-12-06: report.json, log.txt).** Raj Shamani
  × Nikhil Kamath (44 min) through the API in auto mode, 4 shorts: 670 s from link to posts (download 118, Whisper 110,
  scene index 80, selection 138, judge 100, render 48, posts 61, checks 12). Autopilot: 4 of 8 picks complete (all
  "trim", applied), 3 needs_context; every short -14.1 to -14.3 LUFS, -2.1 to -2.4 dBTP, captions clear of faces.
  Fit + Gemma why 40 s for 8 clips; plan "4 X posts (1 thread), 1 Reel, 2 YouTube Shorts, 3 LinkedIn posts"; Write it
  this way 10 s; export pack 106 MB; explainer (Gemma script + render) 78 s. Found and fixed: a "Hinglish" post in
  plain English, explainer lines never grouped onto boards (see post_language.py / whiteboard.py).
- [x] **Real narration-to-export smoke test:** local Gemma repair, saved v2 voice batch, two B-roll matches and
      placements, scene anchor, ranged preview, square export, captions, and ZIP passed in a temporary job.
- [ ] **Broader reference coverage:** add independent checks for proper names and word alignment against
      human timings. Evaluate full `large-v3` only if Turbo keeps missing important words.
- [x] **Audio-based speaker suggestions (2026-12-05, speakers.py):** Chatterbox's VoiceEncoder groups lines by
      voice; face turns name the groups. Calibrated on synthetic voices only (96.5 % for lines ≥ 1 s).
      [ ] Check on a real interview / off-camera dialogue (noise, crosstalk) and tune SAME if needed.
- [x] **Batch narration review filters:** jump to unlabeled lines, flagged script lines, and shorts over duration.
- [x] **Compare timing versions (2026-12-05).** dub.compare_timing(): per scene cut, its output time with automatic
      scene timing (scene_timing(manual=False)) vs with your anchors (output_time() = the same piecewise map as
      render._retime_expression), + which anchors are used. GET /clips/{i}/dub/timing (scene pacing only, 409 else);
      export-preview {timing: automatic} renders the range without anchors as short_N.preview.auto.mp4. SceneAnchors.jsx
      TimingCompare: table + both previews side by side, "Play both". Not yet tried on a real dubbed short.
- [ ] **Other voice ideas.** Spoken hook intros, stills and template cards for Script → Short, lip-sync,
      jump cuts on dubbed clips, and re-voicing longer source videos.
- [x] **31b. Voice conversion that preserves delivery (2026-12-05, convert.py).** ChatterboxVC was already on the
      machine (MIT, same weights as Chatterbox TTS), so OpenVoice V2 / Seed-VC were not needed: Re-voice → 🎭 Keep
      my delivery. Words and timing exact, intonation shape kept with a narrower range (measurements in convert.py).
      [ ] Try it on a real voice (yours, with consent) and on dub clips (needs a clean voice stem: background music
      would be converted too).

For narration, use the quality baseline to pick the next change. Local B-roll can cover mismatched mouth
movements and give the voice room to breathe. Visual indexing (item 19) can follow when file names are too
generic to suggest useful cutaways.
Voice conversion is worth a separate trial if preserving the original delivery matters. Calendar, auto-publish,
desktop packaging, video Q&A, Blender and ComfyUI can wait until the narration workflow is reliable.

### Local model evaluation

- **Machine check:** RTX 4060 Laptop GPU, 8,188 MiB VRAM (6,879 MiB free during the check), 8.7 GiB visible
  system RAM. Evaluate one GPU model at a time. ClipForge normally unloads the language model before Whisper
  or Qwen3-TTS work. Published benchmark figures are estimates for this setup until measured on this machine.
- **Whisper:** the local setup currently uses `small` on CUDA with `int8_float16`. The installed
  faster-whisper recognizes `large-v3-turbo`, and the initial weights-only trial fit on this machine.
  Keep `small` as the default until broader results justify changing it. Use separate fresh transcript
  outputs so job-local edits stay intact.
  Compare word corrections, names, timing, runtime and peak VRAM. The current global Whisper setting also
  affects Voice Library transcription and generated speech alignment, so measure both before switching it.
  [Faster-whisper benchmarks and model loading](https://github.com/SYSTRAN/faster-whisper#benchmark)
- **Qwen3-TTS:** changing Whisper affects recognition and subtitle alignment. The current voice clone
  generates the speech. Its supported languages exclude Hindi. If spoken Hindi/Hinglish is required,
  evaluate a local Hindi-capable cloning model on actual code-switched lines before integrating it.
  [Qwen3-TTS supported languages](https://github.com/QwenLM/Qwen3-TTS#released-models-description-and-download)
- **Demucs:** support is implemented and the executable was absent during this check. Install it in a
  separate environment only if keeping source ambience matters. Try it on CPU on a short sample and
  listen for residual original dialogue before using it across a batch.
  [Demucs setup](docs/setup.md#optional-source-ambience)

### Content Creation Studio backlog

- [x] **Brief to first cut (vertical pilot).** Generate a script and storyboard, reuse theme matches, queue missing images,
  assemble narration and cuts, and optionally generate missing music.
- [x] **Scene revisions.** Revise a scene's opening narration line and reuse unchanged takes when the voice and spoken text
  match. Keep scene visuals and motion editable independently.
- [x] **YouTube upload package.** Review title options, description and source credits, pick a thumbnail frame, and
  download the video, captions, thumbnail and copy together. Verify factual claims before exporting.
- [x] **Landscape explainers.** Add a 16:9 format with up to four minutes of narration, chapter previews and
  timing controls, and checkpoints for prepared chapter footage.
- [x] **Landscape pilot on the RTX 4060.** The five-chapter GPS explainer exported at 1280×720 for 2:15
  with the saved voice and YouTube package. A targeted one-line revision preserved 17 of 18 takes. Moving
  one boundary reused the three unaffected chapter checkpoints. The final 2:17 cut includes one LTX opener.
  A wider performance benchmark remains open.
- [ ] **Research workflow.** Import source material on demand, map evidence to individual claims, and verify links.
- [x] **Scene review workspace.** Review a scene beside the portrait preview, hear and revise its lines, approve takes,
  and audition or restore previous versions with matching wording and voice.
- [x] **Compact review timeline.** Seek across scenes and narration lines and see whether a scene's takes are approved.
- [x] **Full-cut playback and review queue.** Preview the stitched visuals, narration, captions, and music with the
  export renderer. Jump directly to flagged narration or scenes with pending take approvals.
- [x] **Reuse a matching full-cut render for export.** Reuse video and captions from the local preview cache,
  run publishing packaging on the export, and render afresh when settings or inputs change or the cache expires.
- [x] **Finish review desk.** Put the preview and timeline beside the review queue and selected scene, with
  a visible export action and collapsed finishing settings below.
- [x] **Scene-only preview.** Render the selected scene with its final-cut caption and graphics timings and an
  excerpt of the ducked music mix.
- [x] **Full-cut timeline seeking.** Use the rendered scene boundaries to seek the mixed preview and keep the playhead in sync.
- [x] **Local Studio MCP prototype.** Queue a script and storyboard draft through stdio, poll it after reconnecting,
  and list the draft and any exports created in Studio.
- [x] **Editable timeline cuts.** Move a scene start to the playhead and undo or reset manual starts.
- [ ] **Advanced scene editing.** Add independent voice and render-model overrides.
- [x] **Opt-in reference conditioning.** Use the approved still as an SDXL image-to-image input for queued scenes.
- [x] **First visual continuity benchmark.** Three paired satellite shots on the RTX 4060 used the same prompts
  and seeds. Reference pixels preserved the satellite design and setting, with less framing variation.
- [x] **Footage take comparison.** Compare local B-roll takes in Finish and replace one scene while preserving its
  narration and manual start time. The Spare Key pilot pairs a wide shot, speaking close-up and silent reaction.
  The pilot is 4.1 s with one voice and no pauses, and its speaking clips were lip-synced to a different take.
- [x] **Dialogue timing in Script → Short.** `line_voices` (voice for line i: Kokoro preset or saved voice, newest
  version) and `pauses` (seconds before line i, ≤ 5) on ScriptNarrationRequest and drafts. Each voice is loaded once
  for its lines (`_speak` groups). Silence is written by `_join_voice`, so line start/end stay on speech and retakes
  keep pauses. Take reuse compares each line's `line_key`. The fingerprint is unchanged without dialogue fields, so
  older previews keep their IDs. A lead-in stays in scene 0 (`_scene_frames`). ScriptDialogue.jsx and
  util.scriptLines() mirror script_lines(). Footage fill (`_fill_mode`): fits | hold the last frame when
  ≤ HOLD_MAX_SECONDS short | loop (longer gaps and "Generated/AI image" pan/zoom, which loops seamlessly).
- [x] **Local LTX spatial pilot.** The matched LTX 2B upscaler produced a 49-frame 896×512 kitchen shot in 39.7 s
  with 7,641 MiB peak GPU-wide memory. Fine details improved in places, while the reaching hand remained soft.
  That graph decoded the upsampled latent without LTX's second refine pass. `--upscale` now adds it
  (`REFINE_SIGMAS`, `--no-refine` for the old graph). On the wider reaction: 22.5 s, 7,463 MiB peak; much sharper,
  but the refine pass re-draws facial features.
- [x] **End-frame guide (standalone).** `ltx_compare.py` / `local_shot.py --end-guide S` add LTXVAddGuide at
  frame -1 with the reference (+ LTXVCropGuides after each pass). Last-frame SSIM to the reference went from
  0.44–0.48 to 0.83 at 0.3 and 0.91 at 0.8. Motion fell from 3.2–4.6 to 0.4 and 0.1 (0.8 = a still image).
- [x] **Standalone two-take local LTX review.** Render from one approved reference and prompt with two seeds.
  Save a split-screen comparison, reuse finished takes and optionally enhance the selected take.
- [x] **Standalone frame-accurate trimming.** Export a reviewed take or enhanced take using in/out frames.
  The wider Spare Key reaction kept the face in frame and take B yielded a verified 27-frame insert. Both takes
  ignored the eyeline/blink direction (eyes down), and take B's face changes within the insert (frames 0 → 18).
- [x] **Local speaking-shot benchmark.** Compared Wav2Lip and MuseTalk on the same tracked shot and Kokoro audio.
  Both ran on the RTX 4060. Mouth and chin artifacts remain. Runners: scripts/spare_key/lip_sync.py (Wav2Lip,
  external checkout) and benchmarks/track_composite.py + musetalk_proof.py. The MuseTalk face was ~141×176 px and
  skipped its own face parsing, so the result is a harness result. No side-by-side video is saved in data/.
- [x] **Review the wider reaction in the full cut.** scripts/spare_key/full_cut_test.py (13 s two-voice mix kept,
  close-up at its lip-sync offset, insert holds its last frame, scdet report). The timing checks pass; the insert's
  face does not match the adjacent close-ups (the two keyframes draw her as different women).
- [x] **Reaction reference from the close-up.** scripts/spare_key/reaction_reference.py outpaints around the
  untouched close-up panel (prefill + SetLatentNoiseMask 0.9; VAEEncodeForInpaint left grey frames/duplicate heads).
  Unguided LTX still drifted (face ~65 px at 448×256); --end-guide 0.3 held it (SSIM 0.91–0.93). In the full cut,
  identity and eyeline now match. Open: painted room is a café, not the kitchen; a blurred man in the background;
  grade and 2.86× softness.
- [x] **Check shots in Finish.** shot_qa on the cached full cut (POST /api/script-shorts/check-cut, 409 until the
  current cut was played): per scene motion, jumps, faces under captions; loudness + true peak. ShotCheck.jsx.
  Exports level the whole narration once with loudnorm (SCRIPT_LOUDNESS_LUFS -14, TP -1.5) before mixing: the
  pilot went from -22.1 to -15.4 LUFS. A plain gain capped at -1 dBTP stopped at -19.4 (Kokoro peaks).
  backend/benchmarks/briefs.json = the 5 fixed briefs for before/after comparisons.
- [ ] **Finish desk trim and enhancement.** Bring per-take in/out controls and optional local enhancement into
  the existing scene review and carry the approved result through preview and export.
- [ ] **Hosted audio-driven speaking shot.** Standalone comparison harness prepared and tested locally.
  Live evaluation is deferred while the workflow stays local.
- [x] **Cast identity trial (IP-Adapter).** backend/benchmarks/ipadapter_trial.py: 6 cast members x 3 shots (wide
  street, speaking close-up, seated side view), text-only vs IP-Adapter plus-face / plus SDXL (Apache-2.0 tag; ComfyUI
  nodes cubiq/ComfyUI_IPAdapter_plus, GPL-3.0; comfy.server(custom_nodes=True)), human faces scored with OpenCV SFace
  (Apache-2.0; same person ≥ 0.363) plus face height as a framing check. Text only: SFace 0.44, 7/9 same person. Adapter
  from step 0 (0.7 / 0.6): 0.64-0.65, 9/9, but every shot collapses into the frontal portrait (street face height 0.11 →
  0.28-0.40; animated shots copy the grey studio background). Start at 0.25 (face 0.7): 0.57, 9/9, framing kept (street
  0.15, kitchen 0.29, cafe 0.26). Limits: full-body faces are too small to gain (Asha street 0.36 → 0.38); expressions
  drift toward the portrait's; animated designs (Bolt, Nori) are NOT held at a late start (design is set in the first
  Lightning step). ~7.5 s per adapter image vs 4.7 text, peak 7.66 GB GPU-wide.
  [x] Human cast shots in storyboard jobs: VisualPrompt.identity_image = first human's portrait → IPAdapterAdvanced
  (CAST_IDENTITY / _WEIGHT 0.7 / _START 0.25; ComfyUI loads custom nodes only for such a batch; missing setup →
  prompt only; scripts/setup_cast_identity.sh). Cast shots never img2img from the portrait. [ ] animated cast via 3D assets (Quaternius CC0,
  Blender path) or a per-character LoRA; [ ] a face pass for wide shots.
- [x] **Story test, brief → short (2026-12-02).** benchmarks/story_e2e.py, "Asha catches Kabir reusing passwords":
  run 1 (6 shots, 14.3 s): singles held identity, but two-shots put Asha's face on both people / a stranger, and
  3 of 4 singles faced the wrong way → face adapter only for ONE human per shot, story turns two-person shots into
  over-the-shoulder singles, shots.match_eyeline mirrors a still whose head turns the wrong way (storyboard jobs too).
  Run 3: 5 singles, 17.8 s, cast check 0.55-0.71 on every shot, ~95 s brief → checked cut (Gemma 15 s, 5 images
  58 s, narration 11 s, cut 3 s, check 6 s). Open: frontal faces (turn ≈ 0) cannot be mirrored → best-of-N regenerate;
  dialogue reads stiff ("a serious digital mistake"). [x] Best-of-N (SHOT_ATTEMPTS 3): visuals.generate(judge=,
  attempts=) regenerates a shot in the same ComfyUI session (seed + 7919k) until shots.judge passes (mirror, cast face
  ≥ 0.5 on the still AS SHOWN — 9:16 crop at 720x1280 —, head turn ≥ LOOK_MIN toward the planned side; a face shot
  with no face fails), else keeps the best score. Run 4: 2 of 6 shots retried (frontal Asha → turned), but the
  video check still failed one: SFace on one face moved 0.554 (3:4 still) → 0.505 (crop) → 0.404 (720x1280), so
  the judge now scores the output geometry. Run 5: all 5 shots pass every check first time, 17.2 s, ~94 s total.
  Not measured: clothing drift (face adapter holds faces only), "over_shoulder" stills show no shoulder. Also fixed: levelled narration resampled back to 24 kHz
  overshot to 0 dBTP → 48 kHz + alimiter (-2.5 dBFS): 12 narrations -1.8 to -2.5 dBTP after AAC.
- [x] **Story writer model (2026-12-02).** benchmarks/story_llm_compare.py, 3 briefs (password, cat vs fox pizza,
  father/daughter spare key), thinking off, same story.py prompt: qwen3:8b wrote natural lines with subtext ("I didn't
  come back to stay, Dad." / "Then why did you bring the key?"), gemma4 e4b stiff padded ones ("I will definitely
  start using a proper manager"), qwen3.5:4b logic slips. 4-7 s per story warm for all. STORY_MODEL=qwen3:8b (all
  three were already in Ollama), Gemma if it is not installed; a story under MIN_WORDS 38 (~15 s) is asked for once more.
- [x] **Quality options measured (2026-12-02), all off by default unless noted.** Inventory first: qwen3:8b, the
  LTX T5 fp8 (shared with FLUX via a symlink) and GFPGAN v1.4 (Windows, unused) were already on the machine.
  - Images (benchmarks/image_model_compare.py, 4 prompts): SDXL Lightning 2.3 s/image; FLUX.1-schnell Q4_K_S GGUF
    ~31 s, peak 7.4 GB, WSL MemAvailable down to 643 MiB. FLUX follows prompts far better (key ON the table, the
    message IN the bottle, a scene not a framed poster) but runs darker and once drew a fake watermark. IMAGE_MODEL=flux
    uses it for stills without a cast face (the face adapter is SDXL-only). IMAGE_UPSCALE: Real-ESRGAN x4 → half =
    2x stills, +8 s each, visibly finer hair/fabric.
  - Voice (benchmarks/voice_delivery_compare.py, 6 emotional lines): pitch variation Kokoro 3.0 st, Chatterbox 0.5
    5.1 st (Whisper read-back 100 %), 0.9 4.2 st with one garbled word → presets stop at 0.7.
  - Story run 6 (--expressive --motion parallax --upscale): every check passes, 15.9 s, 3.8 min total (narration
    81 s incl. Chatterbox load + reference readings, images 91 s, parallax 31 s) vs ~1.5 min plain.
- [x] **Disk use (2026-12-02).** ~25 GB reclaimed with no feature lost: download caches, the unused Qwen3-TTS
  0.6B CustomVoice, Blender archives + the broken WSL-unpacked Windows copy, the trial-only IP-Adapter plus model, and
  ~/.local/share/clipforge-ltx-trial (never run; its 18 GB fp32 PixArt T5 was the only unshared part — the ComfyUI LTX
  path uses ai-models/ltx-video-2b). Growth stops: best-of-N deletes rejected takes and pre-mirror originals
  (visuals.discard); benchmarks hard-link stills instead of copying; `python benchmarks/prune.py [--apply]` keeps
  results/sheets/cuts/wavs only. Blender moved to C:\Tools\blender-4.5.3-windows-x64 (+ Linux copy in
  ~/.local/share/blender); the scripts find it without CAST_BLENDER / WALKIES_BLENDER. Sources of 7 finished
  YouTube jobs archived: 1.67 GB (source_archive.py).
- [x] **Footprint pass 2 (2026-12-03).** 20 GB freed inside WSL (188 → 168 GB) + 0.46 GB on C:: the JoyVASA trial
  (12 GB; its venv's packages were hard-linked from ~/.cache/uv, so `uv cache clean` freed the last 8.2 GB), MuseTalk
  (3.7 GB), the 3D Blender route (Linux + Windows copies, Quaternius assets), MedGemma (Ollama, 4.1 GB). Kept on
  purpose: qwen3.5:4b + qwen2.5vl:3b (the diagram-qa-factory project uses them), Wan 2.2 5B, Chatterbox. Not worth
  deleting: the ComfyUI uv-cache (6.8 GB, all but 0.08 GB hard-linked into its venv) and the Hugging Face shared blobs
  (Whisper small + Chatterbox, in use). The WSL disk file on C: (213 GB) only shrinks after compaction from Windows.
- [x] **Gap-closing pass vs the WhatsApp samples (2026-12-03).** Writing: subtext rules + 2-14-word lines, markdown
  stripped. Sound: ambient_bed.py room tone per scene + optional ACE-Step score (story_e2e --music). Two-shots: per-face
  pass (visuals._refine_faces: 1024 px crop, masked repaint from the portrait, IP-Adapter weight 1.0, denoise 0.7 —
  0.8 = 0.7 on Lightning) with faces matched to characters by face + clothing colour (face_id.assign; screen side
  swapped faces once). Real two-shots: 0.31-0.39 → 0.49-0.71; one of two passed in 3 attempts (profiles score low),
  clothing can still drift. Motion: animate.py (LTX default, Wan opt-in). Explainer: explainer.py. Lip-sync: MuseTalk
  trial failed on quality (workers/lipsync_worker.py kept as an experiment). Story run 7 (LTX, two-shots, room tone,
  score): every shot moves, 11 s; two two-shot clips lost a face to 0.48 → animate_many retries per clip.
- [x] **Outfits, story length, lip-sync (2026-12-03).** Outfits drifted (torso colour often as far from the character's own
  portrait as from another's) because portraits didn't match their text (Asha: beige coat vs "kurta") and text alone
  doesn't hold clothes. `cast --describe` rewrites human descriptions from the portraits (vision Gemma); IP-Adapter plus
  (CAST_OUTFIT_WEIGHT 0.8, start 0.25) chained after the face adapter, fed cast.outfit_reference() = the character cut
  out (rembg) on grey — the full portrait dragged its outdoor background into kitchen shots. Torso a*b* distance median
  14.5 → 6.7 on 8 shots. Story: 0.5 s turn pauses, 45-word floor, 2 retries → run 9 15.2 s (35 words; qwen still
  writes short). Run 9 (all on): every shot passes the cast check incl. a moving two-shot; outfits hold in singles,
  two-shots still swap colours (no outfit adapter in the per-face pass).
- [x] **Framework pass (2026-12-03).** Stories are an app job (story_job.py, Stories screen) instead of a benchmark
  script; benchmarks/regression.py runs briefs.json (now with a cast per brief) through the same code into
  data/regression/<run>/results.md and flags briefs with more failed checks than the previous run. New design-sheet
  animated cast (composite.py) for consistent high-quality animation.
- [x] **3D animated cast (CC0)** — [REMOVED 2026-12-03: Blender copies + Quaternius assets deleted, superseded by the
  design characters; the scripts stay]. scripts/cast/render_3d_shot.py + blender_shot.py: Quaternius "RPG Characters" and
  "Animated Human" (OpenGameArt, CC0 License.txt; backend/data/cast_assets/quaternius, not in git) rendered by Windows
  Blender 4.5.3 Eevee (use the Windows-unpacked copy: a WSL-unpacked one has case-sensitive folders, Python fails)
  on a transparent background over a generated location image, with a slow push. Framing from mesh bounds, close-ups
  on the Head bone. 4 s portrait shot ≈ 26 s. Wizard short (3 shots, 11.5 s): identical character in every shot,
  Check shots passes; YuNet finds no face on low-poly characters, so eyeline/caption checks are unmeasured there.
  No mouth animation in these rigs (narration, not dialogue). Universal Base Characters' free tier is behind
  itch.io's JS download flow (not scripted).
- [ ] **Broader visual continuity.** Check more diverse camera changes and recurring episodes.
- [x] **Thumbnail variations (2026-12-05).** studio.thumbnail_options(): the best frames (cover.frame_candidates) ×
  cover.STYLES (portrait bottom|cutout|clean, landscape left|bottom|clean; a cutout with nobody = not shown) →
  POST /api/script-shorts/thumbnails {cut_token | export, text} (CPU, data/script_shorts/_thumbs, last 8 kept) →
  ThumbnailPicker.jsx in Finish → StudioPublishOptions cover_time + cover_style. Landscape exports now get a
  1280x720 thumbnail (cover.draw_landscape; it was a portrait crop). POST /api/script-shorts/{id}/thumbnail re-picks
  a finished export's thumbnail and rebuilds the zip. Not yet looked at by the user on real exports.
- [x] **Repurpose Studio exports (2026-12-05).** Exports keep words.json (the narration's words + lines), aspect,
  scene_times, sources. POST /api/script-shorts/{id}/to-shorts {num_clips, mode} (landscape, or longer than a Short)
  → a job: source.mp4 hard-linked, transcript.json from the script's words (Whisper skipped by restore_transcript),
  meta.json {own: true, sources, chapters, studio_export}; content.context_for(): own → no "Clip from" credit,
  sources under the YouTube description. Selection does not use the chapters yet. Older exports (no words.json)
  are transcribed by Whisper as usual.
- [ ] **Publishing analytics.** Revisit after enough uploads to compare topic, hook, title, and thumbnail performance.

### Animated story quality roadmap (from the user's review of "Rhyme Time", 2026-12-03)

Feedback: the wide-shot characters look cuter than the close-ups, and far and near shots should read as the SAME
character; cute + consistent is the goal. Review (data/story-tests/s2v-story-1, design portrait vs wide vs close-up
still vs S2V frames): the cute look exists in the design sheet and the composed stills, and is lost AFTER them:
  - close-up stills: the SDXL harmonize pass (HARMONIZE 0.3) roughens skin/fur and widened Zara's face; the close-up
    source is a redrawn portrait (img2img 0.3 of the head crop), not the sheet's own pixels
  - S2V close-ups: realistic skin texture (freckles, pores), 480x832 upscaled → softer and less "cartoon"
  - LTX wides: small characters are redrawn (Zara's goggles change, shirt turns light blue)
- [ ] **Cute and consistent far/near.** In order:
  1. [x] Close-ups from the same pixels: the existing sheets upscaled 2x (Real-ESRGAN, 65 s for six; a new FLUX
     render at a larger size would draw a DIFFERENT character), close-ups crop that sheet, no portrait overlay. Mouth
     marks still land. Not yet seen through harmonize + S2V in a real story (items 2-3 next).
  2. [x] Harmonize gently: composite.match_light() (a Lab tint toward the set, 15 % lightness / 10 % colour, plus a
     light wrap on the edges) replaces the SDXL pass (HARMONIZE 0 = off). On Rhyme Time's workshop: 0.3 changed
     Zara's eye colour, ears and face shape; 0.15 her eyes, cheeks and Tiko's expression; the match keeps the design.
  3. [x] Style lock for S2V: S2V copies the texture of its still. Same Zara line at 8 steps: old still + cartoon
     wording ≈ old still (freckles, red blotches); NEW still (2x sheet, light match) + wording = clean, smooth, on
     model, and the mouth moved more (open-share std 0.027 → 0.053, ≈ the 20-step run's 0.048). talking.CARTOON is
     positive wording only: at cfg 1 the negative prompt has no effect. Not tried: 576x1024 (memory).
  4. [x] Wides: LTX's first pass was 256x448 (a ~30 px face, re-drawn by the upscaler + refine). benchmarks/
     wide_motion_trial.py, one new-pipeline two-shot: 256+refine 0.885/0.831 motion 1.55 34 s; no refine blurrier,
     eyes morph; 384+refine 0.958/0.923 motion 0.86 31 s (smaller gestures); 512 single 0.919/0.786. PORTRAIT_LTX is
     now 384x672. With the clean still every setup kept Zara cute — items 1-3 did most of the work.
  5. [x] identity.py + story_job._check_identity (a coarse guard: re-render under 0.75, flag under 0.85). Open: a
     measure of FINE drift (freckles, goggle shape, palette) — DINOv2's global score misses it and punishes pose.
  6. Later: a per-character LoRA from the design sheet (identity + style lock; needs training time on the GPU).
- [x] **Validation run through the app (2026-12-03, "Cake Chaos", POST /api/stories, comedy, Zara + Tiko, LTX + S2V).**
  22.5 s, 10 shots, 7 voice-driven talking shots, identity 0.905-0.979 on every shot (earlier stories 0.80-0.93), no
  re-render needed, Check shots: one caption over a face. Far and near shots read as the same cute characters. Worked:
  comedy format, no repeats, 1.5 s silent opening two-shot then Tiko's close-up on line 0. Problems found:
  - [x] S2V drew fake subtitle-like text (Chinese-looking glyphs) under Tiko in one shot — its training videos carry
    burned-in subtitles and the negative prompt does nothing at cfg 1. textcheck.py (PP-OCRv4 det, ONNX, CPU, ~0.8 s
    per clip) flags text lines the still does not have: on Cake Chaos the bad shot 0.0049, the other nine 0. talking.
    speak_many renders one more take above TEXT_MAX 0.001 and keeps the cleaner one. RapidOCR's own preprocessing
    (mean/std 0.5, shortest side 736, box score 0.5) + a long-thin-line rule were needed: with ImageNet normalisation
    the subtitle was missed and eyes were hit.
  - [ ] Memory: the ComfyUI process holds ~9.8 GB with the 14B S2V (the app itself 21 MB); the Q3 text encoder did
    not prevent swapping: peak swap 6.3 GB, free RAM 375 MB, talking shots 8-26 min instead of 5.5 → 117 min total
    (motion 113). Fix: WSL memory=14GB (of 16), else the Q2_K S2V (9.5 GB, quality cost) — measure.
    Measured 2026-12-05 with memory=14GB: Zara's 2.97 s test line took 1104 s in S2V (1073 s at 12 GB; ~660 s
    expected at 3.7 min/s): WSL swap peaked at 3.1 GB and Windows free RAM fell to 16 MB (9 samples < 300 MB),
    so the 16 GB laptop itself pages. 14 GB alone does not help; next: fewer steps or a smaller S2V model.
    S2V_STEPS 6, same line/seed (data/story-tests/s2v-steps: side_by_side.mp4 + frames.jpg): 759 s per take (8 steps
    1104 s, −31 %); take 1 looks almost identical to 8 steps, but textcheck flagged 0.018 → a second take (866 s), so
    that run took 1625 s. Mouth shapes at 6 steps still clear.
  - [x] Brief ending reversed: the brief ends with Tiko holding the cake; the draft ends on "we'll clean it together"
    and missing_beats passed it. missing_beats now asks for the ENDING on its own (must happen in the last two lines)
    and whether the events are in the brief's order. Not re-run on the GPU yet.
  - [x] The closing two-shot covered Zara's last line: coverage.closing() turns a closing wide over dialogue into the
    speakers' close-ups (its action carried, so the final image stays in the prompt). Not re-run on the GPU yet.
  - [x] Actions are said but not shown: "why's your face white?" while Tiko has no flour on him; no cake in the last
    shot. Stills follow framing/eyeline, not story props or states → expression/pose/prop variants per beat.
    [x] Props (2026-12-05): story objects are drawn once and composed into the stills (composite PROPS).
    [x] States, held props, the brief's ending object (2026-12-05, looks.py): flour/paint/mud… painted on the
    design's own pixels from actions AND lines, carried until cleaned; held props in front of the holder at hand
    height; story.check_brief returns the ending's object → ensure_ending() puts it (the story's own phrase for it)
    in the last shot and "<Name> holds <it>" in its action when the ending has someone holding it. The writer prompt
    now asks actions to say holds and on-character changes. Checked on CPU with real sets/props/designs; NOT yet run
    through a whole story on the GPU. Open: a prop literally gripped by the paw (it sits in front of the body), states
    on photo-made humans (marks tuned on cartoon faces), wet reads subtle.
- [x] **One app, one character pipeline (2026-12-03).** Stories appear in the Projects home (create card "Make an
  animated story", in-progress stories under Continue working, a "Stories · N" list that opens one in the Stories
  screen — App.jsx openStoryId → StoryStudio openId). Content Studio scenes with design characters use composite.py
  like Stories. Open: Studio scenes have no S2V talking shots (narration, no on-screen speaker) and no identity check.
- [x] **Convert the six older animated characters into design characters (2026-12-03).** Nori, Grandpa Ott, Juno, Bolt,
  Pip and Miso are design: true + animated3d in cast_starter.json (descriptions, seeds, voices kept; heights 0.7 / 0.95 /
  0.85 / 0.45 / 0.5 / 0.45). Built in one run (FLUX sheets → matte → portrait → 2x). Every cut-out is clean, Bolt's
  glossy teal and Miso's grey fur on the grey sheet included. Mouth marks: YuNet found Nori and Juno; Ott (moustache
  hides it: YuNet picked the nose), Pip and Miso marked by eye; Bolt has a screen face and no mouth → none (S2V animates
  him from the voice). Composed on a shared kitchen set (two-shots Bolt+Pip, Nori+Miso, Ott close-up, Juno wide) with
  sensible relative sizes. Found on the way: composite._head_box CLAMPED the head square inside the cut-out, so slim
  figures' close-ups were off-centre (Juno 12 %, Ines 17 % of the head square) and the 1x portrait and 2x close-up
  boxes disagreed (2x mattes keep floor-shadow bits that widen the cut-out). The square is now centred on the head even
  past the cut-out's edge; existing mouth marks were shifted to match and checked on close-ups. Not yet: one short
  scene each through Stories.
- [x] **Sound effects for actions (built 2026-12-03, foley.py).** Kenney CC0 packs (281 files, on disk in
  data/sounds/sfx) + numpy-made whir/puff/splash; RULE-based cues from each shot's action (verbs only), not writer free
  text; the Stories shot editor lists each shot's sounds with a checkbox (re-cut only, ~20 s). Re-cut of a Cake Chaos
  copy (data/story-tests/foley-test): whir in the silent lead-in (+5 dB over room tone), the flour puff ducked under
  speech, loudness -15.1 LUFS, true peak -5.0 dBTP. Writer-chosen cues TRIED and dropped (2026-12-04): qwen3:8b with
  the library names as an enum gave quiet actions sounds on two briefs ("points at the vase" → clink, "wipes flour" →
  splash; 1 of 4 picks right) → verb rules + sounds added by hand in the shot editor instead. Open: local text-to-audio
  generation, listening review.
  Original plan: Stories have room tone (ambient_bed) and a score, but no sounds for what happens
  (a whisk whirring, flour puffing, a door, footsteps, a splash, a whoosh on a fast move). Requires: a local SFX
  library with a permissive licence (check what is on disk first; candidates: CC0 packs such as Kenney / Sonniss GDC
  bundles — verify each licence) indexed by name/tags, or local generation (e.g. a text-to-audio model — measure
  quality, VRAM and licence first); the story writer adds sound cues per shot ({sound, line or shot, offset}) from the
  action text, validated against the library's tags (never free text); placement in OUTPUT time on the shot/line
  timeline (like sfx.events), levels under the dialogue (ducked like music), no sound over a spoken word's onset;
  the shot editor can remove/replace a cue; checks: loudness stays within the export target, true peak ≤ -1.5 dBTP.
- [ ] **Talking-shot speed.** ~5.5 min per S2V shot → ~1 h per 20 s story. Options: 6 steps, shorter coverage
  shots, an overnight queue, a JoyVASA draft mode (30 s per shot) to check a story before the slow render.
  [x] 6 steps default. [x] Quick draft (2026-12-05, StoryOptions.draft, UI default on): _draft_options() = parallax
  motion + painted mouths (CPU); coverage still plans footage_seconds(FINAL motion) so the draft has the final shots;
  planned["draft"] = {motion, talking} asked for → edit op "final" re-renders motion + talk for every shot (revisions
  +1 so cached mouths aren't reused), keeps narration/stills/faces/music, links the old short as draft.mp4.
  estimate(draft=True) → minutes (draft) + final_minutes (motion + FINISH_SECONDS 60).
  Real draft (data/story-tests/draft-trial, 15 s "Pancake Flip", Zara + Tiko, no score): 7 min end to end (writing
  42 s, voices 17 s, stills 277 s incl. a new set + 2 props, camera moves + mouths ~70 s, cut + check 13 s), every
  check passed. Found: camera moves dropped their file name, so no mouth was painted (fixed: engine "camera" keeps
  it, identity check skipped); the writer made "a pancake on Tiko's head" a prop (grounded() now drops props naming a
  character). The final render itself (S2V) was not run in this test.
  [ ] **IMPORTANT, next: S2V memory flags trial.** Cake Chaos's S2V shots took 468-1857 s each, while its LTX shots
  took 25-56 s. Motion was 6817 s of the story's ~7050 s. The likely cause is swapping: the 14B model plus its text
  encoder do not fit in WSL's RAM. Try ComfyUI's `--fast-disk`, which streams weights from the NVMe instead of
  holding them in RAM, and `--fast`, the Ada fp8/fp16 paths, which "may reduce quality". Use the same line and seed
  as data/story-tests/s2v-steps. Compare wall time, WSL swap peak, Windows free RAM and frames side by side. Adopt a
  flag in comfy._flags(video=True) only if the frames hold. Also try COMFYUI_SAGE=on in the same trial. SageAttention
  1.0.6 is installed in ComfyUI's venv (scripts/setup_comfyui_sage.sh). Wan's self-attention uses it. LTX never
  does: ComfyUI passes low_precision_attention=False for guided attention, so frames were bit-identical, 53.7 vs
  52.8 s. COMFYUI_EXTRA_FLAGS="--fast-disk" etc. passes the other flags without a code change.
  Trial 1 (2026-12-05, data/story-tests/s2v-flags: *.json with 2 s memory samples, side_by_side.mp4, frames.jpg):
  Zara's test still + line, seed 3302, 6 steps, one take each. base 957 s (small pytest runs at low priority ran
  beside it: may read slow; 759 s in the earlier 6-step run), swap +1.6 GB, Windows free RAM min 32 MB.
  --fast-disk 1039 s, BIT-IDENTICAL output, no less swap → no use here. --fast crashed in KSampler (a shape error on
  the GGUF weights) → unusable. SageAttention 626 s (−35 %), swap +1.4 GB, Windows < 300 MB in 1 sample (vs 9);
  same design, SSIM 0.955 to base, but 20 % less mouth/face motion (mean frame difference in the mouth box 4.05 vs
  5.04; mouth-opening variation 0.016 vs 0.018) — one seed only. Not adopted yet: needs a clean base re-run and a
  second seed/character before COMFYUI_SAGE goes on for S2V.
  [x] Trial 2 (2026-12-06, same folder: zara-base, tiko-base/sage, tiko-compare.json, tiko-frames.jpg): Zara base
  re-run BIT-IDENTICAL to the first base (output deterministic; its time 1813 s vs 957 s = swap, 4.2 GB growth, so
  times here are swap-bound). Tiko (another seed/character): base 1660 s, Sage 1236 s (−26 %), same design, no
  invented text either way, mouth motion equal (11.99 vs 11.92), opening variation higher (0.034 vs 0.029).
  → COMFYUI_SAGE default "video": Sage in video sessions only (S2V gains, LTX unaffected; SDXL/FLUX stills untested
  with it, so they keep the default attention). Memory is still the real bottleneck (swap +1.7-4.2 GB per take).
- [ ] **Captions over faces** still fail on one shot in ~8 (11 %): S2V close-ups move the head more than stills.
  Re-reading every story's check.json (2026-12-05): the only real failure left is Cake Chaos shot 5 (0.099), cut
  before caption_layout existed, where YuNet finds Tiko's face in 1 of 7 frames. [x] Known face boxes from the
  composed stills now join the detected ones (caption_layout known=). Not re-run on a GPU story yet.

### Characters from photos (user request, 2026-12-03; built 2026-12-03 — characters.py, character_studio.py)

Goal: turn the user's photos of real people into animated design characters whose FACE and BODY stay recognisably that
person, then write stories with them. Expected similarity: kept well — hair style/colour, skin tone, glasses, beard,
outfit + colours, overall build; kept partly — face shape and features (the cute style enlarges eyes, softens faces);
not kept — photographic likeness, real proportions (bigger heads). "Clearly that person, as an animated character".
Feasible with what is installed: rembg, SDXL Lightning + IP-Adapter plus-face / plus (Apache-2.0), FLUX schnell, vision
Gemma (cast --describe), and the whole design-character pipeline (composite.py, 2x sheets, S2V, identity check).
- [x] **Built (2026-12-03), tested on a GENERATED stand-in (cast Asha's two stills), never a real person's photo.**
  Character Studio = "Characters" in the rail + "Create a character" on the Projects home (CharacterStudio.jsx):
  - From a description: name, look, voice, height → characters.from_description → composite.build_designs (~1-2 min)
  - From photos: name + 1-5 photos + a REQUIRED consent tick (POST /api/people 400 without it; consent_at stored) →
    check_photo per photo (face found, size ≥ MIN_FACE, head turn ≤ MAX_TURN, sharpness, more than one person; kind
    face / upper / body; warnings shown under each photo) → photos white-balanced 0.7 toward neutral when used →
    "Describe from the photos" (vision Gemma, ~15-21 s, editable) → "Make three takes" → pick + name + voice + height →
    design character. Deleting the person deletes photos, takes and the character.
  - Takes, two passes (the one-pass plan failed): photo img2img + face adapter at 0.5/0.6/0.7 stayed a PHOTOGRAPH every
    time, on a textured background. Now pass 1 = design_draft(): FLUX draws the description as an animated design on
    the grey sheet; pass 2 = SDXL img2img of that draft at DIAL (0.3, 0.4, 0.5) with IP-Adapter plus-face on the face
    photo + the outfit adapter on the body cut-out (sheet_source). Stand-in: the draft was cute and on-sheet; the dial
    stepped cartoon → photo; 0.65 was a photograph again (so the dial stops at 0.5). ~105 s for the three takes.
  - choose(): clean_sheet() cuts the take out with rembg (human seg: these are people) onto a perfectly flat sheet —
    the take's floor shadow/haze otherwise stayed in the colour-key matte — then composite.finish_designs (portrait,
    2x sheet, YuNet mouth mark). ~50 s. The stand-in's mouth mark landed on her mouth in a composed close-up.
  - Description prompt: labelled phrases in a fixed order with neutral examples. With examples taken from the cast
    the model copied them word for word; without, it wrote "fair skin" for an olive-skinned stand-in → the
    description is always shown for editing before the takes.
  - Talking test clip (first app run 2026-12-04: Zara on model, mouth moving with the line, no invented text; 1073 s
    with 12 GB WSL RAM — S2V swapped, ~5 min measured with more free RAM; S2V clips are video only, so the line is
    muxed in → data/characters/<id>.test-clip.mp4) per design character (character_studio.test_clip: close-up on a
    plain set + one line in its voice
    → Wan S2V; POST /api/characters/{id}/test-clip, ~5 min). Studio steps run as background Tasks (one at a time,
    data/characters/tasks, a restart marks them failed; one step per character at a time → 409).
  - Dropped after measuring (see character_studio.py): expression sheets and a turnaround via Lightning img2img — near-
    identical faces at 0.45/0.6, no turn at 0.6/0.75. Need a masked face repaint or an instruction-editing model.
  Masked face repaint TRIED (2026-12-04, data/story-tests/expressions-trial: sheets + scripts): mask over eyes/brows/
  mouth on the portrait (YuNet, else the mouth mark). SDXL Lightning 0.75/0.9: "happy" works (big smile, hair and
  outline kept), surprised/sad barely show, Tiko's brown eyes turned green; zoomed crop + weighted words at 0.9/1.0:
  the photo stand-in smiles, but Tiko was redesigned (a visor) and Zara's eyes mismatched; FLUX schnell 0.8 = no
  expression, 0.95 = the expression but a tiny new character painted INSIDE the mask. Neither is an inpaint model, so
  the context is not respected. Next only with an instruction-editing model (FLUX Kontext dev = non-commercial;
  Qwen-Image-Edit Apache-2.0 but 20B: likely too big for 8 GB VRAM + 12 GB RAM) — not installed, not downloaded.
  [x] LivePortrait instead (2026-12-04, data/story-tests/liveportrait-trial: results.md, zoom sheets): warps, never
  redraws → DINOv2 ≥ 0.987 on 35 edits (5 characters x 7) vs SDXL 0.90 / FLUX 0.54; happy/laugh/surprised clear on
  all, sad/angry slight. Built as the Expressions panel (expressions.py) and in Stories (line moods → shot faces,
  "Face:" menu per character in the shot editor). Reaction shots with a face use camera-only motion (parallax: the
  exact face kept). Open: speaking shots — LTX/S2V soften open-mouth faces; sad/angry need a drawing model.
  Open: a held object in the photo is only warned about (not masked); [x] the aging/roughening portrait
  (2026-12-04: portraits are now crops of the 2x sheet, all 12 design characters re-cropped, mouth marks checked); the similarity scores of item 6; a real trial with
  the user's own photos (with consent) and a two-person scene through Stories.
- [ ] **1. Consent + people.** A person record per real person (name, photos, consent_at — like tts.create's voice
  consent); no character is built without recorded consent; only people who agreed, never public figures; photos and
  characters stay local; deleting the person deletes their photos, sheets and stills.
- [ ] **2. Photo intake.** Upload 1-5 photos per person (front face + full body ideal); checks: one person per photo
  (YuNet face count, rembg human mask), face large enough (≥ 8 % of the height), not blurred, frontal enough (head turn
  ≤ 0.3); a full-body photo optional (without one the body is invented from the description). Photos normalised
  (orientation from EXIF, size) and stored under data/people/<id>/. From the user's example photo (waist-up, seated,
  holding a glass, restaurant): keep only the main person (largest figure with the face; others in the background
  dropped); a held object (glass, phone) must be masked and repainted as an empty relaxed hand, or it becomes part of
  the permanent design; correct a warm/cool colour cast toward neutral before building (skin + clothing colours);
  a big graphic print on clothing may be simplified — a choice on the likeness dial; waist-up photos → legs, stance
  and shoes come from the description (ask for a full-body standing photo, same outfit, plain light).
- [ ] **3. Describe.** Vision Gemma writes the stable traits from the photos (hair, skin tone, glasses, facial hair,
  build, clothing + colours), editable by the user before building — the character's description, as for the cast.
- [ ] **4. Build the design sheet.** Cut the person out (rembg u2net_human_seg) → full body on the flat grey sheet
  (SHEET) in a relaxed standing pose → SDXL img2img in the animated3d style with: the photo's own pixels as the source
  (denoise ~0.5-0.7 = the likeness/cuteness dial), IP-Adapter plus-face fed the face photo (weight ~0.6-0.8, start
  ~0.25 as measured for the human cast), IP-Adapter plus fed the outfit cut-out, and the description in the prompt.
  No full-body photo → generate the body from the description, face adapter for the head. Best-of-N with a judge
  (one person, full body visible, flat background, face similarity to the photo), then composite.build_hires (2x).
  FLUX has no face adapter: use it only if the SDXL result is too weak (measure first).
- [ ] **5. Likeness dial + review.** 3 variants per person (closer to the photo ↔ cuter), shown side by side with the
  photo; the user picks one, which becomes the design (seed + settings stored so a rebuild reproduces it).
- [x] **6. Similarity measurement** (2026-12-05: characters.likeness, stand-in calibration above). SFace (face_id) is calibrated on real faces and weak on cartoons; score each
  variant with SFace photo↔cartoon face AND identity.py (DINOv2) on the head crop, plus colour distance of hair/skin/
  outfit regions; calibrate on the trial (what score a "recognisable" variant gets) before using it as a gate.
- [ ] **7. Becomes a design character.** CastMember(design=True, kind "animated", style animated3d, height from the
  photo's build, voice chosen by the user — Kokoro or a saved Voice Library voice of that person, with its own consent),
  mouth mark found automatically (YuNet finds human-like cartoon faces; fall back to marking it by hand), then every
  existing feature works: Stories, series, templates, Content Studio scenes, S2V talking shots, identity check.
- [ ] **8. In the app.** Cast screen: "Create a character from photos" → upload + consent → edit the description →
  pick from the 3 variants → name + voice → saved to the cast; the new character appears in the Stories and Studio
  pickers. Background job (GPU ~2-4 min per person), progress, failure-safe like StoryJobs.
- [ ] **9. Trial first (before building the app part).** 2-3 of the user's photos: build each person at three dial
  settings, compare with the photos (by eye + the scores in 6), then one short two-person scene through Stories.
  Record what worked (denoise, adapter weights) and the limits in CLAUDE.md.
- [ ] **11. Photo set to ask for (shown in the upload screen).** More photos = closer likeness; each type feeds one
  part of the build:
  | Photo | Needed? | Feeds |
  |---|---|---|
  | Front face, eyes to camera, neutral or light smile, glasses as usually worn | REQUIRED (1) | face adapter, facial features |
  | Full body standing, front, arms relaxed, the outfit the character should wear | strongly recommended (1) | body, build, outfit, shoes |
  | Three-quarter face (turned ~30°), left or right | recommended (1-2) | face shape for turned heads in shots |
  | Full body from the side or back | optional | hairstyle from behind, outfit back |
  | A big smile / expressive photo | optional | expressions (item 12) |
  All photos: one person, plain or simple background, even daylight (no strong colour cast, no hard shadows), sharp,
  face ≥ 8 % of the height, no sunglasses/hats/masks unless part of the look, nothing held in the hands, same outfit
  across the body photos. Minimum = 1 front face photo (body then invented from the description); best = 3-5 photos
  of the types above. Children only with a guardian's consent.
- [ ] **12. Character Studio — make a character without making a story.** A feature of its own: create, review and keep
  animated characters (from photos, or from a description like the six design characters), reusable everywhere.
  Requires: a Characters screen (rail button + Projects home card "Create a character") listing the cast with their
  sheets; "From photos" (items 1-11) and "From a description" paths; per character: the design sheet, the 2x sheet,
  a turnaround (front / three-quarter / side, composited or generated from the sheet with the same seed + adapters),
  an expression set (happy, surprised, sad, talking — also roadmap "expression and pose sheets"), the mouth mark
  (auto, editable), height, voice, and a 3-5 s TALKING TEST CLIP (S2V on one line in the chosen voice) to judge before
  using it; edit / rebuild / delete; download the sheet + expressions as PNGs and the test clip as MP4; the character
  then appears in the Stories, Studio and series pickers. Background job per build (GPU ~2-4 min + ~5 min for the
  test clip), consent recorded for photo-based characters.
- [ ] **10. Limits to state in the UI.** Expect "recognisable", not a lookalike; hands and unusual outfits may need a
  rebuild; strong side light / sunglasses / hats in the photo reduce face likeness; children's photos need a guardian's
  consent.

### Hand-drawn whiteboard explainer (from the user's sample, 2026-12-03; v1 built 2026-12-03 — whiteboard.py)

- [x] **v1 built (2026-12-03).** "Make a whiteboard explainer" on the Projects home (ExplainerStudio.jsx): topic →
  "Draft a script" (writer model, facts-only guardrail, 6-9 one-sentence lines, shown for editing) or your own script →
  voice (Kokoro / Chatterbox presets, saved voices) → 16:9 or 9:16 → background job (explainer_jobs.py, data/
  explainers/<id>/, restart → failed) → MP4 + "Copy YouTube chapters" (headings, ≥ 10 s apart). Covers items 1, 2, 3,
  4 (icon library = the Noto Color Emoji already on disk, OFL — no download), 6, 7 (layout + fade between beats), 8
  (explainer.plan + a keyword per heading + the last line a takeaway), 9 (narration only), 10 (no per-section edits).
  Hand: FLUX take 2 of 4 (seed 901, chosen by eye: wrist from the bottom right, tip clear), cut out from its white
  board, grey drop shadow kept as a soft see-through shadow, arm extruded past the image edge, tip = the marker's far
  end along its own axis (`python -m app.pipeline.whiteboard --build-hand`; registry: whiteboard-hand). Strokes: any
  ink mask → skimage skeleton → ordered pen paths → each ink pixel revealed when the pen passes its nearest centre-line
  point, so thick glyphs and outlines draw AS the marker moves. Handwriting = Patrick Hand (OFL, data/fonts). Icons:
  outline traced from the emoji's silhouette + its own colour edges, colour fades in under it. Measured: a 24 s, 7-beat
  DBMS explainer (Kokoro + gemma plan) rendered end to end in ~1-1.5 min; ~0.05 s per 1080p frame.
  [x] Item 5 (2026-12-04, diagrams.py): flow / list / table / compare drawn by the hand; on a 7-line DBMS script
  the planner (qwen3:8b) chose a table, the query flow and files-vs-DBMS, icons elsewhere (21 s plan); a 4-line
  20 s explainer rendered in 43 s end to end. [x] Per-section edits (2026-12-04): on that 20 s explainer a drawing
  edit took 9.5 s (2 of 4 sections drawn), a line edit 13.3 s (one line re-recorded, 2 sections drawn) vs 42 s to
  make it. [x] Marker scratch (2026-12-04, whiteboard.marker_track): band-passed numpy noise pulsing at a stroke
  rhythm while the pen draws (render() reports the pen times), peak -30 dBFS under the -14 LUFS narration
  (EXPLAINER_MARKER_SOUND); explainer measured -15.1 LUFS / -2.2 dBFS peak — not yet listened to by the user.
  [x] The hand leaves between items (2026-12-04): schedule() makes as many trips (TRIP_OUT + AWAY + TRIP_IN, the
  reference's measured ~0.25 s out / ~0.5 s away) as keep drawing at ≥ DRAW_SHARE of the line — first after the
  heading, then after the biggest items; else it glides. A pen-pace rule never fired: one-sentence lines (1.4-4.8 s)
  already draw faster than normal. [x] Side-by-side review (data/story-tests/whiteboard-review: results.md,
  side_by_side.mp4, frames.jpg): hand on screen 78 % ref / 90 % before / 83 % now, trips per 10 s 3.2 / 2.2 / 3.4.
  Open from that review: the reference keeps ONE board for a whole idea (10-15 s, 3-5 items) while ours clears every
  line (planner grouping lines into sections); headings not always first; items scattered over the board; pure white.
  [x] One board per idea (2026-12-06, whiteboard.boards/layout_board): 2-3 lines share a board, items in slots.


Goal: explainers that look like the user's reference (C:\Users\Rahul\Downloads\WhatsApp Video 2026-11-30 at 13.33.51.mp4:
"What is a DBMS?", 71 s, 1920x1080, 24 fps, narration only, no captions). What that video does, frame by frame:
  - a REALISTIC hand holding a black marker enters (bottom right), keeps the marker tip exactly on the line being drawn,
    and leaves the frame when an item is finished
  - each visual is drawn as a black OUTLINE stroke by stroke, then its COLOUR fills in (table → green, cloud → light
    blue); consistent flat-colour icons with outlines (server rack, browser + gear, ID card, key, shield + lock,
    stopwatch, magnifier over a database, group of people)
  - sections: the hand WRITES the heading left to right ("What…" → "What is a DBMS?"), then 2-3 visuals in a row or a
    loose arrangement, optional code typed with red keywords, then the board clears for the next section
  - a handwritten takeaway line at the end with the keyword in red ("DBMS: the engine behind every app")
Today explainer.py (CLI only) writes headings on, wipes in COLOUR EMOJI, follows them with a small drawn pen line and
types code: 33.6 s DBMS explainer in 56 s (data/story-tests/explainer-dbms). Missing for the sample's look:
- [ ] **1. Realistic hand** — our own image of a hand holding a marker, made locally (so no licence question), cut out,
  with the marker tip kept on the line being drawn. Requires:
  - generation: FLUX (installed) prompts for a photoreal right hand holding a black whiteboard marker, from above/side
    as in the sample, on a plain light background; best-of-N on a judge (one hand, five fingers, marker visible, tip
    clear of the fingers); 2-3 poses (drawing, writing, resting); ~1 min of GPU, once — stored like cast designs
  - cut-out: rembg's general model (u2net_human_seg is for people) or a colour key on the plain background; clean
    alpha around fingers and the marker; a soft shadow layer for under the hand
  - anchor: the marker tip located once per pose (the darkest point at the marker's end, checked by eye) and stored
    with the image, so the tip can be placed on any pixel
  - motion: per frame, the tip = the current end of the stroke being drawn; the hand eased (not jumping) between
    strokes, slight natural sway and rotation, enters from bottom-right, leaves the frame after each item; scaled to
    the board size; drawn ON TOP of the ink, under nothing
  - checks: the tip never more than a few px from the stroke end; the hand never covers a heading being read for long;
    a licence/registry entry recording that the image is generated locally
- [ ] **2. Stroke engine.** Any visual → ordered stroke paths (from SVG paths, or contours traced from the icon's
  own edges for raster icons), drawn progressively at a pen speed with marker styling (round caps, slight wobble);
  the hand's anchor rides the current stroke end every frame; long strokes before details, left→right, top→bottom.
- [ ] **3. Outline-then-colour reveal.** After the outline completes, the icon's colours fade/wipe in under it, as in
  the sample; the outline stays on top.
- [ ] **4. Icon library.** One consistent flat-colour-with-outline style, permissive licence, searchable by keyword
  (candidates to check: Microsoft Fluent Emoji Flat/Color — MIT; Twemoji — CC-BY 4.0; NOT OpenMoji (share-alike);
  outline-only sets Tabler (MIT) / Lucide (ISC) lack colour). Check what is on disk first; record in model_registry.
  The planner picks icons by NAME from a local index (tags), never free text → no missing icons.
- [ ] **5. Concept diagrams.** Parameterised templates drawn stroke by stroke for ideas icons cannot show: a table
  with labelled columns/rows, boxes + arrows (flow), database cylinder, client → server, before/after, a list.
- [ ] **6. Handwriting.** Headings and the takeaway written by the hand: text revealed along each glyph's outline in
  writing order (not a left-to-right wipe), keyword in red, the hand following the baseline.
- [ ] **7. Layout + sections.** Heading at the top centre, 2-3 items per section in a row or a loose arrangement with
  safe margins; landscape 1920x1080 and portrait 1080x1920 layouts; the board clears (or an erase/wipe) between
  sections; optional code block with syntax colours (exists).
- [ ] **8. Planner + timing.** Topic or script → sections {heading, 2-3 visuals (icon names or diagram templates with
  labels), optional code, takeaway}; validated like story.py (only known icons, label lengths); each item's drawing
  finishes while its narration line is spoken (draw speed adapts to the line's length); a brief check like
  missing_beats so every point of the script is shown.
- [ ] **9. Voice + sound.** Kokoro / saved voice / Chatterbox narration levelled like exports; optional soft music;
  optional marker-scratch sound under drawing; no captions by default (the sample has none), optional.
- [ ] **10. In the app** — "Make a whiteboard explainer" on the Projects home: type a topic or script, pick a voice,
  get the video. Requires:
  - UI: a Projects home card + a screen (like StoryStudio): topic OR script box, voice picker (Kokoro presets, saved
    Voice Library voices, Chatterbox), landscape/portrait, optional music; progress while it renders; the finished
    video with download; listed under Continue working and a Projects list, like stories
  - topic mode: the writer model drafts a 45-75 s narration script from the topic (facts only — the guardrail line;
    a claim check like the Studio's), shown for editing before rendering; script mode uses the text as written
  - API + job: POST /api/explainers (202) → a background job like StoryJobs (data/explainers/<id>/: explainer.mp4,
    plan.json, script, progress in job.json; restart → failed), GET list/one, files; GPU only for the narration
    voice (gpu_work), the rest CPU
  - edits: change a section's heading/visuals/code or a narration line and re-render just that section (plan.json
    keeps every section's state, like story.json)
  - export: the YouTube package (title options, description, chapters from the section headings, thumbnail frame)
- [ ] **11. Checks.** Every item fully drawn before its line ends; no overlaps; text inside safe margins; the hand never
  covers a heading being read; licence entries for icons and the hand image; a side-by-side review against the
  sample. Target: CPU only (the hand image is a one-off GPU job), ~1-2 min for a 60-70 s explainer.

### Clip selection evidence experiment

- [x] **Compare a deterministic evidence boost on fixed windows.** Six fixtures from four saved sources matched
  14 of 14 approved reference moments with baseline scoring and 13 of 14 with the boost. The four mixed and
  sparse excerpts each had at most five candidates. A follow-up with the full candidate pools on those sources
  dropped one reference moment in each case. Keep the production ranker. The references came from past
  ClipForge picks, so the results measure agreement with those approvals.
- [x] **Check the same boost on fresh candidate pools.** Marked seven transcript reference moments before
  running Gemma on a spacetime excerpt and a hiring tutorial. With normal reasoning, both rankers matched
  two of seven references in their top five. The boost increased boundary error on the matched mixed-footage
  example from 10.32 to 13.87 seconds. Keep the current ranker.
