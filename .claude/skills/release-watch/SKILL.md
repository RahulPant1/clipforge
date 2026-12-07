---
name: release-watch
description: Research today's Release Watch post for ClipForge (GPU Uncle's daily AI release one-pager) from approved official sources only, let the user pick the story and validate the facts, and write the checked JSON item into backend/data/release_watch/inbox/. Use when the user asks for the Release Watch research, today's AI release post, or /release-watch.
---

Follow `docs/release-watch-research.md` exactly. It is the one procedure Codex uses too.

1. In `backend/`, run `python -m app.pipeline.release_watch --status`. If `next:` is `post_waiting` or `done_today`,
   stop and tell the user why, unless they already said to go ahead. Then run `--covered`, `--backlog` and `--sources`.
2. Search for releases from the last 7 days with WebSearch, then read each official page you will cite. Use the
   web-fetch agent or WebFetch. Approved prefixes are in `backend/app/release_sources.json`. A search snippet is
   never a source.
3. Rank 2-6 candidates (new finds + still-good backlog entries), write them to
   `backend/data/release_watch/shortlist.json` and run `--shortlist data/release_watch/shortlist.json --by claude-code`.
4. Ask the user with AskUserQuestion which ONE to post (up to 4 options, best first, "(Recommended)" with the reason).
   If they pick none, stop. The others stay in the backlog.
5. Write `backend/data/release_watch/inbox/<id>.json` for the chosen one, with verbatim evidence for every fact and
   number. Run `--check <file>` until it prints `ok`.
6. Run `--review <file>`, show the user its output as it is and ask "Approve" / "Change something". Apply changes,
   check and review again until they approve.
7. Report that it is ready to draw in Projects → Release Watch. Don't draw it, post it or change any other file.
