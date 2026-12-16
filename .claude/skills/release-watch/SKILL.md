---
name: release-watch
description: Research today's Release Watch post for ClipForge (GPU Uncle's daily AI release one-pager) from approved official sources only, let the user pick the story and validate the facts, and write the checked JSON item into backend/data/release_watch/inbox/. Use when the user asks for the Release Watch research, today's AI release post, or /release-watch.
---

Follow `docs/release-watch-research.md` exactly. It is the one procedure Codex uses too.

0. If the user named something after /release-watch (a backlog id like `molmo-3`, a model name, a maker), run
   `python -m app.social.release_watch --find "<their words>"` in `backend/` and follow the doc's "The user named a
   backlog entry": one match = that is the pick (skip steps 2-4, naming it counts as going ahead); several = ask
   which; none = say so and search for it first in step 2.
1. In `backend/`, run `python -m app.social.release_watch --status`. If `next:` is `post_waiting` or `done_today`,
   stop and tell the user why, unless they already said to go ahead. Then run `--covered`, `--backlog` and `--sources`.
2. If the Gmail connector is available, first do the doc's "Newsletter tips" (label "AI News & Info", last 7
   days, read only): note each launch named + its buzz, write data/release_watch/tips/<date>.md. Tips are leads,
   never sources. Then sweep EVERY lane in step 2 of the doc (LLMs, agents, image & video, voice & music, embeddings & vision, local
   AI tools, prices & platform updates) for the last 7 days with WebSearch, plus the big makers' news pages. Read
   each official page you will cite. Use the
   web-fetch agent or WebFetch. Approved prefixes are in `backend/app/social/release_sources.json`. A search snippet is
   never a source. Search by what is new ("new AI video model launch"), not only by known makers. A release from a
   maker NOT on the list is shown, never dropped: follow the doc's "A maker not on the approved list" (the user
   approves adding the maker's own domain first).
3. Score each candidate with the doc's priority rubric (0-14), keep the best 2-6 (new finds + still-good backlog
   entries, re-scored), write them to
   `backend/data/release_watch/shortlist.json` and run `--shortlist data/release_watch/shortlist.json --by claude-code`.
4. Show one line per lane (found / nothing new), then ask with AskUserQuestion which ONE to post (top 4 by score,
   "(Recommended)" on the first, each with score, lane, maker, date and pitch).
   If they pick none, stop. The others stay in the backlog.
5. Write `backend/data/release_watch/inbox/<id>.json` for the chosen one, in plain English (never romanized Hindi:
   `--check` refuses it), with verbatim evidence for every fact and
   number. Run `--check <file>` until it prints `ok`.
6. Run `--review <file>`, show the user its output as it is and ask "Approve" / "Change something". Apply changes,
   check and review again until they approve.
7. Report that it is ready to draw in Social → Release Watch. Don't draw it, post it or change any other file.
