# Agent notes (Codex)

- Project context and conventions: see `CLAUDE.md`.
- **Release Watch research** ("do the Release Watch research", today's AI release post for GPU Uncle): follow
  `docs/release-watch-research.md` exactly:
  - `python -m app.pipeline.release_watch --status` first: stop when something is waiting to be posted or a post
    went out today, unless the user says otherwise.
  - Official sources only (`backend/app/release_sources.json`). Shortlist 2-6 candidates with `--shortlist`, list
    them numbered with your recommendation and **wait for the user to pick one**.
  - Write one JSON file in `backend/data/release_watch/inbox/` with verbatim evidence for every fact, check it with
    `--check <file>`, then show the user the `--review <file>` output and **wait for their approval** or changes.
  - Never post anywhere.
