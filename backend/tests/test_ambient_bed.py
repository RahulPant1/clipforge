"""Room-tone beds: kinds from location words, levels, length and seamless scene joins."""
import wave

import numpy as np
import pytest

from app.pipeline import ambient_bed


def read(path):
    with wave.open(str(path)) as stream:
        assert (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) == (48000, 2, 2)
        return np.frombuffer(stream.readframes(stream.getnframes()), "<i2").reshape(-1, 2) / 32768


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


def test_kind_for_location_words():
    assert ambient_bed.kind_for("a small kitchen at night") == "room"
    assert ambient_bed.kind_for("a rainy street outside the station") == "rain"
    assert ambient_bed.kind_for("busy city crossing") == "city"
    assert ambient_bed.kind_for("misty forest path at dawn") == "outdoors"
    assert ambient_bed.kind_for("") == "room"


def test_levels_length_and_joins(tmp_path):
    bed = read(ambient_bed.render([(2.0, "room"), (2.0, "rain"), (1.5, "outdoors")], tmp_path / "bed.wav", seed=3))
    assert len(bed) == round(5.5 * 48000)
    assert rms_db(bed[24000:72000]) == pytest.approx(ambient_bed.LEVELS["room"], abs=1.5)
    assert rms_db(bed[120000:168000]) == pytest.approx(ambient_bed.LEVELS["rain"], abs=1.5)
    joins = [rms_db(bed[i - 2400:i + 2400]) for i in (96000, 192000)]
    assert all(level > -60 for level in joins)  # no dip to silence at a scene change
    again = read(ambient_bed.render([(2.0, "room"), (2.0, "rain"), (1.5, "outdoors")], tmp_path / "b.wav", seed=3))
    assert np.array_equal(bed, again)  # same seed, same bed: cached cuts stay reproducible
