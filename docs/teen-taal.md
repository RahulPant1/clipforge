# Teen Taal extraction and editorial workflow

Use this runbook in either Claude Code or Codex. An agent can switch mid-episode by opening the same checkout and running `status`. The episode files carry the handoff. The `claude/` output directory keeps the name used by the E20 pilot and is shared by both tools.

## Where things are

- **Data** (ignored by git): `backend/data/experiments/teen-taal/<YouTube id>/`, one folder per episode, E20 included
  (`o5h31atKCUU`). The root keeps `hosts.json` (voice profiles), `REPORT.md` and the voice samples. `backend/data/experiments/CATALOG.md` lists every item of every show.
- **Agent briefs** (in git): `docs/teen-taal/brief/`: 00-show (read first, every stage), 01-extract, 03-check,
  04-source, 05-write, 06-review, 07-thoughts, 08-anecdotes. Give an agent the brief of its stage.

## Usage, models and handoff (read before any stage)

Hindi costs 2-3x the tokens of English, and every agent starts empty, so the expensive thing is **re-reading the
transcript**. Measured on E20 (Claude Code, Opus): extract 229k tokens, check 249k (a second full read), three
writers ~250k each (each searched the full transcript): ~1.25M before review. The rules:

1. **One full read per episode, by the extractor only.** Everyone after reads per-item slices:
   `python scripts/teen_taal.py slices "$EPISODE"` writes `claude/items/<id>-<slug>/raw.txt` (the spans ± 60 s of the
   labelled transcript + the repaired transcription) and `claude/uncovered.txt` (stretches no item covers).
   Rerun it after the inventory changes. Do not open `transcript.labeled.txt` after stage 1 except for one
   specific time range.
2. **The checker reads `raw.txt` per item and `uncovered.txt`, not the whole transcript** (E129: uncovered.txt is
   ~22 % of it).
3. **Second transcription before extraction (local, no tokens):** `second-pass` transcribes the whole episode again
   with VAD off (~20 min GPU for 3 h) and adds its lines (marked `[h:mm:ss]+`) only where the first pass has holes
   or cut-off lines, then rebuilds transcript.labeled.txt. Agents then rarely need per-item repairs.
4. **Source pairs only for the shortlist** (and thoughts used in a host collection). Every other item gets the
   script-made `archive.md`.
5. **Models per stage:**

   | Stage | Claude Code model | Why |
   |---|---|---|
   | 1 extract, 3 source pairs, 4 drafts, thoughts collections | Opus | judgement, speaker turns, natural translation |
   | 2 check, 4 review | Sonnet | comparing against sources and a checklist |

   Trial 2026-12-08: Sonnet reviewed E129's e129-35/40/51 (76k tokens, 78 s) and found real faults (an invented
   subtitle and Hindi phrases, a wrong pronoun, a misread joke), all confirmed against the transcript. Its e20-07
   source pair (57k tokens) was faithful but left 3 speaker turns as [?] that Opus resolved, read more literally,
   and dropped the setup context, so source pairs (deliverable 1, only 3-5 per episode) stay on Opus.
   Codex: use its default model for all.
6. **One agent at a time; short replies.** Parallel agents end together at a usage limit with work half-written.

**Handoff log:** every stage appends one line to `claude/progress.md` when it finishes (or is stopped):
`2026-12-09 · stage 2 check · Claude Code Sonnet · done · inventory.final.json, check-notes.md · open: e129-12 ending`.
A tool picking the episode up reads `status`, then `progress.md`, then the stage notes, and continues from the first
stage not marked done. A stage is restartable: it rewrites only its own outputs, never deletes another stage's. During extraction, save candidate items and the next unread timestamp incrementally. If a session ends mid-episode, resume at that timestamp and reopen only enough preceding context to finish an item that crosses the boundary.

## Run it unattended (all stages, through usage limits)

`python -m app.social.podcast_run <show> <episode>` (from backend/; `<show>` is `teen-taal` or the folder under
data/experiments, `<episode>` the episode folder) runs every stage the episode still needs, in order: local stages
here, agent stages through `claude -p` with the stage prompt and its model (the table above), working in the repo with
Read/Write/Edit/Glob/Grep/Bash allowed. It reads what is done from the files, so it can be stopped and started again.
- `--until review` stops after that stage; `--dry-run` names the next stage and stops.
- On a usage limit it sleeps until the reset the CLI names (+5 min; 1 h when it names none, or `--wait-until 04:15`)
  and resumes the same Claude session.
- A stage whose files still do not show it done after its call stops the run (read claude/progress.md).
- Every agent call appends tokens (input, output, cache read/write), cost and minutes to `claude/usage.jsonl`;
  `--usage` prints them per stage.
- It runs GPU stages itself, outside the app's queue: don't start it while the app is rendering.
- Medium stories (stage `write`), the stage 6 voice piece and the storyteller's edit stay manual: they need your choice of items. Other shows run prepare, extract, repair, slices, check, drafts, review and finish.

## Other shows (not Teen Taal)

The same stages run for any podcast or interview show. Each show is a folder under `backend/data/experiments/`
(`slow-interview/`, `cyrus-says/`…) with its own brief, `<show>/show.md`, which every agent reads **instead of**
`docs/teen-taal/brief/00-show.md`; the stage briefs 01-08 apply as written. Start an episode with:

```bash
python scripts/teen_taal.py new slow-interview "https://www.youtube.com/watch?v=<id>" \
  --title "<episode title>" --code zk --guest "<guest>" --name <guest-slug>-<id>
conda run --no-capture-output -n clipforge python scripts/teen_taal.py prepare backend/data/experiments/slow-interview/<name> \
  --url "https://www.youtube.com/watch?v=<id>"
```

`new` writes `episode.info.json` (title, show, link, language, draft languages, item code, guest) and the first
`progress.md` line, and a `show.md` template when the show has none: fill it before extraction. `--code` is the
episode's item code: lowercase letters and digits, no hyphen; items are `<code>-01`, `<code>-02`… (Teen Taal keeps
`e<episode number>`). `--language en` makes an English-only bundle. `prepare` keeps these fields and adds only a few of
yt-dlp's (title, channel, date, duration). An RSS show is imported from Social → Podcast Stories instead.

## Start or resume an episode

Run from the repository root. The default episode root is `backend/data/experiments/teen-taal/`. Use the YouTube ID as the directory name, or pass an explicit local episode path. A bare ID below works from the repository root.

```bash
EPISODE=NGQGs8i5bsM
python scripts/teen_taal.py status "$EPISODE"
conda run --no-capture-output -n clipforge python scripts/teen_taal.py prepare "$EPISODE" \
  --url "https://www.youtube.com/watch?v=$EPISODE"
```

Use the show's official upload. On an existing episode, `prepare` reuses the audio, transcript and labelled text. With a local `episode.m4a` or another supported audio file, omit `--url`. Store the episode URL from the upload in `episode.info.json` so both language drafts can link to it. Local processing uses the ClipForge Python environment, faster-whisper, FFmpeg, and yt-dlp for a download. Run one GPU transcription or repair at a time. For CPU Whisper, set `WHISPER_DEVICE=cpu WHISPER_COMPUTE_TYPE=int8` for the command.

Then, before extraction: `conda run --no-capture-output -n clipforge python scripts/teen_taal.py second-pass "$EPISODE"`.

The saved `transcript.labeled.txt` uses episode-relative time and flags larger gaps. Voice labels and automated letter boundaries are hints. The helper reuses the shared `hosts.json` when available and can use the local ClipForge speaker worker for a new episode. With no verified voice profiles or available worker, `?` labels leave speaker attribution to the editor. Identify the host from on-air address, voice and context where possible. Keep ambiguous turns marked. The host names are **Taau** (ताऊ), **Sardar** (सरदार), and **Khancha** (खांचा). The reading host and any guests can vary by episode.

## 1. Extract the full inventory

Assign one agent the uninterrupted transcript read and ownership of `claude/inventory.json`. Read the entire episode in timestamped sections. If you distribute reads, give each reader overlapping edges and have the owner merge by time before assigning IDs. Include self-contained stories, personal anecdotes, individual listener letters, listener comments read on air, and well-formed host thoughts. Skip housekeeping and banter without a point. Note the ranges read, ambiguous portions and notable omissions in `claude/extract-notes.md`.

- Start before the setup and finish after the payoff. Interrupted stories can use several spans in order. Repeated telling is one entry unless the return to it makes a distinct point.
- Keep each listener letter separate. `spans` contains the host's reading and `reply_span` contains the response. A reply anecdote can get its own linked entry. Use the listener's pen name or first name and place. The item's `teller` is the reading host and the listener is the `writer`.
- Treat candidate hints as navigation. Confirm the setup, speaker and sign-off with the actual transcript or audio. Carry uncertainty into the inventory and source texts.

```json
{
  "episode": "Teen Taal Season 2, Episode 129",
  "host_labels_check": "Which labels were confirmed, and how.",
  "items": [{
    "id": "e129-01",
    "type": "anecdote",
    "teller": "Taau",
    "writer": "",
    "title_en": "The English title",
    "title_hi": "हिंदी शीर्षक",
    "spans": [["12:34", "14:24"]],
    "reply_span": null,
    "gist_en": "A short account of the setup and ending.",
    "worth": 4,
    "worth_why": "Editorial potential as a standalone piece.",
    "completeness": 3,
    "missing": "What is unclear or absent.",
    "untranscribed": [],
    "garbled": [],
    "related": []
  }]
}
```

The types are `story`, `anecdote`, `letter`, `comment`, and `thought`. Score `worth` from **1** (archive only) to **5** (exceptional editorial potential). Score `completeness` separately from **1** (fragment) to **5** (clear on its own, including the ending). A compelling incomplete story is a priority for audio repair. Keep ID prefix `e<episode number>-` and chronological numbering in the first pass. Once allocated, retain IDs through checks and assign new IDs to additional items.

## 2. Repair audio and check independently

Run `slices` first. Give a fresh reviewer the inventory, each item's `raw.txt` and `claude/uncovered.txt` (not the full transcript). Inspect around each item's edges in `raw.txt`, read `uncovered.txt` for missed items, and look for omitted items, joined letters, incomplete endings, and speaker swaps. Focus extra audio checks on likely shortlist candidates, gaps inside long Whisper segments, and changes of speaker in letters. Re-transcribe suspect audio with VAD off. Running the command with no item selection repairs entries with `untranscribed` or `garbled` notes. Use repeatable `--item` for particular candidates and `--force` if the previously repaired boundaries changed. These commands access local audio.

```bash
conda run --no-capture-output -n clipforge python scripts/teen_taal.py repair "$EPISODE"
conda run --no-capture-output -n clipforge python scripts/teen_taal.py repair "$EPISODE" --item e129-01 --pad 15
python scripts/teen_taal.py clip "$EPISODE" 2:34:30 2:39:00
```

The clip command exports an episode range for direct review. Record exact times and the evidence used in `claude/audio-checks.md`. Distinguish direct listening from a second model transcription. If a checker cannot hear the original audio, record that limit, leave uncertain details labelled and advance only pieces with sufficiently supported setup, key details and ending. Carry any doubts about the name, motivation, dialogue or punchline into the source and editorial review. Save the corrected inventory as `claude/inventory.final.json` and the changes and unresolved items in `claude/check-notes.md`.

## 3. Build the source library and shortlist

First apply the **story test**: someone wants something or something goes wrong, there is a turn or surprise,
and the ending pays off. Explanations, opinions and memories without a turn fail it. They go to a collection, to
an explainer-form piece, or stay in the archive. Then rank by standalone pull, quality of the ending, evidence,
and variety. Choose the best **3–5** ready pieces for bilingual Medium drafts. If fewer meet the bar, record the reason and keep the rest indexed. Choose a listener item when it earns its place. Save the list and rationale in `shortlist.md`, with both scores, editorial angle and audio status for each pick, and one story-test line taken from the source: `wants: … / turn: … / payoff: …`, or the other form chosen (explainer, monologue excerpt, letter excerpt, collection). A pick with no turn is not drafted as a story. Save machine-readable progress in `shortlist.json`, for example `{"selected":["e129-01","e129-08","e129-14"]}`. For grouped drafts, add `draft_ids` with the anchor IDs that will contain draft files and name all covered IDs on the first `Covers:` line in `additions.md`. Optional lower-priority opportunities go in the notes, so the next tool can resume without repeating the read.

For each shortlisted item, create `claude/items/<id>-<short-latin-slug>/` with these three files, working from its `raw.txt` (run `slices --shortlist` after the shortlist is saved).

- `source.hi.md` contains the faithful Hindi text. Keep dialogue, idiom and the full narrative. Remove repeated filler and irrelevant cross-talk. Use the transcript and repaired audio together, keeping timestamps, guest or host turns, letter writer and reader, and a separate shortened response where relevant. Mark unresolved text with `[?]` or `[अस्पष्ट]`.
- `source.en.md` faithfully translates that same text. Preserve the speaker's humour, sequence and meaning. Gloss a cultural term if needed.
- `notes.md` records important corrections, provenance or open questions. Keep credits to Teen Taal and the source episode in both languages.

Generate the local source archive for the remaining items with `python scripts/teen_taal.py archive "$EPISODE"`. Each `archive.md` includes the English synopsis from the checked inventory and the timestamped machine transcript for the complete Hindi spans. Listener replies have a separate section. The archive preserves the transcript for future editing. If a piece is later selected, use its spans and audio to make the full checked source pair.

## 4. Draft and review

### Per-item handoff

Use `status` to see which shortlisted items still need sources, drafts, or review. Finish and save each item
before opening the next one. For a standalone item, use the same commands in Claude Code and Codex:

```bash
python scripts/teen_taal.py packet "$EPISODE" "$ITEM" --mode write
python scripts/teen_taal.py packet "$EPISODE" "$ITEM" --mode review
python scripts/teen_taal.py packet "$EPISODE" "$ITEM" --mode checkpoint
python scripts/teen_taal.py packet "$EPISODE" "$ITEM" --mode changes
```

- **Write** receives both checked sources, provenance notes, the shortlist angle when available, and the
  source ranges. Open the raw slice only when resolving a specific ambiguity.
- **Review** checks for the input files and episode links first, then adds the drafts and additions to the packet.
  Use an independent reviewer and save their decision and any edits in `review.md` before running **checkpoint**.
  The checkpoint saves the reviewed revision beside it in the ignored episode folder. Use an existing review
  for a first checkpoint only if its decision applies to the current files.
- **Changes** shows the draft and additions diff against the reviewed revision. For small copy edits, review the
  changed passages in both languages against their surrounding text and evidence. Reopen the full packet for
  changes to facts, attribution, opening, ending, or meaning across languages. A changed source or provenance
  file requires full review. Update `review.md` and checkpoint again only after reviewing the new revision.
- For grouped drafts, use the anchor draft and the checked source pairs for all IDs listed in `Covers:`.
  Collections continue to use their dedicated briefs. Keep the final bundle `check` after review and indexing.

Give writers disjoint item folders. Every chosen item gets `story.hi.md`, `story.en.md` and `additions.md`. Choose an editorial angle and open on a clear scene, question or turn. Keep the storyteller's humour, and cut the explanation when the ending already lands. Write idiomatic Hindi and English independently from the same source facts. A long letter may support a more focused retelling. Keep its complete source edition available. Preserve writer and reader attribution with the episode URL and timestamp. Record any transitions, interpretation and externally supplied context in `additions.md`. Add outside factual context only when necessary and cite its supporting source. Keep unsupported details out of drafts.

For host thoughts, keep every strong thought in the source library. If a host has a coherent episode theme, make one paired collection in `claude/thoughts/<host>/` with the same draft, additions and review files and the timestamp of each thought. Record why collections were omitted or seeded for a future cross-episode essay in the review summary.

**Short anecdotes (every episode, after the shortlist).** `python scripts/teen_taal.py short "$EPISODE"` selects
anecdotes and stories of 30 s-3 min with worth ≥ 3 and completeness ≥ 3 that are not shortlisted, grouped by
teller (≥ 2 per host, the best 8 at most) →
`claude/anecdotes/selection.json`, and rewrites those items' `raw.txt` from the checked inventory (items the
checker added or moved get fresh slices). Shorter ones may slip (they stay in the inventory and archive). One Opus agent
writes one collection per host in `claude/anecdotes/<host>/` (source.hi/en for each item, then story.hi/en +
additions) following `docs/teen-taal/brief/08-anecdotes.md`, reading only those items'
`raw.txt`. The Sonnet review covers these pieces too. Cost: ~60-100k tokens an episode.

A reviewer independent of the writing pass compares the drafts with the Hindi and English sources. Check the story arc, punchline or emotional turn, every material fact and quote, sensitive gaps, listener privacy, attribution, credit link and bilingual parity. Save the outcome as `review.md` beside each draft and summarize all selected pieces and unresolved audio in `claude/review-summary.md`. A completed editorial bundle is ready for the user's own edit. Leave the editor byline as an explicit placeholder if unspecified. The workflow stays local and performs no publication.

## 5. Index, validate, and hand off

```bash
python scripts/teen_taal.py index "$EPISODE"
python scripts/teen_taal.py check "$EPISODE"
python scripts/teen_taal.py catalog
```

The episode index links edited source pairs, transcript archives, draft pairs, additions and reviews. `catalog` writes `backend/data/experiments/CATALOG.md`, one table over every show (Show column), searchable by show, English or Hindi title, host or guest, episode and item type; `catalog <folder>` writes one for that folder only. `check` validates the artifact bundle, including bilingual sources and reviews for the shortlist and retrievable source material for every retained item. The written editorial checks establish what was confirmed in the source material.

## 6. A piece in Rahul's own voice (every episode)

After review, pick the **one** reviewed item that best fits Rahul's Medium voice: a moment most readers share, a
contrast (old vs new, show vs substance), a plain hopeful turn. Listener letters and Taau's village stories often
fit best. Read `docs/medium/voice.md` first, then write the piece (Opus) from that item's checked `source.en.md`
and `source.hi.md` only. It is English prose or a rhymed-couplet poem, whichever the material suits, and is not a
translation of the bilingual draft: the story is retold the way Rahul would tell it to a friend.

- Save it as `docs/medium/drafts/NN-<slug>.md` (next free number), so it shows in Social → Medium drafts. Top
  lines, in italics: "Draft for Rahul to edit", the episode, item ID, teller or letter writer (first name + place),
  timestamp link, and the line "nothing is invented"; then the Medium AI-help opening note.
- Facts, names and quotes come from the sources only. Rahul's own reactions or memories are never invented: leave
  **[your detail: …]** markers where the piece wants one.
- Log it in `claude/progress.md` (`stage 6 voice · <file> · from <item id>`) and add the file name to the item's
  `notes.md`. Cost: one item's sources, ~20-30k tokens.

## 7. The storyteller's edit (after review; logged as stage 8)

One Opus agent per episode, one episode at a time, follows `docs/teen-taal/brief/09-story-edit.md`. It reads each
reviewed piece (items, anecdote and thoughts collections) with its sources, `review.md` and `additions.md`, chooses
the form (story, letter story, letter or monologue excerpt, portrait, collection section, archive), and writes
`story.en.v2.md` + `additions.v2.md` beside it, or `v2-notes.md` when the piece is better merged or archived.

- **English only.** No Hindi v2 and no edits to Hindi files. `story.en.md`, `story.hi.md`, `review.md`,
  `additions.md`, sources and checkpoints are never changed.
- Facts come from the sources only. A line taken from `raw.txt`, `repaired/` or an audio recheck that no earlier
  stage used is listed in `additions.v2.md` with its time and "needs a listen".
- A piece that already has a v2 from an earlier pass is revised in place, with a dated "Stage 8" note appended to
  its `additions.v2.md`.
- The episode report `claude/story-edit.md` holds a table of pieces (form, what changed, rubric before/after,
  what is left for the user), the patterns found and the opportunities: strong unwritten items, merges and
  cross-episode collections. Log `stage 8 storyteller's edit (English v2s)` in `claude/progress.md`.
- Spot-check each episode before starting the next: no file outside the v2s, `story-edit.md` and `progress.md`
  changed, and one or two v2s compared line by line with their sources.
- The opportunities from all episodes are gathered in the data root's `STORY-EDIT-OPPORTUNITIES.md` (local, not in
  git). Cost: ~160-300k tokens an episode.

### Switch between Claude Code and Codex

Open the same ClipForge checkout in the next tool and use this prompt:

> Resume Teen Taal episode <episode ID or folder> using docs/teen-taal.md. Run status first, then continue from
> the first unfinished stage or shortlisted item. Use the saved packets and review checkpoints.

Run `python scripts/teen_taal.py status "$EPISODE"` from the repo root, then read the episode's
`claude/progress.md` and the notes for the stage you are resuming. For an item with changes since review, run
`python scripts/teen_taal.py packet "$EPISODE" "$ITEM" --mode changes`. If an older item has `review.md` and no
checkpoint, confirm the review applies to the
current files before recording its first checkpoint. Keep the previous tool's stage outputs in place.

When working in Codex, get explicit user approval before invoking any Claude model. The local CLI commands
can run from either tool. Keep media, model outputs and listener material in the ignored local data tree.
To resume on another machine, transfer the episode's local directory, including `claude/`, and the optional
host profile data separately from the repo.
