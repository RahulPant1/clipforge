"""Teen Taal: the local audio stages (download, transcription, second pass, voice hints, repair) for one episode
folder. Heavy imports (faster_whisper, the voice worker) stay inside the functions."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlsplit

MODEL = "large-v3-turbo"
GAP = 8  # seconds with no first-pass text = a hole the second pass may fill
SINK: ContextVar = ContextVar("teen_taal_sink", default=None)  # the app's run log; None = print (command line)
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
THIN_SECONDS, THIN_RATE = 12, 6  # a first-pass line this long with fewer chars/s lost text inside it (median ~14)


def say(message: str) -> None:
    """Progress from a stage: printed on the command line, written to the episode's run log in the app."""
    sink = SINK.get()
    if sink is None:
        print(message, flush=True)
    else:
        sink(message)


def seconds(value: str) -> int:
    """Parse an episode-relative mm:ss or h:mm:ss timestamp."""
    fields = value.split(":")
    if len(fields) not in (2, 3) or not all(field.isdecimal() for field in fields):
        raise ValueError(f"Invalid episode timestamp: {value}")
    numbers = [int(field) for field in fields]
    if numbers[-1] >= 60 or (len(numbers) == 3 and numbers[-2] >= 60):
        raise ValueError(f"Invalid episode timestamp: {value}")
    return sum(number * 60**i for i, number in enumerate(reversed(numbers)))


def stamp(value: float) -> str:
    minutes, second = divmod(int(value), 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour}:{minute:02}:{second:02}" if hour else f"{minute:02}:{second:02}"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    """Expose a stage artifact only after the complete text has been written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(text)
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def episode_language(work: Path) -> str:
    meta = work / "episode.info.json"
    language = load_json(meta).get("language", "hi") if meta.is_file() else "hi"
    if language not in ("hi", "en"):
        raise ValueError("Episode language must be hi or en")
    return language


def find_audio(work: Path) -> Path:
    candidates = [work / f"episode.{ext}" for ext in ("m4a", "webm", "wav", "mp3", "opus", "ogg", "aac", "flac", "mp4")]
    for path in candidates:
        if path.is_file() and path.stat().st_size:
            return path
    raise FileNotFoundError(f"No episode audio in {work}. Supply --url to prepare, or save local audio as episode.m4a.")


def clip(audio: Path, start: float, end: float, output: Path) -> None:
    if start < 0 or end <= start:
        raise ValueError("The clip needs an end after its start.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        wav = Path(temp) / "clip.wav"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-i", str(audio), "-t", str(end - start),
             "-ac", "1", "-ar", "16000", str(wav)],
            check=True,
        )
        wav.replace(output)


def speaker_cache(work: Path, audio: Path, segments: list[dict]) -> None:
    """Build voice windows once for a future episode when the local voice worker is available."""
    embeddings_file = work / "speaker_embeddings.npy"
    chunks_file = work / "speakers.json"
    if embeddings_file.is_file() and chunks_file.is_file():
        return
    from ..voice import speakers

    if not speakers.available():
        say("Local speaker worker unavailable. Transcript turns will carry '?' hints.")
        return

    import numpy as np

    windows = []
    for segment in segments:
        words = segment.get("words") or [segment]
        start, end = words[0]["start"], words[0]["end"]
        for word in words[1:]:
            if word["end"] - start > 3.0 or word["start"] - end > 0.6:
                if end - start >= 1.5:
                    windows.append((start, end))
                start = word["start"]
            end = word["end"]
        if end - start >= 1.5:
            windows.append((start, end))
    if not windows:
        return

    embeddings = []
    offset = 0
    while offset < len(windows):
        end = offset + 1
        cutoff = windows[offset][0] + 600
        while end < len(windows) and windows[end][0] < cutoff:
            end += 1
        embeddings.extend(speakers.embed(audio, windows[offset:end]))
        offset = end
    present = next((embedding for embedding in embeddings if embedding is not None), None)
    if present is None:
        return
    missing = np.full_like(present, np.nan)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        temporary = Path(temp) / embeddings_file.name
        np.save(temporary, [missing if embedding is None else embedding for embedding in embeddings])
        temporary.replace(embeddings_file)
    write_text(chunks_file, json.dumps({"chunks": [{"start": start, "end": end} for start, end in windows]}))


def label_segments(work: Path, segments: list[dict], hosts_file: Path | None) -> list[str]:
    # Existing hand-checked embeddings can be reused, keeping uncertain turns unlabelled.
    refs_exist = hosts_file and hosts_file.is_file()
    chunks_file = work / "speakers.json"
    embeddings_file = work / "speaker_embeddings.npy"
    if not (refs_exist and chunks_file.is_file() and embeddings_file.is_file()):
        return ["?"] * len(segments)

    import numpy as np

    hosts = load_json(hosts_file)["hosts"]
    names, references = list(hosts), np.asarray(list(hosts.values()))
    references /= np.linalg.norm(references, axis=1, keepdims=True)
    embeddings = np.load(embeddings_file)
    chunks = load_json(chunks_file)["chunks"]
    if len(chunks) != len(embeddings):
        raise ValueError("Speaker chunks and embeddings must come from the same transcript.")
    hints = []
    for chunk, embedding in zip(chunks, embeddings, strict=True):
        norm = np.linalg.norm(embedding)
        if not np.isfinite(norm) or norm == 0:
            continue
        scores = references @ (embedding / norm)
        best = np.argsort(scores)[-2:]
        if scores[best[-1]] - scores[best[-2]] >= 0.02:
            hints.append((chunk["start"], chunk["end"], names[best[-1]]))

    labels = []
    cursor = 0
    for segment in segments:
        start, end = segment["start"], segment["end"]
        while cursor < len(hints) and hints[cursor][1] <= start:
            cursor += 1
        by_host = {}
        for index in range(cursor, len(hints)):
            left, right, host = hints[index]
            if left >= end:
                break
            by_host[host] = by_host.get(host, 0) + min(end, right) - max(start, left)
        host = max(by_host, key=by_host.get, default="?")
        labels.append(host if host != "?" and by_host[host] >= 0.60 * sum(by_host.values()) else "?")
    return labels


def weak_windows(segments: list[dict]) -> list[tuple[float, float]]:
    """Where the first pass (VAD on) lost speech: holes between lines, and long lines with too little text."""
    windows, last_end = [], 0.0
    for segment in segments:
        start, end = segment["start"], segment["end"]
        if start - last_end >= GAP:
            windows.append((last_end, start))
        if end - start > THIN_SECONDS and len(segment["text"]) / (end - start) < THIN_RATE:
            windows.append((start, end))
        last_end = max(last_end, end)
    return windows


def looping(text: str) -> bool:
    words = text.split()
    return len(words) >= 10 and len(set(words)) / len(words) < 0.35  # Whisper without VAD loops on music


def merge_passes(first: list[dict], second: list[dict]) -> list[dict]:
    """First-pass lines everywhere; second-pass lines (marked "second") added only inside its weak windows."""
    windows = weak_windows(first)
    added, previous = [], ""
    for segment in second:
        middle = (segment["start"] + segment["end"]) / 2
        text = segment["text"].strip()
        if not text or looping(text) or text == previous:
            continue
        if any(left <= middle <= right for left, right in windows):
            added.append({"start": segment["start"], "end": segment["end"], "text": text, "second": True})
            previous = text
    return sorted([*first, *added], key=lambda segment: (segment["start"], segment.get("second", False)))


def second_pass(work: Path) -> Path:
    """The whole episode once more with VAD off (~20 min on the RTX 4060 for 3 h; no tokens) → merged transcript."""
    audio = find_audio(work)
    first = load_json(work / f"tx-{MODEL}" / "transcript.json")
    novad = work / f"tx-{MODEL}-novad" / "transcript.json"
    if not novad.is_file():
        with tempfile.TemporaryDirectory() as temp:
            from ..clips import transcribe
            from ..config import settings

            if settings.whisper_device == "cuda":
                transcribe.preload_cuda_wheels()
            from faster_whisper import WhisperModel, decode_audio

            model = WhisperModel(transcribe.model_location(MODEL), device=settings.whisper_device,
                                 compute_type=settings.whisper_compute_type)
            wav = Path(temp) / "episode.wav"
            clip(audio, 0, first[-1]["end"] + 30, wav)
            segments, _ = model.transcribe(decode_audio(wav), language=episode_language(work), vad_filter=False,
                                           condition_on_previous_text=False, beam_size=5)
            out = []
            for segment in segments:
                out.append({"start": round(segment.start, 2), "end": round(segment.end, 2),
                            "text": segment.text.strip()})
                if len(out) % 200 == 0:
                    say(f"second pass at {stamp(segment.end)}")
        write_text(novad, json.dumps(out, ensure_ascii=False))
    merged = merge_passes(first, load_json(novad))
    path = work / "tx-merged" / "transcript.json"
    write_text(path, json.dumps(merged, ensure_ascii=False))
    say(f"{path} · {sum(s.get('second', False) for s in merged)} second-pass lines added in "
          f"{len(weak_windows(first))} weak windows")
    return path


YTDLP_KEEP = ("id", "title", "channel", "upload_date", "duration", "webpage_url", "language")


def prepare(work: Path, url: str | None, hosts_file: Path | None, rebuild: bool = False) -> None:
    work.mkdir(parents=True, exist_ok=True)
    try:
        audio = find_audio(work)
    except FileNotFoundError:
        if not url:
            raise
        if urlsplit(url).hostname not in YOUTUBE_HOSTS:  # an RSS episode's audio file: no yt-dlp needed
            from . import podcast_feed

            say(f"Downloading {url}")
            podcast_feed.download(url, work)
            return prepare(work, None, hosts_file, rebuild)
        info = work / "episode.info.json"
        ours = load_json(info) if info.is_file() else {}
        subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--no-playlist", "--write-info-json",
             "-f", "bestaudio[ext=m4a]/bestaudio", "-o", str(work / "episode.%(ext)s"), "--", url],
            check=True,
        )
        # yt-dlp writes its whole info dump (~700 KB of formats) over the file: keep a few of its fields and let the
        # episode's own (show title, language, draft languages, code, guest) win.
        theirs = load_json(info) if info.is_file() else {}
        write_text(info, json.dumps({**{k: theirs[k] for k in YTDLP_KEEP if k in theirs}, **ours},
                                    ensure_ascii=False, indent=2) + "\n")
        audio = find_audio(work)
    if url and not (work / "episode.info.json").exists():
        write_text(work / "episode.info.json", json.dumps({"webpage_url": url}) + "\n")
    labelled = work / "transcript.labeled.txt"
    if labelled.is_file() and not rebuild:
        say(f"Reusing {labelled}")
        return
    transcript = work / f"tx-{MODEL}" / "transcript.json"
    if not transcript.is_file():
        from ..clips import transcribe
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcribe.transcribe(audio, transcript.parent, whisper_model=MODEL, language=episode_language(work))
    segments = load_json(transcript)
    if not segments:
        raise ValueError(f"Empty transcript: {transcript}")
    if hosts_file and hosts_file.is_file():
        speaker_cache(work, audio, segments)  # chunks come from the first pass's word timings
    merged = work / "tx-merged" / "transcript.json"
    if merged.is_file():  # second_pass() ran: label and print the merged lines instead
        segments = load_json(merged)
    hints = []
    letters = work / "letters.json"
    if letters.is_file():
        hints = sorted(
            (item["start"], item.get("kind", "listener item")) for item in load_json(letters).get("letters", [])
        )
    next_hint = iter(hints)
    hint = next(next_hint, None)
    lines = []
    last_end = 0
    for segment, label in zip(segments, label_segments(work, segments, hosts_file), strict=True):
        start, end = segment["start"], segment["end"]
        if start - last_end >= 8:
            lines.append(f"[… {round(start - last_end)} s not transcribed …]")
        while hint is not None and hint[0] <= start + 0.5:
            lines.append(f"## {stamp(hint[0])} possible {hint[1]} start (automated hint)")
            hint = next(next_hint, None)
        mark = "+" if segment.get("second") else ""  # + = from the second (VAD-off) transcription
        lines.append(f"[{stamp(start)}]{mark} {label}: {segment['text'].strip()}")
        last_end = max(last_end, end)
    write_text(labelled, "\n".join(lines) + "\n")
    say(f"{labelled} · {len(segments)} segments")


def repair(work: Path, items: list[dict], padding: float, force: bool) -> None:
    audio = find_audio(work)
    repair_dir = work / "claude" / "repaired"
    if not force:
        items = [item for item in items if not (repair_dir / f"{item['id']}.txt").is_file()]
    if not items:
        say("No new item repairs requested.")
        return
    with tempfile.TemporaryDirectory() as temp:
        from ..clips import transcribe
        from ..config import settings

        if settings.whisper_device == "cuda":
            transcribe.preload_cuda_wheels()
        from faster_whisper import WhisperModel, decode_audio

        model = WhisperModel(
            transcribe.model_location(MODEL), device=settings.whisper_device, compute_type=settings.whisper_compute_type
        )
        wav = Path(temp) / "range.wav"
        for item in items:
            item_id = item["id"]
            lines = [f"# {item_id} · {MODEL}, VAD off, {padding:g}s padding"]
            spans = list(item["spans"])
            if item.get("reply_span"):
                spans.append(item["reply_span"])
            for left, right in spans:
                start, end = max(0.0, seconds(left) - padding), seconds(right) + padding
                clip(audio, start, end, wav)
                segments, _ = model.transcribe(
                    decode_audio(wav), language=episode_language(work), vad_filter=False,
                    condition_on_previous_text=False, beam_size=5,
                )
                lines.extend(f"[{stamp(start + segment.start)}] {segment.text.strip()}" for segment in segments)
            write_text(repair_dir / f"{item_id}.txt", "\n".join(lines) + "\n")
            say(str(repair_dir / f"{item_id}.txt"))
