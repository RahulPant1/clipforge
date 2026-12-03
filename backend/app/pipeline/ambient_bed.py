"""Room tone under story shorts: a quiet, per-scene ambience bed so dialogue never sits on digital silence.

The WhatsApp reference cuts carry room sound under every line; our story shorts had voice only. kind_for() reads a
shot's location words → room | rain | city | outdoors; render() synthesises each scene's bed with numpy (white
noise shaped in the frequency domain, slow swells for wind / passing traffic, sparse droplets for rain), joins
scenes with short crossfades and writes 48 kHz stereo 16-bit WAV at LEVELS (RMS dBFS, far under the -14 LUFS
narration). No samples, no downloads, no licences; the same seed gives the same bed, so cached cuts stay
reproducible. script_short mixes it as the ambience input (sfx.audio_graph) when a request carries shot specs.
"""
import wave
from pathlib import Path

import numpy as np

RATE = 48000
LEVELS = {"room": -50.0, "outdoors": -44.0, "city": -42.0, "rain": -37.0}  # RMS dBFS
CROSSFADE = 0.4
KEYWORDS = {
    "rain": ("rain", "storm", "drizzle", "downpour", "monsoon"),
    "city": ("street", "city", "road", "traffic", "station", "market", "sidewalk", "crossing", "downtown"),
    "outdoors": ("forest", "park", "garden", "beach", "field", "outdoor", "outside", "shore", "sea", "mountain",
                 "yard", "lake", "river", "meadow", "woods", "terrace", "balcony", "pond", "rooftop", "harbour",
                 "harbor", "pier", "dock", "desert", "camp"),
}


def kind_for(location: str) -> str:
    words = location.lower()
    for kind in ("rain", "city", "outdoors"):  # rain wins: "a rainy street" is mostly rain
        if any(word in words for word in KEYWORDS[kind]):
            return kind
    return "room"


def _shaped(rng, samples: int, exponent: float, low: float, high: float) -> np.ndarray:
    """Noise with a 1/f^exponent spectrum between low and high Hz (soft edges), unit RMS."""
    spectrum = np.fft.rfft(rng.standard_normal(samples))
    freqs = np.fft.rfftfreq(samples, 1 / RATE)
    freqs[0] = freqs[1]
    gain = freqs ** (-exponent / 2)
    gain *= 1 / (1 + (freqs / high) ** 4)  # gentle low-pass
    gain *= 1 / (1 + (low / freqs) ** 4)  # gentle high-pass
    signal = np.fft.irfft(spectrum * gain, samples)
    return signal / (np.sqrt(np.mean(signal ** 2)) + 1e-12)


def _swells(rng, samples: int, every: tuple[float, float], width: float, floor: float) -> np.ndarray:
    """Slow amplitude envelope: Gaussian swells at random intervals over a floor (wind gusts, passing cars)."""
    t = np.arange(samples) / RATE
    envelope = np.full(samples, floor)
    at = rng.uniform(0, every[1])
    while at < samples / RATE + width:
        envelope += np.exp(-0.5 * ((t - at) / width) ** 2) * rng.uniform(0.5, 1.0)
        at += rng.uniform(*every)
    return envelope


def _channel(kind: str, samples: int, rng) -> np.ndarray:
    if kind == "room":
        bed = _shaped(rng, samples, 1.6, 30, 400) + 0.08 * np.sin(2 * np.pi * 100 * np.arange(samples) / RATE)
    elif kind == "outdoors":
        bed = _shaped(rng, samples, 1.0, 60, 1500) * _swells(rng, samples, (3.0, 7.0), 1.2, 0.35)
    elif kind == "city":
        rumble = _shaped(rng, samples, 1.8, 25, 300)
        traffic = _shaped(rng, samples, 1.2, 150, 2500) * _swells(rng, samples, (4.0, 9.0), 1.0, 0.15)
        bed = rumble + 0.8 * traffic
    else:  # rain: a steady hiss plus sparse droplets
        hiss = _shaped(rng, samples, 0.5, 800, 8000)
        drops = np.zeros(samples)
        hits = rng.integers(0, samples, size=int(samples / RATE * 60))
        drops[hits] = rng.uniform(0.5, 1.5, size=hits.size)
        kernel = _shaped(rng, 480, 0.0, 1500, 9000) * np.exp(-np.arange(480) / 60)
        bed = hiss + 0.6 * np.convolve(drops, kernel, mode="same")
    return bed / (np.sqrt(np.mean(bed ** 2)) + 1e-12)


def _scene(kind: str, seconds: float, rng) -> np.ndarray:
    samples = max(1, round(seconds * RATE))
    stereo = np.stack([_channel(kind, samples, rng), _channel(kind, samples, rng)])  # decorrelated L/R
    return stereo * 10 ** (LEVELS[kind] / 20)


def render(scenes: list[tuple[float, str]], path: Path, *, seed: int = 0) -> Path:
    """scenes = [(seconds, kind)] in order → one bed; scenes overlap by CROSSFADE around each boundary."""
    rng = np.random.default_rng(seed)
    fade = round(CROSSFADE * RATE)
    half = fade // 2
    total = round(sum(seconds for seconds, _ in scenes) * RATE)
    bed = np.zeros((2, total))
    at = 0
    for index, (seconds, kind) in enumerate(scenes):
        length = round(seconds * RATE)
        start, end = at - half, at + length + (fade - half)  # each crossfade is centred on the scene boundary
        part = _scene(kind, (end - start) / RATE, rng)[:, :end - start]
        ramp = np.ones(part.shape[1])
        if index:
            ramp[:fade] = np.linspace(0, 1, fade)
        if index < len(scenes) - 1:
            ramp[-fade:] = np.linspace(1, 0, fade)
        part = part * ramp
        lo, hi = max(start, 0), min(end, total)
        bed[:, lo:hi] += part[:, lo - start:hi - start]
        at += length
    pcm = (np.clip(bed[:, :total], -1, 1) * 32767).astype("<i2").T.copy()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(pcm.tobytes())
    return path
