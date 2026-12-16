"""Story jobs: queue, persisted progress, failures, restart recovery, summary and the API (pipeline faked)."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.create import story_job
from app.models import Shot

REAL_MOTION = story_job._motion  # the story_folder fixture fakes it


def fake_make(brief, cast_ids, out, options, progress):
    progress("writing", 0.1, "Writing")
    if brief == "boom":
        raise RuntimeError("Image generation failed: out of memory")
    out.mkdir(parents=True, exist_ok=True)
    (out / "short.mp4").write_bytes(b"video")
    return {"title": "Spare key", "seconds": 15.2, "passed": True}


def wait(jobs, ident, status):
    for _ in range(200):
        record = jobs.get(ident)
        if record["status"] == status:
            return record
        time.sleep(0.01)
    pytest.fail(str(record))


def test_jobs_persist_progress_results_and_failures(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    jobs = story_job.StoryJobs(make_fn=fake_make)
    ok = jobs.submit("a kitchen at night", ["asha", "vikram"], story_job.StoryOptions(), lambda fn: fn())
    done = wait(jobs, ok["id"], "done")
    assert done["result"]["seconds"] == 15.2 and (jobs.folder(ok["id"]) / "short.mp4").is_file()
    bad = jobs.submit("boom", ["asha"], story_job.StoryOptions(), lambda fn: fn())
    failed = wait(jobs, bad["id"], "failed")
    assert "out of memory" in failed["error"] and failed["stage"] == "writing"
    assert [record["id"] for record in jobs.list()] == [bad["id"], ok["id"]]  # newest first


def test_restart_marks_unfinished_stories_failed(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    jobs = story_job.StoryJobs(make_fn=fake_make)
    folder = jobs.folder("abcdef1234")
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(json.dumps({"id": "abcdef1234", "status": "running", "created": 1}))
    assert story_job.StoryJobs(make_fn=fake_make).get("abcdef1234")["status"] == "failed"
    with pytest.raises(KeyError):
        jobs.folder("../etc")


def test_summary_counts_failed_checks(tmp_path):
    (tmp_path / "story.json").write_text(json.dumps({"title": "T", "words": 40}))
    (tmp_path / "timings.json").write_text(json.dumps({"story_s": 10, "images_s": 50, "duration_s": 15.0}))
    shot = {"checks": [{"name": "cast", "value": {"asha": 0.61}, "passed": True},
                       {"name": "eyeline", "value": 0.0, "passed": False}]}
    (tmp_path / "check.json").write_text(json.dumps({"passed": False, "shots": [shot, shot],
                                                     "overall": [{"name": "loudness", "passed": True}]}))
    result = story_job.summary(tmp_path)
    assert result["failed"] == {"eyeline": 2} and result["cast_min"] == 0.61 and result["make_seconds"] == 60


def test_api_starts_lists_and_serves_a_story(monkeypatch, tmp_path):
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(story_job, "make", fake_make)
    client = TestClient(create_app(start_worker=False))
    assert client.post("/api/stories", json={"brief": "x", "cast": ["nobody"]}).status_code == 400
    started = client.post("/api/stories", json={"brief": "a kitchen", "cast": ["asha", "vikram"]})
    assert started.status_code == 202
    ident = started.json()["id"]
    for _ in range(200):
        if client.get(f"/api/stories/{ident}").json()["status"] == "done":
            break
        time.sleep(0.01)
    assert client.get("/api/stories").json()["items"][0]["id"] == ident
    assert client.get(f"/api/stories/{ident}/files/short.mp4").content == b"video"
    assert client.get(f"/api/stories/{ident}/files/missing.mp4").status_code == 404


def test_regression_table_flags_more_failures():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("regression", Path("benchmarks/regression.py"))
    regression = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(regression)
    briefs = {"a": {"seconds": [15, 30]}, "b": {"seconds": [20, 45]}}
    now = {"a": {"seconds": 16.0, "words": 40, "shots": 5, "failed": {"eyeline": 2}, "cast_min": 0.55,
                 "make_seconds": 600}, "b": {"skipped": "needs a saved video job"}}
    text = regression.table(now, briefs, {"a": {"failed": {"eyeline": 1}}})
    assert "| a | 16.0 (15-30) | 40 | 5 | eyeline 2 | 0.55 | 10.0 | **+1 failures** |" in text
    assert "needs a saved video job" in text


def test_footage_length_and_speaker_gates():
    assert 3.0 < story_job.footage_seconds("wan") < 4.0 and story_job.footage_seconds("push") == 4.5
    lines = [{"start": 0.0, "end": 1.0}, {"start": 1.5, "end": 2.5}, {"start": 3.0, "end": 4.0},
             {"start": 4.5, "end": 5.0}]
    gates = story_job.speaker_gates(lines, ["a", "b", "a", "b"], [0, 1], 1, "a", [0.0, 1.5, 5.0])
    assert gates == [(1.5, 2.5)]  # scene 2 = lines 1..3; only a's line, from the scene start


@pytest.fixture
def story_folder(tmp_path, monkeypatch):
    """A finished 3-shot story on disk with every GPU stage faked; returns (folder, calls)."""
    from app.create import script_short, shots

    calls = {"stills": [], "motion": [], "talk": [], "narrate": []}
    plan = [{"kind": "two_shot", "cast": ["zara", "tiko"]},
            {"kind": "close_up", "cast": ["zara"], "speaker": "zara", "look": "screen_right"},
            {"kind": "close_up", "cast": ["tiko"], "speaker": "tiko", "look": "screen_left"}]
    planned = {"title": "T", "text": "One.\nTwo.\nThree.\nFour.\nFive.", "speakers": ["zara", "tiko"] * 2 + ["zara"],
               "line_voices": {"0": "kokoro:af_heart"}, "pauses": {}, "scene_starts": [0, 2, 4], "shots": plan,
               "options": {"motion": "ltx"}, "seed": 7, "preview_id": "p1", "revisions": [0, 0, 0],
               "images": ["a", "b", "c"], "motion": [{"asset": "ma"}, {"asset": "mb"}, {"asset": "mc"}],
               "assets": ["A", "B", "C"], "talk": [None, None, None], "prompts": ["pa", "pb", "pc"]}
    (tmp_path / "story.json").write_text(json.dumps(planned))
    meta = {"lines": [{"start": float(i), "end": i + 0.8} for i in range(5)], "duration": 5.0}
    monkeypatch.setattr(script_short, "_preview_metadata", lambda ident: meta)
    monkeypatch.setattr(shots, "check", lambda plan: [])
    monkeypatch.setattr(story_job, "_stills", lambda out, p, plan, idx, o, r: calls["stills"].append(idx))
    monkeypatch.setattr(story_job, "_motion", lambda p, plan, idx, m, o, r: calls["motion"].append(idx))
    monkeypatch.setattr(story_job, "_talk", lambda p, plan, idx, m, o, r: calls["talk"].append(idx))

    def narrate(p, previous=None):
        calls["narrate"].append((p["text"], previous))
        return meta

    monkeypatch.setattr(story_job, "_narrate", narrate)
    monkeypatch.setattr(story_job, "_finish", lambda out, p, plan, meta, report, timings=None: (
        _write_json(out / "story.json", p), {"shots": len(plan)})[1])
    return tmp_path, calls


def _write_json(path, data):
    path.write_text(json.dumps(data))


def saved(folder):
    return json.loads((folder / "story.json").read_text())


def test_edit_a_line_rerecords_only_the_narration(story_folder):
    folder, calls = story_folder
    story_job.edit(folder, {"op": "line", "line": 3, "text": "Four, but better."})
    assert saved(folder)["text"].split("\n")[3] == "Four, but better."
    assert calls["narrate"] == [(saved(folder)["text"], "p1")]  # previous take: other lines reused
    assert calls["stills"] == [] and calls["motion"] == [] and calls["talk"] == [[0, 1, 2]]
    with pytest.raises(ValueError, match="one sentence"):
        story_job.edit(folder, {"op": "line", "line": 0, "text": "Two sentences. Like this."})


def test_regenerate_motion_keeps_the_still_and_reframe_redraws(story_folder):
    folder, calls = story_folder
    story_job.edit(folder, {"op": "regenerate", "shot": 1, "what": "motion"})
    assert calls["stills"] == [] and calls["motion"] == [[1]] and saved(folder)["revisions"] == [0, 1, 0]
    story_job.edit(folder, {"op": "shot", "shot": 2, "kind": "wide", "action": "paces around"})
    shot = saved(folder)["shots"][2]
    assert calls["stills"] == [[2]] and shot["kind"] == "wide" and shot["action"] == "paces around"


def test_cut_delete_and_add_keep_every_list_aligned(story_folder):
    folder, calls = story_folder
    with pytest.raises(ValueError, match="between"):
        story_job.edit(folder, {"op": "cut", "shot": 1, "line": 4})
    story_job.edit(folder, {"op": "cut", "shot": 1, "line": 1})
    assert saved(folder)["scene_starts"] == [0, 1, 4] and calls["talk"][-1] == [0, 1]
    story_job.edit(folder, {"op": "delete", "shot": 0})
    after = saved(folder)
    assert after["scene_starts"] == [0, 4] and after["images"] == ["b", "c"] and len(after["revisions"]) == 2
    story_job.edit(folder, {"op": "add", "line": 2, "kind": "reaction"})
    after = saved(folder)
    assert after["scene_starts"] == [0, 2, 4] and after["images"] == ["b", None, "c"]
    assert after["shots"][1]["kind"] == "reaction" and after["shots"][1]["speaker"] is None
    assert calls["stills"][-1] == [1] and calls["talk"][-1] == [0, 1]
    with pytest.raises(ValueError):
        story_job.edit(folder, {"op": "add", "line": 2})  # already a cut there


def test_switching_talking_shots_remakes_only_the_speaking_shots(story_folder, monkeypatch):
    folder, calls = story_folder
    modes = {"s2v": ("s2v", None)}
    monkeypatch.setattr(story_job, "talking_mode", lambda options: modes.get(options.talking, ("mouth", None)))
    data = saved(folder)
    data["talking"] = "mouth"
    _write_json(folder / "story.json", data)
    story_job.edit(folder, {"op": "talking", "mode": "s2v"})
    after = saved(folder)
    assert after["talking"] == "s2v" and after["options"]["talking"] == "s2v"
    assert calls["stills"] == [] and calls["motion"] == [[1, 2]] and calls["talk"] == [[1, 2]]
    assert after["revisions"] == [0, 1, 1]  # the silent two-shot is kept
    with pytest.raises(ValueError, match="already"):
        story_job.edit(folder, {"op": "talking", "mode": "s2v"})
    modes["s2v"] = ("mouth", "not enough WSL memory")
    after["talking"] = "mouth"
    _write_json(folder / "story.json", after)
    with pytest.raises(ValueError, match="WSL memory"):
        story_job.edit(folder, {"op": "talking", "mode": "s2v"})


def test_the_edit_api_accepts_expression_and_talking_changes():
    from app.models import StoryEditRequest

    face = StoryEditRequest(op="expression", shot=1, cast="zara", name="happy").model_dump(exclude_none=True)
    assert face["cast"] == "zara" and face["name"] == "happy"
    assert StoryEditRequest(op="talking", mode="s2v").model_dump(exclude_none=True)["mode"] == "s2v"


def test_removing_a_line_reuses_the_other_takes_and_drops_an_emptied_shot(story_folder):
    folder, calls = story_folder
    data = saved(folder)
    data["pauses"] = {"0": 1.5, "1": 0.5, "2": 0.5, "3": 0.5, "4": 0.5}
    data["line_voices"] = {str(i): f"v{i}" for i in range(5)}
    data["motion"][1] = {"asset": "mb", "engine": "s2v"}
    _write_json(folder / "story.json", data)
    story_job.edit(folder, {"op": "remove_line", "line": 4})  # shot 3 said only "Five."
    after = saved(folder)
    assert after["text"] == "One.\nTwo.\nThree.\nFour." and after["scene_starts"] == [0, 2]
    assert after["images"] == ["a", "b"] and len(after["revisions"]) == 2
    assert calls["narrate"][-1][1] == "p1" and calls["stills"] == []  # other takes reused, no new pictures
    assert calls["motion"] == [[1]] and after["revisions"] == [0, 1]  # the S2V shot before it: its voice changed
    story_job.edit(folder, {"op": "remove_line", "line": 1})  # Tiko's "Two.": zara says lines 0 and 1 now
    after = saved(folder)
    assert after["speakers"] == ["zara", "zara", "tiko"] and after["scene_starts"] == [0, 1]
    assert after["line_voices"] == {"0": "v0", "1": "v2", "2": "v3"}
    assert after["pauses"] == {"0": 1.5, "2": 0.5}  # no turn between zara's two lines, the lead-in kept
    with pytest.raises(ValueError):
        story_job.edit(folder, {"op": "remove_line", "line": 9})


def test_the_edit_api_accepts_removing_a_line_and_a_story_length():
    from app.models import StoryEditRequest, StoryJobRequest

    assert StoryEditRequest(op="remove_line", line=3).model_dump(exclude_none=True)["line"] == 3
    assert StoryJobRequest(brief="x", cast=["zara"], seconds=30).seconds == 30
    with pytest.raises(ValueError):
        StoryJobRequest(brief="x", cast=["zara"], seconds=90)


def test_edit_jobs_keep_the_story_when_an_edit_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)

    def fake_edit(out, change, progress):
        progress("images", 0.3, "Shot 2")
        if change["op"] == "delete":
            raise ValueError("A story needs at least one shot")
        return {"title": "Edited", "seconds": 14.0}

    jobs = story_job.StoryJobs(make_fn=fake_make, edit_fn=fake_edit)
    ident = jobs.submit("a kitchen", ["asha"], story_job.StoryOptions(), lambda fn: fn())["id"]
    wait(jobs, ident, "done")
    jobs.edit(ident, {"op": "line", "line": 0, "text": "Hi."}, lambda fn: fn())
    for _ in range(200):
        if jobs.get(ident).get("edits"):
            break
        time.sleep(0.01)
    assert jobs.get(ident)["result"]["title"] == "Edited"
    jobs.edit(ident, {"op": "delete", "shot": 0}, lambda fn: fn())
    for _ in range(200):
        if jobs.get(ident).get("edit_error"):
            break
        time.sleep(0.01)
    record = jobs.get(ident)
    assert record["status"] == "done" and "at least one" in record["edit_error"]
    assert record["result"]["title"] == "Edited"
    record.update(status="editing")
    jobs._save(ident, record)
    assert story_job.StoryJobs(make_fn=fake_make).get(ident)["status"] == "done"  # restart: story intact


def test_a_drifted_character_is_rendered_again_and_the_closer_take_kept(monkeypatch):
    plan = [Shot(kind="two_shot", cast=["zara", "tiko"]), Shot(kind="close_up", cast=["zara"], speaker="zara")]
    planned = {"motion": [{"name": "a"}, {"name": "b"}], "revisions": [0, 0], "identity": [None, None]}
    takes = {"a": {"zara": 0.93, "tiko": 0.70}, "b": {"zara": 0.95}, "a2": {"zara": 0.92, "tiko": 0.88}}
    monkeypatch.setattr(story_job, "_identity_scores", lambda p, i: takes[p["motion"][i]["name"]])
    rendered = []

    def motion(p, plan_, indices, meta, options, report):
        rendered.append(indices)
        for i in indices:
            p["motion"][i] = {"name": "a2"}

    monkeypatch.setattr(story_job, "_motion", motion)
    story_job._check_identity(planned, plan, [0, 1], {}, story_job.StoryOptions(), lambda *a: None)
    assert rendered == [[0]] and planned["revisions"] == [1, 0]  # only the shot under IDENTITY_MIN
    assert planned["motion"][0]["name"] == "a2" and planned["identity"][0]["tiko"] == 0.88
    takes["a2"] = {"zara": 0.6, "tiko": 0.5}  # a worse second take: the first stays
    planned.update(motion=[{"name": "a"}, {"name": "b"}])
    story_job._check_identity(planned, plan, [0], {}, story_job.StoryOptions(), lambda *a: None)
    assert planned["motion"][0]["name"] == "a"
    assert story_job.identity_flags(planned) == [{"shot": 1, "scores": {"zara": 0.93, "tiko": 0.70}}]


def test_expression_edit_warps_the_same_still_and_remakes_its_motion(story_folder, monkeypatch, tmp_path):
    from PIL import Image

    from app.create import composite, expressions, visuals

    folder, calls = story_folder
    stills = tmp_path / "stills"
    stills.mkdir()
    for ident in "abc":
        Image.new("RGB", (200, 300), "grey").save(stills / f"{ident}.png")
    monkeypatch.setattr(visuals, "image_path", lambda ident: stills / f"{ident}.png")
    monkeypatch.setattr(expressions, "available", lambda: None)
    monkeypatch.setattr(expressions, "face_in_still", lambda still, box, mouth: (10, 10, 80))
    warped = []
    monkeypatch.setattr(expressions, "warp", lambda items: warped.append(items) or [s for s, _ in items])
    monkeypatch.setattr(composite, "_save_png", lambda picture: "faced")
    story_job.edit(folder, {"op": "expression", "shot": 1, "cast": "zara", "name": "laugh"})
    story = saved(folder)
    assert story["shots"][1]["expressions"] == {"zara": "laugh"}
    assert story["images"][1] == "faced" and story["base_images"][1] == "b"  # the original still is kept
    (_, faces), = warped[0]
    assert "mouth_open" not in faces[0][1]["controls"]  # Zara speaks in shot 2: her mouth stays closed
    assert calls["stills"] == [] and calls["motion"] == [[1]] and calls["talk"] == [[1]]
    story_job.edit(folder, {"op": "expression", "shot": 1, "cast": "zara", "name": ""})  # back to her own face
    story = saved(folder)
    assert story["shots"][1]["expressions"] == {} and story["images"][1] == "b"
    with pytest.raises(ValueError):
        story_job.edit(folder, {"op": "expression", "shot": 1, "cast": "tiko", "name": "happy"})  # not in the shot
    monkeypatch.setattr(expressions, "available", lambda: "LivePortrait is not installed")
    with pytest.raises(ValueError, match="LivePortrait"):
        story_job.edit(folder, {"op": "expression", "shot": 1, "cast": "zara", "name": "happy"})


def test_a_failing_liveportrait_keeps_the_design_faces(monkeypatch):
    from app.create import expressions, visuals
    from app.models import Shot

    planned = {"images": ["a"], "boxes": [{"zara": [0, 0, 1, 1]}], "mouth_marks": [None]}
    plan = [Shot(kind="close_up", cast=["zara"], expressions={"zara": "happy"})]
    monkeypatch.setattr(expressions, "available", lambda: None)
    monkeypatch.setattr(visuals, "image_path", lambda ident: __import__("pathlib").Path("/nonexistent"))
    from PIL import Image
    monkeypatch.setattr(Image, "open", lambda path: Image.new("RGB", (100, 100)))
    monkeypatch.setattr(expressions, "face_in_still", lambda still, box, mouth: (0, 0, 50))

    def broken(items):
        raise RuntimeError("LivePortrait failed: CUDA")

    monkeypatch.setattr(expressions, "warp", broken)
    story_job._faces(planned, plan, [0], lambda *a: None)
    assert planned["images"] == ["a"] and "CUDA" in planned["expression_note"]


def test_reaction_shots_with_a_face_get_a_camera_move_not_ai_motion(monkeypatch):
    from app.create import animate, visuals
    from app.models import Shot

    plan = [Shot(kind="reaction", cast=["tiko"], render="ltx", expressions={"tiko": "laugh"}),
            Shot(kind="reaction", cast=["tiko"], render="ltx"),
            Shot(kind="close_up", cast=["zara"], speaker="zara", render="ltx", expressions={"zara": "happy"})]
    planned = {"images": ["a", "b", "c"], "prompts": ["pa", "pb", "pc"], "motion": [None] * 3, "seed": 1,
               "revisions": [0, 0, 0], "scene_starts": [0, 1, 2], "shots": [s.model_dump() for s in plan]}
    meta = {"lines": [{"start": float(i), "end": i + 0.8} for i in range(3)], "duration": 3.0}
    moved, saved_moves = [], []
    monkeypatch.setattr(animate, "animate_many", lambda items, **kw: moved.extend(items) or [
        {"asset": f"ai-{k}"} for k in range(len(items))])
    monkeypatch.setattr(visuals, "save", lambda ident, move: saved_moves.append((ident, move)) or {
        "id": f"cam-{ident}"})
    story_job._motion(planned, plan, [0, 1, 2], meta, story_job.StoryOptions(motion="ltx"), lambda *a: None)
    # every silent reaction keeps still (LTX moved listeners' mouths on the other's words), with or without a face
    assert saved_moves == [("a", "parallax"), ("b", "parallax")] and [item[0] for item in moved] == ["c"]
    assert planned["motion"][0]["engine"] == "camera" and planned["motion"][2]["asset"] == "ai-0"
    assert plan[0].render == planned["shots"][0]["render"] == "pan_zoom" and plan[1].render == "pan_zoom"
    plan[2] = plan[2].model_copy(update={"kind": "two_shot", "cast": ["zara", "tiko"]})  # a speaking shot: AI motion
    story_job._motion(planned, plan, [2], meta, story_job.StoryOptions(motion="ltx"), lambda *a: None)
    assert plan[2].render == "ltx" and "engine" not in planned["motion"][2]
    monkeypatch.setattr(story_job.settings, "story_reaction_camera", False)
    assert not story_job.camera_only(Shot(kind="reaction", cast=["tiko"], expressions={"tiko": "laugh"}))
    monkeypatch.setattr(story_job.settings, "story_reaction_camera", True)
    # a speaker with no mouth to paint (Bolt's screen face) keeps still with painted mouths; S2V animates him
    bolt = Shot(kind="close_up", cast=["bolt"], speaker="bolt")
    assert story_job.camera_only(bolt, "mouth") and not story_job.camera_only(bolt, "s2v")
    assert not story_job.camera_only(Shot(kind="close_up", cast=["zara"], speaker="zara"), "mouth")


def test_the_time_estimate_grows_with_length_and_learns_from_past_stories(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "s2v_steps", 6)
    short = story_job.estimate(15, 2, "s2v", "ltx", root=tmp_path)
    long = story_job.estimate(30, 2, "s2v", "ltx", root=tmp_path)
    quick = story_job.estimate(20, 2, "mouth", "ltx", root=tmp_path)
    assert short["minutes"][0] < long["minutes"][0] and long["shots"] > short["shots"]
    assert quick["minutes"][1] < 15 and quick["talking_shots"] == 0  # painted mouths: minutes, not an hour
    assert story_job.estimate(20, 2, "s2v", "parallax", root=tmp_path)["talking"] == "mouth"  # S2V needs AI motion
    # "Cake Chaos" at 8 steps: 16.5 s of talking footage took 6817 s of motion (117 min in all)
    monkeypatch.setattr(settings, "s2v_steps", 8)
    monkeypatch.setattr(settings, "s2v_reserve_vram", 1.5)  # Cake Chaos left 1.5 GB of VRAM free
    cake = story_job.estimate(22, 2, "s2v", "ltx", root=tmp_path)
    assert cake["minutes"][0] <= 117 <= cake["minutes"][1] and cake["basis"] == 0
    monkeypatch.setattr(settings, "s2v_reserve_vram", 0.5)  # S2V takes ~0.53x as long since
    faster = story_job.estimate(22, 2, "s2v", "ltx", root=tmp_path)
    assert faster["minutes"][1] < cake["minutes"][1] * 0.65
    monkeypatch.setattr(settings, "s2v_reserve_vram", 1.5)
    folder = tmp_path / "abc"
    folder.mkdir()
    (folder / "timings.json").write_text(json.dumps({"story_s": 60, "images_s": 60, "s2v_s": 2000.0,
                                                     "s2v_footage_s": 10.0, "s2v_steps": 8}))
    learned = story_job.estimate(22, 2, "s2v", "ltx", root=tmp_path)  # this laptop got faster: 200 s per second
    assert learned["basis"] == 1 and learned["minutes"][1] < cake["minutes"][0]
    monkeypatch.setattr(settings, "s2v_reserve_vram", 0.5)  # an older record (no s2v_reserve) is scaled down
    assert story_job.history(tmp_path)["s2v_rate"] == 200.0 * story_job.RESERVE_SPEEDUP
    (folder / "timings.json").write_text(json.dumps({"s2v_s": 1000.0, "s2v_footage_s": 10.0, "s2v_steps": 8,
                                                     "s2v_reserve": 0.5}))
    assert story_job.history(tmp_path)["s2v_rate"] == 100.0  # measured with it: as recorded


def test_a_quick_draft_uses_camera_moves_and_becomes_the_final_version(story_folder, monkeypatch):
    from app.models import StoryEditRequest, StoryJobRequest

    quick = story_job._draft_options(story_job.StoryOptions(draft=True, motion="ltx", talking="auto"))
    assert (quick.motion, quick.talking) == ("parallax", "mouth")
    assert story_job._draft_options(story_job.StoryOptions()).motion == "ltx"  # not a draft: unchanged
    assert StoryJobRequest(brief="b", cast=["zara"], draft=True).draft
    assert StoryEditRequest(op="final").op == "final"

    folder, calls = story_folder
    monkeypatch.setattr(story_job, "talking_mode",
                        lambda options: ("s2v", None) if options.motion == "ltx" else ("mouth", None))
    data = saved(folder)
    data.update(options={"motion": "parallax", "talking": "mouth", "draft": True}, talking="mouth",
                draft={"motion": "ltx", "talking": "auto"})
    _write_json(folder / "story.json", data)
    (folder / "short.mp4").write_bytes(b"draft cut")
    story_job.edit(folder, {"op": "final"})
    after = saved(folder)
    assert after["options"]["motion"] == "ltx" and after["options"]["draft"] is False and "draft" not in after
    assert after["talking"] == "s2v" and after["drafted"] and after["revisions"] == [1, 1, 1]
    assert calls["stills"] == [] and calls["narrate"] == [] and calls["motion"] == [[0, 1, 2]]
    assert (folder / "draft.mp4").read_bytes() == b"draft cut"  # the draft stays watchable
    with pytest.raises(ValueError, match="already the final"):
        story_job.edit(folder, {"op": "final"})


def test_motion_preview_preserves_current_cut_until_approved(story_folder, monkeypatch):
    folder, calls = story_folder
    data = saved(folder)
    data.update(version=3, talking="mouth", draft={"motion": "ltx", "talking": "mouth"})
    _write_json(folder / "story.json", data)
    (folder / "short.mp4").write_bytes(b"current")

    def motion(planned, plan, indices, meta, options, report, **flags):
        calls["motion"].append(indices)
        if flags.get("force_ai"):
            assert options.motion == "ltx" and options.attempts == 1
            planned["motion"][indices[0]] = {"asset": "new"}

    def talk(planned, plan, indices, meta, options, report):
        calls["talk"].append(indices)
        for index in indices:
            planned["assets"][index] = planned["motion"][index]["asset"]

    def finish(out, planned, plan, meta, report, timings=None, **flags):
        planned["version"] += 1
        _write_json(out / "story.json", planned)
        (out / "short.mp4").write_bytes(b"new cut")
        for name in ("check.json", "timings.json", "contact.jpg"):
            (out / name).write_bytes(b"test")
        return {}

    monkeypatch.setattr(story_job, "_motion", motion)
    monkeypatch.setattr(story_job, "_talk", talk)
    monkeypatch.setattr(story_job, "_finish", finish)
    monkeypatch.setattr(story_job, "_identity_scores", lambda planned, index: {})
    monkeypatch.setattr(story_job, "summary", lambda out: {})
    monkeypatch.setattr(story_job, "talking_mode", lambda options: ("mouth", None))

    story_job.edit(folder, {"op": "preview_motion", "shot": 1})
    take = json.loads((folder / story_job.TAKE_FILE).read_text())
    assert take["start"] == 2 and take["end"] == 4
    assert saved(folder) == data and (folder / "short.mp4").read_bytes() == b"current"
    assert (folder / take["file"]).read_bytes() == b"new cut"
    with pytest.raises(ValueError, match="no longer current"):
        story_job.edit(folder, {"op": "accept_motion", "take": "000000000000"})
    with monkeypatch.context() as patch:
        def fail(out, *args, **kwargs):
            (out / "short.mp4").write_bytes(b"interrupted")
            raise RuntimeError("Could not finish the cut")

        patch.setattr(story_job, "_finish", fail)
        with pytest.raises(RuntimeError, match="Could not finish"):
            story_job.edit(folder, {"op": "accept_motion", "take": take["id"]})
    assert (folder / "short.mp4").read_bytes() == b"current"
    assert (folder / take["file"]).is_file()
    story_job.edit(folder, {"op": "accept_motion", "take": take["id"]})
    assert saved(folder)["assets"] == ["A", "new", "C"]
    assert saved(folder)["motion"][1]["approved"]
    assert not (folder / take["file"]).exists() and not (folder / story_job.TAKE_FILE).exists()
    assert calls["motion"] == [[1]] and (folder / "short.mp4").read_bytes() == b"new cut"

    story_job.edit(folder, {"op": "pin_motion", "shot": 0, "on": True})
    story_job.edit(folder, {"op": "pin_motion", "shot": 0, "on": False})
    story_job.edit(folder, {"op": "pin_motion", "shot": 2, "on": True})
    story_job.edit(folder, {"op": "final"})
    assert calls["motion"] == [[1], [0]]
    assert saved(folder)["assets"][1] == "new"


def test_motion_take_is_visible_after_reload_and_can_be_discarded(story_folder, monkeypatch, tmp_path):
    source, _ = story_folder
    ident = "a" * 10
    monkeypatch.setattr(story_job.StoryJobs, "root", staticmethod(lambda: tmp_path))
    folder = tmp_path / ident
    folder.mkdir()
    _write_json(folder / "job.json", {"id": ident, "status": "done", "result": {"needs_you": []}})
    _write_json(folder / "story.json", saved(source))
    take = {"id": "a" * 12, "file": "motion-take-aaaaaaaaaaaa.mp4", "shot": 0, "start": 0,
            "end": 2, "base_version": 0, "identity_check": None, "plan": {"private": True}}
    _write_json(folder / story_job.TAKE_FILE, take)
    (folder / take["file"]).write_bytes(b"preview")
    monkeypatch.setattr(story_job, "summary", lambda out: {})
    jobs = story_job.StoryJobs()
    assert jobs.list()[0]["motion_take"]["id"] == take["id"]
    assert "plan" not in jobs.get(ident)["motion_take"]
    story_job.edit(folder, {"op": "discard_motion", "take": take["id"]})
    assert "motion_take" not in jobs.get(ident)
    assert not (folder / take["file"]).exists()


def test_a_draft_estimate_gives_the_draft_and_the_final_render(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "s2v_steps", 6)
    draft = story_job.estimate(20, 2, "s2v", "ltx", root=tmp_path, draft=True)
    full = story_job.estimate(20, 2, "s2v", "ltx", root=tmp_path)
    assert draft["draft"] and draft["minutes"][1] < 15  # minutes, not an hour
    assert draft["final_minutes"][0] > draft["minutes"][1] and draft["final_minutes"][1] < full["minutes"][1]


def test_a_drafts_camera_moves_keep_their_file_for_the_painted_mouth(monkeypatch):
    from app.create import visuals
    from app.models import Shot

    monkeypatch.setattr(visuals, "save", lambda ident, move: {"id": f"id-{ident}", "name": f"Generated/{ident}.mp4"})
    planned = {"images": ["a"], "motion": [None], "scene_starts": [0], "talking": "mouth", "revisions": [0]}
    meta = {"lines": [{"start": 0.0, "end": 1.0}], "duration": 1.5}
    story_job._motion(planned, [Shot(kind="close_up", cast=["zara"], speaker="zara")], [0], meta,
                      story_job.StoryOptions(motion="parallax"), lambda *a: None)
    assert planned["motion"][0] == {"asset": "id-a", "name": "Generated/a.mp4", "engine": "camera"}
    assert story_job._identity_scores({**planned, "boxes": [{"zara": [0, 0, 1, 1]}]}, 0) == {}  # camera: not checked


def test_a_shot_edit_follows_who_holds_what_and_accepts_looks(story_folder):
    folder, calls = story_folder
    story_job.edit(folder, {"op": "shot", "shot": 2, "action": "Tiko holds the cake up", "props": ["the cake"]})
    shot = saved(folder)["shots"][2]
    assert shot["held"] == {"tiko": "the cake"} and calls["stills"] == [[2]]
    story_job.edit(folder, {"op": "shot", "shot": 2, "states": {"tiko": "flour:face"}, "held": {}})
    shot = saved(folder)["shots"][2]
    assert shot["states"] == {"tiko": "flour:face"} and shot["held"] == {}


def test_known_faces_go_through_the_cover_crop(monkeypatch, tmp_path):
    from PIL import Image

    from app.create import visuals

    monkeypatch.setattr(visuals, "image_path", lambda ident: tmp_path / f"{ident}.png")
    Image.new("RGB", (768, 1024)).save(tmp_path / "s.png")  # 3:4 still → 9:16 cut loses its sides
    planned = {"images": ["s", "s", None], "faces": [{"tiko": [0.25, 0.4, 0.75, 0.8]}, None, {"a": [0, 0, 1, 1]}]}
    known = story_job.known_faces(planned, 3)
    assert known[1] is None and known[2] is None  # no face, or no still
    x0, y0, x1, y1 = known[0][0]
    assert y0 == pytest.approx(0.4) and y1 == pytest.approx(0.8) and x0 < 0.25 and x1 > 0.75  # wider in the crop
    assert story_job.known_faces({"images": ["s"], "faces": [None]}, 1) is None


def test_a_failed_final_render_keeps_its_finished_shots_for_the_retry(story_folder, monkeypatch, tmp_path):
    """The final render dies after the S2V shots and one LTX shot: the retry renders only what was missing."""
    from app.create import animate, broll, script_short, talking

    folder, calls = story_folder
    library = tmp_path / "broll"
    library.mkdir()
    monkeypatch.setattr(settings, "broll_dir", library)
    monkeypatch.setattr(story_job, "_motion", REAL_MOTION)
    monkeypatch.setattr(story_job, "_check_identity", lambda *a: None)
    monkeypatch.setattr(story_job, "talking_mode", lambda options: ("s2v", None))
    monkeypatch.setattr(script_short, "preview_file", lambda ident: tmp_path / "narration.wav")
    monkeypatch.setattr(talking, "voice_for", lambda narration, a, b, gates, wav: wav)
    rendered = {"s2v": [], "ltx": []}
    crash = {"ltx": True}

    def clip(kind, image):
        name = f"{kind}-{image}-{len(rendered[kind])}.mp4"
        (library / name).write_bytes(b"clip")
        rendered[kind].append(image)
        return {"asset": name, "name": name, "seconds": 1.0, "frames": 9}

    def speak_many(items, progress=None, **kw):
        made = []
        for k, (image, *_rest) in enumerate(items):
            made.append(clip("s2v", image))
            progress(k, made[-1])
        return made

    def animate_many(items, progress=None, **kw):
        made = []
        for k, (image, *_rest) in enumerate(items):
            if crash["ltx"] and made:
                raise RuntimeError("ComfyUI went away")  # the second LTX shot never finishes
            made.append(clip("ltx", image))
            progress(k, made[-1])
        return made

    monkeypatch.setattr(talking, "speak_many", speak_many)
    monkeypatch.setattr(animate, "animate_many", animate_many)
    data = saved(folder)
    data.update(options={"motion": "parallax", "talking": "mouth", "draft": True}, talking="mouth",
                draft={"motion": "ltx", "talking": "s2v"},
                shots=data["shots"] + [{"kind": "wide", "cast": ["zara", "tiko"]}],
                scene_starts=[0, 2, 3, 4], images=data["images"] + ["d"], motion=data["motion"] + [{"asset": "md"}],
                assets=data["assets"] + ["D"], talk=data["talk"] + [None], prompts=data["prompts"] + ["pd"],
                revisions=[0, 0, 0, 0])
    _write_json(folder / "story.json", data)
    with pytest.raises(RuntimeError, match="went away"):
        story_job.edit(folder, {"op": "final"})
    assert saved(folder)["revisions"] == [0, 0, 0, 0]  # nothing landed
    assert rendered == {"s2v": ["b", "c"], "ltx": ["a"]} and story_job.resumable(folder) == 3

    crash["ltx"] = False
    story_job.edit(folder, {"op": "final"})
    assert rendered == {"s2v": ["b", "c"], "ltx": ["a", "d"]}  # only the missing shot was rendered
    after = saved(folder)
    assert [m["name"] for m in after["motion"]] == ["ltx-a-0.mp4", "s2v-b-0.mp4", "s2v-c-1.mp4", "ltx-d-1.mp4"]
    assert after["motion"][1]["engine"] == "s2v" and not (folder / story_job.RESUME).exists()
    assert broll.library_root() == library.resolve()

    # a different take of a shot (new revision) is never mistaken for a finished one
    story_job.edit(folder, {"op": "regenerate", "shot": 1, "what": "motion"})
    assert rendered["s2v"] == ["b", "c", "b"]


def test_retry_runs_the_last_edit_again(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    seen = []

    def fake_edit(out, change, progress):
        seen.append(change)
        if len(seen) == 1:
            (out / story_job.RESUME).write_text(json.dumps({"k1": {"name": "x"}, "k2": {"name": "y"}}))
            raise RuntimeError("out of memory")
        return {"title": "Final", "seconds": 14.0}

    jobs = story_job.StoryJobs(make_fn=fake_make, edit_fn=fake_edit)
    ident = jobs.submit("a kitchen", ["asha"], story_job.StoryOptions(), lambda fn: fn())["id"]
    wait(jobs, ident, "done")
    with pytest.raises(RuntimeError, match="no unfinished edit"):
        jobs.retry_edit(ident, lambda fn: fn())
    jobs.edit(ident, {"op": "final"}, lambda fn: fn())
    for _ in range(200):
        if jobs.get(ident).get("edit_error"):
            break
        time.sleep(0.01)
    record = jobs.get(ident)
    assert record["last_edit"] == {"op": "final"} and record["resumable"] == 2
    jobs.retry_edit(ident, lambda fn: fn())
    for _ in range(200):
        if jobs.get(ident).get("edits"):
            break
        time.sleep(0.01)
    record = jobs.get(ident)
    assert seen == [{"op": "final"}] * 2 and record["last_edit"] is None and record["result"]["title"] == "Final"


def test_key_lines_get_the_voice_driven_render_the_rest_painted_mouths(monkeypatch):
    from app.models import Shot

    plan = [Shot(kind="two_shot", cast=["zara", "tiko"]), Shot(kind="close_up", cast=["zara"], speaker="zara"),
            Shot(kind="close_up", cast=["tiko"], speaker="tiko"), Shot(kind="reaction", cast=["zara"]),
            Shot(kind="close_up", cast=["zara"], speaker="zara"), Shot(kind="close_up", cast=["tiko"], speaker="tiko")]
    planned = {"scene_starts": [0, 1, 3, 5, 6, 8], "speakers": ["zara", "zara", "tiko", "tiko", "zara", "tiko",
                                                                "zara", "zara", "tiko"],
               "moods": ["neutral", "neutral", "neutral", "neutral", "neutral", "neutral", "angry", "neutral",
                         "neutral"], "talking": "s2v", "options": {"talking": "key"}}
    # punchline (last line, shot 5) → the hook (first speaking shot 1) → the angry line (shot 4)
    assert story_job.key_shots(planned, plan, 3) == [5, 1, 4]
    assert story_job.key_shots(planned, plan) == [5, 1]  # STORY_S2V_KEY_SHOTS = 2
    assert [story_job.shot_talking(planned, plan, i) for i in range(6)] == [None, "s2v", "mouth", None, "mouth", "s2v"]
    planned["options"]["talking"] = "s2v"
    assert [story_job.shot_talking(planned, plan, i) for i in range(6)] == [None, "s2v", "s2v", None, "s2v", "s2v"]
    planned["talking"] = "mouth"
    assert story_job.shot_talking(planned, plan, 5) == "mouth"


def test_key_lines_cost_a_fraction_of_all_voice_driven(tmp_path, monkeypatch):
    from app.create import talking

    monkeypatch.setattr(talking, "setup", lambda: None)
    every = story_job.estimate(20, 2, "s2v", "ltx", root=tmp_path)
    key = story_job.estimate(20, 2, "key", "ltx", root=tmp_path)
    assert key["talking"] == "s2v" and key["talking_shots"] == 2 < every["talking_shots"]
    assert key["minutes"][1] < every["minutes"][0]
    monkeypatch.setattr(talking, "setup", lambda: "not enough WSL memory")
    assert story_job.estimate(20, 2, "key", "ltx", root=tmp_path)["talking"] == "mouth"


def test_switching_to_key_lines_remakes_only_the_shots_that_change(story_folder, monkeypatch):
    folder, calls = story_folder
    monkeypatch.setattr(story_job, "talking_mode",
                        lambda options: ("mouth", None) if options.talking == "mouth" else ("s2v", None))
    monkeypatch.setattr(settings, "story_s2v_key_shots", 1)
    data = saved(folder)
    data["talking"], data["options"]["talking"] = "s2v", "s2v"
    _write_json(folder / "story.json", data)
    story_job.edit(folder, {"op": "talking", "mode": "key"})  # shot 1 (zara: last line) keeps S2V; shot 2 → mouth
    after = saved(folder)
    assert after["options"]["talking"] == "key" and after["talking"] == "s2v"
    assert calls["motion"] == [[2]] and after["revisions"] == [0, 0, 1]
    with pytest.raises(ValueError, match="already"):
        story_job.edit(folder, {"op": "talking", "mode": "key"})


def test_a_planned_final_version_starts_when_its_time_comes(monkeypatch, tmp_path):
    import time

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    edits = []

    def fake_edit(out, change, progress):
        edits.append(change["op"])
        return {"title": "Final", "seconds": 14.0}

    jobs = story_job.StoryJobs(make_fn=fake_make, edit_fn=fake_edit, fix_fn=lambda folder, edit, progress: False)
    ident = jobs.submit("a kitchen", ["asha"], story_job.StoryOptions(), lambda fn: fn())["id"]
    wait(jobs, ident, "done")
    tonight = time.time() + 3600
    record = jobs.schedule(ident, {"op": "final"}, tonight)
    assert record["scheduled"] == {"at": round(tonight), "change": {"op": "final"}}
    assert jobs.scheduled() == [{"id": ident, "label": "Spare key", "at": round(tonight), "op": "final"}]
    with pytest.raises(ValueError):
        jobs.schedule(ident, {"op": "final"}, time.time() + 5 * 86400)
    assert jobs.due() == [] and edits == []  # not yet
    assert "scheduled" not in json.loads((jobs.folder(ident) / "job.json").read_text())  # its own file
    restarted = story_job.StoryJobs(make_fn=fake_make, edit_fn=fake_edit,
                                    fix_fn=lambda folder, edit, progress: False)  # survives a restart
    assert restarted.due(now=tonight + 1) == [ident]
    for _ in range(200):
        if restarted.get(ident).get("edits"):
            break
        time.sleep(0.01)
    assert edits == ["final"] and "scheduled" not in restarted.get(ident)
    assert restarted.due(now=tonight + 60) == []  # once only
    restarted.schedule(ident, {"op": "final"}, tonight)
    restarted.edit(ident, {"op": "final"}, lambda fn: fn())  # made now by hand: the plan goes
    for _ in range(200):
        if restarted.get(ident)["status"] == "done":
            break
        time.sleep(0.01)
    assert restarted.scheduled() == []
    with pytest.raises(RuntimeError):
        restarted.unschedule(ident)


def test_saved_options_ignore_options_that_no_longer_exist():
    """Older stories saved "lipsync" (MuseTalk, removed): they must still load for edits and recovery."""
    options = story_job.saved_options({"lipsync": False, "motion": "parallax", "talking": "mouth"})
    assert options.motion == "parallax" and options.talking == "mouth" and not hasattr(options, "lipsync")
    assert story_job.saved_options({}) == story_job.StoryOptions()
