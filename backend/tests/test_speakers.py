"""Who said each line, by voice (speakers.py): clustering, naming after the faces, and the dub suggestion endpoint's
merge. Embeddings are made up; the Chatterbox worker never runs."""
import numpy as np

from app.pipeline import speakers

RNG = np.random.default_rng(3)
VOICES = [RNG.normal(size=256) for _ in range(3)]


def line(voice, noise=0.25):
    return VOICES[voice] + noise * np.linalg.norm(VOICES[voice]) / 16 * RNG.normal(size=256)


def test_lines_group_by_voice_in_order_of_first_appearance():
    voices = [2, 0, 2, 1, 0, 2]
    labels = speakers.cluster([line(v) for v in voices], [2.0] * 6)
    assert labels == [0, 1, 0, 2, 1, 0]


def test_short_lines_join_only_a_clearly_matching_voice():
    embeddings = [line(0), line(1), line(0, noise=0.1), line(1, noise=2.5), None]
    labels = speakers.cluster(embeddings, [3.0, 3.0, 0.6, 0.6, 0.6])
    assert labels[:3] == [0, 1, 0]  # a close short line joins
    assert labels[3] is None and labels[4] is None  # a noisy short line and a missing one stay unlabelled
    assert speakers.cluster([line(0), None], [0.5, 0.5]) == [None, None]  # nothing reliable: no guesses


def test_voices_are_named_after_the_faces_when_they_agree():
    labels = [0, 1, 0, 1, None, 2]
    faces = ["Left speaker", None, "Left speaker", "Right speaker", None, None]
    assert speakers.name_voices(labels, faces) == {0: "Left speaker", 1: "Right speaker", 2: "Speaker 1"}
    assert speakers.name_voices([0, 0, 1], ["Left speaker", "Right speaker", "Left speaker"]) == {
        0: "Speaker 1", 1: "Left speaker"}  # voice 0 split between faces: not named after one


def test_suggest_keeps_face_labels_and_fills_the_rest_by_voice(monkeypatch, tmp_path):
    seen = {}

    def embed(source, spans):
        seen["spans"] = spans
        return [line(v) for v in (0, 1, 0, 1)]

    monkeypatch.setattr(speakers, "embed", embed)
    lines = [(0, 1.0, 3.0), (1, 3.5, 6.0), (2, 6.5, 9.0), (3, 9.5, 12.0)]
    found, sources = speakers.suggest(tmp_path / "x.mp4", lines, {0: "Left speaker"})
    assert seen["spans"] == [(1.0, 3.0), (3.5, 6.0), (6.5, 9.0), (9.5, 12.0)]
    assert found == {0: "Left speaker", 1: "Speaker 1", 2: "Left speaker", 3: "Speaker 1"}
    assert sources == {0: "face", 1: "voice", 2: "voice", 3: "voice"}
    assert speakers.suggest(tmp_path / "x.mp4", [], {}) == ({}, {})
