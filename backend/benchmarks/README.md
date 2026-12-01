# Benchmark briefs

Five fixed briefs from the story-to-Shorts plan (phase 0). After a pipeline change, render each brief, score it
with **Check shots** in Finish (or `python -m app.pipeline.shot_qa <cut.mp4> --boundaries …`), and add a 1–5
human rating. Keep `briefs.json` unchanged so results stay comparable across changes; add a new brief instead of
editing one.

Record results as one row per brief and change: date, change, brief id, failed checks, rating, notes.
