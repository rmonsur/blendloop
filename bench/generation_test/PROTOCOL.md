# Generation test: blockout BEFORE vs AFTER

Written and committed on December 21, 2026, **before any image is generated**.
This test is post-benchmark and measures one narrow question: does fixing the
blockout (lowering the roof and attaching the flag to it, plus the lighting
changes from BlendLoop run 2) make an image model's generated frame closer to
the approved frame?

## Fixed inputs

- **Approved frame:** `demo/showcase/reference.png` (2720x1530 RGB, the user's
  voxel guard tower image).
- **Blockout BEFORE:** `demo/showcase/run2/start.png` (256x256 RGB EEVEE render
  of the start scene).
- **Blockout AFTER:** `demo/showcase/run2/final.png` (256x256 RGB EEVEE render
  after BlendLoop run 2 edits).
- Both blockouts use the same fixed camera: location (7.6, -10.2, 6.0),
  lens 55 mm, sensor 36 mm, target (0, 0, 3.5).
- The only difference between sides is the blockout image passed as the
  structure reference. BEFORE has the roof and flag in their start poses and
  the start lighting. AFTER has the roof lowered with the flag parented to it
  and the lights changed by BlendLoop.

## Model, prompt, and settings (identical for both sides)

- **Provider:** Higgsfield.
- **Model:** Nano Banana Pro, image-to-image mode.
- **Reference:** the blockout image attached as the **structure reference**.
  No other reference images (no approved frame, no style or character
  reference).
- **Aspect ratio:** 16:9 (same as the approved frame).
- **Images per generation:** 1.
- **Generations per side:** 4 (8 images total, 4 BEFORE and 4 AFTER).
- **Other settings:** model defaults. Record the exact settings shown in the
  Higgsfield UI in `bench/generation_test/out/settings.json` after generating
  (model name, aspect ratio, resolution, any exposed strength or seed values).
  Do not put account details or keys in any file.

### Exact prompt (same text for all 8 images)

```text
Turn the attached blockout into a finished voxel-style guard tower scene. Use the attached blockout image as the structure reference: keep its camera angle, framing, perspective, and the exact positions, sizes, and silhouette of every object as shown, and replace only the flat blockout shading with finished voxel materials and detail. The subject is a tall voxel guard tower: a grey stone-brick lower tower with wooden corner posts and a wooden door, a narrower stone middle section with a wooden ladder on its right side, an open wooden platform with railings above it, and a pitched dark red-brown wooden plank roof with a red flag on a pole at the top and a small dark lantern with a warm yellow glow hanging on the right side. The tower stands on a light grey mottled stone backdrop with a matching grey floor. Isometric three-quarter view, blocky voxel art with crisp edges and visible cube steps, flat colors with subtle shading, soft daylight from the upper left, clean and sharp, no text, no watermark, no people. Keep the layout of the blockout unchanged.
```

## Procedure

1. Upload `demo/showcase/run2/start.png` as the structure reference, paste the
   prompt, and generate 4 images with the settings above. Save the originals
   as `bench/generation_test/out/before_1.<ext>` to `before_4.<ext>`.
2. Upload `demo/showcase/run2/final.png` as the structure reference, use the
   same prompt and settings, and generate 4 images. Save the originals as
   `bench/generation_test/out/after_1.<ext>` to `after_4.<ext>`.
3. Write `bench/generation_test/out/settings.json` with the model, aspect
   ratio, resolution, prompt, file names, and the exact UI settings used. No
   account details, keys, or personal information.
4. Score all 8 images with `bench/generation_test/score.py`, which uses only
   the BlendLoop verifier (no model calls), and write `result.json`.

## Metric

- Load each generated image and `demo/showcase/reference.png` the same way the
  loop prepares its reference: center-crop to a square, resize to 256x256, RGB
  float in [0, 1] (`reference_io.load_reference_rgb` and
  `image_ops.prepare_reference`).
- **V** = `verifier.score(Frame(rgb=image), Frame(rgb=reference)).V`. This is
  the loop's deterministic verifier V (sum of photometric, edge, luminance,
  and colour-histogram terms). Generated images have no depth pass, so the
  silhouette term is 0 inside this V, as in the loop when depth is absent.
- **Silhouette term alone** = the verifier's silhouette term with the
  candidate mask set to the same Sobel edge mask the verifier uses for the
  reference (edge magnitude > 0.1):
  `W_SIL * (1 - IoU(edge(image), edge(reference)))`, with `W_SIL = 1.0` and
  both masks computed on the same 256x256 center crop. Lower is better.
- Report all 8 V values and all 8 silhouette values, the median per side for
  each, and whichever side has the lower median V wins. Report the result
  as-is, including a tie or a BEFORE win.

## Stated bias

The AFTER blockout was produced by BlendLoop run 2, which was tuned to lower
the verifier V on this exact reference image. The approved frame is that same
reference. This biases the test in favour of AFTER. The test checks whether
the blockout fix carries through an image generation model; it is not an
independent quality judgement.

## Decision rule and reporting

- Primary comparison: lower median V across the 4 images per side.
- Secondary comparison: lower median silhouette term across the 4 images per
  side.
- No cherry-picking: all 8 images are reported. `demo/generation_test/side_by_side.png`
  uses the median-V image from each side, not the best one.
- If the exact model or a required setting is unavailable on Higgsfield, stop
  and amend this protocol before generating, and disclose the amendment.

## Optional (after the scored test)

One Seedance clip of about 5 seconds per blockout with the same prompt, for
the video only and not scored.
