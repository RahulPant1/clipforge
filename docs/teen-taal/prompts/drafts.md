You do stages 3 and 4 for Teen Taal Season 2 Episode {number} (code "{code}"), {url}. Hosts said on air: Kamlesh (Taau), Kuldeep (Sardar), Asif (Khancha).

Episode folder: {folder}
Read first: {repo}/docs/teen-taal.md (usage rules, sections 3 and 4), {repo}/docs/teen-taal/brief/00-show.md, 04-source.md and 05-write.md. Length rule: never pad. Credit line ends "…edited by [your name]." / "[आपका नाम]". Listeners: first name + place, or pen name.
IMPORTANT: add no FACT the source does not say, including small intensifiers ("all night", "he was sure", "at once"); scene-setting must come from the source or be listed in additions.md as background. Within the facts, tell it as a story: follow "Craft inside the facts" in 05-write.md. Shortlist only items that pass the story test (section 3); sources keep dialogue as dialogue (04-source.md).
Inputs: claude/inventory.final.json, claude/check-notes.md, each item's claude/items/<id>-*/raw.txt. Do NOT read the full transcript.labeled.txt.

1. Shortlist the best 3-5 pieces (section 3), reading only the candidates' raw.txt. Write claude/shortlist.md and claude/shortlist.json ({{"selected": [...], "notes": "..."}}).
2. Work one item at a time. Build or finish source.hi.md, source.en.md and notes.md from that item’s raw.txt. Reuse complete checked sources.
3. Run `python scripts/teen_taal.py packet "{folder}" <id> --mode write` from the repo root. Draft story.en.md, story.hi.md and additions.md from that packet. For a grouped draft, use the checked source pairs for all covered IDs.
4. Append to claude/progress.md: "<today> · stage 3 shortlist + sources, stage 4 drafts · <tool and model> · done · <ids>" (or what is done, if stopped early).

Write only inside claude/. Use only the shared slice and packet commands as needed. No network. Final reply ≤ 10 lines.
