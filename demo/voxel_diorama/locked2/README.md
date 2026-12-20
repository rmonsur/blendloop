# Locked2 two-view voxel set (stretch)

New pre-registered goals (seed 20261220, `goals/LOCK.json` committed before any
run) for a two-camera verifier: `Camera` is the original locked camera and
`Camera2` is a second fixed camera at `(-11, -9, 17)` on the opposite side.
Every candidate is rendered from both cameras and scored by
`verifier.score_views` (V = mean of the two view scores; heatmap/quadrants from
the primary view). Goals are checked for visibility from both cameras.

## Commands

```bash
# goals are already generated + committed; check hashes:
.venv/bin/python demo/voxel_diorama/locked2/make_goals2.py --check

OUT=demo/voxel_diorama/locked2/out
for v in variant_01 variant_02 variant_03 variant_04 variant_05; do
  blender -b --python demo/voxel_diorama/locked2/render_reference2.py -- --variant $v --out $OUT
  set -a; . ./.env.local; set +a
  blender -b --python demo/voxel_diorama/locked2/run_loop2.py -- --variant-dir $OUT/$v
done
.venv/bin/python demo/voxel_diorama/locked2/score2.py --out $OUT

# single-view control on the same locked2 goals (pre-freeze loop):
.venv/bin/python demo/voxel_diorama/locked2/score2.py --out demo/voxel_diorama/locked2/out-single-view
```

## Results (honest negative result)

| Variant | Single-view ratio | Two-view ratio |
| :--- | ---: | ---: |
| variant_01 | 0.937 (yes) | 1.011 (no) |
| variant_02 | 0.680 (yes) | 0.369 (yes) |
| variant_03 | 0.756 (yes) | 0.711 (yes) |
| variant_04 | 1.049 (no) | 1.000 (no) |
| variant_05 | 0.823 (yes) | 1.000 (no) |

Single-view 4/5 success vs two-view 2/5. The prompt shows only the primary
view, weights are a plain 50/50 mean, and N=5; the two-view path stays behind
an optional default-off setting and all single-view results are unchanged.
