# Loop movie (locked voxel replay)

A 21.5 s, 1920x1080, 24 fps EEVEE replay of a logged BlendLoop run, built from
`demo/voxel_diorama/locked/out-post-freeze/variant_04/loop.json` and its
`start_state.json`. No model calls, no new claims: the camera orbits 20
degrees around the island, each round's logged candidate pose appears as a
25%-alpha ghost before the accepted edits slide into place, a corner inset
shows the round's signed residual heatmap, and an overlay shows round number,
V score, served model, tokens per second and cumulative cost. The clip ends
by cross-fading to the locked reference image.

**Data note:** `loop.json` stores each round's best (leader) candidate edits,
not the rejected candidates, so the movie ghosts that candidate's target pose.
Rejected candidates are not logged and are not invented here.

## Files

- `replay.py` — pure Python replay of `loop.json` into per-round states and a
  timeline (`tests/test_loop_movie.py` verifies every round applies exactly the
  recorded edits and that the final state equals `best_edits`).
- `make_movie.py` — Blender 5.3 script: rebuilds the scene with
  `build_scene.build(framing.apply_framing(START_SPEC))`, renders the frames,
  then runs `composite.py`.
- `composite.py` — Pillow overlay / heatmap inset / reference fade + ffmpeg
  H.264 encode.
- `out/variant_04.mp4` — the rendered clip (3.0 MB, committed).

## Rebuild

```bash
blender -b --python demo/loop_movie/make_movie.py
```

Flags: `--variant-dir <dir>`, `--out <mp4>`, `--width/--height/--samples`,
`--keep-frames` (scratch frames otherwise go to a temp dir beside the output).
