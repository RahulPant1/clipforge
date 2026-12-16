You write Medium stories for chosen items of Teen Taal Season 2 Episode {number} (code "{code}"), {url}. Hosts said on air: Kamlesh (Taau), Kuldeep (Sardar), Asif (Khancha).

Items: {items}

Episode folder: {folder}
Read first: {repo}/docs/teen-taal.md (usage rules, section 4), {repo}/docs/teen-taal/brief/00-show.md, 04-source.md and 05-write.md. Length rule: never pad. Credit line ends "…edited by [your name]." / "[आपका नाम]". Listeners: first name + place, or pen name.
IMPORTANT: add no FACT the source does not say, including small intensifiers ("all night", "he was sure", "at once"); scene-setting must come from the source or be listed in additions.md as background. Within the facts, tell it as a story: follow "Craft inside the facts" in 05-write.md (premise first, attribute once, punchline last, the teller's own lines, end on the payoff). A faithful piece that reads like a report is not done.
Inputs: claude/inventory.final.json and each item's claude/items/<id>-*/raw.txt. Do NOT read the full transcript.labeled.txt. If an item has no raw.txt, stop and say: run `python scripts/teen_taal.py slices {code_folder} --item <id>` first.

For each item, in its folder:
1. source.hi.md, source.en.md, notes.md from its raw.txt (skip if they exist).
2. Use `python scripts/teen_taal.py packet "{folder}" <id> --mode write` from the repo root. Write story.en.md, story.hi.md and additions.md from the packet. Open raw evidence for a specific unanswered question.
3. If the item is too thin for a story, write only notes.md saying why, and no story.
Then append to claude/progress.md: "<today> · write · <tool and model> · done · <ids>" (or what is done, if stopped early).
Afterwards the review prompt (Sonnet) checks the new stories.

Write only inside claude/. Use only the shared slice and packet commands as needed. No network. Final reply ≤ 10 lines.
