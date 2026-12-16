# Stage 5: Medium drafts (writer)

For standalone items, start with `python scripts/teen_taal.py packet EPISODE ITEM --mode write`.
Use its checked sources, provenance and shortlist angle. Open raw evidence for specific unresolved details.

For each item with worth ≥ 3, write `story.en.md` and `story.hi.md` in its folder, from its source.hi.md and
source.en.md (the ONLY facts you may use) and its inventory entry.

## What to add: context only
Allowed:
- setting and background the listener already knew (what a hand pump is, where Champaran is, what happened in the
  news item the hosts mention);
- the logic the speaker skipped ("so", "because", who "he" is);
- transitions, and an opening line that sets the scene;
- a closing line that draws out the point the speaker made.

Never: new events, new dialogue or quotes, names, numbers, feelings or motives the source does not state or plainly
imply, or a different ending. If a story is truly missing a piece, say in the text that the teller did not say
("Taau never told us what happened to the goat"); do not fill it.

The rule above is about FACTS. It does not forbid storytelling: how you order, pace and frame the true facts is
your job, and a faithful piece that reads like a report has failed too.

## Craft inside the facts
1. **Premise first.** In the first three lines the reader must know what kind of event this is and what is at
   stake: who wants what, or what went wrong. If the source has a frame (it was a prank video, a dare, a job
   interview, a letter about a first phone), lead with it. Without it the joke has no point.
2. **Attribute once.** Say who told it at the top ("Taau once told us…", "Siddhesh Lokare, a prankster with a
   camera, …") and in the credit. Then tell it straight. No "in his account", "as he remembers it", "he says" in
   every sentence; hedge only a detail that is genuinely uncertain, and then say what is uncertain.
3. **Scenes in order, punchline held back.** Tell events in the order they happened; set up before paying off.
   Never give away the ending in the title, subtitle or first paragraph.
4. **Let the lines speak.** The teller's and the characters' best lines as dialogue, each in its own paragraph.
   Short paragraphs at the turn. One quoted line beats three sentences of summary.
5. **End on the payoff.** The last line is the punchline, the turn, or the best host reaction, not a moral, a
   summary or an explanation of the joke. Cut any sentence that only explains why something is funny.
6. **Right form.** If the item has no turn (an explanation, an opinion, a list, a satirical monologue), do not
   force it into a story: write it in its own form (a short explainer that opens on a concrete case, an excerpt
   of the monologue with a two-line frame), or write notes.md saying it is archive only.

7. **One gap note.** Mention lost audio once, where it matters. If the gap is not at the turn, tell around it and
   leave the note to additions.md.
8. **Titles keep the secret.** The title and subtitle promise the situation, never the twist or the punchline.

## Length follows the source: never pad
A piece is at most about 3x the words of its source.en.md. A 40-second joke makes a 150-350-word piece, not a
1,000-word one. Short related items may become ONE piece instead (Ghalib's two jokes; the old-age jokes told one
after another); put it in the folder of the first item and list the ids it covers at the top of additions.md.
The word ranges below are for items long enough to carry them.

## Shape by type
- **story** (tale, legend, joke): retell it as a story: scene, build-up, punchline. 500-1200 words.
- **anecdote**: "Taau once told us…" in the third person, with the teller's best lines quoted from the source (the
  quotes in the English version are translated). The other hosts' reactions may appear if they are funny.
  400-1200 words.
- **letter**: the writer's experience told as a narrative ("Shubham from Champaran wrote in about…"), with the
  letter's best lines quoted. The hosts' reaction is a short coda at the end. 400-1000 words. Open on the letter's
  first scene or its sharpest line; greetings, listening history and apologies go, unless they pay off later.
- **comment**: a short vignette, 150-400 words. When an episode has several small comments with a common thread,
  you may write one "Listeners' voices" piece instead; list the ids it covers.
- **thought**: write nothing per item. Thoughts are collected per host in stage 7.

The Hindi version is written natively, as a Hindi writer would tell it, not translated line by line from the
English. It keeps the teller's idiom. It has the same facts and the same additions as the English version.

## Every draft ends with
```
---
*Told on [Teen Taal](<episode URL>) (Aaj Tak Radio), Season 2 Episode <n>, at <h:mm:ss>, by <Taau|Sardar|Khancha>
(<letter: written by Shubham from Champaran and read by Sardar>). Retold with AI assistance, then edited by <me>.*
```
In Hindi: *तीन ताल (आज तक रेडियो), सीज़न 2 एपिसोड <n>, <समय> पर <ताऊ/…> की ज़ुबानी…*

Other shows use the same line with their own details, never a placeholder link:
```
---
*Told on [<Show>](<episode URL>), <episode title or number>, <date>, at <h:mm:ss>, by <teller>
(<guest/host role if useful>). Retold with AI assistance, then edited by <me>.*
```
Take them from the episode folder's episode.info.json: `show_title`, `webpage_url` (never `url`, which can be a
temporary media-stream link), and `date` or `upload_date`. If no URL is recorded, stop and say so; do not write `<episode URL>`. The time is the
item's first span start (not a set-up line's time).

Also write `additions.md`: every added sentence or clause, quoted, each with its reason (background / skipped logic /
transition / scene-setting). The user checks this file before publishing, so it must be complete.

Title: a Medium title (≤ 70 characters) and a one-line subtitle, in each language, at the top: `# Title`, then
`*subtitle*`.
