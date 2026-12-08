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
- Header: `# <title_hi>`, then one line: type · teller/writer · times · Teen Taal <episode code>.

## source.en.md: a faithful English translation of source.hi.md
- Same structure and paragraphs. Keep the humour and voice; explain untranslatable words once in brackets (taau
  [elder uncle], jai ho [a cheer]). Couplets: translate the meaning, then the Hindi line in italics.
- No additions: if it is not in source.hi.md, it is not here.

Finally, write `notes.md` in the item folder: the mishearings you fixed that change the meaning (one line each), and
what stays unclear.
