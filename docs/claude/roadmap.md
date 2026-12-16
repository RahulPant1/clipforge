# Roadmap and history

What was built, with the measurements behind each decision, and what is still open (moved from CLAUDE.md on 2026-12-07). Open items are the `[ ]` lines.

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
       `python -m app.clips.eval` compares models × prompts × think on one transcript → report.md + results.json.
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
30. [x] Clip judge + gap detector (judge.py, app.clips.judge_eval), learning mode v1 (learn.py), scene thumbnails
        (scenes/scene_K.jpg, made on request for older indexes). [ ] later: Q&A over a video (BM25 over transcript
        chunks first), search by meaning only if word search falls short (small CPU embedding model).
28. [x] Scene index (from the "Video Intelligence v1" review, Nov 2026) — built, see scenes.py. Slim scope only: scene cuts for every video
        (nospeech.analyse already finds them) → ≤ 1 keyframe per scene / ~20-30 s → vision Gemma description →
        scenes.json (start, end, frame, description, transcript text). Main use: scene lines in the SELECTION prompt
        so visual payoffs (demos, screens, before/after) get picked; then descriptions in transcript search, B-roll
        matching (G), cover / shown-whole hints. Auto-skip vision for single-camera talking heads (few cuts/min, face
        in most samples) so it costs nothing there. ~5 s per frame on gemma4 → ~10-20 min per hour of video
        (estimate). Prove with app.clips.eval on a tutorial-style video before keeping it. Embedding search and video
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
- [ ] **Cute and consistent far/near.** *(1-5 done; only 6, a per-character LoRA, is open.)* In order:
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
    2026-12-17: the ~10 GB is RssAnon (the S2V weights offloaded to RAM), not pinned memory (--disable-pinned-memory
    changed nothing). S2V_RESERVE_VRAM 0.5 halves swap growth (more weights stay on the GPU) and the take time; the
    RAM held is the same. Still open: hold less than ~10 GB (Q2_K S2V, or weights streamed from the mmap'd GGUF).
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
- [ ] **Talking-shot speed.** ~5.5 min per S2V shot → ~1 h per 20 s story.
  [x] **VRAM headroom (2026-12-17, data/story-tests/s2v-memory: *.json with 2 s samples incl. RssAnon/RssFile, GPU
  utilisation and power; *.server.log; Zara's test still + line, 6 steps, Sage).** The S2V model loaded only 1.8-2.3
  GB onto the GPU and streamed the other ~8.2-8.5 GB every step; with --reserve-vram 1.5 the GPU sat ~26 % busy at
  ~50 W. S2V_RESERVE_VRAM 0.5 (S2V sessions only; LTX keeps 1.5): sampling 41-49 s/step vs 117-121 s, take 450 / 538 s
  vs 877 / 909 s (two runs each), GPU 93-96 % busy at ~78 W, swap growth 0.6-0.8 GB vs 1.5-1.9 GB, frames
  BIT-IDENTICAL. Tried in the same trial and dropped: --disable-pinned-memory (908 s, identical memory: the ~10 GB is
  anonymous memory = the offloaded weights, not pinned copies), --disable-dynamic-vram + reserve 1.0 (616 s, 77 s/step).
  story_job.estimate(): RESERVE_SPEEDUP 0.53 on S2V_RATE_8 and on timings.json records without "s2v_reserve". Options: 6 steps, shorter coverage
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
- [x] **1. Consent + people.** *(Built 2026-12-03: POST /api/people requires the consent tick, consent_at stored, deleting the person deletes photos, takes and character.)* A person record per real person (name, photos, consent_at — like tts.create's voice
  consent); no character is built without recorded consent; only people who agreed, never public figures; photos and
  characters stay local; deleting the person deletes their photos, sheets and stills.
- [ ] **2. Photo intake.** *(Built 2026-12-03 except the repaint: 1-5 photos, check_photo face count/size/turn/sharpness, EXIF orientation, colour cast toward neutral. Still open: a held object is only warned about, not masked and repainted.)* Upload 1-5 photos per person (front face + full body ideal); checks: one person per photo
  (YuNet face count, rembg human mask), face large enough (≥ 8 % of the height), not blurred, frontal enough (head turn
  ≤ 0.3); a full-body photo optional (without one the body is invented from the description). Photos normalised
  (orientation from EXIF, size) and stored under data/people/<id>/. From the user's example photo (waist-up, seated,
  holding a glass, restaurant): keep only the main person (largest figure with the face; others in the background
  dropped); a held object (glass, phone) must be masked and repainted as an empty relaxed hand, or it becomes part of
  the permanent design; correct a warm/cool colour cast toward neutral before building (skin + clothing colours);
  a big graphic print on clothing may be simplified — a choice on the likeness dial; waist-up photos → legs, stance
  and shoes come from the description (ask for a full-body standing photo, same outfit, plain light).
- [x] **3. Describe.** *(Built: "Describe from the photos", vision Gemma, editable.)* Vision Gemma writes the stable traits from the photos (hair, skin tone, glasses, facial hair,
  build, clothing + colours), editable by the user before building — the character's description, as for the cast.
- [x] **4. Build the design sheet.** *(Built as two passes, see above: FLUX design draft, then SDXL img2img + plus-face + outfit adapter; one-pass img2img stayed a photograph.)* Cut the person out (rembg u2net_human_seg) → full body on the flat grey sheet
  (SHEET) in a relaxed standing pose → SDXL img2img in the animated3d style with: the photo's own pixels as the source
  (denoise ~0.5-0.7 = the likeness/cuteness dial), IP-Adapter plus-face fed the face photo (weight ~0.6-0.8, start
  ~0.25 as measured for the human cast), IP-Adapter plus fed the outfit cut-out, and the description in the prompt.
  No full-body photo → generate the body from the description, face adapter for the head. Best-of-N with a judge
  (one person, full body visible, flat background, face similarity to the photo), then composite.build_hires (2x).
  FLUX has no face adapter: use it only if the SDXL result is too weak (measure first).
- [x] **5. Likeness dial + review.** *(Built: three takes at dial 0.3/0.4/0.5, picked side by side.)* 3 variants per person (closer to the photo ↔ cuter), shown side by side with the
  photo; the user picks one, which becomes the design (seed + settings stored so a rebuild reproduces it).
- [x] **6. Similarity measurement** (2026-12-05: characters.likeness, stand-in calibration above). SFace (face_id) is calibrated on real faces and weak on cartoons; score each
  variant with SFace photo↔cartoon face AND identity.py (DINOv2) on the head crop, plus colour distance of hair/skin/
  outfit regions; calibrate on the trial (what score a "recognisable" variant gets) before using it as a gate.
- [x] **7. Becomes a design character.** *(Built: choose() → clean_sheet + composite.finish_designs, YuNet mouth mark.)* CastMember(design=True, kind "animated", style animated3d, height from the
  photo's build, voice chosen by the user — Kokoro or a saved Voice Library voice of that person, with its own consent),
  mouth mark found automatically (YuNet finds human-like cartoon faces; fall back to marking it by hand), then every
  existing feature works: Stories, series, templates, Content Studio scenes, S2V talking shots, identity check.
- [x] **8. In the app.** *(Built: Character Studio, background Tasks, one step per character at a time.)* Cast screen: "Create a character from photos" → upload + consent → edit the description →
  pick from the 3 variants → name + voice → saved to the cast; the new character appears in the Stories and Studio
  pickers. Background job (GPU ~2-4 min per person), progress, failure-safe like StoryJobs.
- [ ] **9. Trial first (before building the app part).** *(Still open: only a generated stand-in was used; no trial with the user's own photos and no two-person scene yet.)* 2-3 of the user's photos: build each person at three dial
  settings, compare with the photos (by eye + the scores in 6), then one short two-person scene through Stories.
  Record what worked (denoise, adapter weights) and the limits in CLAUDE.md.
- [x] **11. Photo set to ask for (shown in the upload screen).** *(Built: the table is in CharacterStudio.jsx.)* More photos = closer likeness; each type feeds one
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
- [x] **12. Character Studio — make a character without making a story.** *(Built 2026-12-03/04: Characters rail + home card, from photos or a description, test clip, PNG downloads; expressions via LivePortrait (expressions.py). Turnaround dropped after measuring, see above.)* A feature of its own: create, review and keep
  animated characters (from photos, or from a description like the six design characters), reusable everywhere.
  Requires: a Characters screen (rail button + Projects home card "Create a character") listing the cast with their
  sheets; "From photos" (items 1-11) and "From a description" paths; per character: the design sheet, the 2x sheet,
  a turnaround (front / three-quarter / side, composited or generated from the sheet with the same seed + adapters),
  an expression set (happy, surprised, sad, talking — also roadmap "expression and pose sheets"), the mouth mark
  (auto, editable), height, voice, and a 3-5 s TALKING TEST CLIP (S2V on one line in the chosen voice) to judge before
  using it; edit / rebuild / delete; download the sheet + expressions as PNGs and the test clip as MP4; the character
  then appears in the Stories, Studio and series pickers. Background job per build (GPU ~2-4 min + ~5 min for the
  test clip), consent recorded for photo-based characters.
- [x] **10. Limits to state in the UI.** *(Built: the intake text says "not a lookalike", guardian consent for children, held objects warned.)* Expect "recognisable", not a lookalike; hands and unusual outfits may need a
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
  end along its own axis (`python -m app.create.whiteboard --build-hand`; registry: whiteboard-hand). Strokes: any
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
- [x] **1. Realistic hand** *(Built in v1, 2026-12-03, see above.)* — our own image of a hand holding a marker, made locally (so no licence question), cut out,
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
- [x] **2. Stroke engine.** *(Built in v1, 2026-12-03, see above.)* Any visual → ordered stroke paths (from SVG paths, or contours traced from the icon's
  own edges for raster icons), drawn progressively at a pen speed with marker styling (round caps, slight wobble);
  the hand's anchor rides the current stroke end every frame; long strokes before details, left→right, top→bottom.
- [x] **3. Outline-then-colour reveal.** *(Built in v1, 2026-12-03, see above.)* After the outline completes, the icon's colours fade/wipe in under it, as in
  the sample; the outline stays on top.
- [x] **4. Icon library.** *(Built in v1, 2026-12-03, see above.)* One consistent flat-colour-with-outline style, permissive licence, searchable by keyword
  (candidates to check: Microsoft Fluent Emoji Flat/Color — MIT; Twemoji — CC-BY 4.0; NOT OpenMoji (share-alike);
  outline-only sets Tabler (MIT) / Lucide (ISC) lack colour). Check what is on disk first; record in model_registry.
  The planner picks icons by NAME from a local index (tags), never free text → no missing icons.
- [x] **5. Concept diagrams.** *(Built 2026-12-04: diagrams.py.)* Parameterised templates drawn stroke by stroke for ideas icons cannot show: a table
  with labelled columns/rows, boxes + arrows (flow), database cylinder, client → server, before/after, a list.
- [x] **6. Handwriting.** *(Built in v1, 2026-12-03, see above.)* Headings and the takeaway written by the hand: text revealed along each glyph's outline in
  writing order (not a left-to-right wipe), keyword in red, the hand following the baseline.
- [x] **7. Layout + sections.** *(Built in v1, 2026-12-03, see above.)* Heading at the top centre, 2-3 items per section in a row or a loose arrangement with
  safe margins; landscape 1920x1080 and portrait 1080x1920 layouts; the board clears (or an erase/wipe) between
  sections; optional code block with syntax colours (exists).
- [x] **8. Planner + timing.** *(Built in v1, 2026-12-03, see above.)* Topic or script → sections {heading, 2-3 visuals (icon names or diagram templates with
  labels), optional code, takeaway}; validated like story.py (only known icons, label lengths); each item's drawing
  finishes while its narration line is spoken (draw speed adapts to the line's length); a brief check like
  missing_beats so every point of the script is shown.
- [x] **9. Voice + sound.** *(Built in v1, 2026-12-03, see above.)* Kokoro / saved voice / Chatterbox narration levelled like exports; optional soft music;
  optional marker-scratch sound under drawing; no captions by default (the sample has none), optional.
- [x] **10. In the app** *(Built in v1, 2026-12-03, see above; per-section edits 2026-12-04. The export copies YouTube chapters only: title options, description and thumbnail frame are not built.)* — "Make a whiteboard explainer" on the Projects home: type a topic or script, pick a voice,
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
- [ ] **11. Checks.** *(Partly: side-by-side review done 2026-12-04 (data/story-tests/whiteboard-review). Still open: automatic checks for overlaps, safe margins and the hand over a heading.)* Every item fully drawn before its line ends; no overlaps; text inside safe margins; the hand never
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
- [ ] **Podcast Stories: repair the set-up before an item.** The story briefs now look up to 2 min before an
  item's span for its frame (docs/teen-taal/story-review.md), but when those earlier lines are cut off in the
  transcript (Puliyabaazi e81-04) nothing re-transcribes them: `repair` only covers the item's spans. Add a
  `--lead 120` (or pick up the set-up range from notes.md) so `repair` also re-transcribes the lead-in.
