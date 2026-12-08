"""Where a video job's time goes (pipeline/timing.py): phases per worker task → timings.json + Job.timings."""
import json

from app.clips import orchestrator
from app.clips.orchestrator import Steps
from app.jobs import JobStore, Worker
from app.models import Clip, JobMode, JobStatus
from app.pipeline import llm, timing

from .conftest import FakeLLM


class Ticks:
    """time.monotonic() that moves only when told to."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_phases_add_up_and_an_inner_phase_counts_once(monkeypatch):
    clock_time = Ticks()
    monkeypatch.setattr(timing.time, "monotonic", clock_time)
    with timing.recording() as clock:
        with timing.phase("download"):
            clock_time.now += 20
        with timing.phase("checks"):
            clock_time.now += 5
            with timing.phase("render"):  # a re-render inside the checks: render's, not the checks'
                clock_time.now += 30
            timing.note("model_load", 4.0)
        with timing.phase("render"):
            clock_time.now += 10
        clock_time.now += 3  # saving, waiting for the lock: "other"
    summary = clock.summary()
    assert summary["phases"] == {"download": 20.0, "checks": 5.0, "render": 40.0}
    assert summary["total_s"] == 68.0 and summary["other_s"] == 3.0 and summary["included"] == {"model_load": 4.0}
    assert timing.current() is None


def test_without_a_recording_nothing_is_kept():
    with timing.phase("render"):
        timing.note("model", 3.0)
    assert timing.current() is None


def test_save_keeps_the_last_run_of_each_task(tmp_path):
    with timing.recording() as first:
        timing.note("model", 1.0)
    timing.save(tmp_path, "run", first)
    with timing.recording() as second:
        pass
    data = timing.save(tmp_path, "produce", second, ok=False)
    assert set(data) == {"run", "produce"} and data["produce"]["ok"] is False
    assert json.loads((tmp_path / "timings.json").read_text()) == data
    (tmp_path / "timings.json").write_text("not json")
    assert timing.load(tmp_path) == {}


def test_ollama_durations_are_noted_as_included_time():
    with timing.recording() as clock:
        llm._note_durations({"total_duration": 12_500_000_000, "load_duration": 9_000_000_000})
        llm._note_durations({"total_duration": 2_000_000_000, "load_duration": "?"})
    assert clock.notes == {"model": 14.5, "model_load": 9.0}


def test_prepare_times_transcribe_select_and_judge(tmp_path, segs, monkeypatch):
    from .test_eval import PICKS

    src = tmp_path / "talk.mp4"
    src.write_bytes(b"x")
    monkeypatch.setattr(orchestrator, "transcribe", lambda video, job_dir, cb: segs)
    monkeypatch.setattr(orchestrator, "words_per_minute", lambda s, d=0: 150)
    with timing.recording() as clock:
        orchestrator.prepare(str(src), tmp_path / "job", 1, lambda *a: None, llm=FakeLLM(PICKS), candidates=2)
    assert {"download", "transcribe", "select", "judge"} <= set(clock.phases)


def test_the_worker_saves_timings_for_each_task_and_on_failure(tmp_path):
    def run(source, job_dir, n, report, **kwargs):
        with timing.phase("select"):
            pass
        return [Clip(index=1, start=0, end=30, title="t", hook="h", score=7, approved=True, file="short_1.mp4")]

    store = JobStore(tmp_path)
    job = store.create("https://youtu.be/x", 1, JobMode.auto)
    Worker(store, steps=Steps(run=run))._run("run", job.id, "https://youtu.be/x")
    done = store.get(job.id)
    assert done.status == JobStatus.done and "select" in done.timings["run"]["phases"]
    assert json.loads((store.dir(job.id) / "timings.json").read_text()) == done.timings

    def broken(job_dir, clips, report):
        raise RuntimeError("encoder gone")

    Worker(store, steps=Steps(produce=broken))._run("produce", job.id, restore=JobStatus.done)
    after = store.get(job.id)
    assert after.error == "encoder gone" and after.timings["produce"]["ok"] is False and "run" in after.timings


def test_auto_mode_keeps_the_model_loaded_from_selection_and_a_failure_unloads_it(tmp_path, segs, monkeypatch):
    from .test_eval import PICKS

    src = tmp_path / "talk.mp4"
    src.write_bytes(b"x")
    monkeypatch.setattr(orchestrator, "transcribe", lambda video, job_dir, cb: segs)
    monkeypatch.setattr(orchestrator, "words_per_minute", lambda s, d=0: 150)
    class Tracked(FakeLLM):  # was the model unloaded AFTER its last call? (ingest unloads before Whisper too)
        def chat_json(self, *args, **kwargs):
            self.unloaded = False
            return super().chat_json(*args, **kwargs)

    kept = Tracked(PICKS)
    orchestrator.prepare(str(src), tmp_path / "a", 1, lambda *a: None, llm=kept, candidates=2, keep_loaded=True)
    assert kept.calls and kept.unloaded is False
    plain = Tracked(PICKS)
    orchestrator.prepare(str(src), tmp_path / "b", 1, lambda *a: None, llm=plain, candidates=2)
    assert plain.unloaded is True
    broken = Tracked([])  # selection fails → the model is not left behind
    monkeypatch.setattr(orchestrator, "select_highlights", lambda *a, **k: 1 / 0)
    try:
        orchestrator.prepare(str(src), tmp_path / "c", 1, lambda *a: None, llm=broken, keep_loaded=True)
    except ZeroDivisionError:
        pass
    assert broken.unloaded is True
