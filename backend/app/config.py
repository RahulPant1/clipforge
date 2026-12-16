"""Central settings. Override any value via environment variables or backend/.env."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Storage
    data_dir: Path = Path("data")
    # the built UI (npm run build) that the API serves on / for the desktop launcher (app/ui.py)
    ui_dir: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    broll_dir: Path | None = None  # local MP4 library (defaults to data/broll)
    comfyui_dir: Path = Path.home() / ".local/share/clipforge-comfy-benchmark"
    # SageAttention (BSD-3, INT8 attention in Triton; scripts/setup_comfyui_sage.sh). video (default) = on for video
    # sessions (LTX motion, Wan S2V talking shots) when installed in ComfyUI's venv; still images (SDXL/FLUX) never
    # tested with it, so they keep the default attention. auto = every session when installed. S2V trial (6 steps,
    # data/story-tests/s2v-flags): Tiko 1660 → 1236 s (-26 %), Zara 957 → 626 s (-35 %); same designs, no invented
    # text; mouth motion Tiko equal (11.99 vs 11.92), Zara -20 %. LTX never uses it (masked attention: bit-identical).
    # comfyui_extra_flags: more ComfyUI command-line flags, space-separated (trials)
    comfyui_sage: str = "video"  # video | auto | on | off
    comfyui_extra_flags: str = ""
    # LivePortrait (MIT) for character expressions: code checkout lp/ + weights/ (scripts/setup_liveportrait.sh)
    liveportrait_dir: Path = Path.home() / ".local/share/liveportrait"
    kokoro_dir: Path = Path.home() / ".local/share/clipforge-kokoro"
    chatterbox_dir: Path = Path.home() / ".local/share/clipforge-chatterbox"
    comfyui_checkpoint: str = "sdxl_lightning_4step.safetensors"
    # Human cast shots: IP-Adapter plus-face on the cast portrait (benchmarks/ipadapter_trial.py). Starting at 25 % of
    # the steps keeps the shot's framing; from step 0 every shot turned into the portrait. Needs the IPAdapter nodes.
    story_sounds: bool = True  # action sound effects in stories (foley.py)
    story_expressions: bool = True  # faces from each line's mood, warped onto the stills (expressions.py)
    story_looks: bool = True  # held props in hand, flour on a face… from the story's words (looks.py)
    story_reaction_camera: bool = True  # parallax, not AI motion: silent reactions, mouthless speakers
    # talking "key": at most this many speaking shots are voice-driven (S2V, 8-30 min each here); the rest get AI
    # motion + the painted mouth. key_shots() picks the punchline, the opening speaker, then emotional lines
    story_s2v_key_shots: int = 2
    story_autofix: int = 2  # shots per story retaken automatically when a check fails (story_fix.py); 0 = off
    story_autofix_s2v: bool = False  # also retake voice-driven talking shots (~10-20 min each on an 8 GB GPU)
    explainer_marker_sound: bool = True  # a quiet marker scratch while the whiteboard hand draws
    cast_identity: bool = True
    cast_identity_weight: float = 0.7
    cast_identity_start: float = 0.25
    # Outfit: IP-Adapter plus (whole look) on the same portrait, chained after the face adapter. 0 = off. Measured on
    # 8 single shots (benchmarks: outfit sweep): torso colour distance to the portrait (Lab a*b*) median 14.5 → 6.7
    # at 0.8 with framing unchanged; face match 0.63 → 0.62. Needs descriptions matching the portraits (--describe).
    cast_outfit_weight: float = 0.8
    cast_outfit_start: float = 0.25
    # Image model for generated stills: "sdxl" (SDXL Lightning, default) or "flux" (FLUX.1-schnell GGUF via the
    # ComfyUI-GGUF nodes, CLIP-L + the T5 shared with LTX). Shots with a cast face always use SDXL (IP-Adapter).
    image_model: str = "sdxl"
    flux_unet: str = "flux1-schnell-Q4_K_S.gguf"
    flux_t5: str = "t5xxl_fp8_e4m3fn.safetensors"
    # Real-ESRGAN x4 then halve: stills come out at 2x (1536x2048) for sharper B-roll crops and pushes.
    image_upscale: bool = False
    upscale_model: str = "RealESRGAN_x4plus.pth"
    motion_engine: str = "ltx"  # "ai-motion" scenes: ltx (LTX 2B, ~20 s per shot) or wan (Wan 2.2 5B GGUF)
    shot_attempts: int = 3  # best-of-N: takes per storyboard shot until cast face + eyeline pass
    # speaking shots in stories: s2v = Wan 2.2 S2V 14B (the voice drives lips, head and gestures; ~3.7 min per second
    # of dialogue at 8 steps with the lightx2v LoRA; needs ~11 GB WSL RAM) | mouth = LTX + painted mouth (fast)
    talk_engine: str = "s2v"
    s2v_unet: str = "Wan2.2-S2V-14B-Q3_K_S.gguf"
    s2v_lora: str = "wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors"
    s2v_steps: int = 6  # 20 = best (~10 min/s), 8 = ~3.7 min/s, 6 = default (31 % faster than 8), 4 = barely moves
    # VRAM ComfyUI keeps free in S2V sessions (LTX keeps 1.5). 0.5 = sampling 2.4x faster than 1.5 (41-49 vs 117-121
    # s/step, take 450-538 vs 877-909 s, GPU 93-96 % busy vs ~26 %, swap growth halved), frames bit-identical
    # (data/story-tests/s2v-memory, 2026-12-17, Zara test line, 6 steps, two runs each)
    s2v_reserve_vram: float = 0.5
    s2v_min_ram_gb: float = 11.0  # the 14B GGUF peaked at 10.6 GB RAM; below this a run could crash WSL
    # S2V's text encoder: Q3_K_M (3.06 GB) instead of Wan 5B's Q5_K_M (4.15 GB) — "Rhyme Time" swapped (4.9 GB swap,
    # one shot 18 min instead of 5.5) with the 14B model + Q5 encoder in 12 GB; it only reads the short shot prompt
    s2v_text_encoder: str = "umt5-xxl-encoder-Q3_K_M.gguf"
    # History of every video + its shorts (library.py): readable folders + "ClipForge history.xlsx".
    # Default data/library; e.g. /mnt/c/Users/<you>/Videos/ClipForge to browse it in Windows (files copied there).
    library_dir: Path | None = None
    teen_taal_dir: Path | None = None  # Social → Teen Taal episodes; default data_dir/experiments/teen-taal
    library_fetch_meta: bool = True  # look up full YouTube metadata (no download) for jobs that lack it
    hinglish_default: bool = True  # new jobs: Hindi speech → transcript/captions in Latin letters (hinglish.py)
    # Watched folder (watch.py): every video dropped here becomes a job. Off unless set, e.g.
    # WATCH_DIR=/mnt/c/Users/<you>/Videos/ClipForge inbox. Files are copied, never moved or deleted.
    watch_dir: Path | None = None
    watch_interval: float = 30.0  # seconds between scans
    watch_clips: int = 5
    watch_mode: str = "review"  # review | auto
    watch_topic: str = ""

    # LLM (Gemma via Ollama)
    ollama_url: str = "http://localhost:11434"
    gemma_model: str = "gemma3:4b"
    # Story dialogue (story.py): benchmarks/story_llm_compare.py on 3 briefs, thinking off — qwen3:8b wrote natural
    # lines with subtext, gemma4 e4b stiff padded ones, qwen3.5:4b logic slips. Falls back to GEMMA_MODEL when the
    # model is not installed in Ollama. "" = always GEMMA_MODEL.
    story_model: str = "qwen3:8b"
    story_seconds: int = 20  # story length when neither the brief nor the form says (story.target_seconds)
    ollama_num_ctx: int = 8192
    ollama_temperature: float = 0.3
    ollama_timeout: int = 900
    # Reasoning ("think") for thinking models like gemma4/qwen3, per phase. None = not sent (model default).
    # false is accepted by every model; true makes Ollama reject models without thinking support (e.g. gemma3).
    # Measured on gemma4: post writing with think=false is ~2.5x faster with no visible quality loss, but clip
    # selection with think=false ignores the 20-59 s rule (picks 3-13 s single sentences) — keep it on there.
    select_think: bool | None = None
    content_think: bool | None = None
    post_fit_min: int = 0  # produce: skip a platform's post when the clip fits it below this (fit.py; 0 = all)
    unload_llm_after_job: bool = True  # free VRAM so Whisper has room on the next job

    # Speech-to-text (faster-whisper)
    whisper_model: str = "small"  # tiny | base | small | medium | large-v3
    whisper_device: str = "cuda"  # cuda | cpu
    whisper_compute_type: str = "int8_float16"  # use "int8" on cpu
    whisper_language: str | None = None  # None = auto-detect; "en", "hi", ...
    # Whisper tends to silently drop "um/uh"; a filler-heavy prompt makes it transcribe them,
    # which is what lets jump cuts remove them. Set to "" to disable.
    whisper_initial_prompt: str = "Umm, uh, so, hmm, like, you know, I was, uh, thinking."

    # Highlight selection
    window_seconds: int = 600  # transcript chunk size sent to Gemma
    clips_per_window: int = 2  # minimum asked per chunk; raised automatically so you get the clips you asked for
    min_clip_seconds: float = 20
    # No-speech mode (transcript < 30 words/min: music, gameplay, sport): clips from loudness/motion/cut peaks
    no_speech_mode: bool = True  # false = such videos fail with "not enough speech"
    no_speech_clip_seconds: float = 30  # length of each no-speech clip (edges snap to scene cuts)
    no_speech_vision: bool = True  # keyframes → Gemma scores/titles (vision model: gemma3:4b+, gemma4)
    vision_think: bool | None = False  # reasoning while scoring keyframes (false = much faster)
    max_clip_seconds: float = 59  # keep < 60s: 1-3 min Shorts with any Content ID claim get blocked

    # Content Studio (per-platform posts)
    content_enabled: bool = True
    content_platforms: list[str] = ["x", "instagram", "youtube", "linkedin"]
    content_language: str = "English"  # e.g. "Hinglish", "Hindi"
    content_voice: str = "smart, friendly creator who explains things simply"
    content_temperature: float = 0.85  # more creative than clip selection
    brand_handle: str = ""  # e.g. "@rahul.builds" — used in CTAs and carousel footer
    credit_source: bool = False  # append "Clip from: <video> — <channel>" (needed for CC-BY content)
    carousel_enabled: bool = True
    carousel_font: str = ""  # path to a .ttf; auto-detects DejaVu/Liberation/Windows Arial if empty
    carousel_accent: str = "#ff4d6d"
    cover_style: str = "cutout"  # reel cover: cutout (speaker cut out on a brand-tinted blur) | frame (frame + text)
    quote_cards: bool = True  # quote card images (1:1 for X, 4:5 for LinkedIn/IG) next to each short

    # Download
    ytdlp_cookies: Path | None = None  # path to cookies.txt if YouTube asks "confirm you're not a bot"
    max_height: int = 1080

    # Jump cuts (silence + filler removal)
    jumpcut_enabled: bool = True
    max_pause: float = 0.4  # pauses longer than this get cut
    pause_padding: float = 0.08  # breathing room kept around each word
    # Whisper often stretches word timings over pauses, so pauses are also found in the audio itself:
    # 20 ms frames quieter than (speech level - SILENCE_DROP_DB); that threshold is never above SILENCE_MAX_DB.
    # Needs room noise ~25 dB under the voice (normal for a close mic); noisier rooms: lower SILENCE_DROP_DB
    jumpcut_audio: bool = True
    silence_drop_db: float = 25.0
    silence_max_db: float = -30.0
    jumpcut_crossfade_ms: float = 10.0  # audio crossfade at each cut (avoids clicks); 0 = hard cuts
    jumpcut_zoom: bool = False  # punch in on every other segment (per-clip override in the Shorts step)
    jumpcut_zoom_scale: float = 1.05  # 1.05 = 5% punch-in
    filler_words: set[str] = {"um", "umm", "uh", "uhh", "uhm", "erm", "er", "ah", "hmm", "mm", "mhm"}

    # Render
    # auto = NVENC when a one-time test encode works (render.video_encoder), else libx264 | libx264 | h264_nvenc
    encoder: str = "auto"
    # links: Whisper transcribes an audio-only download while the video downloads (orchestrator.ingest)
    transcribe_while_downloading: bool = True
    output_fps: int = 30

    # Reframe (speaker-following crop)
    reframe_mode: str = "auto"  # auto (two speakers -> two_speaker_layout, else face) | face | split | speaker | center
    two_speaker_layout: str = "stack"  # what auto does with two speakers: stack (split) | speaker (follow talker)
    face_sample_fps: float = 5  # detections per second
    face_deadzone: float = 0.05  # ignore face moves smaller than this (fraction of frame width)
    face_smoothing: float = 0.35  # 0..1 per sample; higher = faster pans
    reframe_lead: float = 0.15  # lead room: crop shift (share of its width) toward where the face looks/moves; 0 = off
    lead_window: float = 1.5  # s of head turn / movement read (median) per decision
    lead_hold: float = 2.0  # a new lead-room side must last this long (glances don't pan)
    face_min_coverage: float = 0.3  # a shot needs faces in >=30% of its samples to be cropped on a face
    reframe_no_face: str = "fit"  # shots without a face: fit (whole frame over a blurred copy) | crop (centre/hold)
    two_speaker_min_share: float = 0.6  # auto: two faces in >=60% of samples -> stacked two-speaker layout
    speaker_window: float = 1.0  # s of mouth activity averaged before deciding who talks
    speaker_min_shot: float = 2.0  # s on a speaker before the camera may cut away
    speaker_margin: float = 0.3  # the other speaker must be 30% more active to take the shot
    speaker_min_turn: float = 1.0  # s of clearly talking before it counts as a turn (ignores "mm-hm")
    split_face_height: float = 0.3  # stacked layout: face height as a share of its 960 px panel
    scene_cut_threshold: float = 0.5  # histogram correlation below this = camera cut (snap, no pan)

    # Captions
    caption_style: str = "karaoke"  # karaoke (word-by-word highlight) | simple (whole line, no animation) | none
    caption_preset: str = "classic"  # look: classic (the CAPTION_* settings below) | punch | clean | boxed | neon
    #   | your own in data/caption_presets.json (see app/clips/presets.py)
    caption_position: str = "bottom"  # bottom | middle (two-speaker stack always uses the seam)
    caption_words: int = 3
    caption_font: str = "Arial"
    caption_size: int = 78  # ASS units on a 1080x1920 canvas
    highlight_scale: int = 110  # active word size in %
    caption_margin_v: int = 420  # px from bottom; keeps text clear of the Shorts UI
    # Sound design (sfx.py): whoosh on jump cuts + pop on keywords, and background music from data/sounds/music,
    # ducked under the voice. Defaults for new shorts; each short can switch them in the Shorts step.
    sfx_default: bool = False
    ace_step_launcher: Path = Path.home() / ".local/share/ace-step/ace-step"
    music_default: str = ""  # a file name in data/sounds/music ("" = no music)
    sfx_whoosh_db: float = -14.0  # effect loudness (the starter sounds peak near -6 dBFS)
    sfx_pop_db: float = -12.0
    # Script → Short exports: the narration is levelled to this integrated loudness (online platforms normalise
    # near -14) with a -1.5 dBTP true-peak limit, once per render. None = leave the narration as recorded.
    script_loudness_lufs: float | None = -14.0
    script_captions_avoid_faces: bool = True  # Script → Short: move a scene's captions off faces
    script_room_tone: bool = True  # story shorts (with shot specs): a quiet per-scene ambience bed
    shorts_loudness_lufs: float | None = -14.0  # every rendered short levelled to this (levels.py); empty = off
    music_lufs: float = -30.0  # every track is loudness-normalised to this (speech sits ~-16), then ducked ~7-10 dB
                               # under speech — the file's own loudness doesn't matter
    # Colour emoji (emoji.py, Noto Color Emoji downloaded once to data/emoji): one above a caption line when a word
    # has one (or you typed one into the transcript) + the hook emoji above the hook card. Per short (Shorts step).
    caption_emoji: bool = False
    # Feed versions (render.ASPECTS): besides the 9:16 short, also render "4:5" (Instagram feed, LinkedIn) and/or
    # "1:1" (X, LinkedIn) — own face-tracked crop (wider: more of the scene), captions/hook/logo re-placed.
    # Comma list for new shorts, e.g. EXTRA_ASPECTS=4:5 ; each short can switch them in the Shorts step.
    extra_aspects: str = ""
    # Clip judge (judge.py): every candidate checked for a missing setup / payoff, meaning kept, hook, value →
    # ready | trim (with a one-click fix) | needs_context | reject. One Gemma call per candidate after selection.
    judge_enabled: bool = True
    judge_context_seconds: float = 30.0  # transcript shown before and after the clip
    judge_think: bool | None = None  # unset = model default (gemma4 reasons): measured, reasoning off flagged 88 %
                                     # of clean clips and caught little; on: damage caught 100 %, ~12 s per clip
    # Learning mode (learn.py): study notes instead of shorts — summary, chapters, concepts, notes, quiz
    learn_think: bool | None = None  # unset = model default
    # Scene index (scenes.py): what is on screen, one keyframe per scene → vision Gemma, fed to clip selection as
    # ON SCREEN lines. auto = only videos that are more than a talking head (cuts / few faces); on = always; off
    scene_index: str = "auto"
    scene_span: float = 30.0  # s: one keyframe per scene, long scenes split into spans this long
    scene_min: float = 4.0  # s: shorter scenes are merged into the one before
    scene_max: int = 160  # keyframes per video at most (longer spans instead)
    scene_skip_cuts_per_min: float = 2.0  # auto: fewer cuts a minute than this…
    scene_skip_face_share: float = 0.75  # …and a face in at least this share of frames → talking head, skipped
    # Your voice (tts.py): Qwen3-TTS voice cloning in its own env, started only when a voice is built / speaks
    tts_python: str = ""  # python of the TTS env ("" = ~/miniconda3/envs/clipforge-tts/bin/python)
    tts_model: str = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"  # or Qwen/Qwen3-TTS-12Hz-0.6B-Base (less VRAM)
    tts_attn: str = "sdpa"  # sdpa (built in) | flash_attention_2 (needs flash-attn in the TTS env)
    tts_language: str = "Auto"  # English, Chinese, ... (10 languages; no Hindi) or Auto
    tts_timeout: float = 900.0  # s per worker run (the first one downloads the model)
    demucs_executable: str = "demucs"  # optional local CLI for source ambience; absolute path or on PATH
    tts_max_new_tokens: int = 2048  # ≈ 2.7 min of speech per line at 12.5 codes/s
    tts_sample_text: str = "Here is a quick test of this voice. If it sounds right, the new version worked."
    # Inserts (inserts.py): motion-graphics cards burned in when a number is spoken (stat_counter). Only approved
    # ones render; drawn by INSERT_RENDERER (pillow; a Blender renderer can plug into insert_render.py later).
    inserts_suggest: bool = True  # produce: Gemma picks which spoken numbers get a card (suggestions, not approved)
    inserts_auto: bool = False  # …and approves them, so they're burned in without a look
    insert_min_worth: int = 6  # Gemma's 1-10 "worth a card" below this → no suggestion
    inserts_max: int = 2  # per short, ≥ 3 s apart
    insert_renderer: str = "pillow"
    insert_count_seconds: float = 0.8  # the count-up; then it holds until the sentence ends
    insert_min_seconds: float = 1.8
    insert_max_seconds: float = 3.5
    # Hook title card: clip.hook as big text for the first seconds (top of frame; captions are at the bottom)
    hook_overlay: bool = True  # per-clip override in the Shorts step
    hook_seconds: float = 3.0
    hook_size: int = 84  # ASS units on a 1080x1920 canvas
    hook_margin_v: int = 260  # px from the top; clears the Shorts top bar
    hook_color: str = "&H00000000"  # ASS &HAABBGGRR — black text…
    hook_box_color: str = "&H0000FFFF"  # …on a yellow box
    caption_color: str = "&H00FFFFFF"  # ASS &HAABBGGRR — white
    highlight_color: str = "&H0000FFFF"  # active word — yellow
    keyword_color: str = "&H0055FF55"  # Gemma keywords — green


settings = Settings()
