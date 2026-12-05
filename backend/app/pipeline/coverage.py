"""Shot coverage: no scene outlasts the footage that fills it.

An AI motion clip is at most ~3 s (animate.frames_for: LTX 73, Wan 81 frames at 24 fps) and a longer scene held its
last frame — "Tiny Wings" froze for 6 s on its last line. An editor would cover a long beat from more angles, so
after the narration is recorded (real line times known) cover() splits every scene that runs longer than
`max_seconds` at line boundaries, and gives each new part a shot the way coverage is shot on a set:
  - the speaker changes → a close-up of the new speaker (their side's eyeline);
  - the same speaker keeps talking → alternate a reaction of the listener and a wider shot of everyone;
  - one character only → alternate a close-up and a wide of them (push in / pull out).
Location and the visible character's action carry over, so the new shots stay on the same set. A single line longer
than max_seconds stays one part (it holds a little rather than cutting mid-sentence).
Pure: tested without a model, a GPU or audio.
"""
from ..models import Shot

MAX_SHOTS = 14
CLOSE = ("close_up", "over_shoulder", "reaction")
WIDE = ("two_shot", "wide", "establishing")
ESTABLISH_SECONDS = 1.5  # silent lead-in the opening wide plays over, before the first line


def scene_lengths(starts: list[int], spans: list[tuple[float, float]], duration: float) -> list[float]:
    edges = [spans[line][0] for line in starts] + [duration]
    edges[0] = 0.0
    return [round(b - a, 3) for a, b in zip(edges, edges[1:], strict=False)]


def _parts(first: int, last: int, begin: float, end: float, spans, max_seconds: float) -> list[int]:
    """Line indices that start each part of the scene covering lines [first, last), greedy at line starts."""
    starts, part_begin = [first], begin
    for line in range(first + 1, last):
        if spans[line][1] - part_begin > max_seconds and end - spans[line][0] > 0.6:  # this line would overrun
            starts.append(line)
            part_begin = spans[line][0]
    return starts


def _single(ident: str, kind: str, origin: Shot, sides: dict, speaker: str | None, action: str = "") -> Shot:
    return Shot(kind=kind, cast=[ident], speaker=speaker, look=sides.get(ident), location=origin.location,
                props=origin.props, action=action or origin.action, render=origin.render)


def cover(plan: list[Shot], starts: list[int], spans: list[tuple[float, float]], speakers: list[str],
          duration: float, max_seconds: float, names: dict[str, str] | None = None) -> tuple[list[Shot], list[int]]:
    """→ (plan, scene_starts) with long scenes split into covered parts. spans[i] = (start, end) of line i."""
    names = names or {}
    order = list(dict.fromkeys(speakers))
    sides = {ident: "screen_right" if i == 0 else "screen_left" if i == 1 else None for i, ident in enumerate(order)}
    for shot in plan:  # the story's own singles win (story.build already set them by side)
        if len(shot.cast) == 1 and shot.look:
            sides[shot.cast[0]] = shot.look
    bounds = starts + [len(spans)]
    out_plan, out_starts = [], []
    for index, origin in enumerate(plan):
        first, last = bounds[index], bounds[index + 1]
        begin = 0.0 if index == 0 else spans[first][0]
        end = duration if index + 1 == len(plan) else spans[last][0]
        parts = _parts(first, last, begin, end, spans, max_seconds)
        previous, cutaways = origin, 0
        for number, line in enumerate(parts):
            if number == 0:
                shot = origin
            else:
                talker = speakers[line]
                listeners = [ident for ident in order if ident != talker]
                if len(order) == 1:
                    kind = "wide" if previous.kind in CLOSE else "close_up"
                    shot = _single(talker, kind, origin, sides, talker)
                elif previous.speaker != talker:  # back on (or newly on) whoever is talking
                    shot = _single(talker, "close_up", origin, sides, talker,
                                   f"talking to {names.get(listeners[0], 'the other')}")
                elif cutaways % 2 == 0:  # the same speaker goes on: the listener's reaction...
                    shot = _single(listeners[0], "reaction", origin, sides, None,
                                   f"listening to {names.get(talker, 'the other')}, reacting")
                    cutaways += 1
                else:  # ...then the two of them together
                    shot = Shot(kind="two_shot", cast=order[:2], speaker=None, look=None, location=origin.location,
                                props=origin.props, action=origin.action, render=origin.render)
                    cutaways += 1
            out_plan.append(shot)
            out_starts.append(line)
            previous = shot
    if len(out_plan) > MAX_SHOTS:  # motion time grows per shot: keep the story's own shots, drop extra parts last
        keep = sorted(range(len(out_plan)), key=lambda i: (out_starts[i] not in starts, -i))[:MAX_SHOTS]
        keep.sort()
        out_plan, out_starts = [out_plan[i] for i in keep], [out_starts[i] for i in keep]
    return out_plan, out_starts


def sync_speakers(plan: list[Shot], starts: list[int], speakers: list[str], names: dict[str, str] | None = None
                  ) -> tuple[list[Shot], list[int]]:
    """Every line plays over its own speaker talking, or over a silent listener's reaction.

    "The Cake Race" (Bolt + Miso, 2026-12-04): scenes shorter than the footage are never split by cover(), so a
    reaction of Bolt covered Miso's line AND Bolt's own reply (no talking mouth was timed to it, and LTX drew him a
    grin that moved on her words), and an over-the-shoulder of Bolt played while Miso spoke. A shot is split at
    each change of speaker; each run of one speaker's lines then plays over:
      - the shot itself, when that character is its speaker;
      - the shot with them as its speaker, when they are in it (a two-shot: the talking mouth follows the line);
      - the shot unchanged, when it is a silent reaction of someone else (the listener, kept still: camera_only);
      - else a close-up of the speaker, on the same set."""
    names = names or {}
    bounds = starts + [len(speakers)]
    out_plan, out_starts = [], []
    for index, origin in enumerate(plan):
        first, last = bounds[index], bounds[index + 1]
        runs = [line for line in range(first, last) if line == first or speakers[line] != speakers[line - 1]]
        if not runs:  # a silent shot (the opening wide over its lead-in)
            out_plan.append(origin)
            out_starts.append(first)
            continue
        for line in runs:
            talker = speakers[line]
            if origin.speaker == talker:
                shot = origin
            elif talker in origin.cast:
                shot = origin.model_copy(update={"speaker": talker, "kind": "close_up" if origin.kind == "reaction"
                                                 else origin.kind})
            elif origin.kind == "reaction" and not origin.speaker:
                shot = origin
            else:
                others = [ident for ident in dict.fromkeys(speakers) if ident != talker]
                look = next((s.look for s in plan if s.cast == [talker] and s.look), None)
                shot = Shot(kind="close_up", cast=[talker], speaker=talker, look=look, location=origin.location,
                            props=origin.props,
                            action=f"talking to {names.get(others[0], 'the other')}" if others else origin.action,
                            render=origin.render)
            out_plan.append(shot)
            out_starts.append(line)
    return out_plan, out_starts


def opens_wide(plan: list[Shot]) -> bool:
    return bool(plan) and plan[0].kind in WIDE and plan[0].speaker is None


def opening(plan: list[Shot], starts: list[int], speakers: list[str], names: dict[str, str] | None = None
            ) -> tuple[list[Shot], list[int]]:
    """"Rhyme Time" opened on a silent two-shot while Zara spoke line 0, so the first line had no talking face. With
    a lead-in pause (ESTABLISH_SECONDS) the opening wide keeps only that silence, and a close-up of the first speaker
    cuts in when they speak: scene_starts [0, 0, ...] (Script → Short puts scene 1 at line 0's start)."""
    if not opens_wide(plan) or not speakers or (len(starts) > 1 and starts[1] == 0):
        return plan, starts
    talker = speakers[0]
    others = [ident for ident in dict.fromkeys(speakers) if ident != talker]
    look = next((shot.look for shot in plan if shot.cast == [talker] and shot.look), "screen_right")
    close = Shot(kind="close_up", cast=[talker], speaker=talker, look=look, location=plan[0].location,
                 props=plan[0].props,
                 action=f"talking to {(names or {}).get(others[0], 'the other')}" if others else plan[0].action,
                 render=plan[0].render)
    return [plan[0], close, *plan[1:]], [0, 0, *starts[1:]]


def closing(plan: list[Shot], starts: list[int], speakers: list[str], names: dict[str, str] | None = None
            ) -> tuple[list[Shot], list[int]]:
    """"Cake Chaos" ended on a two-shot over Zara's last line: the final line had no talking face. The narration has no
    silent tail for a closing wide to play over, so a closing wide that covers spoken lines becomes close-ups of whoever
    says them (one per run of lines by the same speaker), carrying its action so the brief's final image stays in the
    prompt. An opening wide (scene 0) is left to coverage.opening()."""
    if len(plan) < 2 or plan[-1].kind not in WIDE or plan[-1].speaker is not None or not speakers:
        return plan, starts
    last = plan[-1]
    first = starts[-1]
    runs = [line for line in range(first, len(speakers)) if line == first or speakers[line] != speakers[line - 1]]
    shots = []
    for line in runs:
        talker = speakers[line]
        others = [ident for ident in dict.fromkeys(speakers) if ident != talker]
        look = next((shot.look for shot in plan if shot.cast == [talker] and shot.look), None)
        shots.append(Shot(kind="close_up", cast=[talker], speaker=talker, look=look, location=last.location,
                          props=last.props,
                          action=last.action or (f"talking to {(names or {}).get(others[0], 'the other')}"
                                                 if others else ""), render=last.render))
    return [*plan[:-1], *shots], [*starts[:-1], *runs]
