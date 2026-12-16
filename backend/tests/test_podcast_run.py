"""The unattended podcast runner: stage order, usage-limit waits that resume the session, the usage log."""
import json
from datetime import datetime

import pytest

from app.social import podcast_run as runner
from app.social import teen_taal_library as lib

STEPS = [("prepare", "local", ""), ("extract", "agent", "Opus"), ("slices", "local", ""),
         ("check", "agent", "Sonnet"), ("drafts", "agent", "Opus")]


@pytest.fixture
def episode(tmp_path, monkeypatch):
    done: set[str] = set()

    def stages(work, show="teen-taal"):
        out, found = [], False
        for ident, kind, model in STEPS:
            state = "done" if ident in done else ("todo" if found else "next")
            found = found or state == "next"
            out.append({"id": ident, "label": ident.title(), "kind": kind, "model": model, "state": state})
        return out

    monkeypatch.setattr(lib, "podcast_dir", lambda show, ident: tmp_path)
    monkeypatch.setattr(lib, "stages", stages)
    monkeypatch.setattr(lib, "prompt", lambda ident, stage, show: {"model": dict((s[0], s[2]) for s in STEPS)[stage],
                                                                      "text": f"do {stage}"})
    return tmp_path, done


def ok(session="s1", tokens=100):
    return {"is_error": False, "result": "done", "session_id": session, "total_cost_usd": 0.5, "duration_ms": 61000,
            "num_turns": 3, "usage": {"input_tokens": tokens, "output_tokens": 20, "cache_read_input_tokens": 1000,
                                      "cache_creation_input_tokens": 50}}


def test_runs_stages_in_order_until_the_named_one_and_logs_usage(episode):
    work, done = episode
    calls = []

    def call(prompt, model, cwd, session=None):
        calls.append((prompt, model))
        done.add(prompt.split()[-1])
        return ok()

    ran = runner.run("slow-interview", "ep", until="check", call=call, local=lambda i, s, sh: done.add(s),
                     say=lambda m: None)
    assert ran == ["prepare", "extract", "slices", "check"]
    assert calls == [("do extract", "Opus"), ("do check", "Sonnet")]
    rows = [json.loads(x) for x in (work / "claude" / "usage.jsonl").read_text().splitlines()]
    assert [r["stage"] for r in rows] == ["extract", "check"] and rows[0]["input"] == 100 and rows[0]["seconds"] == 61
    summary = runner.usage_summary(work)
    assert summary["extract"] == {"calls": 1, "input": 100, "output": 20, "cache_write": 50, "cache_read": 1000,
                                  "cost_usd": 0.5, "seconds": 61}


def test_a_usage_limit_waits_for_the_reset_then_resumes_the_same_session(episode):
    _, done = episode
    done.update({"prepare"})
    calls, slept = [], []
    answers = [{"is_error": True, "result": "You've hit your 5-hour limit · resets 4:15am", "session_id": "abc",
                "usage": {"input_tokens": 7}}, ok("abc")]

    def call(prompt, model, cwd, session=None):
        calls.append((prompt, session))
        answer = answers.pop(0)
        if not answer["is_error"]:
            done.add("extract")
        return answer

    runner.run("slow-interview", "ep", until="extract", call=call, local=lambda *a: None, sleep=slept.append,
               now=lambda: datetime(2026, 12, 17, 3, 0), say=lambda m: None)
    assert calls == [("do extract", None), (runner.CONTINUE, "abc")]
    assert slept == [75 * 60 + runner.MARGIN]


def test_a_stage_that_does_not_finish_stops_the_run(episode):
    _, done = episode
    with pytest.raises(RuntimeError, match="extract ran but"):
        runner.run("slow-interview", "ep", call=lambda *a: ok(), local=lambda i, s, sh: done.add(s),
                   say=lambda m: None)
    with pytest.raises(RuntimeError, match="extract: boom"):
        runner.run("slow-interview", "ep", call=lambda *a: {"is_error": True, "result": "boom"},
                   say=lambda m: None)


def test_reset_times():
    now = datetime(2026, 12, 17, 23, 30)
    assert runner.reset_at("limit · resets 4am (Asia/Kolkata)", now) == datetime(2026, 12, 18, 4, 0)
    assert runner.reset_at("resets 11:45 pm", now) == datetime(2026, 12, 17, 23, 45)
    assert runner.reset_at("Claude AI usage limit reached|1734400000", now) == datetime.fromtimestamp(1734400000)
    assert runner.reset_at("limit reached", now) is None
    assert runner.wait_until("04:15", now) == datetime(2026, 12, 18, 4, 15)


def test_dry_run_names_the_next_stage_only(episode):
    assert runner.run("slow-interview", "ep", dry_run=True, say=lambda m: None) == ["prepare"]
    with pytest.raises(ValueError):
        runner.run("slow-interview", "ep", until="nope", say=lambda m: None)
