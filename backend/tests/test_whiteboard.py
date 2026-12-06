"""Hand-drawn whiteboard: hand cut-out + tip, stroke order, reveal, timing, planner keyword, explainer jobs."""
import json
import time

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.config import settings
from app.pipeline import explainer, explainer_jobs, whiteboard


def hand_photo() -> Image.Image:
    """White board; a skin-coloured hand from the bottom right; a black marker pointing up-left; a grey shadow."""
    picture = Image.new("RGB", (400, 300), (250, 250, 250))
    draw = ImageDraw.Draw(picture)
    draw.polygon([(300, 300), (400, 300), (400, 180), (330, 150), (250, 170)], fill=(180, 180, 180))  # shadow
    draw.ellipse((220, 120, 340, 230), fill=(224, 172, 140))  # hand
    draw.polygon([(320, 300), (400, 300), (400, 220), (330, 200)], fill=(214, 160, 128))  # wrist to the corner
    draw.line((120, 80, 260, 160), fill=(15, 15, 15), width=14)  # marker
    return picture


def test_hand_is_cut_out_with_its_tip_and_a_soft_shadow():
    hand, (tx, ty) = whiteboard.cut_hand(hand_photo())
    assert abs(tx - 120) < 12 and abs(ty - 80) < 12  # the marker's far end, not the end in the hand
    alpha = np.asarray(hand.getchannel("A"))
    assert alpha[10, 10] == 0 and alpha[170, 280] > 240  # board gone, hand solid
    assert 0 < alpha[290, 395] < 200 or alpha[175, 380] < 200  # the grey shadow is see-through
    longer = whiteboard.extend_arm(hand, 200)
    assert longer.height == hand.height + 200 and np.asarray(longer.getchannel("A"))[-1].max() > 200


def test_strokes_run_left_to_right_and_reveal_along_the_path():
    mask = np.zeros((40, 120), np.uint8)
    mask[18:23, 70:110] = 255  # drawn second
    mask[5:35, 10:15] = 255  # drawn first: further left
    paths = whiteboard.trace(mask, "x")
    assert len(paths) == 2 and paths[0][:, 0].max() < 20 and paths[1][:, 0].min() > 60
    path = np.concatenate(paths)
    order = whiteboard.order_map(mask, path)
    assert (order[mask > 0] >= 0).all() and (order[mask == 0] == -1).all()
    assert order[20, 12] < order[20, 90]  # the left bar is revealed before the right one


def test_schedule_finishes_every_element_before_the_line_ends():
    elements = [whiteboard.Element(0, 0, np.zeros((1, 1, 4), np.uint8), np.zeros((1, 1), np.int32),
                                   np.zeros((n, 2), np.int32)) for n in (3000, 5000, 4000)]
    whiteboard.schedule(elements, 3.0)
    assert elements[0].start == whiteboard.ENTER
    assert elements[-1].end <= 3.0 - whiteboard.EXIT - whiteboard.HOLD + 1e-6
    assert all(b.start >= a.end for a, b in zip(elements, elements[1:], strict=False))


def test_the_hand_leaves_between_items_when_the_line_has_room():
    def items():
        return [whiteboard.Element(10, 10, np.zeros((1, 1, 4), np.uint8), np.zeros((1, 1), np.int32),
                                   np.array([[0, 0], [50, 0]] * (n // 2), np.int32)) for n in (900, 900, 900)]

    roomy = items()
    whiteboard.schedule(roomy, 8.0)  # 3 s of drawing in an 8 s line
    assert [e.leaves for e in roomy] == [True, True, False]
    board = whiteboard.Board((640, 360))
    away = roomy[0].end + whiteboard.TRIP_OUT + whiteboard.AWAY / 2
    assert board.tip_at(roomy, away, 8.0) == board.rest  # off the board, the finished item shows alone
    assert roomy[1].start - roomy[0].end >= whiteboard.TRIP_OUT + whiteboard.AWAY + whiteboard.TRIP_IN - 1e-6
    coming = roomy[1].start - whiteboard.TRIP_IN / 2
    tip = board.tip_at(roomy, coming, 8.0)
    assert tip != board.rest and tip[0] > roomy[1].x  # on its way back from the bottom right
    short = items()
    whiteboard.schedule(short, 4.0)  # room for one trip only: after the heading (the first element)
    assert [e.leaves for e in short] == [True, False, False]
    assert sum(e.seconds for e in short) >= whiteboard.DRAW_SHARE * 4.0 - 1e-6
    tight = items()
    whiteboard.schedule(tight, 2.0)  # leaving would leave too little drawing time: glide as before
    assert not any(e.leaves for e in tight)
    assert tight[1].start - tight[0].end == pytest.approx(whiteboard.GLIDE)


def test_a_beat_draws_heading_then_icons_and_the_marker_follows(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)  # no hand built → the drawn marker stands in
    whiteboard._hand_cache.clear()
    tile = np.zeros((64, 64, 4), np.uint8)
    tile[8:56, 8:56] = (40, 120, 220, 255)
    monkeypatch.setattr(whiteboard, "icon_layers", lambda cluster, px, marker: (
        np.dstack([np.zeros((px, px, 3), np.uint8), np.pad(np.full((px - 8, px - 8), 255, np.uint8), 4)]),
        np.dstack([np.full((px, px, 3), 200, np.uint8), np.full((px, px), 255, np.uint8)])))
    elements = whiteboard.layout({"heading": "What is a DBMS?", "keyword": "DBMS", "icons": ["🗄️"], "code": ""},
                                 (640, 360))
    whiteboard.schedule(elements, 5.0)
    board = whiteboard.Board((640, 360))
    start = np.asarray(board.frame(elements, 0.0, 5.0))
    middle = elements[0].start + elements[0].seconds / 2
    assert board.tip_at(elements, middle, 5.0) == elements[0].tip(middle)
    done = np.asarray(board.frame(elements, 4.9, 5.0))
    heading = slice(elements[0].y, elements[0].y + elements[0].ink.shape[0])
    assert done[heading].min() < 100 < start[heading].min()  # nothing written at 0 s, the heading by the end
    red = (done[..., 0] > 150) & (done[..., 1] < 90)
    assert red.any()  # the keyword in red


class Planner:
    def __init__(self, beats):
        self.beats = beats

    def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
        return {"beats": self.beats}

    def unload(self):
        pass


def test_planner_keeps_only_a_keyword_the_heading_has():
    beats = explainer.plan(["Data lives in tables.", "SQL asks questions."], Planner([
        {"line": 0, "heading": "Data in Tables", "icons": ["📊"], "keyword": "tables"},
        {"line": 1, "heading": "Ask with SQL", "icons": [], "keyword": "database"}]))
    assert beats[0]["keyword"] == "tables" and beats[1]["keyword"] == ""


def test_chapters_from_headings():
    beats = [{"heading": h} for h in ("Intro", "Tables", "SQL", "Safety")]
    text = explainer_jobs.chapters(beats, [[0, 12], [12, 20], [20, 33], [33, 50]])
    assert text.splitlines() == ["0:00 Intro", "0:12 Tables", "0:33 Safety"]  # SQL was < 10 s after Tables


def test_script_draft_is_trimmed_and_punctuated():
    class Writer(Planner):
        def chat_json(self, prompt, schema, temperature=None, think=None, images=None):
            assert "never invent numbers" in prompt
            return {"title": "DBMS", "lines": ["**What is a DBMS**", "It stores data", "ok", "Tables hold rows.",
                                               "A DBMS runs every app"]}
    result = explainer_jobs.draft_script("what is a DBMS", Writer(None))
    assert result["text"].splitlines() == ["What is a DBMS.", "It stores data.", "Tables hold rows.",
                                           "A DBMS runs every app."]


def test_explainer_api_runs_a_job(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)

    def fake(text, voice, output, landscape, progress):
        progress("drawing", 0.5)
        output.write_bytes(b"video")
        return {"seconds": 12.0, "file": output.name}

    monkeypatch.setattr(explainer_jobs, "_default_make", fake)
    client = TestClient(create_app(start_worker=False))
    started = client.post("/api/explainers", json={"text": "What is a DBMS? It stores data.", "landscape": False})
    assert started.status_code == 202
    ident = started.json()["id"]
    for _ in range(200):
        if client.get(f"/api/explainers/{ident}").json()["status"] == "done":
            break
        time.sleep(0.01)
    assert client.get("/api/explainers").json()["items"][0]["result"]["seconds"] == 12.0
    assert client.get(f"/api/explainers/{ident}/video").content == b"video"
    assert client.get("/api/explainers/zzz/video").status_code == 404


def test_diagrams_are_validated_and_never_show_unsaid_numbers():
    from app.pipeline import diagrams

    said = "Indexes find one row among 3 million in 2 steps."
    assert diagrams.validate({"type": "flow", "items": ["Only one"]}, said) is None  # a flow needs 2+ steps
    flow = diagrams.validate({"type": "flow", "items": ["**Ask**", "Check", "Find", "Return", "Extra"]}, said)
    assert flow == {"type": "flow", "items": ["Ask", "Check", "Find", "Return"]}
    table = diagrams.validate({"type": "table", "columns": ["Name", "City"], "rows": [["Asha"], ["", ""]]}, said)
    assert table["rows"] == [["Asha", ""]]  # padded to the columns, empty rows dropped
    assert diagrams.validate({"type": "list", "items": ["3 million rows", "2 steps"]}, said)
    assert diagrams.validate({"type": "list", "items": ["99% faster", "2 steps"]}, said) is None  # 99 never said
    assert diagrams.validate({"type": "compare", "columns": ["Files"], "left": ["x"]}, said) is None
    assert diagrams.validate({"type": "none"}, said) is None


def test_every_diagram_draws_inside_the_board_with_few_pieces():

    cases = [{"type": "flow", "items": ["App sends a query", "DBMS checks access", "Engine finds rows", "Results"]},
             {"type": "list", "items": ["Safe storage", "Fast search with indexes", "Many users"]},
             {"type": "table", "columns": ["Name", "City", "Plan"], "rows": [["Asha", "Pune", "Gold"]]},
             {"type": "compare", "columns": ["Files", "DBMS"], "left": ["Copies everywhere"], "right": ["One source"]}]
    for size in ((1920, 1080), (1080, 1920)):
        for diagram in cases:
            beat = {"heading": "Heading", "keyword": "", "icons": ["🗄️"], "code": "", "diagram": diagram}
            elements = whiteboard.layout(beat, size)
            assert 2 <= len(elements) <= 8, diagram["type"]
            for element in elements:
                h, w = element.ink.shape[:2]
                assert element.x >= 0 and element.y >= 0, diagram["type"]
                assert element.x + w <= size[0] and element.y + h <= size[1], diagram["type"]
                assert len(element.path) and (element.order[element.ink[..., 3] > 96] >= 0).all()
            whiteboard.schedule(elements, 5.0)
            assert elements[-1].end <= 5.0


def test_flow_labels_share_one_size():
    from app.pipeline import diagrams

    short, long = "Ask", "DBMS checks every access rule"
    size = diagrams.group_size([short, long], 180, 64)
    assert size < 64 and diagrams.text_block(short, 180, size).shape[0] <= diagrams.text_block(long, 180, size).shape[0]


def test_planner_keeps_a_valid_diagram_and_drops_it_next_to_code():
    beats = explainer.plan(["Apps send a query, the DBMS finds rows.", "SELECT reads rows."], Planner([
        {"line": 0, "heading": "Query Flow", "icons": [], "diagram": {"type": "flow", "items": ["Send", "Find"]}},
        {"line": 1, "heading": "Read rows", "icons": [], "code": "SELECT * FROM users;",
         "diagram": {"type": "list", "items": ["a", "b"]}}]))
    assert beats[0]["diagram"]["items"] == ["Send", "Find"] and "diagram" not in beats[1]


def test_render_reuses_unchanged_sections(monkeypatch, tmp_path):
    import subprocess

    monkeypatch.setattr(settings, "data_dir", tmp_path)  # no hand → the drawn marker; keeps frames cheap
    whiteboard._hand_cache.clear()
    beats = [{"heading": h, "keyword": "", "icons": [], "code": ""} for h in ("One", "Two", "Three")]
    spans = [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)]
    cache = tmp_path / "segments"
    first = whiteboard.render(beats, spans, tmp_path / "a.mp4", size=(320, 180), cache=cache)
    assert first["drawn"] == [0, 1, 2] and first["reused"] == []
    assert first["drawing"] and all(0 <= a < b <= 3.0 for a, b in first["drawing"])  # pen times, for the scratch
    beats[1] = {**beats[1], "heading": "Second"}
    again = whiteboard.render(beats, spans, tmp_path / "b.mp4", size=(320, 180), cache=cache)
    assert again["drawn"] == [1, 2] and again["reused"] == [0]  # 2 fades in from the changed section
    assert len(list(cache.glob("seg_*.mp4"))) == 3  # stale segments pruned
    frames = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                             "stream=nb_read_frames", "-of", "csv=p=0", str(tmp_path / "b.mp4")],
                            capture_output=True, text=True, check=True).stdout.strip()
    assert int(frames) == 3 * whiteboard.FPS


def _explainer_folder(tmp_path):
    import subprocess

    folder = tmp_path / "abcdef1234"
    folder.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=3", "-ar", "24000",
                    str(folder / "voice.wav")], check=True)
    plan = {"text": "One.\nTwo.\nThree.", "voice": "kokoro:af_heart", "landscape": True, "preview_id": "p1",
            "lines": ["One.", "Two.", "Three."], "spans": [[0, 1], [1, 2], [2, 3]], "duration": 3.0,
            "beats": [{"heading": h, "keyword": "", "icons": [], "code": ""} for h in ("One", "Two", "Three")]}
    (folder / "plan.json").write_text(json.dumps(plan))
    return folder


def _fake_renderer(calls):
    import subprocess

    def renderer(beats, spans, output, size, progress, cache=None):
        calls.append([beat["heading"] for beat in beats])
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=white:s=64x36:d={spans[-1][1]}",
                        "-pix_fmt", "yuv420p", str(output)], check=True)
        return {"drawn": [1]}
    return renderer


def test_edit_a_section_drawing_keeps_the_narration(tmp_path):
    folder = _explainer_folder(tmp_path)
    calls = []

    def no_narration(*args, **kwargs):
        raise AssertionError("a drawing edit must not re-record")

    result = explainer_jobs.apply_edit(folder, {"section": 1, "heading": "Two Tables", "keyword": "Tables",
                                                "diagram": {"type": "list", "items": ["Rows", "Columns"]}},
                                       narrate=no_narration, renderer=_fake_renderer(calls))
    assert calls == [["One", "Two Tables", "Three"]] and result["drawn"] == [1]
    saved = json.loads((folder / "plan.json").read_text())["beats"][1]
    assert saved["keyword"] == "Tables" and saved["diagram"]["items"] == ["Rows", "Columns"]
    assert (folder / "explainer.mp4").is_file()
    import pytest
    with pytest.raises(ValueError, match="cannot be drawn"):
        explainer_jobs.apply_edit(folder, {"section": 1, "diagram": {"type": "list", "items": ["40% off", "x"]}},
                                  narrate=no_narration, renderer=_fake_renderer(calls))
    explainer_jobs.apply_edit(folder, {"section": 1, "diagram": None}, narrate=no_narration,
                              renderer=_fake_renderer(calls))
    assert "diagram" not in json.loads((folder / "plan.json").read_text())["beats"][1]


def test_edit_a_line_rerecords_with_the_previous_takes(tmp_path):
    import pytest

    folder = _explainer_folder(tmp_path)
    seen = []

    def narrate(text, voice, previous=None):
        seen.append((text, previous))
        lines = [line for line in text.split("\n") if line]
        if "Two sentences" in text:
            lines.append("Extra.")
        return {"preview_id": "p2", "lines": lines, "spans": [[0, 1], [1, 2.5], [2.5, 3.5]], "duration": 3.5,
                "wav": str(folder / "voice.wav")}

    result = explainer_jobs.apply_edit(folder, {"section": 1, "line": "Two, said slower"}, narrate=narrate,
                                       renderer=_fake_renderer([]))
    assert seen == [("One.\nTwo, said slower.\nThree.", "p1")] and result["seconds"] == 3.5
    plan = json.loads((folder / "plan.json").read_text())
    assert plan["preview_id"] == "p2" and plan["lines"][1] == "Two, said slower."
    assert not (folder / "voice.new.wav").exists()
    with pytest.raises(ValueError, match="one sentence"):
        explainer_jobs.apply_edit(folder, {"section": 0, "line": "Two sentences. Here."}, narrate=narrate,
                                  renderer=_fake_renderer([]))
    assert json.loads((folder / "plan.json").read_text())["preview_id"] == "p2"  # unchanged after a failed edit


def test_explainer_edit_api(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    folder = tmp_path / "explainers" / "abcdef1234"
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(json.dumps({"id": "abcdef1234", "status": "done", "created": 1,
                                                 "result": {"seconds": 3.0}}))
    client = TestClient(create_app(start_worker=False))
    assert client.post("/api/explainers/abcdef1234/edit", json={"section": 0, "heading": "x"}).status_code == 400
    (folder / "plan.json").write_text("{}")
    monkeypatch.setattr(explainer_jobs, "apply_edit", lambda folder, change, progress: {"seconds": 4.0})
    assert client.post("/api/explainers/abcdef1234/edit", json={"section": 0, "heading": "x"}).status_code == 202
    for _ in range(200):
        record = client.get("/api/explainers/abcdef1234").json()
        if record["status"] == "done":
            break
        time.sleep(0.01)
    assert record["result"]["seconds"] == 4.0 and record["edits"] == 1
    assert client.post("/api/explainers/zzzzzzzzzz/edit", json={"section": 0}).status_code == 404


def test_marker_scratch_only_while_the_pen_draws(tmp_path):
    import wave

    import numpy as np

    path = whiteboard.marker_track([[0.5, 1.5], [2.0, 2.02]], 3.0, tmp_path / "marker.wav")
    with wave.open(str(path)) as source:
        audio = np.frombuffer(source.readframes(source.getnframes()), "<i2") / 32767
        assert source.getframerate() == 48000 and len(audio) == 3 * 48000
    assert np.abs(audio[:24000]).max() == 0 and np.abs(audio[int(1.6 * 48000):]).max() == 0  # a 20 ms stroke: skipped
    assert 0.005 < np.abs(audio[24000:72000]).max() <= 10 ** (whiteboard.MARKER_PEAK_DB / 20) + 1e-3


def fake_icons(monkeypatch):
    monkeypatch.setattr(whiteboard, "icon_layers", lambda cluster, px, marker: (
        np.dstack([np.zeros((px, px, 3), np.uint8), np.pad(np.full((px - 8, px - 8), 255, np.uint8), 4)]),
        np.dstack([np.full((px, px, 3), 200, np.uint8), np.full((px, px), 255, np.uint8)])))


def beat(heading, continues=False, **extra):
    return {"heading": heading, "keyword": "", "icons": ["🗄️"], "code": "", **extra,
            **({"continues": True} if continues else {})}


def test_lines_about_one_idea_share_a_board():
    beats = [beat("What is a DBMS"), beat("Stores data", True), beat("Answers queries", True),
             beat("Keeps it safe", True),  # a 4th item: the board is full → a new board
             beat("Flow", diagram={"type": "list", "items": ["a", "b"]}), beat("After a diagram", True),
             beat("Takeaway", True)]  # the last line always opens its own board
    assert whiteboard.boards(beats) == [[0, 1, 2], [3], [4], [5], [6]]
    assert whiteboard.boards([beat("A"), beat("B", True, code="x = 1")]) == [[0], [1]]  # code: its own board


def test_board_layout_keeps_slots_apart(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    fake_icons(monkeypatch)
    group = [beat("What is a DBMS"), beat("Stores data", True), beat("Answers queries", True)]
    single = whiteboard.layout_board(group[:1], (960, 540))
    assert len(single) == 1 and len(single[0]) == 2  # one beat = the old layout: heading + icon

    for size in ((960, 540), (540, 960)):
        laid = whiteboard.layout_board(group, size)
        assert len(laid[0]) == 2 and [len(items) for items in laid[1:]] == [2, 2]  # heading+icon, icon+label
        boxes = [(e.x, e.y, e.x + e.ink.shape[1], e.y + e.ink.shape[0]) for items in laid for e in items]
        assert all(0 <= x0 and 0 <= y0 and x1 <= size[0] and y1 <= size[1] for x0, y0, x1, y1 in boxes)
        for k, a in enumerate(boxes):
            for b in boxes[k + 1:]:
                assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (size, a, b)  # no overlaps
        slots = [items[0] for items in laid[1:]] + [laid[0][1]]
        axis = 0 if size[0] > size[1] else 1  # side by side on 16:9, stacked on 9:16
        starts = sorted((e.x, e.y)[axis] for e in slots)
        assert starts[0] < starts[1] < starts[2]


def test_a_continuing_line_keeps_the_board_and_fades_only_between_boards(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    whiteboard._hand_cache.clear()
    fake_icons(monkeypatch)
    frames = []
    real = whiteboard.Board.frame

    def spy(self, elements, t, span, base=()):
        picture = real(self, elements, t, span, base)
        frames.append((len(base), t, picture))
        return picture

    monkeypatch.setattr(whiteboard.Board, "frame", spy)
    beats = [beat("What is a DBMS"), beat("Stores data", True), beat("New idea")]
    spans = [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)]
    whiteboard.render(beats, spans, tmp_path / "a.mp4", size=(320, 180))
    second = [f for f in frames if f[0] == 2]  # beat 1 drawn over beat 0's heading + icon
    assert second and second[0][1] == 0.0  # from its first frame: no fade (the board stays)
    first_of_second = np.asarray(second[0][2])
    assert first_of_second[18:60].min() < 100  # the heading is already there
    fades = [f for f in frames if f[1] >= 1e9]  # finished boards drawn for a fade
    assert fades and all(f[0] == 2 for f in fades)  # only beat 2 fades in, from the WHOLE first board

    cache = tmp_path / "segments"
    whiteboard.render(beats, spans, tmp_path / "b.mp4", size=(320, 180), cache=cache)
    beats[1] = {**beats[1], "heading": "Keeps data"}
    again = whiteboard.render(beats, spans, tmp_path / "c.mp4", size=(320, 180), cache=cache)
    assert again["drawn"] == [0, 1, 2]  # the board's layout and the fade into beat 2 both depend on beat 1


def test_planner_marks_continuing_lines_and_chapters_skip_them():
    beats = explainer.plan(["A DBMS stores data.", "It answers queries.", "Code: SELECT."], Planner([
        {"line": 0, "board": 1, "heading": "What is a DBMS", "icons": ["🗄️"]},
        {"line": 1, "board": 1, "heading": "Answers queries", "icons": ["🔎"]},  # same number → continues
        {"line": 2, "board": 1, "heading": "Query", "icons": [], "code": "SELECT 1"}]))  # code: never continues
    assert beats[1]["continues"] is True and "continues" not in beats[0] and "continues" not in beats[2]
    assert "board" not in beats[1]  # the number only groups; beats keep the continues flag
    apart = explainer.plan(["One.", "Two."], Planner([{"line": 0, "board": 1, "heading": "One", "icons": []},
                                                     {"line": 1, "board": 2, "heading": "Two", "icons": []}]))
    assert not any(beat.get("continues") for beat in apart)
    text = explainer_jobs.chapters([{"heading": "Intro"}, {"heading": "Item", "continues": True},
                                    {"heading": "Tables"}, {"heading": "Safety"}],
                                   [[0, 12], [12, 24], [24, 40], [40, 55]])
    assert text.splitlines() == ["0:00 Intro", "0:24 Tables", "0:40 Safety"]
