# Stage 1: extract the inventory (extractor)

Read the WHOLE transcript.labeled.txt of the episode, start to end, in parts if needed. Do not sample or skip. Save completed ranges and the next unread timestamp in extract-notes.md as you go. If interrupted, resume at that boundary with enough overlap to complete any item in progress. Then
write `claude/inventory.json`, listing every item worth keeping as its own piece.

## Item types
- **story**: a tale that is not the teller's own life: folk tale, fable, legend, mythology, a historical incident,
  a story-joke, a story about a famous person (Buddha, Ghalib, Akbar-Birbal…), an urban legend.
- **anecdote**: something that really happened to a host, their family, friends, village or colleagues ("मेरे
  पिताजी…", "हमारे गाँव में…", "जब मैं कॉलेज में था…").
- **letter**: one listener's letter read aloud (one item per letter, never two letters in one item).
- **comment**: one YouTube or listener comment read aloud (short).
- **thought**: an interesting idea, observation, opinion or piece of wisdom from a host, put well enough to quote or
  build a short piece around: a sharp take on news, a life lesson, a funny theory, an etymology, a couplet with its
  meaning. Not routine banter, and not a summary of a news item.

Skip ads, housekeeping, plain news summaries, and banter that never lands anywhere.

## Boundaries
- An item starts where its setup starts ("एक बार…", "मुझे याद है…", the greeting of a letter, or "अगली चिट्ठी") and
  ends after its punchline or point. Do not end it at the first pause.
- A story interrupted by banter and resumed is ONE item with several spans. Leave out the interrupting banter when it
  adds nothing, and keep it when other hosts add to the story.
- Letters: span = the reading. The hosts' reaction after it goes in `reply_span`. A letter discussed for 10 minutes
  still has a reading that is usually 1-4 minutes.
- Stories and anecdotes inside the letters section count too. Hosts often answer a letter with their own memory:
  that memory is its own anecdote item, with `related` pointing at the letter.

## Output: claude/inventory.json
```json
{"episode": "<title>", "host_labels_check": "<one paragraph: do the Name hints match who is talking? examples>",
 "items": [{
  "id": "e20-07",                       // episode code + running number in time order
  "type": "anecdote",
  "teller": "Taau",                     // host name; for letter/comment the reading host
  "writer": "",                         // letter/comment: first name + place ("Shubham, Champaran") or pen name
  "title_en": "…", "title_hi": "…",     // under 60 characters each
  "spans": [["1:23:45", "1:27:10"]],    // the item's own text, in order
  "reply_span": null,                   // letters/comments: [start, end] of the hosts' reaction, else null
  "gist_en": "2-3 sentences: what happens / what the letter says",
  "completeness": 4, "missing": "what a reader would need that the transcript does not give (or '')",
  "worth": 4, "worth_why": "why this would or would not make a good standalone story/post",
  "untranscribed": ["1:24:02 (13 s)"],  // gap marks inside the spans
  "garbled": ["1:25:10-1:25:40 key line unclear"],
  "related": ["e20-06"]
 }]}
```
Scores: completeness 5 = fully understandable on its own; 1 = a fragment. worth 5 = a gem, would make a great Medium
story; 3 = decent; 1 = not worth writing up.

Be complete: a 2.5-hour episode usually holds 15-40 items. After the JSON, write `claude/extract-notes.md`: how you
read it, anything unsure, and items you considered and dropped (one line each).
