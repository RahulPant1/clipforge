"""Talking mouths: loudness gated to the speaker's lines, jaw drop below the mouth line only, tracking guards."""
import numpy as np

from app.pipeline import mouth


def test_envelope_opens_only_inside_the_speakers_lines():
    rate, frames = 16000, 48  # 2 s
    t = np.arange(rate * 2) / rate
    speech = (0.3 * np.sin(2 * np.pi * 180 * t) * (np.sin(2 * np.pi * 4 * t) > 0)).astype(np.float32)
    opening = mouth.envelope(speech, rate, frames, gates=[(0.0, 1.0)])
    assert opening[:24].max() > 0.6 and opening[26:].max() == 0  # the other character's second is silent
    first = opening[:24]
    assert (np.diff(first) < -0.1).any() and (np.diff(first) > 0.1).any()  # syllables open and close
    assert mouth.envelope(speech, rate, frames, gates=[]).max() == 0


def test_open_mouth_drops_the_jaw_below_the_line_only():
    frame = np.zeros((200, 200, 3), np.uint8)
    frame[:, :] = (120, 150, 200)
    frame[110:, :] = (60, 90, 140)  # chin colour below the lips
    left, right = np.array([70, 100.0]), np.array([130, 100.0])  # float64, as track() interpolates them
    assert (mouth.open_mouth(frame, left, right, 0.0) == frame).all()
    opened = mouth.open_mouth(frame, left, right, 1.0)
    assert (opened[:95] == frame[:95]).all()  # above the mouth: untouched
    changed = np.abs(opened.astype(int) - frame.astype(int)).sum(axis=2) > 30
    assert changed[100:125, 95:105].any() and not changed[:, :40].any()  # the middle opens, far sides stay
    assert opened[103, 100].sum() < frame[103, 100].sum()  # dark inside the mouth


def test_mouth_opens_only_near_frames_where_it_was_seen():
    seen = [None, None, (1, 2), None, None, None, None, (1, 2)]
    assert mouth.near_found(seen, reach=1).tolist() == [False, True, True, True, False, False, True, True]


def test_tracking_gives_up_when_the_face_is_mostly_lost():
    class Detector:
        def setInputSize(self, size):
            pass

        def detect(self, frame):
            return None, None

    assert mouth.track([np.zeros((64, 64, 3), np.uint8)] * 10, Detector()) is None
    found = [(np.array([10, 50.0]), np.array([30, 50.0]))] * 6 + [None] * 4
    corners = mouth.track([None] * 10, None, found)
    assert len(corners) == 10 and abs(corners[9][1][0] - 30) < 1e-3  # gaps hold the last mouth


def test_a_mark_on_the_still_maps_into_the_cropped_clip():
    x, y, w = mouth.to_clip((0.5, 0.5, 0.1), still=(768, 1344), clip=(720, 1280))
    assert abs(x - 360) < 1 and abs(y - 640) < 1 and abs(w - 73.1) < 1  # cover crop: centre stays centre


def test_patch_tracking_follows_a_mouth_the_detector_cannot_see():
    rng = np.random.default_rng(0)
    base = (rng.random((240, 240, 3)) * 255).astype(np.uint8)  # fur-like texture: no face for YuNet
    frames = [np.roll(base, shift=(2 * i, 3 * i), axis=(0, 1)) for i in range(10)]  # the head drifts
    corners, found = mouth.track_patch(frames, (120.0, 120.0), 30.0)
    assert all(found)
    left, right = corners[-1]
    assert abs((left[0] + right[0]) / 2 - (120 + 27)) <= 1 and abs(left[1] - (120 + 18)) <= 1
    lost, seen = mouth.track_patch([base] + [np.zeros_like(base)] * 5, (120.0, 120.0), 30.0)
    assert seen[0] and not any(seen[1:]) and abs(lost[-1][0][0] - 105) < 1e-3  # lost → holds the last place
