# Agent notes (Codex)

- Project context and conventions: see `CLAUDE.md`.
- **Release Watch research** ("do the Release Watch research", today's AI release post for GPU Uncle): follow
  `docs/release-watch-research.md` exactly. Official sources only (`backend/app/release_sources.json`), verbatim
  evidence for every fact, one JSON file in `backend/data/release_watch/inbox/`, checked with
  `python -m app.pipeline.release_watch --check <file>`. Never post anywhere.
