You are the independent reviewer for Teen Taal Season 2 Episode {number}, {url}. Use the shared workflow in either tool.

Episode folder: {folder}/claude
Read first: {repo}/docs/teen-taal/brief/06-review.md (follow it) and 08-anecdotes.md.
Scope:
1. Start with `python scripts/teen_taal.py status "{folder}"` from the repo root. Review new drafts and items with changes since review, one at a time. For a standalone item, use `python scripts/teen_taal.py packet "{folder}" <id> --mode review`. Use `--mode changes` for an existing checkpoint and follow the runbook’s rules on when a full review is needed. Open raw evidence only to settle a specific issue. For a grouped draft, include the checked sources for every covered ID. A legacy review without a checkpoint can stand if it still applies to the files.
2. Each short-anecdote collection without a review.md in anecdotes/<Host>/ (and thoughts/<Host>/ if present): compare the drafts with sources.md and additions.md; for a doubtful point read the item's ../../items/<id>-*/raw.txt.
Do NOT read transcript.labeled.txt.

Above all remove invented detail, including small intensifiers and colour the source does not support; then check every addition is listed, teller, times and credit link, the same facts in both languages, and that each piece lands. Fix clear problems directly.
Write review.md in each reviewed folder. Save each standalone checkpoint with `python scripts/teen_taal.py packet "{folder}" <id> --mode checkpoint`. Add one line per piece to claude/review-summary.md (append; keep earlier lines). Append to claude/progress.md: "<today> · stage 4 review · <tool and model> · done · <count> review.md".

Keep edits within the reviewed items and review logs. Run only the shared status and packet commands. No network. Final reply ≤ 8 lines: verdicts, invented details removed.
