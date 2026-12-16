"""Run a podcast episode's workflow unattended (docs/teen-taal.md, "Run it unattended"): every stage the episode
still needs, in order. Local stages run here (teen_taal_library.run); agent stages run in the Claude Code CLI
(`claude -p`, the stage prompt from docs/teen-taal/prompts) — the app itself never calls a cloud model, this is the
user's own CLI on their own plan. A stage is done when its files say so (teen_taal_library.stages), so a run can stop
anywhere and start again. When the plan's usage limit is hit the runner sleeps until the reset the CLI names (or
--wait-until), resumes the same Claude session and carries on. Every agent call appends its tokens, cost and time to
claude/usage.jsonl in the episode folder.

    python -m app.social.podcast_run slow-interview qOvdla2jLpo [--until review] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from . import teen_taal_library as lib

TOOLS = "Read Write Edit Glob Grep Bash"
CONTINUE = "You were stopped by a usage limit. Carry on with the same stage from where you left off."
MARGIN = 5 * 60  # seconds after the named reset
DEFAULT_WAIT = 60 * 60  # when the CLI names no reset time
MAX_TRIES = 6  # agent calls per stage (limits waited out count)
LIMIT = re.compile(r"usage limit|hit your .{0,20}limit|limit reached|rate.?limit", re.I)
RESET_EPOCH = re.compile(r"\|(\d{10})\b")
RESET_TIME = re.compile(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", re.I)


def reset_at(text: str, now: datetime) -> datetime | None:
    """When a usage-limit message says the limit resets: "...|1734400000" or "resets 4am" / "resets 4:15 pm"."""
    if m := RESET_EPOCH.search(text):
        return datetime.fromtimestamp(int(m.group(1)))
    if not (m := RESET_TIME.search(text)):
        return None
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if half:
        hour = hour % 12 + (12 if half == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=1)


def wait_until(clock: str, now: datetime) -> datetime:
    """--wait-until HH:MM: the next time the clock shows it."""
    hour, minute = (int(x) for x in clock.split(":"))
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=1)


def claude(prompt: str, model: str, cwd: Path, session: str | None = None, tools: str = TOOLS) -> dict:
    """One `claude -p` call; returns its JSON result (is_error, result, session_id, usage, total_cost_usd...)."""
    cmd = ["claude", "-p", prompt, "--model", model.lower(), "--output-format", "json",
           "--allowedTools", *tools.split()]
    if session:
        cmd += ["--resume", session]
    out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return {"is_error": True, "result": (out.stderr or out.stdout or f"exit {out.returncode}")[-2000:]}


def log_usage(work: Path, stage: str, model: str, result: dict) -> dict:
    usage = result.get("usage") or {}
    row = {"at": datetime.now().isoformat(timespec="seconds"), "stage": stage, "model": model,
           "session": result.get("session_id"), "error": bool(result.get("is_error")),
           "input": usage.get("input_tokens", 0), "output": usage.get("output_tokens", 0),
           "cache_write": usage.get("cache_creation_input_tokens", 0),
           "cache_read": usage.get("cache_read_input_tokens", 0),
           "cost_usd": result.get("total_cost_usd"), "seconds": round((result.get("duration_ms") or 0) / 1000),
           "turns": result.get("num_turns")}
    folder = work / "claude"
    folder.mkdir(exist_ok=True)
    with (folder / "usage.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def usage_summary(work: Path) -> dict[str, dict]:
    """Tokens and cost per stage from claude/usage.jsonl."""
    out: dict[str, dict] = {}
    path = work / "claude" / "usage.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        total = out.setdefault(row.get("stage", "?"), {"calls": 0, "input": 0, "output": 0, "cache_write": 0,
                                                        "cache_read": 0, "cost_usd": 0.0, "seconds": 0})
        total["calls"] += 1
        for key in ("input", "output", "cache_write", "cache_read", "seconds"):
            total[key] += int(row.get(key) or 0)
        total["cost_usd"] = round(total["cost_usd"] + float(row.get("cost_usd") or 0), 4)
    return out


def run_agent(work: Path, ident: str, stage: str, show: str, *, call: Callable = claude,
              sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = datetime.now,
              wait_clock: str | None = None, say: Callable[[str], None] = print) -> None:
    ask = lib.prompt(ident, stage, show=show)
    model, text, session = ask["model"], ask["text"], None
    for _ in range(MAX_TRIES):
        result = call(text if session is None else CONTINUE, model, lib.REPO, session)
        log_usage(work, stage, model, result)
        session = result.get("session_id") or session
        message = str(result.get("result") or "")
        if not result.get("is_error"):
            return
        if not LIMIT.search(message):
            raise RuntimeError(f"{stage}: {message[:300]}")
        moment = now()
        when = (wait_until(wait_clock, moment) if wait_clock else reset_at(message, moment)
                or moment + timedelta(seconds=DEFAULT_WAIT))
        seconds = max(0.0, (when - moment).total_seconds()) + MARGIN
        say(f"{stage}: usage limit; waiting until {(moment + timedelta(seconds=seconds)):%H:%M}")
        sleep(seconds)
        if session is None:  # the limit hit before a session began: start the stage again
            continue
    raise RuntimeError(f"{stage}: still limited after {MAX_TRIES} tries")


def run(show: str, ident: str, *, until: str | None = None, dry_run: bool = False, call: Callable = claude,
        local: Callable[[str, str, str], None] = lib.run, sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = datetime.now, wait_clock: str | None = None,
        say: Callable[[str], None] = print) -> list[str]:
    """Run the stages still to do, in order, up to and including `until`. Returns the stages run."""
    work = lib.podcast_dir(show, ident)
    ids = [s["id"] for s in lib.stages(work, show)]
    if until and until not in ids:
        raise ValueError(f"{until} is not a stage of this show: {', '.join(ids)}")
    ran: list[str] = []
    while True:
        step = next((s for s in lib.stages(work, show) if s["state"] == "next"), None)
        if step is None or (until and ids.index(step["id"]) > ids.index(until)):
            break
        stage = step["id"]
        if stage in ran:
            raise RuntimeError(f"{stage} ran but its files do not show it done; see claude/ and progress.md")
        say(f"{stage}: {step['label']} ({step['model'] or 'local'})")
        if not dry_run:
            if step["kind"] == "agent":
                run_agent(work, ident, stage, show, call=call, sleep=sleep, now=now, wait_clock=wait_clock, say=say)
            else:
                local(ident, stage, show)
        ran.append(stage)
        if dry_run:
            break
    return ran


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("show", help="teen-taal or the show folder under data/experiments")
    parser.add_argument("episode", help="episode number (Teen Taal) or folder name")
    parser.add_argument("--until", help="stop after this stage")
    parser.add_argument("--dry-run", action="store_true", help="name the next stage and stop")
    parser.add_argument("--wait-until", metavar="HH:MM", help="on a usage limit, wait until this time")
    parser.add_argument("--usage", action="store_true", help="print tokens and cost per stage, run nothing")
    args = parser.parse_args(argv)
    if args.wait_until and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", args.wait_until):
        parser.error("--wait-until takes HH:MM")
    try:
        lib.podcast_dir(args.show, args.episode)
    except KeyError:
        parser.error(f"no episode {args.episode!r} in {args.show} (the folder name under data/experiments/{args.show})")
    if args.usage:
        for stage, total in usage_summary(lib.podcast_dir(args.show, args.episode)).items():
            print(f"{stage:12} calls {total['calls']:2}  in {total['input']:>9,}  out {total['output']:>8,}  "
                  f"cache r/w {total['cache_read']:>11,}/{total['cache_write']:>9,}  ${total['cost_usd']:.2f}  "
                  f"{total['seconds'] // 60} min")
        return 0
    ran = run(args.show, args.episode, until=args.until, dry_run=args.dry_run, wait_clock=args.wait_until)
    print("nothing to run" if not ran else ("next: " if args.dry_run else "ran: ") + ", ".join(ran))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
