# Clips: long video → Shorts → posts

New job / Find videos / Batch → download → Whisper → selection + judge → review → render (jump cuts, reframe, captions, inserts, sfx) → posts (Content Studio) → publish. Also learning mode and the history library.

Code: backend/app/clips/ (this folder; moved from app/pipeline/ and app/ on 2026-12-08: library, watch, eval,
judge_eval, evidence_eval came from app/). app/cli.py stays at the top (`python -m app.cli`), with the core's
wiring. API areas: app/api/jobs, clips, video, dub (Replace voice), library, discover, learn, … (main.AREAS).
BOUNDARY (tests/test_boundaries.py, PARTS["clips"]): Clips may import the core plus the Create and Voice modules
in its "uses"; other parts may import only its "public" modules (the shared transcript, caption, picture and
post helpers). A new dependency = add it there on purpose.

Module notes (moved from CLAUDE.md on 2026-12-07; keep them current when you change a module):

```
    UI                  Projects opens a post by job, clip and platform. PostEditor and DubEditor keep browser
                        text backups. ShortsStep uses OutputControls for the selected aspect and its quality scan.
    library.py          history outside the job folders (LIBRARY_DIR, default data/library): per video a readable
                        "<date> <channel> - <title> [<id>]" folder (shorts/covers/srt/posts as hard links, info.md) +
                        "ClipForge history.xlsx" (Videos + Shorts sheets) from history.json. Debounced thread fed by
                        JobStore.listeners (Library.touch); busy jobs wait; deleted jobs stay (marked); old jobs get
                        full metadata once via download.fetch_meta (no download). `python -m app.clips.library` rebuilds
                        Library.lookup(url) / GET /api/library/lookup: earlier jobs for the same video (video_key = YouTube
                        id, any link form) → "worked on this before" notice on the New job form
    watch.py            WATCH_DIR (off by default): Watcher scans every WATCH_INTERVAL s; a video whose size+mtime held
                        still over two scans is copied into a new job (WATCH_CLIPS/MODE/TOPIC); data/watched.json
                        remembers what was taken (a changed file is taken again). Never moves/deletes your files
  app/cli.py            `python -m app.cli <url|file> --clips N`
    eval.py             `python -m app.clips.eval <job> --model A --model B --prompt f.txt --think on/off` → data/evals/
                        (compares selection variants on one transcript; summarize() is pure + tested)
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
                        `python -m app.clips.ingest_cache --dedupe` hard-links byte-identical source.mp4 (jobs from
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
                        (UI: "outdated" after a trim). Measured (app.clips.judge_eval, damaged copies of real clips): free-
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
    voice.py            brand voice: your posts per platform (data/brand_voice.json, all jobs) → voice_block()
                        few-shot examples in PROMPT (≤5 per platform, borrows 2 from others if none); notes → Voice:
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
    waveform.py         loudness 0-100 at 20/s from one chunked ffmpeg PCM pass → waveform.json
    source_archive.py   finished YouTube jobs can drop source.mp4 (disk): `python -m app.clips.source_archive [--apply]`
                        (goes through POST /api/maintenance/archive-sources when the server runs — JobStore keeps jobs
                        in memory). Eligible: done + YouTube link + file not shared with another job (a cache link of
                        its own goes too). Keeps the link, transcript, clips, renders, posts, waveform.json; writes
                        source_archive.json {url, bytes, duration} = the truth (JobStore._load derives
                        Job.source_archived). ensure() re-downloads via ingest_cache.source_for: worker produce/render
                        do it first (Stage.downloading), POST /jobs/{id}/source/restore = worker task "restore"
                        (SourceArchived.jsx button); interactive endpoints 409 with RESTORE_HINT. Real restore: 20 MB
                        in 9.2 s, same size and duration as before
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
  src/components/Workspace.jsx   6-step stepper: Source → Transcript → Pick clips → Shorts → Posts → Publish
  src/components/steps/*.jsx     one file per step; PostEditor.jsx = per-platform editor (used by Posts)
  src/components/InsertEditor.jsx  stat cards per short (Shorts step): PATCH clip {inserts} with the whole list
  src/components/steps/LearnStep.jsx  📚 study notes: click-to-seek, quiz, copy chapters for YouTube, notes.md
  src/util.js                    stepStates()/defaultStep() decide which steps unlock and where a job opens;
                                 timeline maths (timelineWindow/snapTime/moveEdge/waveBars) for Timeline.jsx
```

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


## Rules for clips
- **Clips must be ≤ 59 s** (`max_clip_seconds`). Shorts 1–3 min with any Content ID claim are blocked globally.
- Job artifacts live in `backend/data/jobs/<id>/` : source.mp4, transcript.json, candidates.json,
  signals.json (no-speech jobs only — also how the API knows a job is no-speech), waveform.json (Pick timeline), short_N.{mp4,srt,jpg}, job.json.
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
- Selection changes: run `python -m app.clips.eval <job>` before/after and compare (select_highlights takes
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


## Environment (clips)
- yt-dlp needs Deno (JS runtime) + `yt-dlp-ejs` (challenge solver, comes with `yt-dlp[default]` in requirements).
  The 2026.11.24 nightly fixed the player JavaScript crash seen on three NASA videos with the October build.
  See the minimum build in requirements when updating an existing environment.
- Download recovery classifies YouTube rate limits, access errors, and downloader failures. Failed downloads
  can resume with a local file on the same job. The updater tests a staged package before activating it;
  the previous downloader remains available for rollback.
  Bot check → export cookies.txt from browser, set `YTDLP_COOKIES` in backend/.env.
- Highlights context budget: one 10-min window ≈ 6.6k prompt tokens (timestamps tokenise at ~2.6 chars/token),
  and thinking needs ~1.2-1.8k more, so `windows()` also caps chunks at half of `num_ctx`
  (`transcript_char_budget()`). Asked-per-window scales with the request (`clips_per_window()`) so review
  mode really gets 2×N candidates. `done_reason=length` from Ollama → clear "ran out of context" error.
