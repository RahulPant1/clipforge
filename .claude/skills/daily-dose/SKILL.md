---
name: daily-dose
description: Research today's Daily Dose post for ClipForge (a daily Instagram carousel of Indian current affairs, politics and fun facts told by a desi cast, in one of eight formats, including a 1-3 page comic strip, with its own heading) from approved sources, let the user pick the story and format, validate the facts, and write the checked JSON item into backend/data/daily_dose/inbox/. Use when the user asks for the Daily Dose, today's India news post, or /daily-dose.
---

Follow `docs/daily-dose-research.md` exactly. It is the one procedure Codex uses too.

1. In `backend/`, run `python -m app.social.daily_dose --status`. If `next:` is `post_waiting` or `done_today`,
   stop and tell the user why, unless they already said to go ahead. If the cast is empty, ask them to set it in
   Social → Daily Dose → Series settings. Then run `--covered`, `--sources` and `--leads` (fresh headlines from every lead feed, fetched from this machine).
2. Focus keywords: the words the user typed after /daily-dose (if any) plus `focus keywords:` from `--status`.
   Search those first for today and yesterday and lead the shortlist with them; a keyword with no fresh, citable
   story is "nothing today". Search every channel theme from `--sources`, rank by the shared rubric and label each pick with its theme. Then sweep EVERY lane in the doc (news, politics, sports, trending, local, money, science, weather, history, offbeat) for today
   and yesterday with WebSearch. Read each page you will cite (web-fetch agent or WebFetch; when that is blocked, `--read URL` prints the article
   from this machine). A search snippet, social
   post or meme page is never a source. Skip anything the doc's "Never" list covers.
3. Show one line per keyword, then one per lane, then ask with AskUserQuestion which story and format to post (up to 4 options, best
   first, "(Recommended)" on the first; the weekday's suggested format from `--status` when the news fits it).
4. Read `docs/daily-dose/prompts/write.md` (the writing prompt, Instagram appeal built in: one page by default,
   1-2 characters, never more than 3, rotate away from `--status`'s "last post used"). Write
   `backend/data/daily_dose/inbox/<id>.json` with its own heading, verbatim evidence for every fact and number, and
   the cast's Hinglish lines. Run `--check <file>` until it prints `ok`.
5. Review your own draft against `docs/daily-dose/prompts/appeal.md`; on `revise` apply the revision, check and
   review again (at most 2 rounds); on `pick_another_story` go back to step 3. Save the final review in the item's
   `editorial` field (`by`: claude-code).
6. Run `--review <file>`, show the user its output as it is (it ends with the appeal verdict) and ask "Approve" /
   "Change something". Apply changes, check, review the appeal and `--review` again until they approve.
   Then the look: run `--layouts <file>` and ask with AskUserQuestion which cover layout (its first 3 + Classic,
   first "(Recommended)") and, when it says a single image is possible, "One image" or "Cover + page". Save them as
   `poster.layout` / `poster.single` in the item and `--check` again (doc: "Look of the post").
7. Report that it is waiting in Social → Daily Dose, where the user reads the script, Confirms and Generates the
   pages. Asked for several options: follow the doc's "Several options at once". Don't draw anything, post it or
   change any other file.
