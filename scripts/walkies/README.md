# Walkies

A frame-addressable, original 20-second comedy scene. Pip and Miso use original Canvas art
and two of ClipForge's local Kokoro voices. The rain and treadmill sounds are synthesized locally.

## Render

Use ClipForge's Python environment, the configured Kokoro installation, FFmpeg, Node, and
Playwright Core with a Chromium executable. Install Playwright Core in any dedicated Node
directory and point `NODE_PATH` at its `node_modules`. Set `WALKIES_CHROMIUM` to an existing Chromium
executable if Playwright's default Chromium is unavailable.

```bash
python scripts/walkies/render.py --preview --out backend/data/animation/walkies/preview
python scripts/walkies/render.py --out backend/data/animation/walkies
```

The preview uses 960×540. The final is 1920×1080, 24 fps, and 480 frames. Both produce an MP4,
a contact sheet, and the resolved scene cues. Output folders under `backend/data/` stay local.

Edit the dialogue, cue windows, and cutaway timing in `scene.json`. Character art, camera motion,
expressions, and scene blocking live in `art.js`. The renderer measures each local voice clip,
fits it to its cue window, and passes per-frame mouth levels to the canvas renderer. Scene
sequencing and easing draw on the approaches in [Motion Canvas](https://github.com/motion-canvas/motion-canvas)
and [Manim Community](https://github.com/ManimCommunity/manim).
