# Guard tower showcase (real input, qualitative)

BlendLoop run on the user's own voxel guard tower image (`reference.png`,
2720x1530 RGB). There is no hidden goal for an external image, so there is no
3D parameter score; the run is a qualitative before/after example scored only
by the deterministic verifier pixel + heatmap score V (lower is better).

- `scene_spec.py` — simple-shapes block-out of the guard tower (6 movable
  pieces: stone base, mid section, ladder, railed platform, stepped roof,
  lantern; the Flag pole+cloth is parented to the Roof so they move together;
  3 lights; fixed grey backdrop), deliberately slightly off in placement and
  lighting at the start.
- `build_scene.py` — builds the scene in Blender 5.3 (EEVEE, 256x256).
- `run_showcase.py` — headless run with Placement + Lighting scope, 60 s
  budget, `reasoning_effort: low`, `model: auto`; renders start/final, applies
  the winning edits and writes `showcase.json` + `run_log.txt`.
- `make_strip.py` — composes `side_by_side.png` (reference | start | final).

## Results (qualitative; no hidden goal, no success claim)

Run 1 (kept in this folder) and run 2 (`run2/`, after the Flag was parented to
the Roof so lowering the Roof no longer leaves the flag floating):

| Run | Verifier V start | Verifier V final | V ratio | Rounds | Stop | Cost |
| :--- | ---: | ---: | ---: | ---: | :--- | ---: |
| run 1 (separate Flag) | 1.1050 | 1.0619 | 0.9609 | 4 | budget | $0.0694 |
| run 2 (Flag parented to Roof) | 1.1050 | 1.0604 | 0.9597 | 5 | stall | $0.0650 |

Run 1 winning edits: Roof to `[-0.16, 0.30, 4.42]`, KeyLight 380 -> 240,
FillLight 160 -> 110 (3x ultrafast + 1x `glm-5p3-flash`). Run 2 winning edits:
Roof to `[-0.30, 0.18, 4.57]` (Flag follows the Roof), KeyLight 380 -> 240,
FillLight 160 -> 100 (all 5 turns `deepseek-v4p1-flash-1214-ultrafast`).
`run2/side_by_side.png` is regenerated for run 2. The block-out is deliberately
rough (flat colours, no textures), so V cannot approach zero; the runs show
the loop finding placement + lighting corrections toward the image. No 3D
parameter score and no success claim exist for an external reference image.

## Reproduce

```bash
set -a; . ./.env.local; set +a
cp demo/showcase/reference.png demo/showcase/run2/reference.png
blender -b --python demo/showcase/run_showcase.py -- --out demo/showcase/run2 --budget 60 --reasoning-effort low
.venv/bin/python demo/showcase/make_strip.py --dir demo/showcase/run2
```
