# Create: stories, Script → Short, explainers, characters

Everything that GENERATES pictures, motion and talking shots (ComfyUI: FLUX, SDXL, LTX, Wan S2V; LivePortrait; design characters) plus the whiteboard explainer (CPU). Script → Short / Studio modules (script_short.py, studio.py, visuals.py, storyboard_jobs.py, broll.py) have no notes of their own yet: read their docstrings.

Code: backend/app/create/ (this folder; moved from app/pipeline/ on 2026-12-08, idea.py was app/create.py), data
files cast_starter.json and story_templates.json beside it, API areas app/api/stories.py, studio.py, explainers.py,
characters.py; workers in backend/workers/ (expression, talk, depth) run in their own envs. BOUNDARY
(tests/test_boundaries.py, PARTS["create"]): Create may import the core, Voice's public speech engines and the Clips
modules listed in its "uses". Other parts may import only its public modules: cast, composite, expressions, face_id
(Social's hosts), broll and caption_layout and shot_qa (Clips: B-roll in clips, Autopilot, levels), narration_review
(Voice's dub). A new dependency = add it there on purpose.

Module notes (moved from CLAUDE.md on 2026-12-07; keep them current when you change a module):

```
    UI                  /api/script-shorts/exports reads recent metadata for Projects without probing models.
                        Recovery.jsx covers briefs, scripts and dialogue. ScriptShort keeps its full workspace
                        plus text copies per draft. Stories, explainers and shorts share OutputControls.
    idea.py             "Start from an idea": recommend(brief, members) = rules, no model → story (names a cast member
                        or STORY words) | explainer (EXPLAIN words) | studio, + why + named cast. GET /api/create/
                        recommend → IdeaStart.jsx → the screen opens with seed {brief, cast} (App clears it on navigate).
                        Story Quality = story_job.PRESETS fast|balanced|best (StoryJobRequest.quality overrides motion/
                        talking/draft; Custom in the form shows them). docs/configuration.md: 17 common + Advanced
    shot_qa.py          automatic shot checks: identity (SSIM to the reference, last frame >= 0.8), motion band per
                        shot kind (frozen / chaotic), scdet jumps inside a shot, eyeline (median YuNet head turn, not
                        gaze), face share under the caption band (caption_band() mirrors presets.placement), loudness
                        + true peak. score_cut(boundaries) → per-shot + overall JSON; `python -m app.create.shot_qa`.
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
                        code types, drawn marker pen) → MP4 with the levelled narration. python -m app.create.explainer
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
                        poster() = ffmpeg still at 1 s → poster.jpg, made on first GET .../poster, redone after an edit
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
                        _motion (animate, LTX default) → _talk (lips.py / mouth.py / S2V; MuseTalk
                        lip-sync removed 2026-12-07) → score (series theme / template music / suggested) → _finish (Script → Short cut,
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
                        Per-shot Try AI motion makes one LTX take with quick lips in a separate versioned preview.
                        Accept is a recut with cached footage, and approved shots survive the final render and autofix.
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
                        comfy.server(reserve_vram=S2V_RESERVE_VRAM 0.5): with LTX's 1.5 GB headroom the 14B loaded
                        ~2 GB onto the GPU and streamed the rest every step (GPU ~26 % busy); 0.5 = 2.4x faster
                        sampling, takes 450-538 s vs 877-909 s, same frames (roadmap "Talking-shot speed", 2026-12-17)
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
                        characters (2026-12-04; `python -m app.create.composite --recrop-portraits` re-crops old ones,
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
                        removes photos, takes and the character. character_studio.py: make_takes()/choose_take() = TAKES 3 description designs
                        (seeds next to each other, data/characters/takes.json until picked; finish_designs on the pick,
                        the rest discarded), edit() = name/voice/height in place (PATCH /api/characters/{id}); talking test clip (S2V) +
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
    poses.py            pose library for design characters (Character Studio "Poses", posters): POSES = 10 OpenPose skeletons
                        drawn by code (COCO keypoints in frame shares, standard colours) → visuals VisualPrompt pose_image
                        (ControlNetApplyAdvanced, xinsir-openpose-sdxl-1.0, STRENGTH 0.9; FLUX skipped) + face adapter
                        (portrait) + whole-look adapter (sheet), img2img from a FLAT SHEET-GREY CANVAS at CANVAS_DENOISE
                        0.9 (from an empty latent Lightning drew shelves/wall blocks behind some poses and the colour
                        key kept them; rembg and a skeleton-shaped mask both cut arms off: dropped) → composite.matte →
                        data/characters/poses/<id>/<name>.png, sheet "poses" {name: {made, seed, image}} (unknown names
                        dropped on the next make). Task "poses" (character_studio), API POST /api/characters/{id}/poses,
                        GET …/poses/{name}. First run GPU Uncle 2026-12-10: 10 poses in 120 s; face + glasses held in all;
                        clothes colour drifted in 2 (grey vest), thumbs/card often not drawn, a haze on shrug, a grey
                        patch between raised arms (matte fills enclosed holes). "At a laptop" (seated + prop) drew him
                        standing → replaced by "relaxed" (hands in pockets). STYLES: cast_starter styles flat2d, clay,
                        comic, anime, pixel, papercut; from_description/make_takes style=; StoryStudio warns on mixed styles
    cast_theme.py       "Make a cast from a theme" (Character Studio): suggest(theme, count 2-6, llm, hindi) = one story-model
                        call (schema: name, role, look, voice_type, personality; names never real/franchise, not taken,
                        dupes and looks < 10 chars dropped) → voice by voice_type (VOICES / HINDI Kokoro), height by
                        type → the user edits → make(people, style) = character_studio.make_takes per character (each
                        waits for its pick). Tasks "cast_ideas" (result = the list) and "cast"; API POST
                        /api/characters/cast-ideas, /cast. CharacterStudio MakeCast; variations Similar / Family member
                        / Younger / Older / Rival = the description form pre-filled with changed words, same style.
                        Starters in the new styles (2026-12-10, FLUX): dash comic, hana anime, bumble clay, priya flat2d,
                        gizmo pixel, rosa papercut: all clearly their style, clean mattes (faint floor shadow kept on 3)
    explainer_ideas.py  topic ideas for the Explainer (docs/explainer-ideas.md, skill explainer-ideas): agent reads the
                        Gmail label, `--add FILE` [{topic, angle, sender, subject}] → data/explainers/ideas.json (same
                        topic refused); GET/PATCH /api/explainers/ideas (new|used|dropped); ExplainerStudio "Use" fills
                        the topic, the script is drafted by draft_script
```
