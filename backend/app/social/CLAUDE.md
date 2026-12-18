# Social series: Release Watch, Daily Dose, Daily tool post, Medium article

Recurring posts with a design-character host. Barely touches the GPU (one LivePortrait face per post). Research for Release Watch happens outside the app (docs/release-watch-research.md).

Code: backend/app/social/ (this folder; moved from app/pipeline/ on 2026-12-08), data files release_sources.json and
showcase_starter.json beside it, API areas app/api/showcase.py + app/api/release_watch.py, UI ReleaseWatch.jsx +
Showcase.jsx. Teen Taal: api/teen_taal.py, TeenTaal.jsx. CLI: `python -m app.social.release_watch …`. BOUNDARY (tests/test_boundaries.py): this part may import
the core and only the shared pipeline modules listed in PARTS["social"]["uses"] (audience, brand, carousel, cast,
composite, content, emoji, expressions, face_id, history, voice, create.poses); nothing outside imports it except its two API
areas. A new dependency = add it there on purpose.

Module notes (keep them current when you change a module):

```
    UI                  Projects opens individual posts, podcast episodes and Medium drafts. Daily Dose lines,
                        Release Watch words and Medium text have browser recovery. Rendered carousels share
                        OutputControls for page preview, editing and ZIP download.
    showcase.py         daily tool post (Social → Daily tool post, Showcase.jsx, api/showcase.py): app/social/showcase_starter.json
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
    release_watch.py    Release Watch (Social → Release Watch, ReleaseWatch.jsx, api/release_watch.py): GPU Uncle's
                        daily AI release one-pager. Research is OUTSIDE the app: Claude Code (.claude/skills/release-
                        watch) or Codex (AGENTS.md) follow docs/release-watch-research.md and write ONE JSON item into
                        data/release_watch/inbox/<id>.json. check(): sources must match app/social/release_sources.json
                        prefixes (official maker pages only), every stat / detail point / laptop verdict has source +
                        VERBATIM evidence and each number it shows is in that quote; numbers in quote/why/hype/asides/
                        caption must be in some quote; lengths refused, never cut; same title = already covered.
                        unsupported(): a rounded number with a unit ("1M", "35 billion") counts within ROUNDING 5 % of
                        a quoted one; "~3B" for "3.8B" does not. `python -m app.social.release_watch --status |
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
                        worker's "eyes" control). POSES: pose(item) = item "pose" (none = standing) → price words → POSE_FOR[reaction]
                        (excited celebrating, suspicious arms_crossed, unimpressed shrug, sleepy relaxed …), only when the host has
                        that pose made; showcase.host_image(pose=) crops the posed cut-out's upper part; weekly page: arms_crossed
                        when inflation ≥ 50 else thumbs_up. SIDEKICKS: series.json "sidekicks" (≤ MAX_SIDEKICKS 2 design characters, not the
                        host); item "exchange" = 2-4 {who host|sidekick id, line ≤ 110, reaction?}, ≥ 1 sidekick line,
                        numbers checked like asides → _exchange_page() = extra LAST page "Meanwhile, at the bench" (rows,
                        host left / sidekicks right, _host_panel + _bubble; exchange_faces() = host_image per line). caption = hook/body + gpu_summary() line + sources + ≤ 5 tags. State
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
                        hand-over; also "Check facts" per inbox item. find_candidates(text) / --find TEXT = backlog by id, model name or
                        maker (exact id, else every word, else most words) → `/release-watch <id or name>` drafts it
                        directly; the Backlog's Copy command copies `/release-watch <cid>`. UI: cadence banner, Backlog, Posted
    daily_dose.py       Daily Dose (Social → Daily Dose, DailyDose.jsx, api/daily_dose.py, skill daily-dose, docs/daily-dose-
                        research.md): Indian current affairs, politics and fun facts carousel told by a desi cast (series.json cast ≤ 4 design
                        characters + fallback anchor; 1-2 per post). Item = format (FORMATS: scene, sach_jhooth, numbers, samjhao, trending,
                        aaj_ke_din, jugaad; theme from daily_sources.json for new drafts (also in --sources, cadence
                        and the appeal check, optional on older drafts); panel count + own fields per format) + its OWN heading ≤ 44 + panels {lane
                        (LANES), title, fact, source, evidence, lines ≤ 2 (cast id, Hinglish ≤ 90, reaction)}. check():
                        daily_sources.json prefixes (official | sports | news | reference; money/science/weather warn when
                        not official), numbers in title/fact/claim/number/steps in THAT panel's evidence (rw.unsupported),
                        lines/intro/caption in any quote, year in the quote, OFF_LIMITS words refused (communal, caste,
                        crime/victims), politics lane and CAREFUL (PM, CM, courts) surface review warnings, a posted panel title refused,
                        jugaad weekly. COMIC ("Dose Comic", 2026-12-10): a panel = a PAGE (2-3, no cover) of FRAMES
                        2-3 {cast 1-3 {who, reaction?, pose? (poses.POSES)}, lines ≤ 2 (who in that frame), narration ≤ 80
                        (numbers: that page's quote)}, fact optional per page but ≥ 1, stamp ≤ 14; _comic_page = compact
                        header + frames (FRAME_COLOURS flat + halftone, figures waist-up (WAIST_UP crop of full-length
                        poses), right-hand ones mirrored, bubbles with tails down to heads) + "Sach baat" fact box.
                        Sample with GPU Uncle / Zara / Dadi read cleanly. Drawing on release_watch's kit with a SAFFRON header: cover (format tag, the day's
                        list or the claims, anchor pointing + intro bubble) + a page per panel (lane chip, title, fact box,
                        format extra: SACH!/JHOOTH! stamp after a question page with the anchor asking for guesses, big
                        number, year tag, numbered steps; cast rows alternating sides). caption() adds sources + AI_LABEL
                        (2026 IT Rules: label synthetic content). STATUS queued (an option) → approved (Confirm in the app; render()
                        refuses anything else) → rendered → published | skipped. recast(id, old, new) swaps a character
                        everywhere (lines + frames, new must be in the cast) and puts it back to queued; speakers(item).
                        2026-12-12 (posts kept short): MAX_STORY_CAST 3 speakers per item (error; item "anchor", the
                        cover speaker, counts), > 1 page warns, the same set as last_cast() (newest posted) warns;
                        scene 1-3, aaj_ke_din 1-2, comic 1-3 pages. cover_speaker() = item anchor → first speaker →
                        series anchor (older files). Prompts in docs/daily-dose/prompts (PROMPT_NAMES write.md, appeal.md;
                        prompt_text/save_prompt, API GET/PUT /api/daily-dose/prompts/{name}, Series settings → Prompts):
                        the writer (Claude Code / Codex) writes from write.md and saves its own appeal review as the
                        item's "editorial" (saved_editorial(), ignored when absent); editorial_review() = local Gemma
                        second opinion with appeal.md; review_text() prints characters, pages and the verdict.
                        edit_line / drop_character refuse an edit that adds an error; refine_prompt() = text to paste
                        into Claude Code / Codex with the findings. Every edit → _changed() (back to queued).
                        series.json "focus" (≤ MAX_FOCUS 6 keywords ≤ 40, Series settings, --status prints them):
                        the research searches them first (plus words typed after /daily-dose), the lanes are the fallback.
                        Hindi punchlines (write.md: optional, the writer's call): rw._text_font() draws any Indic-script
                        text in fonts.font_for()'s font (Nirmala UI…, raqm shaping), else the comic font; OFF_LIMITS_HI
                        = the off-limits topics in Devanagari (stems, no \b).
                        Sach Ya Jhooth (2026-12-17): the quiz cover hero is "Sach ya jhooth?"; item "guess" (≤ 90, optional, checked like intro) = the anchor's
                        ask on the question page, else GUESS_LINE. With the quiz cover (poster_design QUIZ_PROMPT
                        footer) render_pages() drops the question pages: cover → reveal, the claim shown once.
                        DailyDose.jsx: options list, Script (who says what, page by page, character pictures from
                        host_choices "image"), Characters swap menu, Confirm → Generate. cadence(): ≤ 1 a day, WEEKDAY suggested format. State
                        data/daily_dose/{inbox,posts,state.json,series.json}; history = published (titles for repeats)
                        DailyDose.jsx offers Retry evidence if the review request fails.
    daily_leads.py      Daily Dose leads fetched from THIS machine (2026-12-16: News18 and other Indian sites refuse the
                        agent's fetcher; the laptop's plain request gets through). daily_dose --leads [HOURS] = scan():
                        every lead with "rss": true in daily_sources.json (26 feeds: NDTV offbeat/trending, News18 Hindi
                        ajab-gajab, ABP trending, HT/IE/Hindu cities, PIB, Google Trends, 4 Google News searches marked
                        "lead only"), fresh items, each marked with the approved publisher it links to (Google News: by
                        its <source url>), satire flagged; a dead feed = FAILED line, never a crash. --read URL = read():
                        JSON-LD articleBody, else <p> text outside nav/header/footer. Standard library only, fetch
                        injectable (tests offline). scripts/daily-dose-scan.sh runs --leads before the sandboxed Codex
                        scan (no network there) and hands it scans/leads-<day>.txt
    comic_posters.py    character-led cover, evidence and verdict pages for Release Watch and Daily Dose.
                        Eight native Pillow templates with full-width character scenes, illustrated stats, diagrams,
                        numbered facts and two-speaker replies. Non-Classic Release Watch designs use a two-slide
                        export with additional sections and exchanges in the caption. Design references
                        and preview instructions in docs/poster-layouts.md.
    poster_design.py    shared CPU cover templates for Release Watch and Daily Dose. Eligibility uses checked draft
                        fields. Design selection lives in item state, previews use temporary files and cached faces,
                        and render records the selected design for reuse and rotation.
                        2026-12-12 review: header = series · maker / lane (never the layout name); rows measured then
                        centred a little above the middle, boxes sized to their text, indent only beside a marker;
                        comic = host panel + rw._bubble; hardware = 5 tier chips + "On an 8 GB card: runs / too big".
                        item "poster" (optional, the writer's pick): layout (ranked first by options()), hero (stat
                        index; else hero_stat() = the stat the headline names), takeaway ≤ 90, compare {label, before,
                        after: value/label/source/evidence} → comparison, timeline 2-4 dated rows → timeline.
                        check_poster() runs inside both checkers (numbers via rw.unsupported, quotes() = every
                        evidence). test_every_layout_draws_and_fits draws every layout × palette.
    medium_article.py   Release Watch → Medium article (Medium's AI policy: disclose AI help at the start, mostly-AI
                        writing not distributed / not paywalled, AI images captioned): NO model text. Facts = the item's
                        verbatim evidence quotes (distinct source+quote, stat value+label as bold leads, linked); research
                        sentences (points, why, hype, asides, caption) never reused. User writes title + take (≥ MIN_TAKE
                        150 words) + optional run/doubts/try; app adds DISCLOSURE (first paragraph), gpu_summary(), sources,
                        IMAGE_CAPTION for page_1 when drawn. share() = your words vs app headings/labels (quotes and notes
                        apart); copied() = 8-word run from ai_text(); repeats() = take vs earlier takes (3-gram Jaccard >
                        0.35). posts/<id>/medium.json; GET/PUT /api/release-watch/{id}/medium, medium.md; HTML for the
                        clipboard (picture added by hand: Medium can't fetch localhost). MediumArticle in ReleaseWatch.jsx
    medium_drafts.py    Social → Medium drafts (MediumDrafts.jsx, api/medium_drafts.py): the user's own stories/poems as
                        Markdown in docs/medium/drafts/NN-slug.md (ROOT = docs/medium; tests monkeypatch it), voice
                        guide docs/medium/voice.md. drafts() / read() (kind poem|story, words, [your detail: …]
                        PLACEHOLDERs), save() keeps a "# Title", create() = next number, publishable() = editor notes
                        ("*Draft for …*") dropped + the "(Opening note for Medium: "…")" disclosure put first,
                        draft_prompt() = text for Claude Code / Codex. The app never writes the poems itself
    teen_taal.py        Teen Taal episodes (docs/teen-taal.md; agents do extraction/writing in Claude Code or Codex, the
                        app never calls a cloud model). One folder per episode (YouTube id) under data_root() =
                        TEEN_TAAL_DIR or data/experiments/teen-taal; claude/ = the editorial bundle, progress.md = the
                        handoff log. File stages: status, slices (raw.txt per item + uncovered.txt: only the extractor
                        reads the whole transcript), short (30 s-3 min anecdotes, worth >= 3, completeness >= 3, >= 2 and at most 8 per host,
                        best first; re-slices what it picks, E100 lost e100-63 to a stale slice), archive,
                        index, check, catalog. packet: standalone item context, review preflight, reviewed revisions
                        and diffs; status shows shortlist progress. CLI: `python -m app.social.teen_taal` or scripts/teen_taal.py
                        Story quality (2026-12-14, docs/teen-taal/story-review.md: 14 of 23 drafts read like reports):
                        story test at shortlist, sources keep dialogue + the frame up to 2 min before the span,
                        "Craft inside the facts" in brief/05-write.md, a 12-point storytelling score in 06-review.md.
                        Rewrites sit beside the originals as story.en.v2.md + additions.v2.md (English only).
                        Other shows (2026-12-17): ITEM_ID = <code>-<n> with any code [a-z][a-z0-9]{0,11} (no hyphen:
                        folders are <code>-<n>-<slug>), one rule shared with the library. new_episode() / `new <show>
                        <url> --title --code [--guest --language --name]` = podcast_root()/<show>/<name>/ episode.info.json
                        + progress.md + a <show>/show.md template (the show brief agents read instead of 00-show.md).
                        output_catalog(podcast_root()) = one CATALOG.md over every show (Show column = show_title).
    teen_taal_audio.py  the local audio stages: prepare (yt-dlp, Whisper turbo, voice hints from hosts.json via
                        voice.speakers), second_pass (whole episode again with VAD off, merged only into holes and
                        thin lines (< 6 chars/s over > 12 s), marked "+"; E185: 186 lines in 53 windows, ~20 min),
                        repair (item spans, VAD off). prepare() merges yt-dlp's info dump into the episode's own episode.info.json
                        (YTDLP_KEEP fields only; the episode's fields win: it used to overwrite them with ~700 KB).
                        Heavy imports inside the functions. say() writes to SINK (a
                        ContextVar) when the app runs a stage, else prints
    teen_taal_library.py the screen (Social → Podcast Stories, TeenTaal.jsx, api/teen_taal.py): episodes(), detail(), STAGES
                        with done-detection from FILES (a stage done in Claude Code / Codex reads the same; an undone stage
                        before a done one = "skipped": E20 predates some), read_file() (claude/ only, SAFE parts, .md/.txt/
                        .json), search(), prompt() = docs/teen-taal/prompts/<stage>.md filled by str.format (literal braces
                        doubled), create() (YouTube link → folder + claude/episode.json), queued/run (claude/run.json with
                        the log; one stage per episode at a time → 409; GPU stages inside gpu_work(wait=True)),
                        import_podcast() saves reusable show and language metadata on the episode and queues
                        single-pass transcription through the Podcast Stories API. Activity reads the latest run log
                        and opens the episode by show and id. Refresh progress preserves the reading or workflow view.
                        Other shows use a smaller stage list
                        and neutral agent handoffs. outcomes() saves optional post counts per item.
                        clip_path() (≤ 300 s wav cached in claude/audio-clips), set_listening() (claude/listening.json).
                        status() per item: story | collection (anecdotes/selection.json, thoughts/<host>) | possible
                        (worth >= 3) | thin; prompt(stage="write", items) = prompts/write.md for chosen items (Opus).
                        thumbnail() = YouTube's hqdefault.jpg fetched once into claude/thumbnail.jpg (folder = video id).
                        host_names() (hosts.json) / host_cast() / set_host_cast() = data_root/hosts_cast.json {host: design
                        character id}: ORIGINAL stand-ins, never likenesses; GET/PUT /api/teen-taal/hosts, TeenTaal HostCast
    podcast_run.py      Unattended run of an episode (2026-12-17): run(show, ident, until) loops lib.stages() "next" →
                        local = lib.run(), agent = `claude -p <lib.prompt text> --model opus|sonnet --output-format json
                        --allowedTools Read Write Edit Glob Grep Bash` in the repo. Usage limit (LIMIT regex on result):
                        sleep to reset_at() ("|epoch" or "resets 4:15am") + 5 min (else 1 h / --wait-until), then
                        --resume the session with CONTINUE; MAX_TRIES 6. A stage still not done after running stops
                        the run. log_usage() → claude/usage.jsonl per call; usage_summary() / --usage per stage.
                        Other shows' stages = prepare + OTHER_SHOWS (extract, repair, slices, check, drafts, review,
                        finish; 2026-12-17: without repair/finish the Rajpal Yadav run ended with gaps). repair is done
                        when nothing is flagged; finish also rebuilds data/experiments/CATALOG.md. check.md writes
                        audio-checks.md. First run (fo203, 41 min): extract $0.97, check $0.59, drafts $2.30, review
                        $0.42 = $4.28, ~9 min of agent time.
    podcast_feed.py     Podcast Stories from a show's open RSS feed (2026-12-16): episodes(url) = show title, language
                        (hi/en from <language>), newest MAX_EPISODES 200 items with an https audio enclosure {id, title,
                        audio, page, published, duration s}; episode_id() = "rss-" + sha1(host+path of the audio link,
                        query dropped: podtrac/tracking parameters change)[:10]; download() streams to episode.<ext>.part
                        then renames (ext from Content-Type, else the path). teen_taal_library.import_podcast(audio_url,
                        feed) saves audio_url/feed_url in episode.info.json (webpage_url = the episode page, credited);
                        run("prepare") passes audio_url, and teen_taal_audio.prepare() downloads a non-YouTube link here
                        instead of yt-dlp. API GET /api/podcast-stories/feed?url=; ImportPodcast "Load episodes".
                        Tried on Aaj Tak Radio's Bhaunchak (2-min narrated odd-news, music intro): first pass misses the
                        first ~30 s and drops 25-30 s holes; repair over the whole episode fills the middle
    newsletter_week.py  weekly "What N newsletters said this week" (docs/newsletter-week.md, skill newsletter-week):
                        agent reads Gmail label "AI News & Info", writes data/release_watch/weekly/week-<date>.json =
                        3-5 stories {title, maker, mentions, senders (names), claims[{claim (own words), official +
                        approved source + verbatim maker evidence | no_source}]}; inflation() = no_source share
                        (computed); one_pager() on release_watch's drawing helpers; state weekly/state.json; API
                        /api/release-watch/weekly…; ReleaseWatch.jsx Weekly. Never newsletter text, never a source
```
