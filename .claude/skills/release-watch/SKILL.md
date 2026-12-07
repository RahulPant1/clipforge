---
name: release-watch
description: Research today's Release Watch post for ClipForge (GPU Uncle's daily AI release one-pager) from approved official sources only, and write the checked JSON item into backend/data/release_watch/inbox/. Use when the user asks for the Release Watch research, today's AI release post, or /release-watch.
---

Follow `docs/release-watch-research.md` exactly. It is the one procedure Codex uses too.

1. In `backend/`, run `python -m app.pipeline.release_watch --covered` and `--sources`.
2. Search for releases from the last 7 days with WebSearch, then read each official page you will cite. Use the
   web-fetch agent or WebFetch. Approved prefixes are in `backend/app/release_sources.json`. A search snippet is
   never a source.
3. Pick ONE qualifying story, or report that none qualifies and write nothing.
4. Write `backend/data/release_watch/inbox/<id>.json` with verbatim evidence for every fact and number.
5. Run `python -m app.pipeline.release_watch --check <file>` until it prints `ok`.
6. Report the title, the maker, the laptop verdict and the sources. Don't draw it, post it or change any other file.
