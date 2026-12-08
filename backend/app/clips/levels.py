"""One loudness for every short: measure the encoded file, then one fixed gain + a peak limiter on the audio only.

Shorts used to keep their source's level. Measured on the 27 shorts in the library (2026-12-05): -26.1 to -7.2 LUFS,
true peaks up to +0.6 dBTP (clipping). Platforms turn loud uploads down to about -14 LUFS but do not turn quiet ones
up, so the Steve Jobs shorts (-23 to -26) played far quieter than everything around them.

level(): EBU R128 measurement of the finished file (shot_qa.loudness, ~1 s), then — only when it is off target —
`volume=<gain>dB,alimiter` re-encodes the AUDIO (video stream copied, same duration). A fixed gain keeps the mix's
dynamics (one-pass loudnorm pumps); MAX_BOOST caps how far a near-silent source is raised (its noise comes up too).
LIMIT is a sample-peak ceiling: AAC overshoots it by ~1 dB, so -2.5 dBFS lands near -1.5 dBTP (Script → Short
narrations measured -1.8 to -2.5 dBTP the same way). SHORTS_LOUDNESS_LUFS = target; empty = off.
"""
import logging
import os
import subprocess
from pathlib import Path

from ..config import settings

log = logging.getLogger(__name__)

MAX_BOOST_DB = 12.0
LIMIT_DB = -2.5  # alimiter ceiling (sample peak)
PEAK_OK_DB = -1.5  # true peak that needs no limiter pass
TOLERANCE_DB = 0.7  # close enough to the target: leave the file alone


def gain_for(lufs: float | None, peak: float | None, target: float) -> float | None:
    """dB to apply (None = leave the file as it is: no audio, or already at the target with safe peaks)."""
    if lufs is None or lufs < -70:  # no audio track / digital silence
        return None
    gain = min(target - lufs, MAX_BOOST_DB)
    if abs(gain) <= TOLERANCE_DB and (peak is None or peak <= PEAK_OK_DB):
        return None
    return round(gain, 2)


def level(path: Path, target: float | None = None) -> dict | None:
    """Bring `path` (an mp4 with audio) to the target loudness in place. Returns {"lufs", "peak", "gain"} as
    measured before, or None when nothing was measured. Never raises: a short keeps its audio when this fails."""
    from ..create import shot_qa

    target = settings.shorts_loudness_lufs if target is None else target
    if target is None:
        return None
    try:
        lufs, peak = shot_qa.loudness(path)
    except Exception as error:  # measuring is a nicety: the short is fine without it
        log.warning("Loudness measurement failed for %s: %s", path.name, error)
        return None
    measured = {"lufs": lufs, "peak": peak, "gain": 0.0}
    gain = gain_for(lufs, peak, target)
    if gain is None:
        return measured
    limit = 10 ** (LIMIT_DB / 20)
    temp = path.with_name(f".level-{path.name}")
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-map", "0", "-c:v", "copy",
         "-af", f"volume={gain}dB,alimiter=limit={limit:.4f}:level=0", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", str(temp)], capture_output=True, text=True)
    if result.returncode != 0 or not temp.is_file():
        temp.unlink(missing_ok=True)
        log.warning("Levelling %s failed: %s", path.name, result.stderr.strip()[-300:])
        return measured
    os.replace(temp, path)
    measured["gain"] = gain
    return measured
