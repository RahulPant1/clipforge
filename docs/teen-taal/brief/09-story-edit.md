# Stage 8: the storyteller's edit (after review)

A reviewed draft is faithful. This pass makes it read like a story someone chose to tell, the way an editor of a
story collection would shape it. Facts stay exactly as in the sources (05-write.md rules: nothing new, every addition
in additions). What changes is the form: which piece this is, where it starts, what it leaves out, how it is laid out
on the page, and where it stops.

Write the result beside the original: `story.en.v2.md` + `additions.v2.md`. English only: this pass writes no
Hindi version (the user's decision, 2026-12-16). If a `story.en.v2.md` exists, edit that one and keep its additions. Never touch story.en.md,
story.hi.md, review.md or checkpoints. If a piece should not be a piece at all, write `v2-notes.md` saying what it
should become (archive, a section of a collection, merged with another id) instead of a v2.

## 1. Decide what the piece is (before editing a line)

| Material | Form | Shape |
|---|---|---|
| Something happens: someone wants something, it goes wrong or turns, it lands | **story** | scene → build → turn → last line |
| A letter with a scene in it | **letter story** | open on the letter's scene, the writer's lines as dialogue, the hosts' reply as a 1-3 line coda |
| A letter that argues or confides, no scene | **letter excerpt** | 2-line frame, the strongest passage quoted, the hosts' best reply line |
| A riff, opinion or satire with a turn | **monologue excerpt** | 2-line frame, the host's own words, trimmed, as a quote block |
| A portrait of a person (Abbu, a shopkeeper) | **portrait** | one telling scene, then the detail that sums them up; no moral |
| Under ~150 words with one good line | **section of a collection** | do not stand alone |
| No turn, no line worth quoting | **archive** | v2-notes.md only |

If the form is wrong, change the form; do not polish a report.

## 2. The story

- **Title:** the situation and its odd element, never the turn ("Two Men, a Taxi and the Night Road to Jaipur", not
  "The Tyre We Never Missed"). Under 70 characters. **Subtitle:** who, where, what is at stake, in one line.
- **First line:** a person in a situation. Not the show, not the episode, not "Taau once told us" unless the
  attribution is the hook. The show and episode go in the credit, or one clause in paragraph two.
- **Frame:** the reader must know in three lines what kind of event this is (a prank, a first job, a live show
  aside). If the frame came from the hosts' set-up, use it.
- **Attribution once.** Who told it, then tell it straight. No "he says", "in Taau's telling", "as he remembers".
  If the subtitle already names the teller, the body does not name him again; never a paragraph about the telling
  between the setup and the turn.
- **Cut what does not serve the turn:** side remarks by other hosts (keep one only if it is funnier than the
  narration), background the reader can do without, a second example of the same point, the set-up's set-up.
- **Dialogue:** every spoken line its own paragraph; the teller's best line verbatim (translated), never summarised.
  Prefer the source's line to narration about it.
- **Pace at the turn:** short paragraphs, one beat each, just before and at the turn. White space is the drum roll.
- **Scene breaks:** a story that jumps in time or place gets a line break with `* * *`; otherwise none.
- **Last line:** the punchline, the turn, or the best reaction, in someone's own words when possible. Then stop.
  Read the last two sentences: if the second explains the first, cut it. No moral, no recap, no "and that's why".
- **Gaps:** one note at most, only where the gap sits at the turn. Otherwise tell around it and record it in
  additions.
- **Length:** at most ~3x the source; shorter is usually better. A 300-word story that lands beats 900 that report.
- **Credit block:** unchanged format (05-write.md).

## 3. The collection (anecdotes, thoughts, cross-episode)

A collection is a set someone curated, not a list of what was said.

- **A through-line.** One idea in the title and the opening two lines that every section serves ("Khancha behind
  the counter", "Taau on getting old"). A section that does not serve it goes.
- **5-7 sections.** Drop the weakest even when they are fine; name them in additions.v2.md.
- **Order for the reader:** open with a quick, sure laugh (short); vary long and short; put the strongest, or the
  most moving, LAST. Group sections that answer each other (two shopkeeper tricks side by side).
- **Section headings:** promise the situation, never the punchline (same rule as titles).
- **Each section:** premise in its first line, its payoff as its last line, nothing after. 60-250 words.
- **Links:** where two sections touch (the same person, a reply to the story before), one bridging clause; never a
  paragraph of commentary between sections.
- **Times:** move the per-section `*(at 32:50)*` lines out of the body into the credit block ("Sections at 32:50,
  35:38, …"), unless the collection is a reference archive.
- **Closing:** end on the last section's line, or one short line that closes the through-line in the hosts' own
  words. No summary of the sections.

## 4. Report

For each piece, a row in the episode's `claude/story-edit.md`: id or folder, form chosen, what changed (one line),
score before/after on the 06-review.md storytelling rubric (P T E V H F, 0-2 each), and anything left for the user.
Then list **opportunities**: strong inventory items (worth ≥ 4) that are only archived; pieces that would read
better merged; sections that belong in a cross-episode collection (name the theme and the ids).
