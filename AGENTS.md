# Agent notes (Codex)

- Project context and conventions: see `CLAUDE.md`, then `docs/claude/<part>.md` for the part you change.
- **Teen Taal episode extraction and drafting**: use [the shared workflow](docs/teen-taal.md). It covers starting an
  episode, resuming saved stages in either Claude Code or Codex, and producing the bilingual editorial bundle.
- **Release Watch research** ("do the Release Watch research", today's AI release post for GPU Uncle): follow
  `docs/release-watch-research.md` exactly:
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
