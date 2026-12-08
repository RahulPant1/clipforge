"""Pipeline phases.

Review mode (default):  prepare()  → you edit/approve clips in the UI →  produce()
Auto mode:              run_pipeline() = prepare() + produce()
Single clip re-render:  render_one()

prepare: download → transcribe → Gemma picks candidates (more than you asked for; best N pre-approved)
produce: render approved clips → generate optional posts and covers
"""
import json
import logging
import shutil
import threading
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from ..config import settings
from ..models import Clip, LearnNotes, Segment, Stage
from ..pipeline import timing
from ..pipeline.llm import LLM, OllamaClient
from . import fit, hinglish, inserts, judge, learn, post_language, scenes, transcript_edit
from .content import context_for, generate_all, load_meta, write_posts_md
from .cover import make_cover
from .download import download, download_audio
from .highlights import select_highlights
from .history import get_history
from .ingest_cache import restore_transcript, source_cached, source_for
from .nospeech import probe_duration, select_no_speech
from .presets import get_preset
from .quote import make_cards
from .render import render_clip
from .transcribe import transcribe, words_per_minute

log = logging.getLogger(__name__)

# (stage, progress 0..1, message)
Reporter = Callable[[Stage, float, str], None]

MIN_WPM = 30  # below this the video is mostly music/gameplay/sport → no-speech mode (nospeech.py)
CANDIDATE_FACTOR = 2  # review mode shows 2x the requested clips so you have real choice


def load_segments(job_dir: Path) -> list[Segment]:
    return [Segment(**s) for s in json.loads((job_dir / "transcript.json").read_text())]


def ingest(source: str, job_dir: Path, report: Reporter, llm: LLM,
           romanize: bool = False, *, whisper_model: str | None = None) -> tuple[Path, list[Segment], float]:
    """Video in (download / copy an upload — both reused when already there) → transcript (cached) → Hinglish if
    asked. Shared by prepare() (shorts) and learn_pipeline() (study notes)."""
    job_dir.mkdir(parents=True, exist_ok=True)

    link = source.startswith(("http://", "https://"))
    if link and not (job_dir / "source.mp4").is_file():
        report(Stage.downloading, 0, "Getting source video")
    early = None
    if (link and settings.transcribe_while_downloading and not (job_dir / "source.mp4").is_file()
            and not (job_dir / "transcript.json").is_file() and not source_cached(source)):
        video, early = _overlapped(source, job_dir, report, llm, whisper_model)
    else:
        with timing.phase("download"):
            video = source_for(source, job_dir, lambda url, staged: download(
                url, staged, lambda p, m: report(Stage.downloading, p, m)))

    def build_transcript(staged: Path) -> None:
        if early is not None:  # Whisper already heard the same audio track while the video downloaded
            for name in ("transcript_info.json", "transcript.json"):
                if (early / name).is_file():
                    (staged / name).write_bytes((early / name).read_bytes())
            return
        llm.unload()  # Whisper may need the memory held by a previous interactive model call.
        report(Stage.transcribing, 0, f"Loading Whisper ({whisper_model or settings.whisper_model})")
        raw = transcribe(video, staged, lambda p, m: report(Stage.transcribing, p, m),
                         **({"whisper_model": whisper_model} if whisper_model else {}))
        if not (staged / "transcript.json").exists():
            transcript_edit.save(staged, raw)

    with timing.phase("transcribe"):
        try:
            restore_transcript(video, job_dir, build_transcript, whisper_model=whisper_model)
        finally:
            if early is not None:
                shutil.rmtree(early, ignore_errors=True)
        segs = load_segments(job_dir)
        if romanize and segs and hinglish.romanize(job_dir):  # Hindi in Devanagari → Hinglish before anything reads it
            report(Stage.transcribing, 1.0, "Hindi → Hinglish (Latin letters)")
            segs = transcript_edit.load(job_dir)
    return video, segs, probe_duration(video)


def _overlapped(source: str, job_dir: Path, report: Reporter, llm: LLM,
                whisper_model: str | None) -> tuple[Path, Path | None]:
    """A link's video downloads in a thread while Whisper transcribes its audio-only download (the same m4a stream
    format_selector merges in, so the word times match the video): download + transcribe → about the longer of the
    two (full trial: 118 s + 110 s for a 44-min video). → (video, folder with the transcript | None). A failing
    audio path is logged and skipped (Whisper then runs on the video as before); a failing video download fails
    the job as it always did."""
    state: dict = {"progress": 0.0}

    def fetch() -> None:
        try:
            state["video"] = source_for(source, job_dir, lambda url, staged: download(
                url, staged, lambda p, m: state.update(progress=p)))
        except BaseException as error:  # handed to the job's own thread below
            state["error"] = error

    thread = threading.Thread(target=fetch, name="clipforge-video-download", daemon=True)
    thread.start()

    def heard(p: float, message: str) -> None:
        note = "" if "video" in state or "error" in state else f" · video {state['progress']:.0%} downloaded"
        report(Stage.transcribing, p, message + note)

    early: Path | None = job_dir / ".early-transcript"
    with timing.phase("transcribe"):
        try:
            report(Stage.downloading, 0.0, "Getting the audio first")
            audio = download_audio(source, early)
            llm.unload()  # Whisper may need the memory held by a previous interactive model call
            heard(0.0, f"Loading Whisper ({whisper_model or settings.whisper_model})")
            raw = transcribe(audio, early, heard, **({"whisper_model": whisper_model} if whisper_model else {}))
            if not (early / "transcript.json").exists():
                transcript_edit.save(early, raw)
        except Exception as error:  # cancel.Cancelled is a BaseException: a stop still stops
            log.warning("Transcribing while downloading did not work (%s); Whisper runs on the video", error)
            shutil.rmtree(early, ignore_errors=True)
            early = None
    with timing.phase("download"):  # only the wait left after Whisper finished
        while thread.is_alive():
            report(Stage.downloading, state["progress"], "Downloading video (transcript ready)" if early
                   else "Downloading video")
            thread.join(timeout=2)
    if "error" in state:
        raise state["error"]
    return state["video"], early


def prepare(source: str, job_dir: Path, num_clips: int, report: Reporter,
            llm: LLM | None = None, candidates: int | None = None, topic: str = "",
            romanize: bool = False, *, whisper_model: str | None = None,
            judge_until: int | None = None, keep_loaded: bool = False) -> list[Clip]:
    """judge_until=n: stop judging once n candidates are complete (auto mode, judge.review_all(enough=)).
    keep_loaded: leave the model in memory when selection succeeds (auto mode: stat cards and posts follow the
    renders, which need no GPU memory to speak of — saves a reload, ~13 s measured). A failure still unloads."""
    llm = llm or OllamaClient()
    video, segs, duration = ingest(source, job_dir, report, llm, romanize,
                                   **({"whisper_model": whisper_model} if whisper_model else {}))
    no_speech = not segs or words_per_minute(segs, duration) < MIN_WPM
    if no_speech and not settings.no_speech_mode:
        raise RuntimeError("Not enough speech found (and NO_SPEECH_MODE is off).")

    trace: dict = {}
    on_select = lambda p, m: report(Stage.selecting, p, m)  # noqa: E731
    try:
        if no_speech:
            report(Stage.selecting, 0, "Hardly any speech: finding highlights in the sound and picture")
            with timing.phase("select"):
                clips = select_no_speech(video, num_clips, llm, on_select, keep=candidates or num_clips,
                                         title=load_meta(job_dir).get("title", ""), cache=job_dir / "signals.json",
                                         trace=trace, topic=topic)
        else:
            seen = scene_lines(video, job_dir, llm, report, trace)
            base = 0.4 if seen is not None else 0.0  # the scene pass had the first part of the bar
            report(Stage.selecting, base, f"Asking Gemma for moments about “{topic}”" if topic
                   else "Asking Gemma for highlights")
            with timing.phase("select"):
                clips = select_highlights(segs, num_clips, llm, lambda p, m: on_select(base + (1 - base) * p, m),
                                          keep=candidates or num_clips, trace=trace, topic=topic,
                                          **({"scenes": seen} if seen else {}))  # only when there are any
            with timing.phase("judge"):
                judge_clips(segs, clips, num_clips, llm, report, trace, scenes=seen or None, enough=judge_until)
    except BaseException:
        llm.unload()
        raise
    if not keep_loaded:
        llm.unload()
    if not clips and 0 < duration <= settings.max_clip_seconds:
        clips = [whole_video_clip(duration, trace, load_meta(job_dir).get("title", ""))]
    # every pick Gemma made and why it was kept/dropped — raw data for prompt eval (python -m app.clips.eval)
    (job_dir / "candidates.json").write_text(json.dumps(trace, indent=1, ensure_ascii=False, default=str))
    if not clips and topic:
        raise RuntimeError(f"No moments about “{topic}” found in this video. Retry with a broader topic "
                           f"(or none) — the transcript is reused.")
    if not clips:
        raise RuntimeError("Gemma returned no usable clips. Try a bigger model or tweak the prompt.")
    report(Stage.selecting, 1.0, f"{len(clips)} candidates ready for review")
    return clips


def learn_pipeline(source: str, job_dir: Path, report: Reporter, llm: LLM | None = None,
                   romanize: bool = False, *, whisper_model: str | None = None) -> LearnNotes:
    """Learning mode: video in → transcript → (scene index) → study notes in learn.json + notes.md. Works on an
    existing shorts job too (download and transcript are reused)."""
    llm = llm or OllamaClient()
    video, segs, duration = ingest(source, job_dir, report, llm, romanize,
                                   **({"whisper_model": whisper_model} if whisper_model else {}))
    meta = load_meta(job_dir)
    try:
        if settings.scene_index != "off":  # screens/slides: what's shown is part of what's taught
            scene_lines(video, job_dir, llm, report, {})
        with timing.phase("notes"):
            notes = learn.build(segs, llm, duration, meta.get("title", ""),
                                lambda p, m: report(Stage.writing, p, m))
    finally:
        llm.unload()
    learn.save(notes, job_dir, meta.get("url", ""))
    report(Stage.done, 1.0, f"Study notes ready: {len(notes.notes)} notes, {len(notes.quiz)} quiz questions")
    return notes


def judge_clips(segs: list[Segment], clips: list[Clip], n: int, llm: LLM, report: Reporter, trace: dict,
                scenes: list | None = None, enough: int | None = None) -> None:
    """Clip judge on every candidate while Gemma is loaded (judge.py); a rejected pre-approved clip gives its place
    to the best spare that isn't rejected. Never fails prepare."""
    if not settings.judge_enabled or not clips or not any(s.words for s in segs):
        return
    try:
        counts = judge.review_all(segs, clips, llm, lambda p, m: report(Stage.selecting, 0.9 + 0.1 * p, m),
                                  scenes=scenes, enough=enough)
        trace["judge"] = {"verdicts": counts, "swapped": judge.rebalance(clips, n), "scenes": bool(scenes),
                          "validation": None,
                          "clips": [{"start": c.start, "end": c.end, "verdict": c.review.verdict,
                                     "fix": c.review.fix.model_dump() if c.review.fix else None,
                                     "issues": [f"{x.key}: {x.note}" for x in c.review.checks if not x.ok]}
                                    for c in clips if c.review]}
        trace["judge"]["validation"] = judge.validate(clips, n)
    except Exception as e:
        log.exception("clip judge failed — candidates kept unjudged")
        trace["judge"] = {"error": str(e)[:300]}


def apply_fixes(clips: list[Clip]) -> int:
    """Auto mode (nobody reviews): move "trim" clips to their suggested boundaries. Returns how many moved."""
    moved = 0
    for c in clips:
        if c.review and c.review.verdict == "trim" and c.review.fix:
            c.start, c.end = c.review.fix.start, c.review.fix.end
            moved += 1
    return moved


def scene_lines(video: Path, job_dir: Path, llm: LLM, report: Reporter, trace: dict) -> list | None:
    """Scene index for a speech video (scenes.py) → the scenes worth an ON SCREEN line in the selection prompt.
    None = the pass didn't run (SCENE_INDEX=off); [] = ran but nothing to add. Never fails the job."""
    if settings.scene_index == "off":
        return None
    try:
        with timing.phase("scenes"):
            index = scenes.build(video, job_dir, llm, lambda p, m: report(Stage.selecting, 0.4 * p, m),
                                 title=load_meta(job_dir).get("title", ""))
    except Exception as e:
        log.exception("scene index failed — selecting from the transcript only")
        trace["scene_index"] = {"mode": "failed", "reason": str(e)[:300]}
        return []
    trace["scene_index"] = {"mode": index.mode, "reason": index.reason, "described": len(index.described),
                            "cuts_per_min": index.cuts_per_min, "face_share": index.face_share}
    return index.for_prompt()


def whole_video_clip(duration: float, trace: dict, title: str = "") -> Clip:
    """The source already fits in a Short (an ad, a reel): Gemma's picks inside it are all too short, so the whole
    video is the clip — titled with the best pick's title/hook/keywords when there was one."""
    picks = [i["raw"] for i in trace.get("items", []) if isinstance(i.get("raw"), dict)]
    best = max(picks, key=lambda r: r.get("score") if isinstance(r.get("score"), int) else 0, default={})
    score = best.get("score") if isinstance(best.get("score"), int) else 5
    trace["whole_video"] = True
    return Clip(index=1, start=0.0, end=round(duration, 2), title=str(best.get("title") or title or "Full video")[:80],
                hook=str(best.get("hook") or "")[:60], score=max(1, min(10, score)),
                keywords=[str(k) for k in best.get("keywords") or []][:8] if isinstance(best.get("keywords"), list)
                else [])


def produce(job_dir: Path, clips: list[Clip], report: Reporter, llm: LLM | None = None, *,
            on_clip: Callable[[Clip], None] | None = None, model_lock=None) -> list[Clip]:
    """Make approved shorts available before generating their optional posts."""
    llm = llm or OllamaClient()
    segs = load_segments(job_dir)
    todo = [c for c in clips if c.approved]
    if not todo:
        raise RuntimeError("No clips approved — approve at least one clip first.")

    need_cards = [c for c in todo if not c.inserts_checked] if settings.inserts_suggest else []
    if need_cards and settings.inserts_auto:  # Approved cards affect the video itself.
        with model_lock or nullcontext(), timing.phase("stat cards"):
            try:
                for i, clip in enumerate(need_cards, 1):
                    report(Stage.rendering, 0.0, f"Short {clip.index}: stat cards ({i}/{len(need_cards)})")
                    suggest_cards(clip, segs, llm)
            finally:
                if settings.unload_llm_after_job:
                    llm.unload()
        need_cards = []

    video = job_dir / "source.mp4"
    to_render = [c for c in todo if not c.file or c.stale]
    rendered = set()
    for i, clip in enumerate(to_render):
        report(Stage.rendering, i / len(to_render), f"Rendering short {clip.index} ({i + 1}/{len(to_render)})")
        try:
            with timing.phase("render"):
                clip.file = render_clip(video, clip, segs, job_dir)
            rendered.add(clip.index)
        except Exception as e:
            log.exception("render failed for clip %s", clip.index)
            clip.render_error = str(e)[:300]
        if on_clip:
            on_clip(clip)

    need_posts = [c for c in todo if not c.content] if settings.content_enabled else []
    # covers + quote cards (CPU: frames, cut-out) are made while the model writes the posts (GPU): measured 30 s of
    # covers and 49 s of posts for 4 shorts, one after the other. Renders are done, so nothing else uses the face
    # detector meanwhile; on_clip snapshots may miss a cover, the job's final save has it.
    need_covers = [c for c in todo if c.file and (c.index in rendered or not c.cover
                                                   or (settings.quote_cards and not c.quote_cards))]
    covers = threading.Thread(target=_covers, args=(video, need_covers, job_dir, timing.current()),
                              name="covers", daemon=True)
    covers.start()
    try:
        if need_posts or need_cards:
            meta, history = load_meta(job_dir), get_history()
            language = post_language.for_job(job_dir)["name"]
            with model_lock or nullcontext():
                try:
                    for i, clip in enumerate(need_cards, 1):
                        report(Stage.writing, 0.0, f"Short {clip.index}: stat cards ({i}/{len(need_cards)})")
                        with timing.phase("stat cards"):
                            suggest_cards(clip, segs, llm)
                    index = scenes.load(job_dir) if settings.post_fit_min > 0 else None
                    for i, clip in enumerate(need_posts):
                        ctx = context_for(clip, segs, meta, language)
                        # only passed when POST_FIT_MIN is on, so writers without `skip` (tests) keep working
                        poor = fit.skip(clip, segs, index, settings.post_fit_min)
                        with timing.phase("posts"):
                            clip.content = generate_all(
                                ctx, llm, history, job_dir,
                                lambda p, m, i=i, n=clip.index: report(
                                    Stage.writing, (i + p) / len(need_posts), f"Short {n}: {m}"),
                                **({"skip": poor} if poor else {}))
                            write_posts_md(clip, job_dir)
                        if on_clip:
                            on_clip(clip)
                finally:
                    if settings.unload_llm_after_job:
                        llm.unload()
    finally:  # what is left of the covers once the posts are written (all of them when there were none)
        with timing.phase("covers"):
            covers.join()
    report(Stage.done, 1.0, f"{sum(1 for c in todo if c.file)} shorts ready")
    return clips


def _covers(video: Path, clips: list[Clip], job_dir: Path, clock: timing.Clock | None) -> None:
    """Background thread of produce(): cover + quote cards per short. Its time is noted as "covers (alongside)",
    included in the phases running meanwhile (posts), not a phase of its own."""
    import time

    began = time.monotonic()
    for clip in clips:
        cover_for(video, clip, job_dir)
    if clock is not None and clips:
        clock.notes["covers (alongside)"] = clock.notes.get("covers (alongside)", 0.0) + time.monotonic() - began


def suggest_cards(clip: Clip, segs: list[Segment], llm: LLM) -> None:
    """Stat card suggestions for one clip (INSERTS_AUTO: approved, and a rendered short goes stale). Never raises."""
    try:
        new = inserts.suggest(clip, segs, llm, approve=settings.inserts_auto)
    except Exception:
        log.exception("stat cards failed for clip %s", clip.index)
        return
    clip.inserts = inserts.merge(clip, new)
    clip.inserts_checked = True
    if clip.file and any(i.approved for i in new):
        clip.stale = True


def cover_for(video: Path, clip: Clip, job_dir: Path) -> None:
    """Reel cover + quote cards next to the short; a failure is logged, never fails the render."""
    font = get_preset(clip.options.caption_preset).font
    try:
        make_cover(video, clip, job_dir, font)
    except Exception:
        log.exception("cover failed for clip %s", clip.index)
    if settings.quote_cards:
        try:  # after the cover: same frame, so the speaker cutout is reused
            make_cards(video, clip, job_dir, load_segments(job_dir), load_meta(job_dir), font)
        except Exception:
            log.exception("quote cards failed for clip %s", clip.index)


def render_one(job_dir: Path, clip: Clip) -> Clip:
    clip.file = render_clip(job_dir / "source.mp4", clip, load_segments(job_dir), job_dir)
    cover_for(job_dir / "source.mp4", clip, job_dir)
    return clip


def run_pipeline(source: str, job_dir: Path, num_clips: int, report: Reporter,
                 llm: LLM | None = None, topic: str = "", romanize: bool = False, *,
                 on_clip: Callable[[Clip], None] | None = None, whisper_model: str | None = None) -> list[Clip]:
    """Auto mode = the autopilot (autopilot.py): 2×N candidates → the best N complete ones (judge trims applied) →
    render + posts → every short checked, captions moved off a face where the other position is clear →
    autopilot.json (what it chose, fixed and left for you). Nothing complete → NeedsReview (the job waits in
    review instead of rendering cut-off clips). The model stays loaded from selection to the posts."""
    llm = llm or OllamaClient()
    try:
        return _autopilot_run(source, job_dir, num_clips, report, llm, topic, romanize, on_clip, whisper_model)
    finally:
        llm.unload()  # kept loaded from selection to the posts; never left behind (no-op when already gone)


def _autopilot_run(source, job_dir, num_clips, report, llm, topic, romanize, on_clip, whisper_model) -> list[Clip]:
    from . import autopilot

    clips = prepare(source, job_dir, num_clips, report, llm, candidates=num_clips * CANDIDATE_FACTOR, topic=topic,
                    romanize=romanize, judge_until=num_clips, keep_loaded=True,
                    **({"whisper_model": whisper_model} if whisper_model else {}))
    summary = autopilot.choose(clips, num_clips)
    if not summary["approved"]:
        summary["needs_you"] = [{"index": None, "text": "No complete moment found: pick the clips yourself"}]
        autopilot.write(job_dir, summary)
        raise autopilot.NeedsReview("Autopilot found no complete moment to render — pick the clips yourself", clips)
    clips = produce(job_dir, clips, report, llm, on_clip=on_clip)
    if not any(c.file for c in clips):
        raise RuntimeError("All renders failed: " + "; ".join(c.render_error or "" for c in clips)[:300])
    with timing.phase("checks"):  # incl. re-renders with the captions moved
        summary["fixed"] = autopilot.check_and_fix(job_dir, clips, render_one,
                                                   lambda p, m: report(Stage.rendering, p, m))
    summary["needs_you"] = autopilot.needs_you(summary, clips)
    autopilot.write(job_dir, summary)
    return clips


@dataclass
class Steps:
    """Injectable pipeline phases (tests swap in fakes)."""
    prepare: Callable = prepare
    produce: Callable = produce
    render_one: Callable = render_one
    run: Callable = run_pipeline
    learn: Callable = learn_pipeline
