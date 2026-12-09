# Newsletter Week: research procedure (Claude Code with the Gmail connector)

GPU Uncle's weekly one-pager **"What N newsletters said this week"**. Once a week (weekly, not daily; it does not
count against Release Watch's one post a day). The app only checks and draws the file
(`backend/app/social/newsletter_week.py`, Social → Release Watch → Weekly hype meter).

## Rules
- **Read only.** Search the Gmail label **"AI News & Info"**; never label, mark read, reply, forward or delete.
- **Newsletter writing is the newsletters' own.** Never copy a sentence, headline or quote from a newsletter. The
  file holds only: story names, makers, how many newsletters named each story, the senders' display NAMES, and
  claims re-stated in your own short words.
- **A newsletter is never a source.** A claim is `official` only when the MAKER's own page (an approved prefix in
  `backend/app/social/release_sources.json`) says it; `evidence` is the verbatim sentence from that page. Everything
  else is `no_source` with no source or evidence. A maker not on the list: its claims stay `no_source` unless the
  user approves adding the maker (same rule as Release Watch).
- The **hype share is computed by the app** (claims with no official page ÷ claims), never chosen by you.
- Skip funding, lawsuits, opinion pieces, job news and tutorials: launches and product claims only.

## Steps
1. In `backend/`: `python -m app.social.newsletter_week --list` (one file per week; skip if this week exists unless
   the user says to redo it).
2. Search `label:"AI News & Info" newer_than:7d` (subjects and snippets; open round-up issues for the story list).
   Count the different newsletters read (`newsletters`).
3. Group the same story across senders. Keep the **3-5 named by the most newsletters**. For each, write 1-4
   claims the newsletters made, in your own words (≤ 90 characters each): the headline numbers and promises.
4. For each claim, look for the maker's own page (WebSearch + web-fetch). Found and it says so → `official` with
   `source` + verbatim `evidence` (every number in the claim must be in it). Not found, or the page says something
   else → `no_source` (write the claim as the newsletters put it, e.g. "Beats GPT-6 on coding").
5. Write `backend/data/release_watch/weekly/week-<YYYY-MM-DD>.json` (date = today):

```json
{"id": "week-2026-12-14", "newsletters": 18, "headline": "≤ 48 chars, GPU Uncle's take",
 "quote": "≤ 90 chars, GPU Uncle's line in the bubble (numbers only from official quotes or the counts)",
 "caption": {"hook": "≤ 120", "body": "≤ 600, own words, no newsletter text"},
 "stories": [{"title": "≤ 40", "maker": "≤ 40", "mentions": 9, "senders": ["The AI Report", "…"],
   "claims": [{"claim": "Open weights, 35B total", "status": "official", "source": "https://…",
               "evidence": "verbatim sentence from the maker's page"},
              {"claim": "Beats every closed model", "status": "no_source"}]}]}
```

6. `python -m app.social.newsletter_week --check data/release_watch/weekly/<file>` until it prints `ok`.
7. Show the user each story: mentions, each claim with BACKED (link + quote) or NOT BACKED, and the hype share.
   Ask "Approve" / "Change something". After approval, tell them to draw it in Social → Release Watch → Weekly hype
   meter. Don't draw or post it yourself.
