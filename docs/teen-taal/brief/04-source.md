# Stage 4: faithful source texts (editor)

For each item you are given, write two files in `claude/items/<id>-<slug>/`. The slug is title_en in lowercase
latin with dashes, ≤ 40 characters.

## source.hi.md: the complete item in clean Hindi
- All of the item's spans, in order. Use claude/repaired/<id>.txt instead of the transcript for an item that has one.
- Fix Whisper's mishearings from context: spelling (चिट्ठी, ख़ुद, ज़्यादा), wrong words, English words back to Latin
  where the speaker plainly said English ("hand pump", "YouTube"). Add punctuation and paragraphs.
- Remove fillers (मतलब, हाँ हाँ, अच्छा अच्छा repeated), false starts and cross-talk that adds nothing. Keep every
  sentence that carries content, and the speaker's own voice: dialect, idiom, humour. This is a clean transcript,
  not a rewrite.
- Mark speaker turns when more than one person talks: **ताऊ:** … **सरदार:** … For a letter, the reading is plain
  text and the hosts' reply comes after a `---` and a "प्रतिक्रिया" heading, in shortened form.
- Where the text is unclear and context does not settle it: `[?]`, or `[अस्पष्ट]` for a whole unclear line. Where
  audio was not transcribed: `[… कुछ सेकंड छूटे …]`.
- It is a transcript, never a summary: keep what people said as they said it, as dialogue. Do not rewrite it as
  reported speech ("Lokare says that he…"). Keep the frame the teller gives (why they did it, what kind of event
  it was: a prank video, a bet, a first job), even if it comes before the item's start time.
- **Look back for the frame.** Ask: does the source say why the teller did this, or what kind of event it was? If
  not, read up to 2 minutes before the first span (one `clip` or a short transcript range) and add the set-up lines,
  timestamped, at the top under a `Set-up (before the item):` label. The frame is often 20-60 s before the span.
  Set-up lines do not move the item: its spans, start time and credit time stay as in the inventory. Note the
  set-up range in notes.md.
- Speaker lines carry their time: `**[38:44] Lokare:** I'm paying in coins.`. This applies to English and Hinglish
  shows too, where it is tempting to summarise.
- Header: `# <title_hi>`, then one line: type · teller/writer · times · Teen Taal <episode code>.

## source.en.md: a faithful English translation of source.hi.md
- Same structure and paragraphs. Keep the humour and voice; explain untranslatable words once in brackets (taau
  [elder uncle], jai ho [a cheer]). Couplets: translate the meaning, then the Hindi line in italics.
- No additions: if it is not in source.hi.md, it is not here.
- Dialogue stays dialogue, translated line by line. No reported-speech summaries.

Finally, write `notes.md` in the item folder: the mishearings you fixed that change the meaning (one line each), and
what stays unclear.
