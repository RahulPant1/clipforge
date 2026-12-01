"""Stabilize a 640x352 speaking shot for lip sync, then feather the generated mouth back onto the moving original.

    python track_composite.py SHOT_DIR prepare                        # original.mp4 → track.npy, stabilized.mp4
    python track_composite.py SHOT_DIR composite [RAW.mp4] [OUT.mp4]  # default tracked-raw.mp4 → tracked-picture.mp4

`prepare` follows a template from the first frame's face (normalized cross-correlation, held when the score drops
below 0.58, smoothed over five frames) and shifts every frame to cancel the motion. Run Wav2Lip or
musetalk_proof.py on stabilized.mp4, then `composite` moves the result back along the track and blends it inside a
feathered ellipse around the mouth, keeping the original eyes and upper face. The boxes are for the Spare Key shot.
"""
import sys
from pathlib import Path

import cv2
import numpy as np

out = Path(sys.argv[1])


def frames(name):
    cap = cv2.VideoCapture(str(out / name))
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        yield frame
    cap.release()


def writer(name):
    return cv2.VideoWriter(str(out / name), cv2.VideoWriter_fourcc(*"mp4v"), 24, (640, 352))


if sys.argv[2] == "prepare":
    shots = list(frames("original.mp4"))

    def gray(image):
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    anchor = gray(shots[0])[36:80, 320:394]
    offsets = []
    for frame in shots:
        match = cv2.matchTemplate(gray(frame)[23:98, 302:414], anchor, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(match)
        offsets.append((x - 18, y - 13) if score > 0.58 else (offsets[-1] if offsets else (0, 0)))
    offsets = np.array(offsets, dtype=np.float32)
    offsets = np.stack([np.convolve(np.pad(col, (2, 2), mode="edge"), [.1, .2, .4, .2, .1], mode="valid")
                        for col in offsets.T], axis=1)
    np.save(out / "track.npy", offsets)
    stabilized = writer("stabilized.mp4")
    for frame, (x, y) in zip(shots, offsets, strict=False):
        stabilized.write(cv2.warpAffine(frame, np.float32([[1, 0, -x], [0, 1, -y]]), (640, 352),
                                        borderMode=cv2.BORDER_REFLECT))
    stabilized.release()
else:
    result = writer(sys.argv[4] if len(sys.argv) > 4 else "tracked-picture.mp4")
    offsets = np.load(out / "track.npy")
    y, x = np.ogrid[:352, :640]
    mask = np.clip((1 - np.sqrt(((x - 355) / 45) ** 2 + ((y - 132) / 37) ** 2)) * 3, 0, 1).astype("float32")
    generated = list(frames(sys.argv[3] if len(sys.argv) > 3 else "tracked-raw.mp4"))
    for i, (frame, (dx, dy)) in enumerate(zip(frames("original.mp4"), offsets, strict=False)):
        transform = np.float32([[1, 0, dx], [0, 1, dy]])
        patch = cv2.warpAffine(generated[min(i, len(generated) - 1)], transform, (640, 352))
        weight = cv2.warpAffine(mask, transform, (640, 352))[:, :, None]
        result.write(np.uint8(np.round((1 - weight) * frame + weight * patch)))
    result.release()
