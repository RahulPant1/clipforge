# Short-anecdote collections, one per host (Opus writer)

Input: `claude/anecdotes/selection.json` ({host: [item ids]}), and for each id its `claude/items/<id>-*/raw.txt` and
inventory entry. Read nothing else of the transcript.

For each host, in `claude/anecdotes/<Host>/`:
1. `sources.md`: for every selected item, the clean Hindi text and then a faithful English translation, under a
   heading with the id, title and times (04-source.md rules, shortened: one file instead of two per item).
2. `story.en.md` and `story.hi.md`: "<Host>'s small stories from Teen Taal, Episode <n>" (a better title is welcome).
   A two-line opening, then one section per anecdote, best first: a heading, the anecdote told tight (80-250 words;
   never pad), the best line quoted, and the time at the end *(at 1:06:00)*. Each one opens on its premise and
   ends on its payoff line (05-write.md, "Craft inside the facts"). Leave out any with no turn or payoff, or that
   reads flat on the page, and name it in additions.md.
3. `additions.md`: the ids covered (first line "Covers: …"), then every context addition with its reason.
Rules from 05-write.md: context only, the credit block (all times), both languages with the Hindi written natively,
listeners as first name + place.
