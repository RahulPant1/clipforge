# The Spare Key

An original 13-second scene. Two siblings meet in a kitchen, a key on the counter
between them. Their lines move from hesitation to an invitation to come home.
The visual reference was the user's kitchen dialogue clip, which uses a wide
two-shot, individual reactions, consistent lighting and deliberate pauses.

The two keyframes were generated with ImageGen. The timing, Kokoro voices and
FFmpeg assembly run locally. The dialogue cut uses slow moves over the stills.
It is an animatic with off-camera dialogue and reaction coverage, with no
speech-driven facial animation. The shared keyframe sheet is required input.

```bash
python scripts/spare_key/render.py backend/data/animation/the-spare-key/keyframes.png \
  --out backend/data/animation/the-spare-key/the-spare-key.mp4
```

## Choosing a ClipForge workflow

| Video you want | Where to start | How to make it |
| --- | --- | --- |
| Photorealistic emotional dialogue | Record or upload acted footage for the final. Use a dialogue animatic to plan shots. | Record or approve voices first. Plan a two-shot, speaker close-ups and listener reactions. Lock camera positions and eyelines. Check lip sync and emotional timing before export. Use silent generated inserts for an opening, reaction or close-up of a prop. |
| Animated dialogue with recurring characters | Use the standalone Walkies Blender prototype for this kind of scene. | Keep the same character rigs, record or synthesize takes, map sounds to mouth shapes, then stage blinks and reactions. Approve a short close-up before rendering the sequence. |
| Narrated story or educational short | Start in Script → Short or Content Studio. | Approve the script and voice, review the storyboard, use a visual reference across shots, select B-roll, then review the full cut with captions and music. Animate only the moments that benefit from motion. |
| Tutorial or product demo | Record or upload a screen recording. | Show the actual interface, then re-voice or replace individual lines as needed. Use narration-timed callouts to highlight the action. |
| Repurpose a long recording | Start with Make shorts from a video. | Review suggested clips, tighten the opening and captions, then export the approved shorts. |
| Silent establishing shot or atmospheric B-roll | Run the standalone `local_shot.py` (LTX image-to-video) on an approved still. In the app, stills get pan and zoom only. | Start with a two-second motion test. Check faces, hands, window edges and other fixed details. If they drift, use a slow camera move over the still or source footage. Run local GPU jobs sequentially. |

For emotional human dialogue, the final quality check is the performance.
Judge whether the voice, mouth motion and listener response support the same
emotion before spending time on resolution. The local LTX 2B trial is silent
image-to-video and provides neither dialogue timing nor lip synchronization.

The optional `--motion-opener` replaces the first 49 picture frames with a
local LTX trial and keeps the dialogue timing. On the RTX 4060, the silent
448×256 kitchen trial took 16.8 seconds including startup and comparison
encoding. It added a recognizable reach toward the key, but the hand softened
during the gesture and the framing jumped when cutting back to the animatic.

## Speaking close-up proof

The local Wav2Lip GAN test uses the sister's existing Kokoro line and the
approved fictional portrait. The side-by-side MP4 uses the same audio for
both versions. A feathered lower-face composite keeps the eyes and tear from
the source frame. The result demonstrates visible speech-driven articulation
on the RTX 4060. The mouth softens in some frames and the upper-face
performance stays static. The uploaded acted reference is the bar for natural
eye, head and facial motion.

The proof uses Wav2Lip under its personal and research-use terms. For a
reproduction, use the official checkout, its GAN weights and a Python
environment with PyTorch, OpenCV and librosa. With modern librosa, the
upstream call to `librosa.filters.mel` needs keyword arguments `sr=` and
`n_fft=`. The standalone wrapper's `--help` lists its inputs. The proof's
face box is `15 428 293 648` (top, bottom, left, right).

### Same-line model comparison

For a local benchmark, both engines received the same tracked 67-frame kitchen
shot and the same Kokoro take of “They offered me London.” The comparison used
the same feathered lower-face composite. MuseTalk 1.5 ran in FP16 with a batch
size of one and peaked at 5,073 MiB allocated by PyTorch on the RTX 4060. The
isolated runner used the MuseTalk model and audio modules with the shared
tracked crop, bypassing the upstream landmark detector and face parser.
MuseTalk's lower face was blurrier than Wav2Lip's in this test. A square crop
did not resolve it. This is a single-shot result for the shared harness.
The face was only about 141×176 pixels in the 640×352 source, and the harness
skipped MuseTalk's own face parsing and blending. It therefore measures this
harness more than the model. The tracking and MuseTalk runners are in
[`benchmarks/`](benchmarks/): `track_composite.py` (stabilize, then feather the
mouth back onto the moving shot) and `musetalk_proof.py` (run from a MuseTalk
checkout, `--crop square` for the square variant). The Wav2Lip checkout and
weights used for the proofs are not part of the repository.

### Finish desk quality pilot

Open **The Spare Key · Quality pilot** under saved drafts and select a scene
in Finish. **Compare footage takes** shows the current visual alongside a
library candidate. The pilot library includes two options for the wide shot,
speaking close-up and silent reaction. The speaking options use the earlier
local lip-sync previews. Hosted audio-driven generation was not run.
`benchmarks/build_quality_pilot.py` rebuilds the draft and its two cuts. The
pilot predates per-line voices and pauses, so it is 4.1 seconds long with one
voice for both siblings. Its speaking clips were lip-synced to the 2.8-second
`lip-sync/line.wav` take, not to the pilot's 1.6-second line.

The wide-shot enhancement used `scripts/walkies/ltx_compare.py --upscale`
with the matching LTX 2B checkpoint and spatial model. That run decoded the
upsampled latent directly. LTX's official multi-scale pipeline adds a short
second denoising pass after upsampling, which `--upscale` now includes (see
below; `--no-refine` reproduces the earlier graph). It rendered 49 frames
at 896×512 in 39.7 seconds on the RTX 4060, peaking at 7,641 MiB of GPU-wide
memory. At the same comparison size, the spatial version brought out some
set and fabric detail. The moving hand remained soft. The second silent
reaction took 18.6 seconds. Its lips remained closed in the sampled frames,
although the head and gaze moved more than the direction requested.

### Hosted speaking-shot comparison

Run the trial without `--submit` to inspect the model, resolution and input
duration locally. The optional submit mode sends the fictional portrait and
Kokoro line to LTX and requires `LTX_API_KEY` in the process environment.
It saves the resulting video and assembles a side-by-side comparison with
the stronger local moving lip-sync version using the original dialogue WAV.
Both panels preserve aspect ratio and run at 24 fps. Use `--compare PATH`
to review an existing take with no hosted request.

```bash
python scripts/spare_key/hosted_ltx.py backend/data/animation/the-spare-key/lip-sync
```

### Local shot direction

`local_shot.py` runs the installed LTX 2B model twice with the same approved
PNG and prompt, using two different seeds. It records the shot inputs and
builds a labeled side-by-side MP4. Each take folder includes its ComfyUI
workflow, logs and memory samples. A repeat run can reuse completed takes.

```bash
python scripts/spare_key/local_shot.py reference.png \
  --out backend/data/animation/local-shot \
  --prompt "Locked close-up. She listens and blinks once with her mouth closed."
```

Review `compare-takes.mp4`. If the chosen take needs more detail, repeat the
command with `--enhance A` or `--enhance B`. The matched spatial model runs
on that take's seed and prompt and preserves the draft output. Compare the
two versions before selecting footage in Finish.

`--end-guide STRENGTH` (0 to 1) also conditions the last frame on the same
reference, so the take has to return to the approved face and set. On the
wider-kitchen reference with the same prompt and seeds, structural similarity
to the reference rose from 0.44–0.48 to about 0.83 on the last frame at 0.3
and 0.91 at 0.8. The guide also removes motion: mean frame-to-frame change
fell from 3.2–4.6 to 0.4 at 0.3 and 0.1 at 0.8, which is a still image. Start
around 0.3 and judge whether the remaining movement reads as a performance.

`--enhance` now runs the upsampler and the refine pass. On take B with a 0.3
end guide it rendered 896×512 in 22.5 seconds including startup, peaking at
7,463 MiB GPU-wide with at least 2,022 MiB of WSL RAM available. Hair, brows
and the earring sharpened clearly over the draft. The refine pass also
re-drew facial features, so compare the face with the reference before use.

The shot manifest records image, prompt, seeds and end-guide strength. Edits to
the engine script no longer lock existing shot folders.

Use `--trim A 6 24` with the same shot inputs to export frames 6 through 23
as a standalone insert. The out frame is exclusive. Use `A-enhanced` or
`B-enhanced` as the take name to trim an enhanced version.

## Full-cut test

`full_cut_test.py` places a reaction insert into a copy of the 13-second
animatic (`the-spare-key-motion.mp4`). It keeps that cut's two-voice mix and
its pauses unchanged. The speaking close-up starts where its lip-sync take
sits in the mix, measured by cross-correlation at 4.850 seconds. An insert
shorter than its slot holds its last frame. The script writes a JSON report next
to the MP4 with the shot boundaries, enlargement factors and any scene change
detected inside the insert window.

```bash
python scripts/spare_key/full_cut_test.py \
  --insert backend/data/animation/the-spare-key/quality/wider-kitchen/take-B-frames-8-35.mp4 \
  --out backend/data/animation/the-spare-key/quality/full-cut-wider-reaction.mp4
```

With the wider take B insert over the brother's line (9.21–11.00 s), the cut
passed the timing checks. The close-up was within 0.017 s of its audio, no scene
change occurred inside the insert, and its last frame held for 16 frames instead
of looping. The insert was enlarged 2.86×. In the frames, the insert does not
work in context. The woman in it is visibly younger with different hair, and she
looks down. The over-the-shoulder close-ups on either side show the close-up
portrait's face. Her lips also turn pink during the hold. The next reaction
take needs a reference made from the close-up portrait, so a different seed or
a shorter trim would not fix it.

### Reaction reference from the close-up portrait

The two keyframes draw the sister as two different women, and the
wider-kitchen reference came from the wide panel. `reaction_reference.py`
starts from the close-up panel instead. It places that panel smaller in a
1344×768 canvas over a blurred, stretched copy of itself. SDXL Lightning then
repaints only the surroundings and a 28-pixel band inside the panel edge
(`SetLatentNoiseMask`, denoise 0.9). The untouched panel core is composited
back, and the script verifies that every core pixel is unchanged.

```bash
cd backend && python ../scripts/spare_key/reaction_reference.py \
  --out data/animation/the-spare-key/quality/reaction-ref
```

Four seeds took 31 seconds including startup. Seed 2104 was coherent: seated
at the table, hand near the chin and looking screen-left. A wrist in the blend
band looks semi-transparent. The first try used `VAEEncodeForInpaint`, which
fills the area with grey. It left a grey frame on one seed, duplicated a head
on two and showed a seam on all four.

Shot with `local_shot.py` and the same prompt, the reference alone did not
hold the face. Without a guide, take A turned to the camera and grinned, and
take B looked down. Similarity to the reference fell to 0.49 and 0.62. The face
is only about 65 pixels wide at 448×256. With `--end-guide 0.3`, both takes
stayed at 0.91–0.93 with a small head tilt and a shifting smile (motion 0.22).

`full-cut-close-up-reaction.mp4` uses take A in the timed cut. The timing
checks pass, and the reaction now shows the same woman with the same
screen-left eyeline as the close-ups. Three problems remain. The painted room
is a café with bulbs and bottles rather than the kitchen. A blurred man sits in
the background at left. The insert is warmer and softer (2.86× enlargement)
than the shots around it. Next, prompt the outpaint toward the kitchen (rainy
window, hanging plant, no second person) and match the grade to the close-up.

