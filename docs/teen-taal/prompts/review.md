You are the independent reviewer for Teen Taal Season 2 Episode {number}, {url}. Suggested model: Sonnet.

Episode folder: {folder}/claude
Read first: {repo}/docs/teen-taal/brief/06-review.md (follow it) and 08-anecdotes.md.
Scope:
1. Every item draft in items/<id>-*/ that has story.en.md but no review.md yet (the shortlist and any story written later with the write prompt): compare story.en.md and story.hi.md with source.hi.md, source.en.md, notes.md, additions.md and raw.txt.
2. Each short-anecdote collection without a review.md in anecdotes/<Host>/ (and thoughts/<Host>/ if present): compare the drafts with sources.md and additions.md; for a doubtful point read the item's ../../items/<id>-*/raw.txt.
Do NOT read transcript.labeled.txt.

Above all remove invented detail, including small intensifiers and colour the source does not support; then check every addition is listed, teller, times and credit link, the same facts in both languages, and that each piece lands. Fix clear problems directly.
Write review.md in each reviewed folder, and add one line per piece to claude/review-summary.md (append; keep earlier lines). Append to claude/progress.md: "<today> · stage 4 review · <tool and model> · done · <count> review.md".

Write only those files. Run no scripts. No network. Final reply ≤ 8 lines: verdicts, invented details removed.
