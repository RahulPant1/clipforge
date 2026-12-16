# Stage 3: check the inventory (checker, a fresh pair of eyes)

Start with `claude/inventory.json`, `claude/extract-notes.md`, each item’s `raw.txt`, and
`claude/uncovered.txt`. Use the item slices and uncovered ranges to check every item. Open the full transcript
only at a specific timestamp range needed to resolve an ambiguity:
1. **Boundaries:** does each span really start at the setup and end after the punchline? Check 30-60 s before and
   after each edge. Are two letters merged into one item, or one letter split in two?
2. **Type and teller:** a host's own memory is an anecdote, not a story. A letter read by a host is the writer's,
   not the host's.
3. **Writer names:** first name + place only. Fix full names.
4. **Missed items:** any story, anecdote, letter, comment or strong thought with no item? Add it, with the next free
   id. Look hardest at the letters section and at long monologues.
5. **Scores:** are completeness and worth fair? Is a worth-4 item really better than a worth-2 one?

Write `claude/inventory.final.json` (same schema, all items, ids kept, new items numbered after the last). Then write
`claude/check-notes.md` with every change, one line each: `e20-07: end 1:27:10 → 1:28:30 (punchline is at 1:28:05)`.
If an item was transcribed again from the audio (claude/repaired/<id>.txt exists), use that text for it.
