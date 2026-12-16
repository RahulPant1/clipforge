# Stage 6: review the drafts (reviewer, a fresh pair of eyes)

For one standalone item at a time, start with `packet EPISODE ITEM --mode review` from the shared CLI.
Resolve missing inputs before editorial review. After saving the reviewed files and `review.md`, run
`packet EPISODE ITEM --mode checkpoint`. On resumption, use `--mode changes` and the runbook's re-review
rules. For a grouped draft, include the sources for every covered ID.

For each item folder that has story.en.md / story.hi.md, compare the drafts with source.hi.md and source.en.md:
1. **Invented content:** any event, quote, name, number, feeling or outcome not in the source, and not listed in
   additions.md as context? This is the most important check.
2. **additions.md complete:** pick 5 sentences that are not in the source and check that they are listed.
3. **Attribution:** the right teller (a letter is the writer's, read by a host), and the right times in the credit.
4. **Privacy:** listeners as first name + place only (or their pen name).
5. **Credit block** present, with the episode link, in both languages.
6. **Both languages** have the same facts; the Hindi reads natively.
7. **Storytelling** (05-write.md, "Craft inside the facts"). Score each 0-2:
   - premise and stakes clear in the first three lines;
   - a turn or surprise;
   - ending on the payoff, not a moral or explanation;
   - the teller's voice in quoted lines;
   - hedging only where something is truly uncertain;
   - the right form for the material.

   A piece scoring below 8 of 12 needs work.

Fix every problem in 1-6 yourself, directly in the files. For 7, rewrite within the source's facts: move the premise
up, cut repeated hedges, reorder so the punchline comes last, turn summary into the source's own lines, end on the
payoff. When you cut invented colour, keep the premise and the dialogue: a review that leaves a faithful but
lifeless report has not finished. Two quick checks on every piece: read the last two sentences, and if the second
explains the first, cut it; read the title and subtitle, and if they give away the turn, rewrite them. If the item is not a story at all, say so in review.md and recommend its form. Then write `review.md` in the item folder: verdict (ready to edit / needs work),
what you changed, and anything left for the user. Write `claude/review-summary.md` with one line per item.
