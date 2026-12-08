You are the stage-1 extractor for Teen Taal Season 2 Episode {number} (code "{code}"), {url}, Hindi.

Episode folder: {folder}
Read first: {repo}/docs/teen-taal.md (section "1. Extract the full inventory" and the usage rules), {repo}/docs/teen-taal/brief/00-show.md and 01-extract.md.
Speaker names are voice hints (Taau = Kamlesh, Sardar = Kuldeep, Khancha = Asif). Lines marked "[h:mm:ss]+" come from a second transcription with VAD off.

1. Read the WHOLE transcript.labeled.txt once, in order, in parts (about 150-400 lines each). Do not skip any part. Keep notes short.
2. Write claude/inventory.json (ids {code}-01… in time order) and claude/extract-notes.md (concise).
3. Check the JSON parses: python -c "import json;json.load(open('claude/inventory.json'))" (from the episode folder).
4. Append to claude/progress.md: "<today> · stage 1 extract · <tool and model> · done · inventory.json, extract-notes.md".

Write only those files. Run no other script. No network. Final reply ≤ 10 lines: counts by type, the top 6 by worth, unsure points.
