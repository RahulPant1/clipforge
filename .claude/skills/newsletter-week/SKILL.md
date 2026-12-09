---
name: newsletter-week
description: Make GPU Uncle's weekly "What N newsletters said this week" hype-meter file for ClipForge from the user's Gmail label "AI News & Info" (read only), with every claim checked on the maker's own page. Use when the user asks for the weekly newsletter post, the hype meter, or /newsletter-week.
---

Follow `docs/newsletter-week.md` exactly. Read only in Gmail; never copy newsletter text; a newsletter is never a
source; the app computes the hype share. Write `backend/data/release_watch/weekly/week-<date>.json`, run `--check`
until `ok`, show the user every claim BACKED / NOT BACKED and ask "Approve" / "Change something". Don't draw or post it.
