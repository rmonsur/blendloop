# Guard tower showcase (real input, qualitative)

BlendLoop run on the user's own voxel guard tower image (`reference.png`,
2720x1530 RGB). There is no hidden goal for an external image, so there is no
3D parameter score; the run is a qualitative before/after example scored only
by the deterministic verifier pixel + heatmap score V (lower is better).

- `scene_spec.py` — simple-shapes block-out of the guard tower (7 movable
  pieces: stone base, mid section, ladder, railed platform, stepped roof, flag,
  lantern; 3 lights; fixed grey backdrop), deliberately slightly off in
  placement and lighting at the start.
- `build_scene.py` — builds the scene in Blender 5.3 (EEVEE, 256x256).
- `run_showcase.py` — headless run with Placement + Lighting scope, 60 s
  budget, `reasoning_effort: low`, `model: auto`; renders start/final, applies
  the winning edits and writes `showcase.json` + `run_log.txt`.
- `make_strip.py` — composes `side_by_side.png` (reference | start | final).

## Result (one un-cherry-picked run)

| Metric | Start | Final |
| :--- | ---: | ---: |
| Verifier V (lower better) | 1.1050 | 1.0619 |
| Improvement ratio | — | 0.9609 (success) |

4 rounds, stop `budget`, cost $0.0694; served-model mix 3x
`deepseek-v4p1-flash-1214-ultrafast`, 1x `glm-5p3-flash` (via `auto`).
Winning edits: Roof moved to `[-0.16, 0.30, 4.42]`, KeyLight energy 380 -> 240,
FillLight energy 160 -> 110. The block-out is deliberately rough (flat colours,
no textures), so V cannot approach zero; the run shows the loop finding real
placement + lighting corrections toward the image.

## Reproduce

```bash
set -a; . ./.env.local; set +a
blender -b --python demo/showcase/run_showcase.py -- --out demo/showcase --budget 60 --reasoning-effort low
.venv/bin/python demo/showcase/make_strip.py
```
