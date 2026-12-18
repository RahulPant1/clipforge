# Voice: Voice Library, dubbing, re-voice, conversion

Qwen3-TTS cloning (own env), Kokoro and Chatterbox presets, per-clip dubs, re-voicing a recording, voice conversion, who-said-what by voice.

Code: backend/app/voice/ (this folder; moved from app/pipeline/ on 2026-12-08). API areas app/api/voices.py,
app/api/dub.py, app/api/revoice.py; workers in backend/tts/ (Qwen3-TTS, Kokoro) and backend/workers/ (Chatterbox,
speaker, convert), each in its own env. The brand voice (app/clips/voice.py, how posts sound) is Clips, not this.
BOUNDARY (tests/test_boundaries.py, PARTS["voice"]): Voice may import the core plus capture, judge, jumpcut, llm,
narration_review, scenes, shot_qa and transcribe from app/pipeline. Other parts may import only the public modules,
tts, kokoro, chatterbox, dub and ambience (Create narrates with them, Clips renders the dub track and ambience);
revoice, convert and speakers are reached through Voice's API areas (and the diagnostics probe). A new dependency
= add it there on purpose.

Module notes (moved from CLAUDE.md on 2026-12-07; keep them current when you change a module):

```
    UI                  RevoicePanel uses OutputControls for full recordings, conversions and pickups.
                        Line edits keep a browser backup per recording and sentence until saved.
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
```

## Environment (voice)
- TTS env (clipforge-tts): qwen-tts pulls torch 2.15+cu132, which SEGFAULTS on CUDA init with this WSL driver
  (592.82) → setup_tts.sh pins torch/torchaudio 2.9 cu128. The worker drops LD_LIBRARY_PATH (ClipForge's CUDA 12
  Whisper wheels must not leak in). Full fine-tuning (finetuning/sft_12hz.py) is all-parameter AdamW: 1.7B needs
  ~14 GB → not on 8 GB; the user chose cloning without training anyway.
