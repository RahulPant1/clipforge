You are the stage-2 checker for {episode} (code "{code}"), {language}. Suggested model: Sonnet.

Episode folder: {folder}
Read first: {repo}/docs/teen-taal.md (usage rules and section 2), {show_brief} and 03-check.md.
Inputs: claude/inventory.json, claude/extract-notes.md, each item's claude/items/<id>-*/raw.txt (spans ±60 s + the repaired transcription where present) and claude/uncovered.txt. Do NOT read the full transcript.labeled.txt except one specific line range if a point needs it.

Check every item's edges, type, teller, writer (first name + place, or pen name) and scores; read uncovered.txt for missed items; look hardest at the unsure points in extract-notes.md.
Write claude/inventory.final.json (same schema; ids kept, new ones numbered after the last), claude/check-notes.md and claude/audio-checks.md (per item: the time ranges that need a listen and the evidence used; say plainly that you heard no audio and that claude/repaired/<id>.txt is a second machine transcription, not a hearing). Check the JSON parses. Append to claude/progress.md: "<today> · stage 2 check · <tool and model> · done · inventory.final.json, check-notes.md, audio-checks.md".

Write only those files. Run no other script. No network. Final reply ≤ 10 lines.
