"""Rebuild the "The Spare Key · Quality pilot" draft and its two 4-second preview cuts. Run from backend/:

    cd backend && python ../scripts/spare_key/benchmarks/build_quality_pilot.py

Copies six local takes into the B-roll library (Spare Key quality pilot/), saves a landscape Script → Short draft
with one scene per line, and renders the first cut and the cut with the enhanced wide shot. The pilot keeps the
Script → Short defaults: one voice (af_bella) for both siblings and no pauses, so it runs 4.1 s rather than the
13-second scene, and the speaking close-ups were lip-synced to a different take (lip-sync/line.wav). Use
full_cut_test.py for the timed two-voice cut.
"""
from pathlib import Path
from shutil import copyfile

from app.models import ScriptNarrationRequest, ScriptShortDraft, ScriptShortRequest, StoryboardScene
from app.pipeline import broll, script_short

source = Path("data/animation/the-spare-key")
root = broll.library_root() / "Spare Key quality pilot"
root.mkdir(parents=True, exist_ok=True)
pairs = [
    ("01 Wide - draft.mp4", "motion/walkies-ltx.mp4"),
    ("01 Wide - spatial enhancement.mp4", "quality/wide/walkies-ltx.mp4"),
    ("02 Speaking - still lip sync.mp4", "lip-sync/close-up-refined.mp4"),
    ("02 Speaking - moving lip sync.mp4", "lip-sync/moving/moving-close-up.mp4"),
    ("03 Reaction - take A.mp4", "lip-sync/moving/walkies-ltx.mp4"),
    ("03 Reaction - take B.mp4", "quality/reaction/walkies-ltx.mp4"),
]
for filename, asset in pairs:
    if not (root / filename).exists():
        copyfile(source / asset, root / filename)


def id_at(index):
    return broll.asset_id(Path(root.name, pairs[index][0]))


asset_ids = [id_at(i) for i in (0, 2, 4)]
lines = ["You kept the key.", "I thought you'd want to come home.", "I do. If you'll let me."]
prompts = ["Wide kitchen two-shot with a brass key between siblings.", "Close-up as the sister answers.",
           "Silent reaction as she listens."]
text = "\n".join(lines)
voice = "kokoro:af_bella"
preview = script_short.preview(ScriptNarrationRequest(aspect="landscape", text=text, voice=voice))
assert len(preview["lines"]) >= 3, preview
title = "The Spare Key · Quality pilot"
draft = script_short.save_draft(ScriptShortDraft(
    title=title, aspect="landscape", text=text, voice=voice, preview_id=preview["id"],
    assets=asset_ids, section="export", timing="lines",
    scene_lines={asset: index for index, asset in enumerate(asset_ids)},
    storyboard=[StoryboardScene(line=i, prompt=prompts[i], text=lines[i], asset_id=asset_ids[i]) for i in range(3)],
))
args = dict(title=title, draft_id=draft["id"], aspect="landscape", text=text, voice=voice,
            preview_id=preview["id"], assets=asset_ids, scene_starts=[0, 1, 2])
raw, starts, _ = script_short.preview_cut(ScriptShortRequest(**args))
(source / "quality/pilot-first-cut.mp4").write_bytes(raw)
args["assets"] = [id_at(1), *asset_ids[1:]]
raw, alternate_starts, _ = script_short.preview_cut(ScriptShortRequest(**args))
assert starts == alternate_starts
(source / "quality/pilot-enhanced-wide.mp4").write_bytes(raw)
print("Draft", draft["id"], "scene starts", starts, "same narration", preview["id"])
