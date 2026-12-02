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

## Cinematic 3D render

The optional Blender path uses the same dialogue and timing as the Canvas short. The
scene includes an original set, articulated characters, and shot-level camera and
exposure controls in `scene.json`. Blender 4.5 LTS renders each shot into a numbered
PNG cache under the output directory. Interrupted renders resume from valid cached
frames. Changes to a shot's settings or dialogue refresh that shot's frames.

With the Blender executable on PATH, render the four-second 540p reaction proof
and then the full 1080p cut.

```bash
python scripts/walkies/cinematic_render.py --proof --out backend/data/animation/walkies/cinematic
python scripts/walkies/cinematic_render.py --out backend/data/animation/walkies/cinematic
```

Use `--blender /path/to/blender` or set `WALKIES_BLENDER` for a portable release.
Without either, the script uses `blender` on PATH, then
`C:\Tools\blender-4.5.3-windows-x64\blender.exe`, then `~/.local/share/blender/blender-4.5.3-linux-x64`.
WSL can pass a Windows Blender executable with `--blender`, or render with the Linux
build and `--engine cycles` if WSL's Eevee graphics context is unavailable. Cycles
requires a visible NVIDIA GPU in this harness. The default renderer is Eevee.

Pass `--reuse-audio /path/to/walkies.mp4` to reuse an existing mix. The adjacent
`timed-scene.json` must match the dialogue text and cue windows. If omitted, the
harness builds a new local Kokoro mix. The renderer validates frame count, image
dimensions, frame rate, stereo audio, and audio duration before publishing the MP4.

After Blender finishes, compare its silent reaction shot with one first-frame
LTX result using the shared ClipForge models and local ComfyUI installation.

```bash
python scripts/walkies/ltx_compare.py --out backend/data/animation/walkies/cinematic
```

The left side of the comparison is the keyed Blender shot. The right side is
the LTX result, with both shown at 448×256 per side.
`--upscale` doubles the size with the matching spatial model and then runs the
second pass of the official 2B distilled multi-scale config (timesteps 0.9094,
0.7250, 0.4219). `--no-refine` decodes the upsampled latent directly, as the
earlier runs did. `--end-guide STRENGTH` also conditions the last frame on the
keyframe. It holds characters on model, but strong values freeze the motion
(see the Spare Key README for measurements). Running the GPU jobs one at
a time leaves room for the shared LTX video checkpoint and FP8 T5 encoder.

### Local benchmark

Measured with native Windows Blender 4.5.3 Eevee and WSL ComfyUI on the RTX 4060
Laptop (8 GB VRAM). Wall time includes startup and MP4 encoding.

| Run | Output | Wall time | Peak GPU-wide memory | Minimum available WSL RAM |
| --- | --- | ---: | ---: | ---: |
| Blender proof | 960×540, 96 frames | 52.8 s | 1,247 MiB | 6,406 MiB |
| Blender final | 1920×1080, 480 frames | 662.6 s | 1,520 MiB | 6,273 MiB |
| LTX 2B FP8 reaction | 448×256, 49 frames | 39.3 s | 7,088 MiB | 2,013 MiB |

The local LTX pass kept the staging and colors and produced a larger head turn.
The character faces shifted as they moved, and the cat's slow blink was clearer
in the keyed shot. The benchmark records available WSL memory only. It does not
measure the native Blender process's Windows RAM use.

The expressive close-up uses text-keyed, hand-authored English visemes in
`scene.json`. The renderer distributes them across the active part of each
take, with the audio envelope driving the amount of motion. Lines without
authored visemes retain envelope-driven movement. This timing is approximate.
The silent wide-shot LTX evaluation took 19.7 seconds and peaked at 7,362 MiB
GPU-wide. It held the set reasonably well but changed the faces and introduced
mouth movement despite the silent direction.
