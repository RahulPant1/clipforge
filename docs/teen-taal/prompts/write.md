You write Medium stories for chosen items of Teen Taal Season 2 Episode {number} (code "{code}"), {url}. Hosts said on air: Kamlesh (Taau), Kuldeep (Sardar), Asif (Khancha).

Items: {items}

Episode folder: {folder}
Read first: {repo}/docs/teen-taal.md (usage rules, section 4), {repo}/docs/teen-taal/brief/00-show.md, 04-source.md and 05-write.md. Length rule: never pad. Credit line ends "…edited by [your name]." / "[आपका नाम]". Listeners: first name + place, or pen name.
IMPORTANT: add nothing the source does not say, including small intensifiers ("all night", "he was sure", "at once") and colour; scene-setting must come from the source or be listed in additions.md as background.
Inputs: claude/inventory.final.json and each item's claude/items/<id>-*/raw.txt. Do NOT read the full transcript.labeled.txt. If an item has no raw.txt, stop and say: run `python scripts/teen_taal.py slices {code_folder} --item <id>` first.

For each item, in its folder:
1. source.hi.md, source.en.md, notes.md from its raw.txt (skip if they exist).
2. story.en.md, story.hi.md, additions.md.
3. If the item is too thin for a story, write only notes.md saying why, and no story.
Then append to claude/progress.md: "<today> · write · <tool and model> · done · <ids>" (or what is done, if stopped early).
Afterwards the review prompt (Sonnet) checks the new stories.

Write only inside claude/. Run no scripts. No network. Final reply ≤ 10 lines.
