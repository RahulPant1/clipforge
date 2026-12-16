# Agent notes (Codex)

- Project context and conventions: see `CLAUDE.md`, then `docs/claude/<part>.md` for the part you change.
- **Teen Taal episode extraction and drafting**: use [the shared workflow](docs/teen-taal.md). It covers starting an
  episode, resuming saved stages in either Claude Code or Codex, and producing the bilingual editorial bundle.
  The extractor reads the full transcript once. Later stages use item slices, uncovered ranges, or editorial packets.
- **Daily Dose research** ("do today's Daily Dose", the India news carousel): follow `docs/daily-dose-research.md`
  exactly: `python -m app.social.daily_dose --status` first (stop on post_waiting / done_today except the authorized daily scan-only shortlist), search the user's
  focus keywords first (words they give + `focus keywords:` from --status), then search every channel theme from `--sources` and sweep every lane (start from `--leads`: every lead feed read from this machine; `--read URL` when a site blocks your fetcher),
  list the options numbered with your recommendation and **wait for the user to pick a story and format**, write one
  JSON file in `backend/data/daily_dose/inbox/` from `docs/daily-dose/prompts/write.md` (one page by default, 1-2
  characters, max 3, rotated), `--check` it, review it against `docs/daily-dose/prompts/appeal.md` and save that as
  its `editorial` (`by`: codex), show `--review` and **wait for approval**. Approved
  sources: `backend/app/social/daily_sources.json`. Never post anywhere.
- **Release Watch research** ("do the Release Watch research", today's AI release post for GPU Uncle): follow
  `docs/release-watch-research.md` exactly:
  - The user names a backlog entry (an id like `molmo-3`, a model name or maker): `python -m app.social.release_watch
    --find "<words>"`; one match = that is the pick, go straight to writing it (the doc's "The user named a backlog entry").
  - `python -m app.social.release_watch --status` first: stop when something is waiting to be posted or a post
    went out today, unless the user says otherwise.
  - Sweep every lane (LLMs, agents, image & video, voice & music, embeddings & vision, local AI tools, prices &
    platform updates), score candidates with the doc's priority rubric, shortlist the best 2-6 with `--shortlist`.
    Official sources only (`backend/app/social/release_sources.json`). Search by what is new, not only known makers; a
    release from a maker not on the list is shown as "maker not approved yet" and its domain is added only after
    the user says yes. Show one line per lane, list the shortlist numbered by score with your recommendation and
    **wait for the user to pick one**.
  - Write one JSON file in `backend/data/release_watch/inbox/` with verbatim evidence for every fact, check it with
    `--check <file>`, then show the user the `--review <file>` output and **wait for their approval** or changes.
  - Never post anywhere.
