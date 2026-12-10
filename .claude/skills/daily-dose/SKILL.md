---
name: daily-dose
description: Research today's Daily Dose post for ClipForge (a daily Instagram carousel of light India news and fun facts told by a desi cast, in one of eight formats, including a 2-3 page comic strip, with its own heading) from approved sources, let the user pick the story and format, validate the facts, and write the checked JSON item into backend/data/daily_dose/inbox/. Use when the user asks for the Daily Dose, today's India news post, or /daily-dose.
---

Follow `docs/daily-dose-research.md` exactly. It is the one procedure Codex uses too.

1. In `backend/`, run `python -m app.social.daily_dose --status`. If `next:` is `post_waiting` or `done_today`,
   stop and tell the user why, unless they already said to go ahead. If the cast is empty, ask them to set it in
   Social → Daily Dose → Series settings. Then run `--covered` and `--sources`.
2. Sweep EVERY lane in the doc (news, sports, trending, local, money, science, weather, history, offbeat) for today
   and yesterday with WebSearch. Read each page you will cite (web-fetch agent or WebFetch). A search snippet, social
   post or meme page is never a source. Skip anything the doc's "Never" list covers.
3. Show one line per lane, then ask with AskUserQuestion which story and format to post (up to 4 options, best
   first, "(Recommended)" on the first; the weekday's suggested format from `--status` when the news fits it).
4. Write `backend/data/daily_dose/inbox/<id>.json` with its own heading, verbatim evidence for every fact and
   number, and the cast's Hinglish lines. Run `--check <file>` until it prints `ok`.
5. Run `--review <file>`, show the user its output as it is and ask "Approve" / "Change something". Apply changes,
   check and review again until they approve.
6. Report that it is waiting in Social → Daily Dose, where the user reads the script, Confirms and Generates the
   pages. Asked for several options: follow the doc's "Several options at once". Don't draw anything, post it or
   change any other file.
