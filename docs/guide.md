# ClipForge user guide

ClipForge makes videos and posts on this laptop: shorts from long videos, animated stories, whiteboard explainers,
narrated shorts, voices, and a daily AI-news post. Nothing is sent to a cloud service.

Open it with the **ClipForge** shortcut on the desktop or in the Start menu (set up once with
`bash scripts/install_desktop.sh`, see [setup](setup.md#opening-clipforge)). Closing the window does not stop work in
progress; **Stop ClipForge** in the Start menu does.

## What do you want to make?

| I want to… | Go to | Time | Section |
|---|---|---|---|
| Turn a long video or podcast into shorts and posts | Clips → **Make shorts from a video** | 5-20 min | [Clips: shorts](#clips-make-shorts-from-a-video) |
| Get study notes, chapters and a quiz from a video | Clips → **Study notes from a video** | a few min | [Clips: study notes](#clips-study-notes-from-a-video) |
| Not sure which kind of video fits my idea | Create → **From an idea** | seconds | [Create: from an idea](#create-start-from-an-idea) |
| Make a short cartoon with talking characters | Create → **Animated story** | minutes (draft) to an hour+ | [Create: animated story](#create-animated-story) |
| Explain a topic with a hand drawing on a whiteboard | Create → **Whiteboard explainer** | ~1 min | [Create: whiteboard explainer](#create-whiteboard-explainer) |
| Have my script read over footage or pictures | Create → **Narrated short** | 5-30 min | [Create: narrated short](#create-narrated-short) |
| Design a character to reuse in stories | Create → **Characters** | 2-5 min | [Create: characters](#create-characters) |
| Clone my voice, or pick a preset voice | Voice → **Voice Library** | a few min | [Voice: library](#voice-voice-library) |
| Fix a sentence in a recording, or say it in another voice | Voice → **Re-voice a recording** | a minute | [Voice: re-voice](#voice-re-voice-a-recording) |
| Post about a new AI release (GPU Uncle) | Social → **Release Watch** + `/release-watch` in Claude Code | 15-30 min | [Social: Release Watch](#social-release-watch) |
| A daily India news / fun-facts carousel | Social → **Daily Dose** (research with `/daily-dose`) | ~10 min research, seconds to draw | [Social: Daily Dose](#social-daily-dose) |
| Turn a Teen Taal episode into stories | Social → **Podcast Stories** | GPU ~30 min, then reading | [Social: Podcast Stories](#social-podcast-stories) |

Times are on this laptop (RTX 4060, 8 GB). Features that need an extra install say so; see [setup.md](setup.md).

## Finding your way

- **Home** has one tile for each enabled part. Select the title to open the part or use the shortcut below
  to make shorts, start from an idea, re-voice a recording or review Daily Dose. A number badge counts items
  that need your attention.
- **Projects** on Home lists work from enabled parts. Search by title, type or ID and filter by part
  and status. Search covers the whole list, including rows beyond **Show more**. **Open** takes you
  to the selected project, post, recording, episode, draft or completed short. Use **Refresh** after
  adding files from another tool.
- Open a part and the rail on the left shows its screens. Each part's home page has **Start new** (what you can
  make) and **Your work** (cards with a picture; **▶ Play** watches a finished video in place).
- **Activity** and **Settings** are always in the rail. « hides the rail.
- **Settings** has tabs: **Parts** (switch a part you don't use off: it is hidden, nothing is deleted),
  **Visual identity**, **Writing style**, **Audiences** and **Ready to run?**. The model pill at the top right opens
  Ready to run? too. Select **View fixes** when a model is missing, then **Check again** after setup.

## Recovering edits

ClipForge keeps browser copies of text as you type in supported editors. These include clip posts, dubbing
and re-voice lines, ideas, story briefs and dialogue, explainer scripts, narrated shorts, Daily Dose lines,
Release Watch copy and Medium drafts. **Browser draft** in Projects finds unfinished Create text.
For edits to existing work, reopen the same item and field. **Restore** fills the editor for review.
Use its normal save or render control afterwards. Voice lines still save when you leave the field.
**Discard backup** removes the local copy. A successful save that matches the backup clears it.

Backups belong to this browser profile and address. Clearing site data removes them. They exclude
uploaded media and recordings. Save named drafts before changing computers or browser profiles.

## Reviewing an export

Use **Preview** to inspect the finished output in a larger view. **Edit** returns to the relevant controls
when the source is available. **Download** saves the selected output. Social carousels preview all pages.

**Check quality** runs a local FFmpeg scan on supported MP4 and WAV outputs. It checks readability,
missing streams, silence or possible clipping, and long black or frozen video sections. It also checks
caption timing and likely overflow when ASS or SRT subtitles are available. **Unknown** means a check
could not run. Review warnings in the preview, especially deliberate pauses, stills or fades. The checks
are estimates and do not inspect text directly in the final pixels. Downloads remain available.

## Work in the background

- **Activity** shows the video queue and the background queue. Both can make progress at once. Only one
  task can hold the GPU lock, so **Waiting for GPU** means the task has reached a step that needs it.
  **Next in queue** refers to that queue alone. **Open** jumps to the relevant project or podcast episode.
  You can close the browser tab while ClipForge works. **Finished in the last 24 hours** lists recent results.
- **Activity** refreshes NVIDIA VRAM and utilization about every five seconds while open. Time estimates
  use observed progress. Video estimates cover the current stage because progress resets between stages.
  A job waiting for the GPU or without enough progress samples has no reliable estimate.
- **Needs you** (top of Activity, amber badge): finished work waiting for you, such as a failed job, clips to
  approve, a short that did not render completely, or a story whose checks still fail. **Open** goes to it;
  **Dismiss** hides it until something else goes wrong there.
- **Stop** (on each Activity row and next to progress bars): waiting work leaves the queue at once; running work
  stops at the next safe point, which can take a few seconds. A stopped story edit leaves the story as it was, and
  **Try again** keeps the shots it already rendered.
- **Notifications:** tick **Notify me when long work finishes** on Activity. Work longer than a minute then shows a
  desktop notification when it finishes or needs you; click it to open the item.
- **Ready to run?** checks this machine: GPU memory, WSL memory, disk, FFmpeg, the language models, voices, images,
  AI motion, talking shots and expressions. Each line is ✓ ready, ! works with a fallback or slowly, ✕ cannot run,
  or – optional and not set up, with what to do. Forms show the lines that matter to them.

## Contents

- **Clips:** [make shorts from a video](#clips-make-shorts-from-a-video) · [study notes](#clips-study-notes-from-a-video)
- **Create:** [from an idea](#create-start-from-an-idea) · [animated story](#create-animated-story) ·
  [whiteboard explainer](#create-whiteboard-explainer) · [narrated short](#create-narrated-short) ·
  [characters](#create-characters)
- **Voice:** [Voice Library](#voice-voice-library) · [re-voice a recording](#voice-re-voice-a-recording)
- **Social:** [Release Watch](#social-release-watch) · [Daily Dose](#social-daily-dose) · [Podcast Stories](#social-podcast-stories)
- [Settings: brand and writing style](#settings-brand-and-writing-style) · [Housekeeping](#housekeeping) ·
  [Hidden for now: Daily tool post](#hidden-for-now-daily-tool-post)

## Clips: make shorts from a video

Paste a link or upload a video. ClipForge downloads it, writes down every word, picks the best 20-59 second
moments, and turns each into a vertical short with captions, plus posts for each platform. Everything runs on this
laptop.

A job moves through three tabs: **Review source** (Source · Transcript · Pick clips) → **Edit shorts** →
**Deliver** (Posts · Publish tracker). Choose *Review before rendering* (default) or *Autopilot* when you start.

**Autopilot** makes the shorts without stopping, and checks its own work:
- it looks at twice as many moments as you asked for and keeps only **complete** ones (the clip judge's verdict);
  a cut-off start or end is trimmed to whole sentences. If fewer are complete it makes fewer shorts, and if none
  are, the job waits in *Pick clips* for you instead of rendering cut-off clips;
- after rendering, every short is checked: sound level, clipping, and whether the captions cover a face. Captions
  are moved to the other position when that one is clear of faces;
- a banner on the job says what it chose, trimmed and fixed; anything left appears in **Activity → Needs you**.

**Time taken** (under the job's banners) shows how long the last run of each task took: finding clips, creating
shorts, a re-render. Open it to see where the time went: download, transcription, scene index, picking, judging,
rendering, posts, covers and checks. Model loading time is shown separately. The same numbers are kept in the
job folder's `timings.json`.

| Tab | What you do |
|---|---|
| **Source** | Watch the video. If the download failed, fix the cause and **↻ Retry**, or use a local file |
| **Transcript** | Read and search what is said (and, for screen or demo videos, what's on screen), fix misheard words, mark start/end to **add your own clip** |
| **Pick clips** | Gemma gives 2× the clips you asked for, each with the clip judge's verdict and a one-click fix. Trim, fix title/hook/keywords, **approve** → **Create shorts & posts** |
| **Edit shorts** | Watch the vertical shorts; per short change framing, captions, cards, voice, music, feed versions, cover → re-render just that one |
| **Posts** | Per-platform posts. Edit inline, 🎲 **New angle**, mark **Approved** |
| **Publish tracker** | Every short × platform: file links, one copy button per upload field, paste the live link to mark **posted**. Download the full pack |

### Start a job
- Paste a YouTube link **or** upload a video
- **Find videos:** search YouTube for a topic without an API key — long-form only, optional Creative Commons
  filter. Each result is scored 0–100 from its captions (how much of it is about your topic, with the best
  moments' timestamps); videos you already did are flagged. Optional **smart search**: Gemma adds 3 more angles
  to the query (one in Hinglish) and rates the top results from their captions
- **Batch:** paste several links, a playlist or a channel → one job per video, queued in order (private/live
  skipped). Tick results in Find videos to queue them too
- **Watched folder** (`WATCH_DIR`, off by default): drop a video in and it becomes a job once the file stops
  growing. Your files are only copied, never moved or deleted
- **Record video:** choose **Make shorts from a video → Record video** to capture the screen or webcam with your microphone,
  preview it, and use it as a source. New jobs can record up to ten minutes. **Re-voice a recording** also accepts
  short screen and webcam recordings. Capture requires browser device permissions and localhost
  or HTTPS. Screen recording captures microphone audio.
- **Topic (optional):** "salary negotiation" → Gemma only picks moments about it, rates each 1–10 for how
  on-topic it is (shown on the Pick cards) and drops the unrelated ones. Nothing found → retry with a
  broader topic; the download and transcript are reused
- **Faster start for links:** Whisper transcribes the audio track while the video is still downloading. A
  44-minute video was ready for picking in 168 s instead of 228 s, with the same words at the same times. If the
  audio-only download fails, Whisper runs on the video as before (`TRANSCRIBE_WHILE_DOWNLOADING=false` turns it
  off).
- **Per-job Whisper:** in **Make shorts from a video → Advanced settings**, choose **App default**, **Whisper Small**, or **Whisper Turbo** for source
  transcription. Turbo is useful for difficult Hindi or Hinglish speech. Model choices have separate transcript
  caches. ClipForge looks for an installed Turbo snapshot in `backend/data/models/whisper/large-v3-turbo`,
  and faster-whisper downloads the weights on first use if it needs them. For the CLI, use
  `--whisper-model large-v3-turbo` with a fresh output directory. Other Python projects can reuse these
  weights by passing the absolute directory path to `faster_whisper.WhisperModel(path)`. This model
  transcribes audio. Voice Library uses a separate model for speech generation.
- **Hinglish:** Hindi speech is written in Latin letters (`kismat`, `samajhna`) for captions, `.srt` and posts;
  switch back to Devanagari any time. Hindi and other Indic text is drawn with a font that has the letters
- **History:** every video gets a readable folder (shorts, covers, captions, posts) plus a spreadsheet of all
  videos and shorts (`data/library/ClipForge history.xlsx`); the New job form warns when you've done a video before

### Review source: transcript and clip picking
- Whisper transcription with word-level timing. Jobs reuse cached source videos and raw transcripts, and keep
  caption edits and Hinglish conversions in their own folders. The History sidebar shows reclaimable source
  cache space. With ClipForge stopped, you can remove `data/cache` to clear the shared cache.
- **Sees what's on screen:** for videos that are more than a talking head (screen recordings, slides, demos,
  b-roll), Gemma looks at one frame per scene and describes it, then picks clips from what is said *and* what is
  shown — a demo or a result on screen counts too. The Transcript step shows those scenes (with thumbnails) between
  the lines and searches them ("spreadsheet", "calendar"). Plain talking-head videos skip it automatically (no extra Gemma time)
- **Fix captions:** click any word Whisper misheard to correct it, or replace a word or phrase everywhere
  ("open ai" → "OpenAI"); captions, `.srt` and posts all use the fix. **Names & terms** on the New job form
  (remembered for all jobs) help Whisper spell your name, brands and jargon right from the start
- **Cut by text:** in the same word view, switch to ✂ Cut words and click words (⇧-click for a run) to cut them
  from the short — the pause around them goes too, captions and posts skip them, the preview jumps over them.
  Works with jump cuts off as well
- Gemma ranks moments by hook strength / self-containedness, writes title + hook + virality score
- Cuts snapped to sentence boundaries, overlaps removed, clips capped at 59 s (Content ID safe zone)
- **No-speech videos** (music, gameplay, sport, nature): when hardly anything is said, clips come from the
  loudest, busiest moments (loudness, motion, scene cuts), and Gemma *looks* at keyframes to score and title
  them; credits and title screens are marked down. Those shorts render without captions or jump cuts
- **Check before creating:** the Pick step opens with the judge's verdict on the whole job — how many of the shorts
  you asked for can be complete within 59 s, how long the incomplete ideas would need, and what to do (create fewer,
  allow longer clips, or skip a video that has no self-contained moment). It only recommends: **Approve only the
  complete ones** and **Apply all fixes** are buttons, and creating shorts from flagged clips asks you to confirm
- **Clip judge:** every candidate is checked like an editor would — does it start mid-thought or lean on something
  said before it, does it stop before its payoff, does the cut change what the speaker meant — and gets a verdict
  (ready / trim / needs context / reject) with the evidence and a one-click **Apply fix** that moves the edges to
  the right sentences. Rejected picks give their place to the next best candidate; in automatic mode the fixes
  are applied for you. **Check again** after you trim
- **Pick step timeline:** trim each clip on its audio waveform — drag the edges (they snap to sentence
  boundaries), drag the whole clip, click to seek; keyboard: `A` approve, `[`/`]` pick edge, `J`/`K` nudge
  (Shift = 1 s), `I`/`O` set start/end at the playhead, `Space` play
- **Hook variants:** ✨ More hooks on a Pick card — Gemma writes 5 title + hook pairs in different styles
  (question, bold claim, curiosity gap, POV, mistake…) from what's actually said; click one to use it

### Edit shorts
- Finished shorts appear as they render. Posts and covers follow automatically.
- **Even sound:** every short is levelled to the same loudness (−14 LUFS, what YouTube and Instagram play at),
  so a quiet interview and a loud vlog sound alike in the feed; the picture is not re-encoded
- Vertical 1080×1920 render + thumbnails + `.srt` export for YouTube upload
- **Face tracking:** crop follows the speaker like a camera operator — steady when they're still,
  smooth pans when they move, instant snap on camera cuts; leaves room in the direction they look.
  Shots with no face (slides, screen, b-roll) are shown whole over a blurred copy instead of a blind centre crop
- **Adjust the crop by hand:** ✋ drag where the crop sits at any moment of the short — it holds until your next
  key, or glides there
- **Choose who to follow:** on a Shorts card, pick a face found in the clip — the crop tracks only that person
  (podcasts where Auto follows the wrong one)
- **Two-speaker layouts:** podcast-style shots (two people side by side) become two stacked close-ups with
  captions on the seam — or a single close-up that **cuts to whoever is talking** (mouth movement per face;
  short "mm-hm"s don't steal the shot)
- **Jump cuts:** pauses > 0.4 s and filler words ("um", "uh") removed automatically using word timestamps, with a 10 ms audio crossfade at every cut so there are no clicks; optional 5% punch-in zoom on every other segment so cuts feel intentional
- **Animated captions:** active word pops in yellow, Gemma-picked keywords and numbers in green
- **Caption looks:** Classic, Punch (Impact, gold/cyan), Clean (sentence case, the spoken word lights up),
  Boxed (text on a dark box) and Neon (glow) — per short, with bottom/middle placement; add your own in
  `backend/data/caption_presets.json`
- **Hook title card:** Gemma's hook shown big at the top for the first 3 s (editable in **Pick clips**)
- **Colour emoji:** an emoji above a caption line when a word has one (money 💰, gym 🏋️ — or type one into the
  transcript), and the hook's emoji above the title card (open-source Noto Color Emoji, downloaded once)
- **Stat cards:** when a striking number is said ("40% of startups fail", "₹2.5 crore"), it counts up on a card
  with a short label at that moment. Numbers are read from the transcript — digits, words ("fifty percent"),
  Hinglish ("das hazaar"), lakh/crore — never made up by the model; Gemma only picks which ones are worth a card
  and labels them with words from the same sentence. Suggestions appear on the Shorts card: **Show** the ones
  you want, edit the label or timing, or add your own
- **Sound design:** optional whoosh on jump cuts and pop on keywords, plus background music from your own folder
  (`data/sounds/music`) that ducks automatically whenever someone speaks
- **Feed versions:** 4:5 (Instagram feed, LinkedIn) and 1:1 (X) renders next to each 9:16 short — their own
  wider face-tracked crop, captions and logo re-placed, same cuts
- **Reel cover:** every short gets a 1080x1920 cover — the speaker cut out with a white outline on a blurred,
  brand-tinted copy of the frame (or the plain frame), with the cover text kept inside Instagram's grid crop.
  Change the text, style or frame; included in the export pack
- **Quote cards:** a line actually said in the clip, set big next to the speaker — 1:1 for X, 4:5 for LinkedIn
  and Instagram. Picked automatically (never written by the model), or type your own
- **Local B-roll:** in **Edit shorts**, add up to 12 local MP4 cutaways per short and set their output start and end
  times. Cutaways use separate ranges. The footage loops if needed, fills the picture, and leaves the short's
  captions and audio mix in place.
  To get suggestions, put descriptively named MP4s in `backend/data/broll` or set `BROLL_DIR` in `backend/.env`.
  **Find matches in local B-roll** compares file and folder names with the short's title, keywords, narration,
  and available scene descriptions. Review a match and choose **Use cutaway** to attach it.

### Your voice on a short (needs the Voice install)
- **🎙 Replace voice:** on a short, rewrite any sentence of its dialogue and have a Voice Library voice say it —
  each new sentence is placed where the original was said (sped up a little if needed, flagged "too long —
  shorten" if it can't fit), captions follow the new words, and you can regenerate a single line. The whole clip
  audio is replaced (add music under it if you like); lips won't match on a speaker's face. Marked 🤖 AI voice
- **Audio and export:** after approving clips, choose **Keep original audio** or **Use a saved voice**.
  With a saved voice, select the shorts and voice version, then prepare scripts
  from the transcript or request a narration rewrite, then review the wording and preview the first line over
  the picture. Queue narration and follow each short's progress in the workspace. ClipForge continues with the
  tab closed while its backend is running. Use **Retry failed narrations** for failed or interrupted shorts,
  then choose **Create shorts & posts** to export.
- **Narration script check:** likely mid-sentence openings and incomplete lines are flagged during review.
  Use **Suggest a fix** beside a flagged line to review a rewrite based on the surrounding transcript. Changes
  apply only when you accept them. A batch shares one voice-model load and one word-timing model load for
  the lines that need generation.
- **Narration duration** is available in batch narration and under **Edit shorts → Replace voice**.
  **Preserve video duration** fits the script with pitch-preserving tempo adjustment.
  **Preserve voice naturalness** keeps the speech at its generated speed and extends the picture as needed.
  **Smart duration fitting** trims gaps between lines, caps speedup at 15%, and allows up to four extra
  seconds. Optionally set a maximum export duration in seconds. Trim a source clip that already exceeds
  the limit. ClipForge shortens or omits the end card if needed to respect the limit.
  Review the estimated speech duration, tempo and video duration before generating.
  Estimates use the saved voice version's pace after three distinct completed lines, and use source timing
  until then. Open a short's script review in a batch to override its duration mode or Smart limit.
  ClipForge keeps each override when retrying failed narration.
  **Fit before queueing** shows every prepared short's estimate and flags likely overruns. Review and
  accept a suggested shorter line directly from the summary. Use **Review issues** to jump to overruns,
  flagged lines, stale takes, or unlabeled speakers in clips with multiple assignments.
  Choose **Suggest shorter wording** in batch narration to review a more concise script before generating speech.
  **Match source cues** and **Scene-aware pacing** remain available for cue-based timing.
- **Pronunciation and speaker voices:** save all-voice or voice-specific spoken spellings under **Voice Library →
  Pronunciation dictionary**, then test them under **Try it**. Caption spelling stays intact. In a short's
  script, label the speakers and assign a saved voice to each, with an optional per-line override.
  Use **Select lines to label** to apply one speaker label to several script rows at once.
  **Generate pace sample** under **Voice Library → Try it** measures three lines with the selected version
  and lets you listen to them before starting a narration batch.
- **Generated take checks:** after generation, ClipForge compares the intended spoken text with what Whisper
  heard. Flagged lines show likely number changes, omissions, or wording differences. Listen to confirm and
  optionally ask Gemma for a suggested fix. The check uses spoken aliases where configured.
- **Narration line review:** expand **Compare source and generated audio** beside a flagged or generated
  line to replay **A · Original** and **B · Generated take** from the same line start. The panel shows the
  assigned voice, raw take length, and fitted playback speed when available. Source excerpts are capped at 30 seconds.
  **Suggest speaker labels** proposes labels from clear mouth movement in two-person shots (👄 left/right) and, when
  Chatterbox is installed, from the voices themselves (🎙 Speaker 1, Speaker 2…), so off-camera dialogue and edits that
  cut between people get labels too. Voices are named after the faces when both agree. Lines under a second are left
  for you. Select the suggestions you want to apply.
- **Preview export:** choose a start and up to 10 seconds on the output timeline to review current captions,
  narration and audio mix at lower resolution. Find the preview next to ready narration or on the Shorts step.
- **Manual scene anchors:** under **Edit shorts → Replace voice → Scene-aware pacing**, pair a point in the source
  video with a point in the generated voice track. Manual anchors take priority over nearby automatic cuts.
  **Compare with automatic timing** lists every scene cut with where it lands without your anchors and with them,
  and renders the same few seconds both ways, side by side (**Play both**).
- **Preview a narration line:** use **Preview this line in export** beside a generated line in an active dub
  to open the final mix and captions around that line.

### Deliver: posts and publishing
- **Posts for every platform:** for every short, Gemma writes platform-native posts —
  YouTube (title, description, tags, pinned comment), Instagram (caption + **carousel images**),
  X (single post or thread, 280-char safe), LinkedIn (hook-driven post)
- **Where this fits:** every clip in **Pick clips** shows a 1-10 score for YouTube Shorts, Instagram Reels, X and
  LinkedIn. The scores read the clip as it is now: its length, the hook, the clip judge's verdict, numbers, what is
  on screen, work and career words (LinkedIn), opinions and lists (X), and swearing (marks LinkedIn down). It names
  the platforms the clip is best on. **Why?** lists the reasons. **Ask Gemma why** has Gemma read the clip and give a
  one-line reason per platform, mixed into the score. That takes about 3 s per clip once the model is loaded. A
  trim marks Gemma's answer outdated. The Posts step shows the clip's fit next to each post. Set `POST_FIT_MIN`
  (e.g. 5) in `backend/.env` to skip posts for platforms a clip fits below that score. **Write it anyway** writes
  one on demand. The default writes every post.
- **Audiences (Settings → Audiences):** for each platform, say who you talk to, what they come for, and notes (tone,
  language, what to avoid), or untick a platform you don't post on. Every post is then written for that reader. The
  facts still come only from the clip, and posts never claim you are one of the readers. **Where this fits** adds
  points where a clip's words match that audience ("matches your audience: job"). Gemma's reasons are judged for that
  audience too. A platform you don't post on gets no posts, and its badge is greyed. Nothing filled in = everyone,
  as before.
- **Post language:** posts follow the language spoken in the video. Hindi speech gets **Hinglish** posts in Latin
  letters, or Hindi in Devanagari when you kept the captions in Devanagari. English speech gets English, or your
  `CONTENT_LANGUAGE`. Choose another language on the New job form (**Posts in**) or at the top of **Posts**. A
  switch applies to new posts, **🎲 New angle** and **Write it this way**. Posts already written stay as they are and
  show which language they're in. Hindi hashtags keep their vowel signs.
- **Content plan (top of Posts):** the whole video at a glance. For each platform it lists the approved shorts that
  fit it well (7+ of 10), best first, marked **post first**. A platform you post on whose shorts all score lower
  still gets its best one if that scores 5 or more. Each one gets a format that suits what the clip has: a list
  becomes an X thread, an Instagram listicle or a LinkedIn framework. A number leads an X post or a YouTube title.
  A lesson becomes a LinkedIn lesson. An opinion becomes a hot take. Shorts on one platform get different formats.
  The plan also names extras that apply (the Instagram carousel, quote cards). It shows whether each post is
  already written that way. **Write it this way** rewrites the post in that format. Shorts that fit nowhere well
  are listed under **Left out**, with the reason. The plan uses rules only, so it is instant and follows every
  trim or edit.
- **Variety engine:** 5–6 creative angles per platform (hot take, thread, POV, myth vs fact, framework, …)
  rotated so consecutive posts never feel templated; recent openers are banned; **🎲 New angle** button
- **Export pack:** one zip with shorts, captions, post copy, carousels and a `titles.csv`

### Behind the scenes
- Web UI with live progress (pushed over Server-Sent Events — no polling), preview, download — plus a CLI.
  Watch a job from a terminal: `curl -N localhost:8000/api/jobs/<id>/events`
- One-GPU-friendly: models load sequentially and are freed between stages
- **Retry failed jobs:** picks up where it stopped — a finished download or transcript is reused
- Safe while you edit: busy jobs can't be deleted, and edits made while Gemma writes a new angle are kept

## Clips: study notes from a video
- **📚 Study notes from a video:** choose **Clips → Study notes from a video** (or **Make study notes** on any job) for a
  summary, chapters (ready to paste into a YouTube description), key concepts, timestamped notes, a quiz,
  hands-on exercises and what to learn next — every point jumps to where it's said; download it all as Markdown

## Create: start from an idea
Create → **From an idea** (or **Make a video from an idea** on Create's home): describe the video in a sentence.
ClipForge recommends an animated story (characters named or a scene described), a whiteboard explainer ("explain",
"how does…", "what is…") or a narrated short (anything else), says why, and opens that screen with your brief filled
in and the characters it names selected. Pick another kind if you prefer.

## Create: animated story
Needs the Images and animation install. **Create → Stories**, or **Animated story** on Create's home.

- **Story quality** (one choice on the form): **Best** = quick draft first, then AI motion and voice-driven
  talking shots (an hour or more; quick lips if this machine can't run them). **Balanced** = quick draft, then AI
  motion with quick lips. **Fast** = camera moves and quick lips only (minutes). **Custom** shows each option.
- **Your stories** are cards with the first shot on **Create**'s home: **▶ Play** watches the short in place,
  **Open** goes to the editor.
- **The editor:** at the top, anything the checks still flag (with one button to fix it), the quick-draft bar and
  **Whole-story options** (talking shots, caption script). A strip of shot pictures jumps to any shot. Each shot
  shows its picture, its lines (edit, **Re-record**, ✕ remove, **+ Shot**) and **New picture**, **Try AI motion**,
  **Starts at line**, **Delete shot**. **More for this shot** holds sounds, faces, what is on a character and
  re-framing; its title says what is set ("Zara: surprised").
- **Automatic retakes:** when a story is finished every shot is checked. A shot whose picture froze, jumped or
  drifted, or whose character looks the wrong way or is not recognisable, gets one new take automatically (up to
  two shots per story), kept only if the story then passes more checks. Voice-driven talking shots are not retaken
  automatically (10-20 minutes each). Whatever is left appears at the top of the editor.

- **How it works:** give a brief and
  pick up to 4 cast members (each format sets its own range). The story model (`qwen3:8b`, Gemma if it isn't installed) writes one-sentence dialogue
  lines and a shot list. Each draft is checked against the brief: the events must happen in order, the ending
  must land in the last two lines, and no line may repeat. A draft that fails is rewritten, up to three times.
  ClipForge then:
  - records the narration first, so shots follow the real line timings;
  - plans coverage: close-ups on speaker changes, listener reactions, and two-shots, with a silent opening
    wide shot and closing close-ups;
  - composes the stills;
  - adds motion (LTX 2B by default, Wan 2.2 5B optional);
  - makes the speaking shots talk from the voice;
  - adds room tone, action sounds and an optional score;
  - cuts the short and runs **Check shots**.

  Stories run in the background, one at a time.
- **Length:** pick 15, 20, 30 or 45 s on the form, or write "about 20 seconds" in the brief (default 20 s). The
  writer is told how many lines fit, and a draft that runs more than about 15 % over or short is written again.
  Every line costs about a second of its own, so short stories have few lines rather than tiny ones.
- **Quick draft first** (on by default): the story is made with camera moves and quick lips instead of AI motion
  and voice-driven talking shots, so it takes minutes, not an hour. Check the script, timing, pictures and props, and
  fix them with edits (seconds on a draft). Then press **Make the final version**: only the motion is rendered again
  (LTX and S2V, as chosen on the form). Script, voices, stills, faces, sounds and music are kept, and the draft stays
  watchable beside the final short. The draft already has the final version's shots, so nothing moves.
  To keep the GPU free while you work, set a time under the button and press **Plan it**. The default is 23:00,
  and the final version starts then. Planned items are listed in **Activity → Planned**, where you can cancel
  them. A plan survives a restart; if ClipForge was closed at that time, it starts as soon as ClipForge runs again.
- **If an edit stops** (out of memory, ComfyUI crashed, ClipForge restarted), the story stays as it was and the editor
  offers **Try again**. Every shot that edit had already rendered is kept, so a final render that stopped after 5 of
  8 talking shots only renders the last 3.
- **Time estimate:** under **Make the story**, the form shows how long it will take on this laptop for the chosen
  length, characters and talking mode, and what quick lips would take instead. With a quick draft it
  shows the draft's time and the final version's time separately. It starts from
  stories measured with WSL at 12 GB and learns from each new story's own timings.
- **Props in the stills:** objects the story is about (a bowl of eggs, a blanket) are drawn once per story and
  placed into every shot that uses them: at the characters' feet in wide shots, in the foreground of close-ups.
  An object counts only if the brief, a line or the shot's action mentions it. In the shot editor, **Re-frame** has
  a Props box (up to two, comma-separated) to add, change or clear them for that shot.
- **Held objects and messy faces:** when a shot's action says a character holds a prop ("Tiko holds the cake"), it is
  placed in front of them at hand height instead of on the floor. When the story puts something on a character —
  flour on a face, paint, mud, chocolate, soaked, snow on the head — it is drawn on that character from the shot where
  it happens (in an action, or a line such as "why is your face white?") until a later action cleans it off. The
  object the brief ends with is shown in the last shot. In the shot editor, **On them** changes or clears what is on
  each character, and **Put down** stands a held object beside them. Captions also keep clear of the characters'
  faces where the face detector misses a cartoon face.
- **Edit one part of a story:** re-record or ✕ remove a line, regenerate a shot's image or motion, re-frame, cut, delete or
  add a shot, change a character's face, or switch an action sound. Only what the change touches is re-made.
  If an edit fails, the story stays as it was.
- **Try AI motion** generates one LTX take with quick lips for the selected shot. Compare the current and new shots, then
  choose **Use new take** or **Discard preview**. Only one motion preview is held per story. If you edit the story
  before choosing, make a fresh preview. Approved takes and draft shots marked **Keep for final** carry through
  **Make the final version**.
- **Story formats and series:** dialogue, comedy, fable, POV, explainer, bedtime and ad templates. A series keeps
  its cast, sets and theme music across episodes, and the writer sees earlier episodes so plots don't repeat.
- **Cast:** 12 original starter characters, 6 human and 6 animated. Each has a fixed description, voice and
  seed. Add your own or edit them. Human characters keep their face and outfit across shots through
  IP-Adapter (`bash scripts/setup_cast_identity.sh`).
- **Design characters (consistent animation):** each animated character is drawn once as a full-body sheet,
  cut out, and placed on one shared set per location. Shots are composed from those same pixels, never
  redrawn, so wide shots and close-ups show the same character.
  - Close-ups crop a 2× upscale of the sheet.
  - The lighting is matched gently to the set.
  - An identity check (DINOv2) re-renders a shot that drifted and flags one that might have.
- **Talking shots:** Wan 2.2 S2V animates lips, head and blinks from each speaker's voice. Clips are checked
  for text the model invented; a clip with such text gets one re-render and the cleaner take is kept. With too
  little RAM, or `TALK_ENGINE=mouth`, speaking shots get **quick lips** instead: LivePortrait opens and closes the
  character's own lips with their lines (and blinks every few seconds) on every frame of the shot, about 20 s per
  shot. Whatever the motion model did to the mouth is undone first, so there is never a second mouth. It works for
  animated characters (even Tiko's muzzle) and for human cast. It needs LivePortrait
  (`bash scripts/setup_liveportrait.sh`); without it a painted mouth is used. In the shot editor,
  **Talking shots** switches between **Every line voice-driven**, **Key lines only** and **Quick lips**,
  and re-makes only the speaking shots whose way of talking changes. Stills and silent shots are kept.
  **Key lines only** gives S2V to two speaking shots (`STORY_S2V_KEY_SHOTS`): the one with the last line (the
  punchline), the opening speaker, then emotional lines. The rest get quick lips, so a final version takes
  a fraction of the time. Choose it on the story form under **Custom → Talking shots** as well.
- **Hindi captions:** a story whose lines are in Hindi (characters with a Hindi voice) shows them in Hinglish
  ("are beta, phone rakho") by default, since most viewers read that faster. English words keep their English
  spelling (phone, app, startup). **Hindi captions → Show in Devanagari** switches; it only re-cuts the short.

## Create: whiteboard explainer
Works with the basic install (Kokoro, Chatterbox or a saved voice for narration).

- **✏️ Whiteboard explainers** (**Create → Explainers**): give a topic, get a
  drafted script to edit, or use your own. Pick a voice and choose 16:9 or 9:16. A hand holding a marker draws
  every section stroke by stroke:
  - handwritten headings in Patrick Hand;
  - emoji icons drawn as an outline, then coloured in;
  - code typed with red keywords;
  - diagrams: flow, list, table, compare.

  The hand leaves the board between items, as a person drawing would. A quiet marker-scratch sound plays under
  the drawing. **Copy YouTube chapters** gives chapters made from the section headings.
  - The video is drawn on the CPU; only the voice uses the GPU. A 20–30 s explainer takes about a minute.
  - **Edit sections** changes one section's heading, icons, diagram or code, or re-records one line.
    Only the affected sections are redrawn, in about 10–15 s.
  - **One board per idea:** like a teacher, 2–3 lines about the same idea share a board. The first line writes the
    heading, and each next line adds its icons with a short handwritten label beside the others (side by side on
    16:9, one under the other on 9:16). The board clears for the next idea. Diagrams, code and the closing takeaway
    get a board of their own. In **Edit sections**, **Add to the board before** moves a line onto the previous board
    or back to its own.
- **Your explainers** are cards on **Create**'s home with a still of each one; **▶ Play** watches it there.
- **Topic ideas from your newsletters:** type `/explainer-ideas` in Claude Code. It reads your Gmail label "AI News
  & Info" (read only) and adds topic ideas in its own words. They appear at the top of **Create → Explainers**:
  **Use** puts the topic in the form, then **Draft a script** writes a script from scratch; **Drop** hides an idea.
  No newsletter text is used.

## Create: narrated short
Your script read by a voice (yours or a preset) over your own footage or generated pictures. It used to be called
*Script → Short* and *Content Creation Studio*.

### What it makes
- A captioned 720×1280 short (or a 1280×720 landscape explainer) with a separate SRT, from a script and a voice.
  Narration is up to 60 seconds for shorts and up to four minutes for landscape explainers.
- The workspace keeps the portrait preview beside three tabs: **Script**, **Storyboard** and **Finish**.

### Start
- For a first cut, enter a brief or paste a script, add optional source notes, choose a voice, and select
  **Generate first cut**. ClipForge reuses theme matches when a theme is selected, queues missing images,
  and prepares the narration and scene cuts. **Generate missing music** is optional. Image generation
  continues while the tab is closed; audio and final assembly resume when you reopen the draft.
  To change a scene, use **Revise opening narration line** or select replacement footage. Preparing the
  revised narration reuses unchanged takes when the voice and spoken text match.
- To start with a topic, open **Draft a script from a topic**, give Gemma a brief, then edit the script and
  choose a voice.
- **With your own footage:** paste a script, choose a saved voice version, and arrange up to six MP4s from your
  local B-roll library. Footage plays in order for equal parts of the narration. A clip up to two seconds
  shorter than its scene holds its last frame, so a generated take does not restart mid-scene; longer gaps
  loop, and still-image motion always loops because it is rendered as a seamless cycle.
- **Save draft** keeps your script, voice, footage order, scene timing, and any current preview in local
  ClipForge data. In **Listen by script line**, **Retake** regenerates just that line with the same wording.
  Later captions and line-based cuts follow the new timing. Save again to keep the new take with your draft.
- Generating storyboard images saves the draft and starts a background job. You can close the browser tab and
  reopen the draft from **Home → Recent**. Each scene shows its status, and **Retry failed scenes**
  keeps completed images. ClipForge must stay running for the job to finish. On a GPU-memory error it also tries a
  lower-memory mode. The current workspace is recovered when reopening Narrated short in the same browser,
  including your script, selected voice, storyboard images and narration preview. Use **Save draft** to keep a
  named copy in ClipForge.

### Narration and dialogue
- **Preview narration** lets you listen before rendering and reuses the same audio
  and timing in the export. Under **Scene timing**, choose **Start scenes at script lines** to place each visual
  change at a specific line of the preview. With footage selected, use **Suggest B-roll plan** to review a
  Gemma-proposed sequence. Gemma describes only your shortlist and reuses descriptions of unchanged footage.
- **Dialogue: voices and pauses** (below the voice) gives any script line its own voice, such as a
  second character in a Kokoro preset, and a pause before it. The first line's pause is a lead-in. Each
  voice is loaded once for all of its lines, and changing one line's voice or pause re-records only what
  changed. Captions and line-based scene starts follow the spoken words, and a lead-in stays in the first scene.
- **Narration voice** lists your saved voices and, when installed, the local Kokoro presets: five English voices
  and four Hindi voices (two women, two men; see [setup](setup.md#kokoro-narration-voices-cpu)). A Hindi voice
  pronounces Hindi only when the line is written in Devanagari ("अरे बेटा, फ़ोन रखो"). A line in Latin letters is
  read as English in the same Indian voice. In **Stories**, a character with a Hindi voice speaks Hindi: the
  story is written first, then the local model rewrites that character's lines in Devanagari. Characters
  with English voices keep English lines, so one scene can mix both.

### Storyboard
- Under **Storyboard → Generate a standalone image**, use a prompt to preview, regenerate and save
  individual images as B-roll, or choose **Plan images from script** to draft a sequence of up to six scenes.
  Select a storyboard thumbnail to edit its prompt and review its image. Choose **Use storyboard and continue**
  to prepare the narration and open **Finish**, then choose **Export short**. The optional pan and zoom applies
  to the saved footage. Saved drafts also keep the storyboard and its generated previews.
- In **Storyboard → Theme library**, tag generated images, local videos, and selected music with a theme and
  description. **Find matches for this story** uses Gemma to propose reusable assets and explain its choices.
  Apply the suggestions to empty scenes, then generate any remaining images or use the suggested music prompt
  in **Finish**. For visual continuity, select an approved scene image and choose **Use as visual reference**.
  Gemma describes the actual image, and future scene prompts include that editable description. Each image
  can use a still frame, slow push, side pan, or the default pan and zoom.
- In a storyboard scene, open **Compare footage takes** to preview the current visual beside another
  local B-roll asset. **Use this take** replaces that scene's footage and keeps its narration and manual
  start time. The selection is saved when the scene belongs to a saved draft.
- For a continuity comparison, approve one generated still as the visual reference. Generate the same
  storyboard prompts first with **Use reference pixels** off, then with it on. Set a **Comparison seed**
  to use the same starting seed for each scene across both runs. The second run uses built-in
  SDXL image-to-image conditioning with the same approved still for each queued scene. Compare subject identity,
  setting, framing variety, and how many scenes you would keep. The option is off for new drafts.
- Images need the local ComfyUI install ([setup](setup.md#images-and-animation-comfyui)).

### Finish
- The **Finish** review desk keeps the timeline below the preview and the review queue and scene controls alongside it.
  Select a scene to hear, revise, regenerate, or approve individual lines. Use **Preview this scene** to play
  just that scene with its visuals, narration, captions, graphics, and music mix. Caption styling, graphics, background music,
  and the YouTube upload package are in collapsible panels below the desk.
  **Take history** lets you listen to earlier takes and restore versions with matching wording and voice.
- The timeline lets you seek by scene or narration line. Select **Play full cut** to preview footage,
  narration, captions, graphics, and the music mix together before export. The scene strip, narration markers,
  and playhead seek the video while full-cut playback is open. Export reuses the current preview when
  its render inputs still match. Use **Review queue** to jump
  to flagged lines or scenes with unapproved takes. Approving a take clears its queue entry.
- In **Finish → YouTube upload package**, review claims, choose a title, edit the description and source
  credits, and select a thumbnail frame. The ZIP contains the video, SRT, JPEG and upload copy.
  After **Play full cut**, **Compare thumbnails** draws the best few frames in each title style side by side
  (title at the bottom, the speaker cut out, no text; landscape: title on the left, at the bottom, no text).
  Click one to use it. Landscape exports get a 1280×720 YouTube thumbnail. A finished export's thumbnail can be
  changed later under **Change the YouTube thumbnail**; the ZIP is rebuilt with it.
- Open **Caption styling** in **Finish** to use the same font and colour presets as
  the Shorts editor, choose animated or simple captions, and set their position. Turning off burned-in
  captions still produces a separate SRT. Animated captions can use the brand colour (Settings → Visual identity).
- In **Finish → Background music**, select and audition a track from the shared music folder or choose
  **Suggest from script** to get an editable Gemma prompt. **Generate instrumental** uses the shared local
  ACE-Step launcher, defaults to 20 seconds before you have a narration preview, and saves its WAV in the
  same music library for other projects. Export loops, fades and ducks the track under the voice.
  Music generation needs the ACE-Step launcher ([setup](setup.md#extras)).
- In **Finish → Animated graphics**, prepare narration timing and add an arrow, label, or highlight.
  Choose the line that cues it, its position, and how long it stays on screen. The graphic follows the
  timing of the current narration take and is burned into the exported video.

### Landscape explainers
- In **Script**, select **Landscape explainer** for 1280×720 output with up to four minutes of narration.
  Each storyboard scene is a chapter. Use **Chapter timing** (or **Scene timing** for vertical shorts) in
  Finish to select a boundary, scrub to the desired time, and choose **Set scene start at playhead**.
  **Undo** restores the previous timing. Chapter previews render one scene. Landscape exports reuse unchanged
  prepared chapter footage from disk. Final captions, graphics, and audio are composed for the complete cut.
- **Send to Shorts** (under a finished landscape export) makes a video job from it, as if you had uploaded the
  video. The job uses the script's own words and timings as its transcript, so nothing is transcribed. It keeps
  the title and the chapters, and puts your reviewed source credits under every YouTube Shorts description. Posts
  do not credit the video as someone else's clip. Pick, edit and publish the shorts as for any video.

## Create: characters
Needs the Images and animation install. **Create → Characters**.

- **🧑‍🎨 Character Studio** (**Create → Characters**):
  - **From a description:** a new design character in about 1–2 minutes.
    **Make 3 designs to pick from** (about 3–5 minutes) draws three takes of the same words; **Use this one** turns the
    pick into the character and discards the others (**Just one** keeps the old single design). Look chips (cute and
    round, small child, robot…) and an **Outfit and colours** field are added to the description; the line "Sent as"
    shows the exact words. Your existing characters show as thumbnails so a new one can match them.
  - **Edit name, voice, height** on a character you made saves in place with no redraw (stories keep using it).
  - **New outfit:** same face, new clothes. Describe the outfit, get three takes (~2 min), pick one: it replaces
    the design and the character keeps working in every story.
  - **Make a variation:** Similar, Family member, Younger, Older or Rival opens the description form pre-filled
    with the words changed for that kind, in the same style, so the new character looks like it belongs.
  - **Make a cast from a theme:** type a theme ("Indian office comedy", "school kids", "AI lab"), pick how many (2–6)
    and a style. The story model suggests different characters (a boss, an intern, a granny, a pet…) with a name,
    a look and a voice; change or leave out any of them, then **Draw**: each gets three designs to pick from, one
    after another in the background (about 3–5 min a character). Nothing joins your characters until you pick.
  - **Used in** lists the stories and narrated shorts that use the character, and marks the Release Watch host.
  - **From photos:** 1–5 photos of a real person who agreed (a consent tick is required). The photos are
    checked, a vision model writes an editable description, and you pick one of three takes, from more
    cartoon to closer to the photo. Each take shows how close its face looks to the photo (as a percentage, for
    comparing the three takes with each other) and whether its skin, hair or top colour differs. If the person is
    holding something in a photo (a glass, a phone), the studio warns: it can come along into the takes.
  - **Talking test clip** (~7 min): a line spoken in the character's voice, to try a character before using it.
    While it runs, the close-up it starts from is shown.
  - Deleting a person removes their photos, takes and character.
- **😀 Expressions** (Character Studio panel): happy, laugh, surprised, wink, look left/right, sad and angry, at a
  strength from 0.5 to 1.5. LivePortrait (MIT) *warps* the portrait's own pixels, so eye colour, goggles and
  freckles never change. Install it with `bash scripts/setup_liveportrait.sh`.
  - About 11 s per character, using 1.2 GB of GPU memory.
  - Happy, laugh and surprised are clear on every character. Sad and angry stay subtle.
  - In stories, each line gets a mood. The speaker makes that face and the listeners react. You can change any
    face in the shot editor.
  - Silent reaction shots with an expression move the camera only (depth parallax), so the face stays exactly as
    warped.
- **🕺 Poses** (Character Studio panel, design characters): pointing, thumbs up, arms crossed, shrug, thinking,
  holding up a card, waving, facepalm, celebrating, hands in pockets. Each is drawn once from a stick-figure pose
  while the character's portrait and design hold the look, cut out and saved as a transparent PNG for posters.
  **Make all** takes about 2 minutes (~12 s a pose); **Redo** draws a new take of one pose.
  - Needs the OpenPose ControlNet (`xinsir-openpose-sdxl-1.0.safetensors` in ComfyUI/models/controlnet, 2.5 GB,
    Apache-2.0).
  - Honest limits (first run on GPU Uncle, 2026-12-10): the face and glasses hold in every pose, but clothes
    colours can drift (a grey vest instead of orange), small hand gestures (thumbs up, the card) are often not
    drawn, and some takes keep a grey haze or a patch between raised arms. Redo until a take looks right.
- **Style** (description form): 3D animated (default), flat 2D vector, clay, comic ink, anime, pixel art or paper
  cut-out. Each character keeps its own style; a story whose cast mixes styles gets a warning.
  Six starter characters show each new style: Dash (comic ink), Hana (anime), Bumble (clay), Priya (flat 2D),
  Gizmo (pixel art) and Nana Rosa (paper cut-out).

## Voice: Voice Library
- **🗣 Voice Library:** several voice profiles — yours, or anyone who agreed (a consent tick when you create one).
  Record or import takes, fix their words, build. Each build is a new **version** with its own test sample, so you
  can add recordings later and **compare** v1 against v2 on the same sentence. It's reference-based cloning, not
  training: the voice is averaged over your takes (ones that don't sound like the rest are left out) and the
  clearest take sets the pace and tone; the model itself never changes. Runs only when you ask (Qwen3-TTS, Apache
  2.0, in its own environment — `bash scripts/setup_tts.sh`). English and 9 other languages; no Hindi yet

Setup and recording tips: [setup.md](setup.md#voice-cloning-voice-library).

## Voice: re-voice a recording
Needs the Voice install.

- **🔁 Re-voice a recording:** under **Re-voice a recording** (Voice), record or import your narration (audio or video, up to 3 min)
  and have it spoken again in any library voice — every sentence starts where you said it, so the timing and pauses
  stay (your intonation doesn't: the voice reads the words its own way). A video keeps its picture
- **🎭 Keep my delivery:** with a voice chosen, this converts the recording itself instead of re-speaking it: your
  words, timing, pauses and intonation stay and only the voice changes (Chatterbox voice conversion, runs locally,
  about half a second per second of audio). Sentence edits don't apply to it; the result is listed as "Your delivery".
  Chatterbox adds an inaudible watermark to what it makes.
- **Sentence pickup:** in **Re-voice a recording**, choose a voice, edit the sentence, then
  select **Replace only this sentence**. The download uses the original recording and replaces only that
  sentence's audio window. To combine fixes, use **Select sentences for pickups** and export up to 20
  selected sentences together. Each export starts from the original. If a replacement needs too much
  speedup, shorten the wording and try again.

## Social: Release Watch

**Social → Release Watch**: GPU Uncle (a design character; Series settings → Host) reacts to one AI release a day.
You get a one-pager (1080x1350) in a retro comic style plus up to three detail pages and a caption. The one-pager
reads top to bottom:
- a headline written for that release, with the model name under it
- GPU Uncle (his face and what he holds fit the news) and his line in a speech bubble
- three numbers, rounded for reading (1M, not 1,048,576)
- **The clever bit**: how it works in one sentence, with a small illustration
- **Why care?**
- **Hype check**: exactly what is still unproven. The colour shows solid, mixed or unproven.
- the **GPU check**: the minimum GPU memory it needs (the maker's figure, or an estimate from its size and the
  smallest official version) and which common cards it fits: 8, 12, 16, 24 or 48 GB. API-only releases say so
- the sources, with "Less hype. More bytes." in the footer

- **The research happens outside ClipForge.** In Claude Code, type `/release-watch` in this project. In Codex, ask
  it to "do the Release Watch research". Both follow docs/release-watch-research.md and only use pages on the
  approved list (backend/app/social/release_sources.json: the makers' own blogs, docs, model cards and GitHub / Hugging Face
  orgs; edit the list to add a maker). A run goes like this:
  1. **Rhythm.** The aim is one post a day at most, ideally one every 1-3 days. The banner at the top says where you
     are. The agent stops when an item is still waiting to be posted or skipped, or when you already posted today,
     unless you tell it to go on.
  2. **You pick the story.** The agent sweeps every area each run: LLMs, agents and coding agents, image and video,
     voice and music, embeddings and vision, local AI tools, and price or platform changes. It shows what it found
     in each, scores the releases by a fixed priority rubric, and asks which ONE to post, with its recommendation. The others go into the **Backlog** and are offered again on the
     next days. **Drop** the ones you never want; they also disappear 14 days after release. To post one later,
     **Copy command** copies a one-line command (`/release-watch molmo-3`) for Claude Code; typing a model name or
     maker works too (`/release-watch Nano Banana`). The agent goes straight to writing that one.
  3. **You check the facts.** The agent writes the item and shows you every fact beside its official quote and link,
     then the headline, his line and the caption. Ask for changes until you approve. The same table is under **Check
     facts** on each inbox item.
  4. Press **Reload**: the item is in the inbox, ready to draw.
- **Never repeated.** **Posted** lists everything you marked posted (date, episode, link to the post). The agent
  reads it before searching, and the checker refuses an item with the same name (any spelling) or the same main
  official page, even after the inbox file was deleted. **Not posted after all** takes it off the list.
- **Checked before drawing.** Each highlight, detail point and GPU figure quotes its official page word for
  word, and every number shown must be in that quote. Numbers in his line, the why, the hype check and the caption
  must be in some quote. A non-official link, a number nobody published, a text too long or a release already
  covered shows under the item as **Needs fixing**, and it can't be drawn until the agent fixes it.
- **Draw pages** takes about a second, or ~10 s the first time he makes a new face (LivePortrait). His face
  follows the item's reaction: excited, happy, shocked, sly, suspicious, unimpressed, confused or sleepy. Change it
  with **Face**, and what he holds up (🔍, 🧮, 💸, 🎉, 💤 …) with **Holds**.
- **Pose:** in **Auto by page**, detail pages choose saved poses for figures, practical uses, or explanations.
  Once his poses are made (Characters → Poses), the cover follows the reaction too: excited → celebrating,
  suspicious → arms crossed, unimpressed → shrug, a price story → pointing at the number. Pick another with **Pose**,
  or **Standing** for the plain design. The weekly hype meter crosses his arms when coverage is mostly hype.
- **Sidekicks:** in **Series settings**, pick up to 2 regulars besides the host. When the research writes a short
  exchange (2–4 lines, at least one from a sidekick, numbers checked like his other lines), it is drawn as an extra
  last page, "Meanwhile, at the bench", each speaker in a panel with their own face.
- Edit the headline, his line, the why, the hype check or the caption under **Edit the words**. The same checks run again. Then
  **Download pages + caption**, **Copy caption**, paste the post's link and **Mark posted**, or **Skip** an item.
  Episode numbers count up as items are first drawn. Posting stays manual.
- **Medium article (you write the take).** Under each inbox item. Medium's AI policy holds back stories that are
  mostly AI-written with little human editing, wants AI help disclosed at the start, keeps AI-written stories out of
  the paywall and wants AI-made pictures captioned. So the app writes none of the article's sentences itself:
  - **The facts** are the makers' own words: every quote you already checked, word for word, each linked to its
    official page (the stat labels in bold). Sentences the research agent wrote are not used.
  - **Your part:** a title in your own words and **My take** (at least 150 words), plus optional "Can you run it at
    home?", "What I'm not sure about" and "What I'd try first". The app only asks guiding questions.
  - **Added for you:** a first-paragraph note on how AI helped (finding the release, collecting the quotes) and that
    the opinions are yours, the GPU line, the source list, and a caption for page 1 saying GPU Uncle is AI-made art.
  - **Checks:** a word meter (your words vs the app's headings and labels; the makers' quotes counted apart), a
    warning when an answer copies 8 or more words in a row from the AI-written research, and a warning when your
    take reads very close to an earlier article's (Medium holds back near-identical posts).
  - **Copy for Medium** (once the title and your take are there) copies the story with headings, quotes and links:
    paste it into a new Medium story, then add the downloaded picture above its caption. Also **Download .md**,
    **Copy picture caption** and the five tags to use. Saved per item; the Instagram post is not changed.

### Scheduled drafts (Daily Dose 8:00, Release Watch 8:30 IST)
Two user timers (`scripts/systemd/`, installed with `systemctl --user enable --now clipforge-<name>.timer`) run Codex
through `scripts/social-auto-draft.sh`: Daily Dose writes 2-3 checked options (after the 8:00 scan), Release Watch one
checked English draft. You only read, Confirm, draw and post them in Social. A draft that fails `--check` goes to
`data/<series>/auto/rejected/`; each run's log and Codex's report are in `data/<series>/auto/<date>.log` / `.md`.
A run is skipped when today's post is done, Release Watch has a post waiting, or 3+ Daily Dose options are waiting.
Run one by hand with `bash scripts/social-auto-draft.sh daily-dose` (once a day: delete `auto/<date>.done` to rerun).

### Poster design for Release Watch and Daily Dose

Open **Poster design** inside an Inbox draft. **Auto** recommends a layout based on the draft’s facts and recent
posts. Use **Preview pages** to compare compatible layouts and palettes using saved character assets on CPU.
**Save design** keeps the selection for future draws. If pages already exist, draw again to update the export.
The cover's top bar shows the series and the maker (Release Watch) or the topic (Daily Dose), never the layout name.
Claude Code / Codex can suggest a layout in the draft (`poster` block): their pick is recommended first, and it is
the only way to get **Before and After** (two quoted values) and **Timeline** (2-4 quoted dates). **Big Number**
shows the stat the headline is about (or the writer's pick) with a "so what" line; **Can It Run?** marks the card
sizes that fit and says whether an 8 GB card runs it. Classic remains available for existing posts and drafts. Release Watch includes its original fact page after a
designed cover. Daily Dose keeps the story pages, including any quiz reveal.

`/daily-dose` now asks for the look after you approve the story: a cover layout (the ones the story's facts fit,
plus Classic) and, for a one-page news post, **One image** (the story page carries the heading, no cover) or
**Cover + page**. **Generate pages** uses that pick on the first draw; a design saved in Poster design wins, and
posts drawn before keep their look. The quiz (reveal page) and the Dose Comic (no cover already) can't be one image.

### Medium drafts (your stories and poems)
**Social → Medium drafts** lists your own stories and poems for Medium, kept as files in `docs/medium/drafts/`. Pick
one to read it as it will look; yellow **[your detail: …]** marks are places only you can fill (a memory, a name, a
place). **Edit** changes the text in place; **Copy for Medium** copies it ready to paste into a new Medium story,
without the editor notes and with the AI disclosure line first. **New draft**: say what it is about (a Teen Taal item
works too, e.g. "e185-38, the rank-one boy from Kota"), pick poem or short story, and paste the copied prompt into
Claude Code or Codex; it writes in your voice from **Your voice guide** (`docs/medium/voice.md`), which you can
correct on the same screen. Or start a blank draft and write it yourself.

### Weekly hype meter (from your newsletters)
Once a week, type `/newsletter-week` in Claude Code. It reads your Gmail label "AI News & Info" (read only), picks
the 3-5 launches the most newsletters wrote about, and checks each claim on the maker's own page. GPU Uncle's page
"What N newsletters said this week" shows, per launch, how many newsletters named it, how many claims are **backed**
(the maker says so) and a hype bar; the share not backed is counted by the app, not guessed. No newsletter text is
copied. You check every claim before it reaches the app. Then in **Social → Release Watch → Weekly hype meter**:
**Draw**, **Download page**, post it yourself, **Mark posted**. It does not count against the one post a day.

### Newsletter tips in the daily research
When Claude Code can read your Gmail, `/release-watch` first lists the launches your newsletters named this week
(saved in data/release_watch/tips/). They are only leads: every story still needs the maker's own page.

## Social: Daily Dose

If the evidence table fails to load, use **Retry evidence** to fetch the quotes before reviewing the draft.

**Options to review** groups stories by extraction date, newest first. Expand a Monday–Sunday week,
then a day to browse its stories. The newest week and day open by default. Use **Skip** beside a title
to hide it from review. To restore it as a queued option, open **Skipped archive** and choose **Bring back**.

Social → Daily Dose is a daily Instagram carousel of Indian current affairs, politics and fun facts, told by your own desi cast in
Hinglish. Every post has its own heading (the day's news decides it) and one of eight formats:

| Format | What it is |
|---|---|
| **Aaj Ka Scene** | 1–3 light headlines of the day, each with the cast's reactions |
| **Sach Ya Jhooth?** | a strange claim; people guess in the comments, then swipe for the answer stamp |
| **Desi Numbers** | one striking official number, drawn big |
| **Nani Samjhaao** | a new rule or deadline (UPI, tax, FASTag…) explained in 2–4 plain steps |
| **Trending Kyun Hai?** | why something is trending in India today |
| **Aaj Ke Din** | on this day in Indian history |
| **Jugaad of the Week** | one clever invention or local fix (weekly) |
| **Dose Comic** | a 1–3 page comic strip about one story: 2–3 frames a page, the cast in their poses and faces with speech bubbles, the checked fact in a "Sach baat" box, a punchline stamp at the end. No cover page |

- **Set up once:** make the cast in Create → Characters (for example "Make a cast from a theme"), then in Daily
  Dose → **Series settings** pick up to 4 characters. Each post uses only 1–2 of them (never more than 3), rotating from
  post to post, and the story's first speaker opens the cover (the **cover speaker** setting is only the fallback
  for older posts). Make their poses and expressions too: the cover speaker points on the cover and each line uses the speaker's reaction face. A Dose Comic uses
  the poses the most (a pose that isn't made yet is drawn standing), so redo any weak pose before a comic day.
- **Hindi punchlines:** most lines are Hinglish in Latin letters. When a story's joke works best in Hindi, the
  agent may write the punchline in Devanagari, drawn in a Hindi font (Nirmala UI from Windows, or Noto Sans
  Devanagari). It's the agent's call per story, never a rule. Headings, facts and captions stay in Latin letters.
- **Focus keywords:** to steer the research toward what you know is trending, type a few words after the command
  (`/daily-dose ISRO, Virat Kohli`) or save up to 6 in Series settings → **Focus keywords**. The agent looks for
  fresh stories on those first and falls back to its usual sweep when it finds none.
- **Every day:** type `/daily-dose` in Claude Code (or ask Codex to "do today's Daily Dose"). The agent sweeps news,
  politics, sports, trending, local, money, science, weather, history and offbeat stories, asks which story and format to post
  (the weekday suggests one: Monday Nani Samjhaao … Sunday Jugaad), writes the item and shows every fact beside its
  quote for your OK. Posts are one page unless the story needs more. The agent also reviews its own draft for
  **Instagram appeal** (the fact worth sharing, the first-page hook, the payoff, a cast with no idle speaker) and
  revises it before you see it; its verdict shows on the option. You can also ask for several options at once ("make Daily Dose options from the last 15
  days"): each one waits on the screen.
- **Review, Confirm, Generate:** each option shows **The story: who says what**: page by page, the facts with
  their source, and every line with the speaker's picture, reaction and pose (comic frames too). In the
  **Characters** row, swap a character for another cast member or remove them (✕); edit any line with ✎ (a
  number in a line must still be in a quote). **Second opinion (local Gemma)** checks the appeal again, and **Copy
  prompt to refine** gives a prompt to paste into Claude Code or Codex that revises the story with those findings.
  Any change puts the story back to waiting for your OK. **Confirm this story** when it is right, then
  **Generate pages** draws it on this laptop (nothing is drawn before you confirm; **Not yet** takes it back). Then
  **Download pages + caption**, post it and **Mark posted**. Options you don't use stay for the next days, or **Skip**
  them.
- **Prompts:** Series settings → **Prompts** shows the writing prompt and the Instagram appeal rubric that Claude
  Code and Codex use (`docs/daily-dose/prompts/`). Edit and Save them to change how the next posts are written.
- **Sources:** official bodies (PIB, ISRO, IMD, RBI, NPCI, Railways…), official sports bodies, established news
  outlets for trending and local stories, and reference pages for history (`backend/app/social/daily_sources.json`).
  Every number on a page must be in that story's quoted sentence.
- **Kept out:** party politics and elections, communal or caste conflict, crime and its victims. Public figures may
  appear in a fact, but the jokes stay on the news, not the person. Every caption ends with "Characters are
  AI-generated."

## Social: Podcast Stories

**Refresh progress** updates the episode without leaving the reader. **Workflow** opens the stage controls.

Open **Social → Podcast Stories**. Start in **Stories** to search Hindi or English titles and descriptions
across shows, or switch to **Episodes** to browse one show at a time. The reader shows the draft languages
available for each item, its source notes, and local audio where available.

### Add another podcast

In **Episodes → Add another podcast**, enter the show and episode details and paste the official YouTube link.
Select the spoken language and the draft languages. You can reuse those settings from an existing episode of the
same show. **Add and transcribe** queues the audio download and transcription. Use the episode’s **Workflow** to
copy the next editorial prompt into Codex or Claude Code, then refresh progress after the agent saves its work.

**From the show's RSS feed instead of YouTube.** Many podcasts publish an open feed (Apple Podcasts and
Spreaker list it; Aaj Tak Radio's shows, BBC Hindi's and most Anchor/Spotify-for-Creators shows have one). Paste
the feed link in **RSS feed** and click **Load episodes**: the show name, a slug and the language are filled in,
and **Episode** lists the newest 200 episodes that carry audio (✓ = already imported). Picking one fills the
title and the episode page, which is the link the stories credit. **Add and transcribe** then downloads the
episode's audio file directly (no yt-dlp) into a folder named `rss-<id>`. Short episodes with a music intro may
transcribe with holes, marked `[… N s not transcribed …]` in the transcript: have the agent re-transcribe those
spans from the audio (`python scripts/teen_taal.py repair`) before it writes from them.

On a drafted story, **Compare draft and source** opens both texts together. The review summary reflects the files
and checkpoints on disk. Enter views, saves and shares under **Post results** to keep a local record.

#### Import from other sources with Codex or Claude Code

Give the agent the official episode link, the spoken language and the draft languages you want. Have it
save the episode under `backend/data/experiments/<show-slug>/<episode-slug>/`. Use `episode.info.json`
in that folder, with `title`, `show_title`, `webpage_url`, `language` and `draft_languages`, for example
`{"title":"A local history","show_title":"Example Podcast","language":"en","draft_languages":["en"]}`.
Set `webpage_url` to the official episode page. For Hindi transcription with Hindi and English drafts,
use `"language":"hi"` and `"draft_languages":["hi","en"]`.

Save the original audio locally as `episode.mp3` (or another supported extension). The same
`python scripts/teen_taal.py prepare <episode-folder>` command transcribes it in the language set above.
Use the [shared editorial runbook](teen-taal.md) for extraction, slices, packets, and review checkpoints.
For English-only work, keep the English source and draft with the usual notes, additions and review files.
Save the item inventory under `claude/` and add `region` to an item only when its source establishes it.
Click **Reload episodes** in the app after saving the episode. Other podcast imports use the local agent
workflow.

### Teen Taal

In **Episodes**, choose **Teen Taal** to find its existing Hindi and English drafts, letters and host
collections, plus its full workflow. The [shared Teen Taal runbook](teen-taal.md) includes
a handoff prompt and resume steps for Claude Code and Codex.

- **Host characters:** pick a drawn character for each host (Khancha, Taau, Sardar) for posters and story
  pictures. Use original stand-ins made from a description in Create → Characters, not likenesses of the real
  hosts and never from their photos.
- **New episode:** paste the YouTube link and the episode number, then click *Add and prepare*. The app downloads
  the episode and transcribes it twice (the second pass fills the gaps). This uses the GPU for about 20-40 minutes.
- **Reading an episode:** sections for Tales (क़िस्से), From the hosts' lives (आपबीती), Hosts' ideas (विचार), Letters
  (comments read on air are listed with them) and Host collections (each host's short anecdotes in one piece). Each
  item's badge says why it has a story or not: *Story*, *In <host>'s collection*, *Story possible* (worth one, not
  written yet: only 3-5 are written per episode; *Copy prompt to write this story* gives the Opus prompt) or *Too
  short*. Open an item to read its Medium story in Hindi and English side by side.
  Folded below it: what was said on the show (the faithful text), the editor's notes (what the story adds, the
  review) and the audio of that part of the episode.
- **⚙ Workflow (for making episodes):** every stage, worked out from the files. *Run* starts a local stage (repair,
  slices, short-anecdote selection, archive/index/check). *Copy prompt* gives the prompt for a reading or writing
  stage, to paste into Claude Code or Codex with the model shown; the app never calls a cloud model. Also the handoff
  log, the audio checks and the review summary.
- **Episode pictures** are the YouTube thumbnails, fetched once and kept with the episode.
- **Search:** finds items across all episodes by title, teller or writer, in Hindi or English.

The episode files live in data/experiments/teen-taal (or `TEEN_TAAL_DIR`). The show belongs to Aaj Tak: ask before
republishing anything.

## Settings: brand and writing style
- **Settings → Visual identity:** your logo in a corner, an end card with a call to action after the last word, and your
  brand colour on covers, quote cards, carousels and (optionally) the active caption word
- **Settings → Writing style:** paste a few of your own best posts per platform (or pick from posts you edited or
  published) and Gemma writes in *your* voice — tone, casing, emoji and hashtag habits — while the facts still
  come only from the clip

## Housekeeping
- **Report a problem:** failed jobs, stories, edits, explainers, recordings and character steps show a **Report a
  problem** link (stories always have one). It downloads a small zip: the item's settings, progress, errors and
  timings, the log lines about it, and this machine's GPU, memory, disk and versions. No video, audio, photos or
  transcripts go in it, and passwords and cookie paths are blanked. The full log is in `backend/data/logs/`.
- **Model registry:** `python -m app.model_registry --check` lists every model and tool with its licence.
  It names the ones not yet checked for monetized use.
- **Free disk space:** `python -m app.clips.source_archive --apply` drops the source video of finished
  YouTube jobs. Their clips, renders and posts stay. A job downloads its source again when it needs it.
- **Command line:**
  ```bash
  cd backend && conda activate clipforge
  python -m app.cli "https://www.youtube.com/watch?v=VIDEO" --clips 5
  python -m app.cli "https://www.youtube.com/watch?v=VIDEO" --clips 3 --topic "salary negotiation"
  ```

## Hidden for now: Daily tool post

It has no menu entry or tile for now; the code stays, ready to switch back on. **Social → Daily tool post**: a design character (Series settings → Host; Zara by default) introduces one ClipForge
tool a day in six Instagram slides (1080x1350) plus a caption to paste.

- **Make today's post** picks the next tool: app features first, then the models ClipForge runs. Each day it picks a
  different category from the day before. Each catalog row can also be made on its own. Writing and drawing takes
  about 10 s once Gemma is loaded, or about a minute when it has to load first.
- The slides: the host's speech bubble, what it does, why it helps, use it for, how to run it, try it. The host
  makes a face that fits the category when LivePortrait is installed; otherwise the design is shown as drawn.
- **Facts only:** Gemma reads just this guide's section for the feature (or the model's entry in the model list), so
  a post can't invent features. The install commands are copied from docs/setup.md, never written by the model.
  Models whose licence blocks commercial use, and retired ones, are never featured.
- **Links:** a model post links to that model's own project page. Feature posts show the link you set in Series
  settings, or no link line when it is empty.
- Edit the words and **Redraw the slides** (no model, a second or so). **Download slides + caption** gets a zip;
  **Copy caption**; paste the post's link and **Mark posted**. Posting stays manual.
