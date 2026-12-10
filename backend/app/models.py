"""Pydantic schemas shared by the API, job store and pipeline."""
import math
import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class JobStatus(str, Enum):
    queued = "queued"
    running = "running"
    review = "review"  # waiting for you to approve clips (review mode)
    done = "done"
    failed = "failed"


class JobMode(str, Enum):
    review = "review"  # pause after clip selection so you can edit/approve
    auto = "auto"  # run everything end to end


class Stage(str, Enum):
    queued = "queued"
    downloading = "downloading"
    transcribing = "transcribing"
    selecting = "selecting"
    narrating = "narrating"
    writing = "writing"  # Content Studio: per-platform posts
    rendering = "rendering"
    done = "done"


class Word(BaseModel):
    start: float
    end: float
    word: str


class Segment(BaseModel):
    start: float
    end: float
    text: str
    words: list[Word] = []


class Post(BaseModel):
    """Ready-to-paste content for one platform."""
    platform: str  # x | instagram | youtube | linkedin
    angle: str  # creative angle key, e.g. "hot_take"
    angle_label: str = ""
    text: str  # final copy, ready to paste (X threads joined with ---)
    parts: list[str] = []  # X: individual posts; Instagram: carousel slide texts
    title: str | None = None  # YouTube title
    hashtags: list[str] = []
    carousel: list[str] = []  # Instagram carousel PNG filenames in the job folder
    extra: dict[str, str | list[str]] = {}  # yt tags, pinned comment, ig cover text …
    status: str = "draft"  # draft | approved | posted
    edited: bool = False  # you changed the text by hand
    posted_at: datetime | None = None  # set when marked posted (cleared if it goes back)
    url: str = ""  # link to the live post, pasted after posting (History links to it)
    language: str = ""  # the language it was written in ("Hinglish"); "" = before post languages


class CropKey(BaseModel):
    """A hand-set crop position (Shorts step → Adjust crop): from `t` on, the crop is centred on `x`."""
    t: float = Field(ge=0)  # SOURCE seconds (survives trims, like clip.removed)
    x: float = Field(ge=0, le=1)  # crop centre, 0..1 of the source width
    pan: bool = False  # glide here from the previous key (camera pan) instead of cutting at t


class SceneAnchor(BaseModel):
    source: float = Field(ge=0, allow_inf_nan=False)
    narration: float = Field(gt=0, allow_inf_nan=False)


class BrollPlacement(BaseModel):
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    revision: int = Field(ge=1)
    asset: str | None = Field(None, pattern=r"^[0-9a-f]{12}$")  # None identifies a legacy upload

    @field_validator("end")
    @classmethod
    def after_start(cls, end, info):
        if "start" in info.data and end - info.data["start"] < 0.2 - 1e-6:
            raise ValueError("B-roll needs at least 0.2 seconds")
        return end


class RenderOptions(BaseModel):
    """Per-clip overrides; None = use the global setting."""
    jumpcut: bool | None = None
    reframe: str | None = None  # auto | face | split | speaker | center | fit | manual (crop_keys)
    crop_keys: list[CropKey] | None = Field(None, max_length=200)  # reframe="manual": where the crop sits, over time
    caption_style: str | None = None  # karaoke | simple | none
    caption_preset: str | None = None  # classic | punch | clean | boxed | neon | custom (presets.py)
    caption_position: str | None = None  # bottom | middle
    zoom: bool | None = None  # punch-in on alternate jump-cut segments
    hook: bool | None = None  # show clip.hook as a title card for the first seconds
    follow: float | None = None  # follow THIS person: face centre x (0..1 of source width) picked in the UI
    watermark: bool | None = None  # brand kit logo in the corner (None = on when the kit has a logo)
    end_card: bool | None = None  # brand kit end card after the last word (None = the kit's setting)
    sfx: bool | None = None  # whoosh on cuts + pop on keywords (None = SFX_DEFAULT)
    music: str | None = None  # track in data/sounds/music ("" = none, None = MUSIC_DEFAULT)
    emoji: bool | None = None  # colour emoji above caption lines + the hook's emoji (None = CAPTION_EMOJI)
    aspects: list[Literal["4:5", "1:1"]] | None = None  # feed versions next to the 9:16 (None = EXTRA_ASPECTS)
    dub: bool | None = None  # Replace voice: the clip's dub track (dub.py) instead of the original speech
    dub_smart_max_seconds: float | None = Field(None, gt=0, le=86400)
    dub_pacing: Literal["source", "natural", "scene", "fixed", "smart"] = "source"
    dub_ambience: bool = False
    dub_ambience_level: float = Field(0.18, ge=0, le=0.5)
    dub_anchors: list[SceneAnchor] = Field(default_factory=list, max_length=24)
    broll: BrollPlacement | None = None  # legacy single placement
    brolls: list[BrollPlacement] = Field(default_factory=list, max_length=12)

    def cutaways(self) -> list[BrollPlacement]:
        return sorted([*([self.broll] if self.broll else []), *self.brolls], key=lambda item: item.start)

    @model_validator(mode="after")
    def valid_cutaways(self) -> "RenderOptions":
        items = self.cutaways()
        if len(items) > 12 or len({item.asset for item in items}) != len(items):
            raise ValueError("Use up to 12 distinct B-roll placements")
        if any(a.end > b.start + 1e-6 for a, b in zip(items, items[1:], strict=False)):
            raise ValueError("B-roll placements cannot overlap")
        return self

    @field_validator("dub_anchors")
    @classmethod
    def ordered_anchors(cls, anchors: list[SceneAnchor]) -> list[SceneAnchor]:
        ordered = sorted(anchors, key=lambda anchor: anchor.source)
        if any(b.source - a.source < 0.05 or b.narration - a.narration < 0.05
               for a, b in zip(ordered, ordered[1:], strict=False)):
            raise ValueError("Scene anchors must advance in both timelines and be at least 0.05 seconds apart")
        return ordered


class ExportPreviewRange(BaseModel):
    start: float = Field(0, ge=0, allow_inf_nan=False)
    length: float = Field(10, ge=0.5, le=10, allow_inf_nan=False)
    timing: Literal["current", "automatic"] = "current"  # automatic: the same short without manual scene anchors


class Insert(BaseModel):
    """A motion-graphics card burned into the short (inserts.py). stat_counter: a number counting up to `value`
    with a label, shown when the number is spoken. The number comes from the transcript (numbers.py), never a model."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8], pattern=r"^[0-9a-z]{1,16}$")
    template: Literal["stat_counter"] = "stat_counter"
    t: float = Field(ge=0)  # SOURCE second the number starts being said (custom: where you put it)
    spoken: str = Field("", max_length=80)  # the words as transcribed ("fifty percent")
    value: float
    decimals: int = Field(0, ge=0, le=3)
    prefix: str = Field("", max_length=4)  # ₹ $ € £
    suffix: str = Field("", max_length=12)  # % · x · K · M · " lakh" · " crore"
    grouping: Literal["western", "indian", "none"] = "western"
    label: str = Field("", max_length=40)
    position: Literal["auto", "upper", "lower"] = "auto"
    approved: bool = False  # only approved inserts are rendered
    custom: bool = False  # you added it (not tied to a spoken number)

    @field_validator("value")
    @classmethod
    def _finite(cls, v: float) -> float:
        if not math.isfinite(v) or abs(v) >= 1e15:
            raise ValueError("value must be a finite number")
        return v


class HookVariant(BaseModel):
    style: str  # hooks.STYLES key (question, bold_claim, …) or "other"
    title: str
    hook: str


class ReviewCheck(BaseModel):
    """One thing the clip judge checked (judge.py). source: rule = measured from the transcript, gemma = model."""
    key: str  # opening | ending | list | hook | faithful | value | clear
    ok: bool
    note: str = Field("", max_length=400)
    quote: str = Field("", max_length=200)  # words from the transcript that show it (checked to be there)
    source: Literal["rule", "gemma"] = "gemma"


class ClipFix(BaseModel):
    start: float
    end: float
    reason: str = Field("", max_length=300)


class ClipReview(BaseModel):
    """Clip judge verdict on the span start-end (a trim since makes it outdated; the UI offers to check again)."""
    verdict: Literal["ready", "trim", "needs_context", "reject"]
    checks: list[ReviewCheck] = []
    fix: ClipFix | None = None  # boundaries that fix the opening/ending issues (sentence-snapped, ≤ max clip)
    start: float
    end: float
    model: str | None = None
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    need_seconds: float | None = None  # the whole idea's length when it doesn't fit max_clip_seconds


class PlatformScore(BaseModel):
    model: int = Field(ge=1, le=10)  # the language model's fit for this platform
    why: str = Field("", max_length=200)


class PlatformFit(BaseModel):
    """Where this clip fits, as the language model judged the span start-end (fit.py; a trim makes it outdated)."""
    start: float
    end: float
    scores: dict[str, PlatformScore] = {}
    model: str | None = None
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FitRequest(BaseModel):
    clips: list[int] = Field(default_factory=list, max_length=20)  # [] = the approved clips (else all)


class Clip(BaseModel):
    index: int = 0
    start: float
    end: float
    title: str
    hook: str
    brand_rev: int = -1  # BrandKit.rev it was rendered with (-1 = no kit in use)
    score: int = Field(ge=1, le=10)
    relevance: int | None = None  # 1-10 how on-topic (only when the job has a topic)
    keywords: list[str] = []  # Gemma-picked words highlighted in captions
    file: str | None = None  # filename inside the job folder once rendered
    cut_seconds: float = 0.0  # silence/filler removed by jump cuts
    out_duration: float | None = None  # final length after cuts
    reframe: str = "center"  # face | split | speaker | center | fit | none — how the crop was chosen
    fit_seconds: float = 0.0  # source seconds shown whole over a blurred copy (shots with no face)
    content: dict[str, Post] = {}  # platform -> generated post
    approved: bool = True  # chosen for rendering (review step)
    custom: bool = False  # added by you from the transcript
    removed: list[tuple[float, float]] = []  # words you struck in the transcript (SOURCE seconds) → cut out
    review: ClipReview | None = None  # clip judge (judge.py): verdict, checks, suggested fix
    fit: PlatformFit | None = None  # where it fits per platform, model part (fit.py; rules are live)
    variants: list[HookVariant] = []  # alternative title + hook pairs to choose from (Pick step)
    cover: str | None = None  # short_N.cover.jpg once made (reel cover / thumbnail)
    cover_text: str = ""  # text printed on the cover ("" = Instagram cover_text, else the hook)
    cover_t: float | None = None  # SOURCE second of the cover frame (None = best frame, picked automatically)
    cover_version: int = 0  # bumps on every cover render (cache-busting)
    cover_style: str | None = None  # cutout | frame; None = settings.cover_style
    cover_cutout: bool = False  # the cover really is a cutout (a "cutout" cover with no person falls back to frame)
    quote: str = ""  # quote card text: a line said in the clip ("" = picked automatically)
    quote_custom: bool = False  # you wrote the quote: kept as is (a picked one is re-picked if a trim drops it)
    quote_cards: list[str] = []  # short_N.quote.png (1:1), short_N.quote45.png (4:5) once made
    quote_version: int = 0  # bumps on every quote card render (cache-busting)
    inserts: list[Insert] = Field([], max_length=8)  # stat cards etc. (only approved ones are burned in)
    inserts_checked: bool = False  # cards already suggested (produce doesn't ask Gemma again)
    visual: str = ""  # no-speech clips: what the vision model saw on screen (feeds the posts instead of speech)
    options: RenderOptions = RenderOptions()
    stale: bool = False  # edited after rendering -> needs re-render
    formats: list[str] = []  # feed versions rendered with it: "4:5" → short_N.45.mp4, "1:1" → short_N.11.mp4
    version: int = 0  # bumps on every render (cache-busting in the UI)
    render_error: str | None = None
    checks: dict | None = None  # autopilot checks of the rendered short (autopilot.check_short); None = not checked

    @property
    def duration(self) -> float:
        return self.end - self.start


Purpose = Literal["create", "learn"]  # create = shorts + posts; learn = study notes (learn.py)
WhisperChoice = Literal["small", "large-v3-turbo"]


PostLanguage = Literal["auto", "english", "hinglish", "hindi"]  # post_language.py; auto = what Whisper heard


class JobCreate(BaseModel):
    url: str
    purpose: Purpose = "create"
    num_clips: int = Field(default=5, ge=1, le=20)
    mode: JobMode = JobMode.review
    topic: str = Field(default="", max_length=200)  # optional: only moments about this ("salary negotiation")
    hinglish: bool | None = None  # Hindi speech → Latin letters; None = settings.hinglish_default
    post_language: PostLanguage = "auto"
    whisper_model: WhisperChoice | None = None
    title: str = Field(default="", max_length=300)  # known up front (Find videos) → shown before the download
    channel: str = Field(default="", max_length=200)


class VideoInfo(BaseModel):
    title: str = Field(default="", max_length=300)
    channel: str = Field(default="", max_length=200)


class BatchCreate(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=50)  # one job each, same settings, queued in this order
    info: dict[str, VideoInfo] = {}  # url -> title/channel already known from the list (optional)
    num_clips: int = Field(default=5, ge=1, le=20)
    mode: JobMode = JobMode.review
    topic: str = Field(default="", max_length=200)
    hinglish: bool | None = None
    post_language: PostLanguage = "auto"
    whisper_model: WhisperChoice | None = None


class BatchLinks(BaseModel):
    text: str = Field(min_length=1, max_length=20000)  # pasted links: videos, playlists, channels


class PostLanguageChoice(BaseModel):
    language: PostLanguage


class ScriptChoice(BaseModel):
    hinglish: bool  # True: transcript in Latin letters; False: back to Whisper's Devanagari


class Retry(BaseModel):
    topic: str | None = Field(default=None, max_length=200)  # change the topic ("" = none); None = keep it


class ClipEdit(BaseModel):
    start: float | None = None
    end: float | None = None
    title: str | None = None
    hook: str | None = None
    keywords: list[str] | None = None
    approved: bool | None = None
    removed: list[tuple[float, float]] | None = None  # struck word ranges, replaces the list ([] restores all)
    inserts: list[Insert] | None = Field(None, max_length=8)  # replaces the list
    options: RenderOptions | None = None


class CoverEdit(BaseModel):
    text: str | None = Field(default=None, max_length=80)  # None = keep
    style: str | None = None  # cutout | frame; None = keep
    t: float | None = None  # source second of the frame; None = keep
    auto: bool = False  # forget the chosen frame and pick the best one again


class QuoteEdit(BaseModel):
    text: str | None = Field(default=None, max_length=300)  # None = keep, "" = pick a line automatically again


class SmartTopic(BaseModel):
    topic: str = Field(min_length=1, max_length=120)


class SmartJudge(BaseModel):
    id: str = Field(pattern=r"^[\w-]{11}$")  # YouTube video id
    topic: str = Field(min_length=1, max_length=120)


class ClipAdd(BaseModel):
    start: float
    end: float
    title: str = "My clip"
    hook: str = ""


class PostEdit(BaseModel):
    text: str | None = None
    title: str | None = None
    parts: list[str] | None = None
    status: str | None = None  # draft | approved | posted
    url: str | None = Field(default=None, max_length=500)  # link to the live post ("" clears it)


class NarrationItem(BaseModel):
    status: Literal["queued", "running", "ready", "failed"] = "queued"
    progress: float = 0.0
    message: str = ""


class NarrationDuration(BaseModel):
    smart_max_seconds: float | None = Field(None, gt=0, le=86400)
    pacing: Literal["source", "natural", "scene", "fixed", "smart"] = "source"


class NarrationOptions(NarrationDuration):
    ambience: bool = False
    ambience_level: float = Field(0.18, ge=0, le=0.5)


class NarrationBatchOptions(NarrationOptions):
    duration_overrides: dict[int, NarrationDuration] = Field(default_factory=dict, max_length=30)

    def duration_for(self, index: int) -> NarrationDuration:
        return self.duration_overrides.get(index, self)


class NarrationBatch(NarrationBatchOptions):
    items: dict[int, NarrationItem]
    restore: JobStatus

    def fail_pending(self, message: str) -> "NarrationBatch":
        items = {index: NarrationItem(status="failed", message=message)
                 if item.status in ("queued", "running") else item for index, item in self.items.items()}
        return self.model_copy(update={"items": items})


class NarrationQueue(NarrationBatchOptions):
    clips: list[int] = Field(min_length=1, max_length=30)


class Job(BaseModel):
    id: str
    source: str  # URL or uploaded filename
    title: str = ""  # the video's title (from the batch/Find list, else meta.json once downloaded); "" = not known yet
    channel: str = ""
    source_archived: bool = False  # source.mp4 removed to save space (source_archive.py); restored on demand
    num_clips: int = 5
    mode: JobMode = JobMode.review
    topic: str = ""  # steers clip selection (highlights.FOCUS); "" = best moments on any subject
    hinglish: bool = False  # Hindi (Devanagari) transcript converted to Latin letters (app/clips/hinglish.py)
    post_language: PostLanguage = "auto"  # language of the posts (post_language.py)
    whisper_model: WhisperChoice | None = None  # source transcription only; None uses the server default
    purpose: Purpose = "create"
    learn: bool = False  # study notes made (learn.json) — any job can have them
    status: JobStatus = JobStatus.queued
    stage: Stage = Stage.queued
    progress: float = 0.0  # 0..1 within the current stage
    message: str = ""
    error: str | None = None
    stopped: bool = False  # the last task was stopped by you (Stop): error says so, nothing needs fixing
    download_failure: Literal["rate_limit", "access", "downloader", "network"] | None = None
    clips: list[Clip] = []
    narration: NarrationBatch | None = None
    autopilot: dict | None = None  # auto mode: what it chose, trimmed, fixed and left for you (autopilot.json)
    timings: dict | None = None  # where each task's time went: {kind: {total_s, phases, ...}} (timings.json)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BrandKit(BaseModel):
    """Your look on every short (data/brand_kit.json, all jobs): logo watermark, end card, brand colour."""
    enabled: bool = True
    logo: bool = False  # data/brand/logo.png uploaded (POST /api/brand-kit/logo)
    position: str = Field(default="top-left", pattern=r"^top-(left|right)$")  # bottom corners: platform buttons
    size: int = Field(default=14, ge=6, le=35)  # logo width, % of the 1080 px frame
    opacity: float = Field(default=0.85, ge=0.2, le=1.0)
    end_card: bool = True
    end_seconds: float = Field(default=2.0, ge=1.0, le=4.0)
    end_text: str = Field(default="Follow for more", max_length=60)
    handle: str = Field(default="", max_length=40)  # "" = BRAND_HANDLE from .env
    accent: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$")  # "" = CAROUSEL_ACCENT from .env
    accent_captions: bool = False  # karaoke active word in the brand colour
    rev: int = 0  # bumped when anything burned into a short changes (shorts made with an older rev → "re-render")


class BrandVoice(BaseModel):
    """Your own writing, used as few-shot examples so posts sound like you (data/brand_voice.json, all jobs)."""
    enabled: bool = True
    notes: str = ""  # free-form voice notes ("lowercase, no emojis, Hinglish ok"); replaces CONTENT_VOICE
    examples: dict[str, list[str]] = {}  # platform -> your best posts on that platform


class AngleRequest(BaseModel):
    angle: str | None = Field(None, max_length=40)  # a content.ANGLES key; unknown → the variety engine picks


class PlatformAudience(BaseModel):
    """Who you reach on one platform (audience.py): used by the fit scores and the post prompts."""
    active: bool = True  # you post here; off = no posts written for it, its fit shown greyed
    who: str = Field("", max_length=300)  # "hiring managers and recruiters in tech"
    wants: str = Field("", max_length=300)  # what they come for: "practical interview advice"
    notes: str = Field("", max_length=300)  # tone / language / avoid: "Hinglish ok, no slang"


class Audiences(BaseModel):
    platforms: dict[str, PlatformAudience] = {}


class WordEdit(BaseModel):
    seg: int
    i: int
    word: str


class ReplaceWords(BaseModel):
    find: str
    replace: str
    dry_run: bool = False
    remember: bool = False  # also add the replacement to the vocabulary for future transcripts


class Vocabulary(BaseModel):
    terms: list[str] = []


class VoiceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    consent: bool = False  # it's your voice, or its owner agreed to it being cloned


class VoiceUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    description: str | None = Field(None, max_length=300)
    language: str | None = None


class RecordingEdit(BaseModel):
    text: str | None = Field(None, max_length=600)  # what is said in it (fix Whisper's transcript)
    style: str | None = None
    use: bool | None = None  # include in the voice


class VoiceBuild(BaseModel):
    style: str = ""  # prefer a recording tagged with this style as the delivery reference
    sample_text: str = Field("", max_length=300)  # the test sentence for this version ("" = TTS_SAMPLE_TEXT)


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: str = Field("", max_length=20)  # "" = the voice's / TTS_LANGUAGE
    version: int | None = None  # None = the newest


class CompareRequest(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    versions: list[int] = Field(min_length=2, max_length=3)
    language: str = Field("", max_length=20)


class Chapter(BaseModel):
    t: float  # SOURCE seconds — a real transcript time
    title: str = Field(max_length=100)


class Concept(BaseModel):
    name: str = Field(max_length=80)
    explanation: str = Field(max_length=600)
    t: float  # where it's explained


class StudyNote(BaseModel):
    t: float
    title: str = Field(max_length=120)
    note: str = Field(max_length=600)


class QuizQuestion(BaseModel):
    q: str = Field(max_length=300)
    choices: list[str] = Field(min_length=2, max_length=5)
    answer: int = Field(ge=0)  # index into choices
    explain: str = Field("", max_length=400)
    t: float  # where the video answers it


class LearnNotes(BaseModel):
    """Learning mode (learn.py): what a video teaches, every point tied to where it's said."""
    title: str = ""
    summary: str = ""
    chapters: list[Chapter] = []
    concepts: list[Concept] = []
    notes: list[StudyNote] = []
    quiz: list[QuizQuestion] = []
    hands_on: list[str] = []  # exercises to try it yourself
    next_steps: list[str] = []  # what to learn next
    language: str | None = None
    model: str | None = None
    made_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PronunciationAlias(BaseModel):
    written: str = Field(min_length=1, max_length=120)
    spoken: str = Field(min_length=1, max_length=200)
    voice: str = Field("", max_length=40)

    @field_validator("written", "spoken", mode="before")
    @classmethod
    def normalize_alias(cls, value):
        return " ".join(value.split()) if isinstance(value, str) else value


class PronunciationDictionary(BaseModel):
    aliases: list[PronunciationAlias] = Field(default_factory=list, max_length=250)

    @model_validator(mode="after")
    def unique_aliases(self):
        if len({(a.voice, a.written.casefold()) for a in self.aliases}) != len(self.aliases):
            raise ValueError("Use one pronunciation per term and voice")
        return self


class DubLine(BaseModel):
    """One sentence of a clip's dialogue: the original (SOURCE times) and what the chosen voice says instead."""
    i: int
    speaker: str = Field("", max_length=40)
    voice_override: str = Field("", max_length=40)
    spoken: str | None = None  # actual TTS input when pronunciation differs from caption text
    heard_text: str | None = None  # raw Whisper transcript before caption alignment
    start: float  # SOURCE seconds — where the original sentence starts (the new one starts here too)
    end: float
    original: str = Field(max_length=2000)
    text: str = Field(max_length=2000)  # what to say ("" = silence in its place)
    file: str | None = None  # dub_N_i_<hash>.wav, the generated speech for `said`
    said: str | None = None  # the text `file` was made from (≠ text → regenerate)
    voice: str | None = None  # voice/version it was made with ("id@v3")
    seconds: float | None = None  # length of the generated speech
    words: list[Word] = []  # its words, timed relative to the generated file (Whisper), for captions
    fit: Literal["ok", "stretched", "too_long"] | None = None
    rate: float | None = None  # speed-up applied to fit the slot (1 = none)
    at: float | None = None  # clip-relative start where the layout put it (≠ original when borrowing time)
    over: float | None = None  # seconds cut off a too_long line (how much to shorten it)


class DubScript(BaseModel):
    """Replace voice for one clip (dub_N.json): which voice speaks, and each sentence's new text."""
    clip: int
    voice: str = ""
    version: int | None = None  # None = the voice's newest version
    lines: list[DubLine] = []
    speaker_voices: dict[str, str] = Field(default_factory=dict, max_length=30)
    track: str | None = None  # dub_N.wav once assembled (clip-relative, clip length)
    track_version: int = 0  # bumps on every assembly (cache-busting)
    span: tuple[float, float] | None = None  # the clip's start/end the track was laid out for
    smart_max_seconds: float | None = Field(None, gt=0, le=86400)
    pacing: Literal["source", "natural", "scene", "fixed", "smart"] = "source"
    track_duration: float | None = None


class DubEdit(BaseModel):
    voice: str | None = Field(None, max_length=40)
    version: int | None = None
    texts: dict[int, str] = {}  # line i → new text ("" = silence there)
    speakers: dict[int, str] = Field(default_factory=dict, max_length=200)
    expected_speakers: dict[int, str] = Field(default_factory=dict, max_length=200)
    line_voices: dict[int, str] = Field(default_factory=dict, max_length=200)
    speaker_voices: dict[str, str] = Field(default_factory=dict, max_length=30)
    expected_texts: dict[int, str] = {}  # guard acceptance of an earlier suggestion
    reset: bool = False  # start again from the clip's current sentences


class DubGenerate(BaseModel):
    lines: list[int] | None = None  # None = every line that needs it; else regenerate just these
    activate: bool = False


class VoiceConvert(BaseModel):
    """Re-voice by voice conversion: a Voice Library voice (+ version) or a Kokoro preset ("kokoro:af_heart")."""
    voice: str = Field(min_length=1, max_length=80)
    version: int | None = Field(None, ge=1)


class SentencePickup(BaseModel):
    expected_text: str = Field(min_length=1, max_length=2000)


class SentencePickups(BaseModel):
    expected_texts: dict[int, str] = Field(min_length=1, max_length=20)


StudioAspect = Literal["portrait", "landscape"]


class ScriptNarrationRequest(BaseModel):
    aspect: StudioAspect = "portrait"
    previous_id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    text: str = Field(min_length=1, max_length=4800)
    voice: str = Field(min_length=1, max_length=40)
    version: int | None = Field(None, ge=1)
    # Dialogue: another voice for script line i (Kokoro preset or saved voice, newest version), and seconds of
    # silence before line i (0 = lead-in). Keys outside the script are ignored, so edits never break a request.
    line_voices: dict[int, str] = Field(default_factory=dict, max_length=300)
    pauses: dict[int, float] = Field(default_factory=dict, max_length=300)

    @field_validator("line_voices")
    @classmethod
    def _line_voices(cls, value: dict[int, str]) -> dict[int, str]:
        if any(index < 0 or not 1 <= len(name) <= 40 for index, name in value.items()):
            raise ValueError("Assign voices to script lines by their position")
        return value

    @field_validator("pauses")
    @classmethod
    def _pauses(cls, value: dict[int, float]) -> dict[int, float]:
        if any(index < 0 or not 0 <= seconds <= 5 or not math.isfinite(seconds) for index, seconds in value.items()):
            raise ValueError("Pauses must be between 0 and 5 seconds")
        return {index: round(seconds, 2) for index, seconds in value.items() if seconds > 0}


class RestoreScriptTake(ScriptNarrationRequest):
    take_preview_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    take_line: int = Field(ge=0)


class ScriptBrollPlanRequest(BaseModel):
    preview_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    assets: list[str] = Field(min_length=1, max_length=6)


class ScriptBrief(BaseModel):
    aspect: StudioAspect = "portrait"
    brief: str = Field(min_length=1, max_length=1600)
    source_notes: str = Field("", max_length=3000)


class StudioLineEdit(BaseModel):
    text: str = Field(min_length=1, max_length=4800)
    line: int = Field(ge=0)
    replacement: str = Field(min_length=1, max_length=240)


class StudioPublishOptions(BaseModel):
    title: str = Field("", max_length=100)
    description: str = Field("", max_length=3500)
    cover_text: str = Field("", max_length=100)
    cover_time: float = Field(0, ge=0, le=240)
    cover_style: Literal["auto", "bottom", "cutout", "left", "clean"] = "auto"  # cover.STYLES; auto = per shape
    sources: str = Field("", max_length=1000)


class ThumbnailRequest(BaseModel):
    """Thumbnail choices from the current full cut (cut_token) or a finished export (export)."""
    cut_token: str | None = Field(None, pattern=r"^[0-9a-f]{16,64}$")
    export: str | None = Field(None, pattern=r"^[0-9a-f]{10}$")
    text: str = Field("", max_length=100)


class ThumbnailChoice(BaseModel):
    """A finished export's thumbnail, chosen again (the package zip is rebuilt)."""
    cover_time: float = Field(0, ge=0, le=240)
    cover_style: Literal["auto", "bottom", "cutout", "left", "clean"] = "auto"
    cover_text: str = Field("", max_length=100)


class ToShortsRequest(BaseModel):
    """A landscape Studio export → a video job (Shorts workflow) with its script, chapters and source credits."""
    num_clips: int = Field(3, ge=1, le=10)
    mode: JobMode = JobMode.review


class StudioPublishRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4800)
    title: str = Field("", max_length=120)
    source_notes: str = Field("", max_length=3000)


class StoryboardRequest(BaseModel):
    aspect: StudioAspect = "portrait"
    text: str = Field(min_length=1, max_length=4800)
    count: int = Field(3, ge=1, le=6)


class FaceRef(BaseModel):
    """One character's face in a multi-person still, in screen order left to right (visuals._refine_faces)."""
    portrait: str = Field(pattern=r"^[0-9a-f]{32}$")
    prompt: str = Field("", max_length=600)


class VisualPrompt(BaseModel):
    aspect: StudioAspect = "portrait"
    reference_image: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    identity_image: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")  # a cast portrait for the face adapter
    outfit_image: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")  # the character cut out on grey (outfit adapter)
    denoise: float | None = Field(None, ge=0.1, le=1.0)  # img2img strength from reference_image (None = 0.65)
    pose_image: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")  # an OpenPose skeleton (poses.py): SDXL follows it
    pose_strength: float = Field(0.9, ge=0.1, le=1.5)
    model: Literal["sdxl", "flux"] | None = None  # None = settings.image_model
    upscale: bool | None = None  # None = settings.image_upscale
    faces: list[FaceRef] = Field(default_factory=list, max_length=4)  # per-face identity pass, left to right
    prompt: str = Field(min_length=1, max_length=1000)
    seed: int | None = Field(None, ge=0, le=2**32 - 1)


class VisualBatch(BaseModel):
    images: list[VisualPrompt] = Field(min_length=1, max_length=6)


SceneMotion = Literal["pan-zoom", "push", "pan", "still", "parallax", "ai-motion"]


class SaveVisual(BaseModel):
    aspect: StudioAspect = "portrait"
    motion: bool | SceneMotion = True
    prompt: str = Field("", max_length=1000)  # ai-motion: what the shot shows (the scene's image prompt)
    seconds: float = Field(3.0, ge=1.0, le=6.0)  # ai-motion: clip length (longer scenes hold the last frame)


ShotKind = Literal["establishing", "wide", "two_shot", "over_shoulder", "close_up", "reaction", "insert"]
ShotLook = Literal["camera", "screen_left", "screen_right"]
ShotRender = Literal["still", "pan_zoom", "ltx", "footage", "lip_sync"]


class Shot(BaseModel):
    """What one scene shows: framing, who is in it, who speaks, where they look, and what renders it.
    Cast ids come from the cast bible (app/create/cast.py); shots.py turns this into prompts and QA inputs."""
    kind: ShotKind = "insert"
    cast: list[str] = Field(default_factory=list, max_length=4)
    speaker: str | None = Field(None, max_length=40)
    look: ShotLook | None = None
    location: str = Field("", max_length=200)
    action: str = Field("", max_length=600)
    render: ShotRender = "still"
    reference_image: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")  # approved keyframe for identity QA
    sounds: list[Annotated[str, Field(pattern=r"^[a-z_]{2,30}$")]] = Field(default_factory=list, max_length=3)
    # action sounds added by hand in the story editor (foley.CUES names; foley.py places and mixes them)
    expressions: dict[str, Annotated[str, Field(pattern=r"^[a-z_]{2,20}$")]] = Field(default_factory=dict)
    # cast id → face it makes in this shot (expressions.PRESETS name), warped onto the still before motion
    props: list[Annotated[str, Field(min_length=2, max_length=60)]] = Field(default_factory=list, max_length=2)
    # objects the shot must show ("a lopsided birthday cake"): one cut-out per phrase per story (composite.py)
    held: dict[str, Annotated[str, Field(min_length=2, max_length=60)]] = Field(default_factory=dict)
    # cast id → the prop (one of props) that character holds: placed in front of their body (looks.held)
    states: dict[str, Annotated[str, Field(pattern=r"^[a-z_]{2,20}(:(face|body))?$")]] = Field(default_factory=dict)
    # cast id → how the story changed their look, "flour:face", "wet:body" (looks.STATES), drawn on the cut-out

    @model_validator(mode="after")
    def _speaker_in_shot(self):
        if len(set(self.cast)) != len(self.cast):
            raise ValueError("List each character once per shot")
        # coverage re-plans shots: a look or a held prop of someone no longer in the shot is dropped, not an error
        self.held = {ident: prop for ident, prop in self.held.items() if ident in self.cast and prop in self.props}
        self.states = {ident: state for ident, state in self.states.items() if ident in self.cast}
        if any(ident not in self.cast for ident in self.expressions):
            raise ValueError("An expression must belong to a character in the shot")
        if self.speaker is not None and self.speaker not in self.cast:
            raise ValueError("The speaker must be one of the characters in the shot")
        return self


class StoryJobRequest(BaseModel):
    brief: str = Field(min_length=1, max_length=1200)
    cast: list[str] = Field(min_length=1, max_length=4)
    motion: Literal["ltx", "wan", "parallax", "push", "pan-zoom", "auto"] = "ltx"
    music: bool = True
    expressive: bool = False
    template: str = Field("dialogue", pattern=r"^[a-z0-9_-]{1,40}$")
    series: str | None = Field(None, pattern=r"^[a-f0-9]{10}$")
    talking: Literal["auto", "s2v", "key", "mouth"] = "auto"
    seconds: int | None = Field(None, ge=10, le=45)  # target length (else the brief's, else STORY_SECONDS)
    draft: bool = False  # quick draft first (camera moves + painted mouths); "final" edit renders S2V/LTX
    quality: Literal["fast", "balanced", "best"] | None = None  # story_job.PRESETS; set = overrides the three above


class CharacterDescription(BaseModel):
    """A new design character from words (Character Studio), or a person's edited description."""
    name: str = Field("", max_length=40)
    description: str = Field(min_length=10, max_length=350)
    voice: str = Field("kokoro:af_heart", max_length=40)
    height: float = Field(1.0, gt=0.1, le=1.5)
    style: str = Field("animated3d", max_length=20)  # a cast_starter "styles" key (Character Studio style chips)


class CastTheme(BaseModel):
    """Make a cast: the theme the story model suggests characters for."""
    theme: str = Field(min_length=3, max_length=120)
    count: int = Field(4, ge=2, le=6)
    hindi: bool = False  # Hindi Kokoro voices


class CastPerson(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=10, max_length=350)
    voice: str = Field("kokoro:af_heart", max_length=40)
    height: float = Field(1.0, gt=0.1, le=1.5)
    role: str = Field("", max_length=60)


class CastMake(BaseModel):
    """The edited suggestions: takes for each, in one style."""
    people: list[CastPerson] = Field(min_length=1, max_length=6)
    style: str = Field("animated3d", max_length=20)


class CharacterChoice(BaseModel):
    """The picked take on the likeness dial becomes the person's design character."""
    variant: int = Field(ge=0, le=2)
    name: str = Field("", max_length=40)
    voice: str = Field("kokoro:af_heart", max_length=40)
    height: float = Field(1.0, gt=0.1, le=1.5)


class CharacterEdit(BaseModel):
    """Change a character in place (Character Studio): no redraw."""
    name: str | None = Field(None, max_length=40)
    voice: str | None = Field(None, max_length=40)
    height: float | None = Field(None, gt=0.1, le=1.5)


class CharacterOutfit(BaseModel):
    outfit: str = Field(min_length=3, max_length=120)


class CharacterPoses(BaseModel):
    names: list[str] = Field(default_factory=list, max_length=12)  # empty = every pose


class CharacterTakePick(BaseModel):
    take: int = Field(ge=0, le=5)


class CharacterTestClip(BaseModel):
    line: str = Field("", max_length=160)  # what the character says in the talking test clip


class CharacterExpressions(BaseModel):
    # which expressions to (re)make; [] = all of them
    names: list[Annotated[str, Field(pattern=r"^[a-z_]{2,20}$")]] = Field(default_factory=list, max_length=12)
    strength: float = Field(1.0, ge=0.5, le=1.5)


class ExplainerScriptRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)


class ExplainerRequest(BaseModel):
    """A hand-drawn whiteboard explainer: one narration sentence per beat (whiteboard.py)."""
    text: str = Field(min_length=10, max_length=2000)
    voice: str = Field("kokoro:af_heart", max_length=40)
    landscape: bool = True
    title: str = Field("", max_length=80)


class ExplainerEditRequest(BaseModel):
    """One section of a finished explainer (explainer_jobs.apply_edit). Unset fields stay; diagram null = remove it."""
    section: int = Field(ge=0, le=40)
    line: str | None = Field(None, max_length=240)
    heading: str | None = Field(None, max_length=60)
    keyword: str | None = Field(None, max_length=30)
    icons: list[str] | None = Field(None, max_length=3)
    code: str | None = Field(None, max_length=160)
    diagram: dict | None = None


class SeriesRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    logline: str = Field("", max_length=400)
    cast: list[str] = Field(min_length=1, max_length=4)
    template: str = Field("dialogue", pattern=r"^[a-z0-9_-]{1,40}$")


class StoryEditRequest(BaseModel):
    """One change to a finished story (story_job.edit)."""
    op: Literal["line", "remove_line", "regenerate", "shot", "cut", "delete", "add", "sound", "expression",
                "talking", "final", "captions", "preview_motion", "accept_motion", "discard_motion", "pin_motion"]
    shot: int | None = Field(None, ge=0, le=40)
    line: int | None = Field(None, ge=0, le=60)
    text: str | None = Field(None, max_length=240)
    kind: ShotKind | None = None
    look: ShotLook | None = None
    action: str | None = Field(None, max_length=600)
    props: list[Annotated[str, Field(min_length=2, max_length=60)]] | None = Field(None, max_length=2)  # shot
    held: dict[str, Annotated[str, Field(min_length=2, max_length=60)]] | None = None  # shot: cast id → its prop
    states: dict[str, Annotated[str, Field(pattern=r"^[a-z_]{2,20}(:(face|body))?$")]] | None = None  # shot: flour…
    what: Literal["image", "motion"] = "image"
    take: str | None = Field(None, pattern=r"^[a-f0-9]{12}$")
    cue: str | None = Field(None, pattern=r"^[a-z_]{2,30}$")  # sound: which action sound of the shot
    on: bool | None = None  # sound: switch it on or off
    cast: str | None = Field(None, pattern=r"^[\w\-]{1,40}$")  # expression: whose face
    name: str | None = Field(None, max_length=30)  # expression: which one ("" = the design's own)
    mode: Literal["s2v", "key", "mouth"] | None = None  # talking: how speaking shots move their lips
    script: Literal["latin", "as_written"] | None = None  # captions: Hindi lines as Hinglish or in Devanagari


class StoryScheduleRequest(BaseModel):
    """Run one edit of a finished story later ("Make the final version tonight")."""
    change: StoryEditRequest
    at: float  # epoch seconds, within three days


class StoryRequest(BaseModel):
    brief: str = Field(min_length=1, max_length=1200)
    cast: list[str] = Field(min_length=1, max_length=4)
    seconds: int | None = Field(None, ge=10, le=45)  # target length (else the brief's, else STORY_SECONDS)


class StoryboardScene(BaseModel):
    line: int = Field(ge=0)
    prompt: str = Field(max_length=600)
    image_id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    text: str = Field("", max_length=4800)
    asset_id: str | None = Field(None, pattern=r"^[0-9a-f]{24}$")
    motion: SceneMotion | None = None
    shot: Shot | None = None  # None = an older draft: one untyped scene


CastKind = Literal["human", "animated"]


class CastMember(BaseModel):
    """A recurring character (cast bible). `description` = stable traits injected into every shot prompt that
    features them; `images` = generated reference ids (first = portrait, second = full body)."""
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    name: str = Field(min_length=1, max_length=40)
    kind: CastKind = "human"
    style: str = Field("photo", max_length=300)  # a key of the starter styles, or a style prompt of your own
    description: str = Field(min_length=1, max_length=350)
    voice: str = Field("", max_length=40)  # kokoro:<preset> or a Voice Library id
    seed: int = Field(0, ge=0, le=2**32 - 1)
    images: list[str] = Field(default_factory=list, max_length=6)
    starter: bool = False  # from app/cast_starter.json (edits are saved as your own copy)
    design: bool = False  # animated: one design sheet, composited into every shot (composite.py), never redrawn
    height: float = Field(1.0, gt=0.1, le=1.5)  # design characters side by side: 1 = a grown-up, a red panda ~0.55
    mouth: list[float] | None = Field(None, min_length=3, max_length=3)  # design: [x, y, width] on the portrait


class ThemeAsset(BaseModel):
    theme: str = Field(min_length=1, max_length=80)
    kind: Literal["image", "music", "video"]
    asset: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=600)


class ThemeMatchRequest(BaseModel):
    theme: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=4800)
    reference: str = Field("", max_length=350)
    scenes: list[StoryboardScene] = Field(min_length=1, max_length=6)


class ScriptMusicSuggestion(BaseModel):
    text: str = Field(min_length=1, max_length=1200)


class ScriptMusicGeneration(BaseModel):
    prompt: str = Field(min_length=1, max_length=480)
    duration: int = Field(20, ge=10, le=30)


class ScriptMusicPreview(BaseModel):
    preview_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    music: str = Field(min_length=1, max_length=255)
    music_gain_db: float = Field(0, ge=-18, le=6)


class ScriptGraphic(BaseModel):
    kind: Literal["label", "arrow", "highlight"]
    line: int = Field(ge=0)
    duration: float = Field(2.5, ge=0.5, le=8)
    text: str = Field("", max_length=60)
    horizontal: Literal["left", "center", "right"] = "center"
    vertical: Literal["top", "middle", "bottom"] = "top"
    direction: Literal["left", "right", "up", "down"] = "right"


class ScriptCaptionOptions(BaseModel):
    graphics: list[ScriptGraphic] = Field(default_factory=list, max_length=12)
    music: str = Field("", max_length=255)
    music_gain_db: float = Field(0, ge=-18, le=6)
    caption_style: Literal["karaoke", "simple", "none"] = "simple"
    caption_preset: str | None = Field(None, max_length=80)
    caption_position: Literal["bottom", "middle"] | None = None
    # "latin": Devanagari caption words shown as Hinglish ("अरे बेटा" → "are beta"); the voice still reads Devanagari
    caption_script: Literal["as_written", "latin"] = "as_written"
    # with "latin": English words written in Devanagari → their spelling ("स्टार्टअप" → "startup"; story.to_hindi)
    caption_spellings: dict[Annotated[str, Field(max_length=40)], Annotated[str, Field(max_length=30)]] = Field(
        default_factory=dict, max_length=200)


class SoundCue(BaseModel):
    """An action sound in OUTPUT seconds (foley.py), mixed into the story's room-tone bed."""
    t: float = Field(ge=0, le=600)
    cue: str = Field(pattern=r"^[a-z_]{2,30}$")
    gain_db: float = Field(0.0, ge=-30, le=6)
    shot: int | None = Field(None, ge=0, le=40)


class ScriptShortRequest(ScriptNarrationRequest, ScriptCaptionOptions):
    cut_token: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")
    draft_id: str | None = Field(None, pattern=r"^[0-9a-f]{10}$")
    publish: StudioPublishOptions | None = None
    title: str = Field("Script short", max_length=120)
    assets: list[str] = Field(min_length=1, max_length=16)  # story coverage cuts more often than the 6-scene editor
    preview_id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    scene_starts: list[int] | None = Field(None, max_length=16)
    scene_offsets: list[float | None] | None = Field(None, max_length=16)
    shots: list[Shot | None] | None = Field(None, max_length=16)  # per scene, for Check shots
    sound_cues: list[SoundCue] = Field(default_factory=list, max_length=24)  # story action sounds (foley.py)
    # per scene: face boxes [x0, y0, x1, y1] (fractions of the frame) known from the composed still — captions keep
    # clear of them even where the face detector misses a cartoon face (caption_layout.plan known=)
    known_faces: list[list[Annotated[list[float], Field(min_length=4, max_length=4)]] | None] | None = Field(
        None, max_length=16)


class ScriptShortDraft(ScriptCaptionOptions):
    aspect: StudioAspect = "portrait"
    scene_offsets: dict[str, float] = Field(default_factory=dict, max_length=6)
    reference_conditioning: bool = False
    reference_comparison_seed: int | None = Field(None, ge=0, le=2**32 - 1)
    approved_takes: list[str] = Field(default_factory=list, max_length=300)
    previous_id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    studio_auto_cut: bool = False
    studio_generate_music: bool = False
    publish: StudioPublishOptions | None = None
    source_notes: str = Field("", max_length=3000)
    id: str | None = Field(None, pattern=r"^[0-9a-f]{10}$")
    title: str = Field("", max_length=120)
    text: str = Field("", max_length=4800)
    voice: str = Field("", max_length=40)
    version: int | None = Field(None, ge=1)
    line_voices: dict[int, str] = Field(default_factory=dict, max_length=300)
    pauses: dict[int, float] = Field(default_factory=dict, max_length=300)
    assets: list[str] = Field(default_factory=list, max_length=6)
    scene_lines: dict[str, int] = Field(default_factory=dict, max_length=6)
    timing: Literal["equal", "lines"] = "equal"
    section: Literal["script", "footage", "export"] = "script"
    preview_id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    storyboard: list[StoryboardScene] = Field(default_factory=list, max_length=6)
    image_motion: bool = True
    theme: str = Field("", max_length=80)
    theme_music_prompt: str = Field("", max_length=480)
    visual_reference: str = Field("", max_length=350)
    reference_image: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")


class DubBatchDraft(BaseModel):
    clips: list[int] = Field(min_length=1, max_length=30)
    voice: str = Field(min_length=1, max_length=40)
    version: int | None = Field(None, ge=1)
    mode: Literal["original", "rewrite", "compact"] = "original"


class ProduceRequest(BaseModel):
    confirm: bool = False  # yes, create approved clips the judge flagged (needs context / reject)
    original_audio: bool = False
