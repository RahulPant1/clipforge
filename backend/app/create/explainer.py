"""Whiteboard explainer: narrated, drawn-on headings, icons and code — the wa1 reference format, no GPU video model.

plan(): the story model turns each narration line into a beat {heading (≤ 6 words), 1-3 icons (emoji, drawn as
Noto Color Emoji — OFL, already used for captions), optional code (≤ 3 short lines)}; every field validated, a
failed plan falls back to a heading from the line itself. render(): Pillow frames at 24 fps — off-white board, the
heading writes on letter by letter, icons wipe in left to right one after another, code types out, and a marker
pen (drawn, not a photo) follows whatever is being drawn; beats change with a short fade on the narration's line
times. make(): narration (Kokoro / Chatterbox / saved voice via script_short.preview) → plan → frames → MP4 with
the narration levelled like Script → Short exports (script_short._level_voice).
"""
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from ..config import settings
from ..pipeline import emoji
from ..pipeline.fonts import pil_font
from . import diagrams

FPS = 24
BOARD = (250, 250, 247)
INK = (24, 24, 28)
KEYWORD = (196, 40, 60)
HEADING_SECONDS, ICON_SECONDS, CODE_SECONDS, FADE = 0.7, 0.45, 1.2, 0.2
CODE_WORDS = re.compile(r"\b(SELECT|FROM|WHERE|INSERT|INTO|VALUES|UPDATE|DELETE|JOIN|ON|AND|OR|def|return|if|else|"
                        r"for|in|import|class|function|const|let|print)\b")
SCHEMA = {"type": "object", "required": ["beats"], "properties": {"beats": {"type": "array", "items": {
    "type": "object", "required": ["line", "board", "heading", "icons"], "properties": {
        "line": {"type": "integer", "minimum": 0}, "heading": {"type": "string", "maxLength": 60},
        "icons": {"type": "array", "maxItems": 3, "items": {"type": "string"}},
        "keyword": {"type": "string", "maxLength": 30},
        "board": {"type": "integer", "minimum": 1},
        "code": {"type": "string", "maxLength": 160},
        "diagram": diagrams.SCHEMA}}}}}


def _fallback(line: str) -> dict:
    words = re.findall(r"[\w'’-]+", line)
    return {"heading": " ".join(words[:5]).capitalize() or "…", "icons": [], "code": ""}


def plan(lines: list[str], llm) -> list[dict]:
    """One beat per narration line; anything invalid is repaired, a failed call falls back per line."""
    prompt = ("You design a whiteboard explainer. For EACH numbered narration line give: heading = a 2-6 word "
              "on-screen title (not the sentence itself), icons = 1-3 single emoji that picture the line's nouns "
              "(objects, not faces), keyword = the ONE most important word of the heading (drawn in red), code = "
              "only when the line is about code or a query: up to 3 short lines of real, correct code, else empty. "
              "The LAST line's heading is a one-line takeaway of the whole explainer. "
              "board = the number of the board the line is drawn on (1, 2, 3 …). A teacher does not wipe the board "
              "after every sentence: 2-3 consecutive lines that explain the SAME idea share one board number, so "
              "6-9 lines use about 3-4 boards. On a shared board the first line's heading is the board title and each "
              "next line's heading is a 2-4 word LABEL of the item it adds (1-2 icons). A line with a diagram or "
              "code, and the last line, get a board of their own. " + diagrams.PROMPT + "\n"
              + json.dumps({"lines": [{"line": i, "text": text} for i, text in enumerate(lines)]}, ensure_ascii=False))
    try:
        raw = llm.chat_json(prompt, SCHEMA, temperature=0.4, think=settings.content_think)
        found = {beat["line"]: beat for beat in raw.get("beats", []) if isinstance(beat, dict) and "line" in beat}
    except Exception:  # a planning failure must not stop the video: headings from the lines themselves
        found = {}
    for index, beat in found.items():  # same board number as the line before → it continues that board
        before = found.get(index - 1)
        if index and before and isinstance(beat.get("board"), int) and beat.get("board") == before.get("board"):
            beat["continues"] = True
    script = " ".join(lines)
    return [clean_beat(found.get(index), script) or _fallback(text) for index, text in enumerate(lines)]


def clean_beat(beat, script: str) -> dict | None:
    """A validated beat {heading, icons, code, keyword[, diagram]} from the model's (or an editor's) dict; None when
    it has no heading. Keyword only if the heading has it; a diagram never next to code, numbers only if said."""
    if not isinstance(beat, dict) or not str(beat.get("heading", "")).strip():
        return None
    icons = [cluster for item in beat.get("icons") or [] for cluster in emoji.clusters(str(item))][:3]
    code = "\n".join(str(beat.get("code") or "").strip().splitlines()[:3])[:160]
    heading = re.sub(r"\s+", " ", str(beat["heading"])).strip()[:60]
    keyword = str(beat.get("keyword") or "").strip().strip(".,!?:;")
    if keyword.lower() not in {word.strip(".,!?:;").lower() for word in heading.split()}:
        keyword = ""  # only a word the heading really has
    cleaned = {"heading": heading, "icons": icons, "code": code, "keyword": keyword}
    diagram = None if code else diagrams.validate(beat.get("diagram"), script)
    if diagram:
        cleaned["diagram"] = diagram
    elif beat.get("continues") is True and not code:  # adds to the board before (whiteboard.boards); its heading
        cleaned["continues"] = True  # is the item's label
    return cleaned


def _pen(draw: ImageDraw.ImageDraw, tip: tuple[float, float], scale: float) -> None:
    """A marker pen leaning right, its tip at `tip` (drawn shapes, no image asset)."""
    x, y = tip
    angle = math.radians(35)
    length, width = 260 * scale, 34 * scale
    dx, dy = math.cos(angle), -math.sin(angle)
    nx, ny = -dy, dx
    nib = [(x, y), (x + dx * 28 * scale + nx * width / 3, y + dy * 28 * scale + ny * width / 3),
           (x + dx * 28 * scale - nx * width / 3, y + dy * 28 * scale - ny * width / 3)]
    body_start = (x + dx * 28 * scale, y + dy * 28 * scale)
    body = [(body_start[0] + nx * width / 2, body_start[1] + ny * width / 2),
            (body_start[0] + dx * length + nx * width / 2, body_start[1] + dy * length + ny * width / 2),
            (body_start[0] + dx * length - nx * width / 2, body_start[1] + dy * length - ny * width / 2),
            (body_start[0] - nx * width / 2, body_start[1] - ny * width / 2)]
    draw.polygon(nib, fill=(70, 70, 76))
    draw.polygon(body, fill=(30, 30, 34))
    band = [(body_start[0] + dx * length * 0.15 + nx * width / 2, body_start[1] + dy * length * 0.15 + ny * width / 2),
            (body_start[0] + dx * length * 0.24 + nx * width / 2, body_start[1] + dy * length * 0.24 + ny * width / 2),
            (body_start[0] + dx * length * 0.24 - nx * width / 2, body_start[1] + dy * length * 0.24 - ny * width / 2),
            (body_start[0] + dx * length * 0.15 - nx * width / 2, body_start[1] + dy * length * 0.15 - ny * width / 2)]
    draw.polygon(band, fill=KEYWORD)


class Board:
    """Draws one beat at time t (seconds into the beat) on a canvas of `size`."""

    def __init__(self, size: tuple[int, int]):
        self.size = size
        self.scale = min(size) / 1080
        family = settings.caption_font
        self.heading_font = pil_font(family, round(96 * self.scale))
        mono = pil_font("DejaVu Sans Mono", round(58 * self.scale))
        self.code_font = mono or pil_font(family, round(54 * self.scale))
        self._icons: dict[tuple[str, int], Image.Image] = {}

    def icon(self, cluster: str, px: int) -> Image.Image | None:
        key = (cluster, px)
        if key not in self._icons:
            path = emoji.png(cluster, min(px, 220))
            self._icons[key] = Image.open(path).convert("RGBA").resize((px, px), Image.LANCZOS) if path else None
        return self._icons[key]

    def frame(self, beat: dict, t: float) -> Image.Image:
        width, height = self.size
        canvas = Image.new("RGB", self.size, BOARD)
        draw = ImageDraw.Draw(canvas)
        pen = None
        heading = beat["heading"]
        shown = heading[:max(0, min(len(heading), int(len(heading) * t / HEADING_SECONDS)))]
        box = draw.textbbox((0, 0), heading, font=self.heading_font)
        hx, hy = (width - (box[2] - box[0])) / 2, height * 0.13
        draw.text((hx, hy), shown, font=self.heading_font, fill=INK)
        if t < HEADING_SECONDS:
            end = draw.textbbox((hx, hy), shown or " ", font=self.heading_font)
            pen = (end[2], end[3])
        icons, code = beat["icons"], beat.get("code", "")
        px = round((340 if not code else 250) * self.scale)
        gap = round(110 * self.scale)
        row = len(icons) * px + max(0, len(icons) - 1) * gap
        top = height * (0.40 if not code else 0.31)
        for index, cluster in enumerate(icons):
            begin = HEADING_SECONDS + index * ICON_SECONDS
            share = min(1.0, max(0.0, (t - begin) / ICON_SECONDS))
            picture = self.icon(cluster, px)
            if share <= 0 or picture is None:
                continue
            x = round((width - row) / 2 + index * (px + gap))
            visible = picture.crop((0, 0, max(1, round(px * share)), px))
            canvas.paste(visible, (x, round(top)), visible)
            if share < 1:
                pen = (x + px * share, top + px * (0.35 + 0.3 * math.sin(share * 9)))
        if code:
            begin = HEADING_SECONDS + len(icons) * ICON_SECONDS
            share = min(1.0, max(0.0, (t - begin) / CODE_SECONDS))
            typed = code[:round(len(code) * share)]
            y = top + px + round(80 * self.scale)
            for line in typed.splitlines() or [""]:
                x = (width - max(draw.textlength(row, font=self.code_font) for row in code.splitlines())) / 2
                for token in re.split(r"(\s+)", line):
                    colour = KEYWORD if CODE_WORDS.fullmatch(token) else INK
                    draw.text((x, y), token, font=self.code_font, fill=colour)
                    x += draw.textlength(token, font=self.code_font)
                y += round(76 * self.scale)
            if 0 < share < 1:
                pen = (x, y - round(20 * self.scale))
        if pen:
            _pen(draw, pen, self.scale)
        return canvas


def render(beats: list[dict], spans: list[tuple[float, float]], output: Path, *, size=(1920, 1080)) -> None:
    """Frames for every beat over its narration span (fade between beats), piped to libx264."""
    board = Board(size)
    total = spans[-1][1]
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
               f"{size[0]}x{size[1]}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "18", "-pix_fmt", "yuv420p", str(output)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as encoder:
        try:
            previous = None
            for index in range(math.ceil(total * FPS)):
                now = index / FPS
                beat = next((i for i, (start, end) in enumerate(spans) if start <= now < end), len(spans) - 1)
                frame = board.frame(beats[beat], now - spans[beat][0])
                into = now - spans[beat][0]
                if beat and into < FADE and previous is not None:
                    frame = Image.blend(previous, frame, into / FADE)
                elif into >= FADE or not beat:
                    previous = None
                if beat + 1 < len(spans) and spans[beat + 1][0] - now <= 1 / FPS:
                    previous = frame
                encoder.stdin.write(frame.tobytes())
        finally:
            encoder.stdin.close()
        if encoder.wait(timeout=300):
            raise RuntimeError(encoder.stderr.read().decode(errors="replace")[-300:])


def narrate(text: str, voice: str, previous: str | None = None) -> dict:
    """Record the narration (with `previous`, only changed lines are re-recorded) →
    {preview_id, lines, spans, duration, wav}; beat k is shown over spans[k] (the first from 0)."""
    from ..models import ScriptNarrationRequest
    from . import script_short

    request = ScriptNarrationRequest(text=text, voice=voice, **({"previous_id": previous} if previous else {}))
    preview = script_short.preview(request)
    meta = script_short._preview_metadata(preview["id"])
    starts = [line["start"] for line in meta["lines"]]
    starts[0] = 0.0
    spans = list(zip(starts, [*starts[1:], meta["duration"]], strict=True))
    return {"preview_id": preview["id"], "lines": [line["text"] for line in meta["lines"]],
            "spans": [[round(a, 3), round(b, 3)] for a, b in spans], "duration": round(meta["duration"], 3),
            "wav": str(script_short.preview_file(preview["id"]))}


def finish(beats: list[dict], spans, voice_wav: Path, output: Path, *, landscape: bool = True, renderer=None,
           progress=None, cache: Path | None = None) -> dict:
    """Draw the beats (`renderer`, default the plain board; `cache` = per-section segments when the renderer takes
    it) and mux the levelled narration into `output` (written atomically: a failure keeps the old file)."""
    from ..files import atomic_output
    from . import script_short

    report = progress or (lambda stage, fraction: None)
    size = (1920, 1080) if landscape else (1080, 1920)
    spans = [tuple(span) for span in spans]
    drawn = {}
    with TemporaryDirectory() as folder:
        work = Path(folder)
        shutil.copyfile(voice_wav, work / "voice.wav")
        report("drawing", 0.35)
        if renderer is None:
            render(beats, spans, work / "board.mp4", size=size)
        else:
            extra = {"cache": cache} if cache is not None else {}
            drawn = renderer(beats, spans, work / "board.mp4", size=size,
                             progress=lambda share: report("drawing", 0.35 + 0.6 * share), **extra) or {}
        voice_file = script_short._level_voice(work)
        if settings.explainer_marker_sound and drawn.get("drawing"):
            from .whiteboard import marker_track

            marker_track(drawn["drawing"], spans[-1][1], work / "marker.wav")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(work / voice_file), "-i",
                            str(work / "marker.wav"), "-filter_complex",
                            "[0:a]aresample=48000[v];[1:a]aresample=48000[m];"
                            "[v][m]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.75:level=false",
                            "-c:a", "pcm_s16le", str(work / "voice-marker.wav")], check=True, capture_output=True,
                           timeout=300)
            voice_file = "voice-marker.wav"
        output.parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(output) as staged:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(work / "board.mp4"), "-i",
                            str(work / voice_file), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                            "-b:a", "160k", "-shortest", "-movflags", "+faststart", "-f", "mp4", str(staged)],
                           check=True, capture_output=True, timeout=300)
    return drawn


def make(text: str, voice: str, output: Path, llm, *, landscape: bool = True, renderer=None, progress=None,
         cache: Path | None = None) -> dict:
    """Narrate `text`, plan the beats, draw them and mux the levelled narration. progress(stage, fraction) when
    given. → summary dict (beats, lines, spans, preview_id, wav = the narration file to keep for later edits)."""
    report = progress or (lambda stage, fraction: None)
    report("narrating", 0.05)
    voice_take = narrate(text, voice)
    report("planning", 0.25)
    beats = plan(voice_take["lines"], llm)
    try:
        llm.unload()
    except Exception:
        pass
    finish(beats, voice_take["spans"], Path(voice_take["wav"]), output, landscape=landscape, renderer=renderer,
           progress=report, cache=cache)
    report("done", 1.0)
    return {"output": str(output), "seconds": round(voice_take["duration"], 2), "beats": beats,
            "lines": voice_take["lines"], "spans": voice_take["spans"],
            "preview_id": voice_take["preview_id"], "wav": voice_take["wav"]}


def main(argv=None) -> int:
    """python -m app.create.explainer script.txt --voice kokoro:af_heart --out data/explainers/x.mp4"""
    import argparse

    from ..pipeline.llm import OllamaClient

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("script", type=Path, help="narration text file (one beat per sentence)")
    parser.add_argument("--voice", default="kokoro:af_heart")
    parser.add_argument("--portrait", action="store_true", help="1080x1920 instead of 1920x1080")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    llm = OllamaClient(model=settings.story_model or None)
    try:
        result = make(args.script.read_text(encoding="utf-8"), args.voice, args.out, llm, landscape=not args.portrait)
    finally:
        llm.unload()
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
