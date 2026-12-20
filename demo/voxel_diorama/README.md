# Voxel Diorama Demo (Photo-to-Scene showcase)

A judge-facing demo of BlendLoop matching a blocky voxel diorama to a hidden
goal version using only the existing **placement** and **lighting** edit
families. Everything is built from cubes in our own flat palette (no external
assets, no third-party textures or brands).

## What it is

- `scene_spec.py` — the diorama as pure data: island base, path, house (body +
  roof + door), two trees, two lamp posts, two rocks, a camera, and three
  lights (`KeyLight` area + two lamp point lights). Each semantic object is a
  group of cubes parented to an origin-anchored main block, so `set_transform`
  moves/rotates the whole group.
- `goal.py` — the **hidden goal**: same diorama with 5 objects moved/rotated
  (Tree1, Tree2, House, LampPost2, Rock1) and the lighting changed to a sunset
  mood (KeyLight warmer/brighter/repositioned, lamp lights warmer/dimmer/moved).
  Never visible to the loop. Because we wrote the goal, 3D parameter error is
  measured exactly like BlenderGym (position m, rotation deg, light colour RGB
  distance, energy relative % against the brightest goal light).
- `build_scene.py` — builds the start or goal scene inside Blender (bmesh-sized
  cubes, scale 1, clean bounding boxes) and optionally renders a still.
- `run_demo.py` — headless end-to-end run: renders the reference from the goal
  scene, runs the BlendLoop loop on the start scene (warm worker pool, Nexus
  Auto VLM, deterministic verifier, micro-polish, 60 s budget), applies the
  winner, renders the final, computes exact 3D parameter error start vs final,
  and writes the renders + JSONs under `out/`.
- `demo_metrics.py` — pure parameter-error + instance/summary record builders
  (unit-tested in `tests/test_voxel_demo.py`).

## Reproduce

```bash
set -a; . ./.env.local; set +a        # stages BLENDLOOP_FW_KEY (gitignored)
blender -b --python demo/voxel_diorama/run_demo.py -- \
    --budget 60 --reasoning-effort low
```

Useful flags: `--budget <seconds>`, `--max-rounds <n>`, `--out <dir>`,
`--reasoning-effort low|minimal|medium|high`. The demo passes an explicit
`max_tokens=8192` (the reasoning model otherwise truncates on multi-image
prompts) and `reasoning_effort=low`; both are recorded in `out/voxel_diorama.json`
under `demo`. Rebuild the scenes alone with:

```bash
blender -b --python demo/voxel_diorama/build_scene.py -- \
    --state goal --blend /tmp/goal.blend --render /tmp/reference.png
```

## Measured result (single run, Blender 5.3.1, 2026-12-20)

| Metric | Start | Final | Note |
| :--- | ---: | ---: | :--- |
| Verifier V (lower better) | 0.9773 | 0.9551 | deterministic pixel + heatmap |
| Placement position error (m) | 0.4773 | 0.3944 | mean over 8 objects |
| Placement rotation error (deg) | 3.5088 | 3.5088 | no rotation edit was proposed |
| Light colour RGB distance | 0.3509 | 0.1930 | mean over 3 lights |
| Light energy relative % | 10.463 | 6.759 | vs brightest goal light (3600 W) |
| Aggregate improvement ratio | — | **0.7335** | final / start (< 1.0 = better) |
| Success (B3-style) | — | **true** | |

Run telemetry: 5 rounds, stop reason `budget` (60 s; wall clock 80.5 s including
worker spawn, reference/start/final renders and polish), served model
`deepseek-v4p1-flash-1214-ultrafast` (`model: "auto"`), prompt-cache hit
96.4% on the last round, estimated cost **$0.096** for the whole scene.
The winning edit set moved the House and Tree1 and warmed `KeyLight` to
(1.0, 0.72, 0.48) at 3000 W. Micro-polish ran on the round-0 and round-2
leaders (V 0.9646 -> 0.9638 and 0.9587 -> 0.9551, ~1.9 s each).
Two rounds (1 and 4) hit the 8192-token output cap on the reasoning model and
were counted honestly in `invalid_json_count` (1 each); the loop recovered via
its single retry and continued.

This is one un-cherry-picked run: BlendLoop moved toward the reference on
placement and colour, but did not discover the rotations or all object moves in
60 s. The full round log, every candidate/heatmap image and the exact per-round
DSL are in `out/voxel_diorama.json` and `out/rounds/`.

## Outputs (committed; scratch `out/tmp/` is gitignored)

- `out/start.png`, `out/reference.png`, `out/final.png` — 256x256 EEVEE renders
- `out/rounds/r<N>_candidate.png`, `out/rounds/r<N>_heatmap.png` — per-round
  winning candidate render and the signed spatial residual heatmap fed to the VLM
- `out/voxel_diorama.json` — instance record (rounds telemetry, final, images,
  `param_errors` start/final, `improvement_ratio`, `success`, `demo` metadata)
- `out/summary.json` — one-line summary

The site Photo-to-Scene tab can use `images.start/reference/final` plus the
`rounds/` images and `rounds[]` telemetry directly; the video script can show
the start -> reference -> final curtain wipe and the round heatmaps.

## Locked voxel demo: post-freeze S2b-v2 re-run

`locked/out/` holds the pre-freeze run (1/5 success, every variant stopped on
`stall`). After the S2b-v2 loop fix (round-outcome feedback in the next round
message + 0.01% stall threshold; Amendment 2 in `bench/PROTOCOL.md`), the same
5 locked variants were re-run into `locked/out-post-freeze/` beside it; the
pre-freeze folder is untouched. Goals, references, verifier weights, model and
60 s budget are identical.

```bash
OUT=demo/voxel_diorama/locked/out-post-freeze
for v in variant_01 variant_02 variant_03 variant_04 variant_05; do
  blender -b --python demo/voxel_diorama/locked/render_reference.py -- --variant $v --out $OUT
  set -a; . ./.env.local; set +a
  blender -b --python demo/voxel_diorama/locked/run_loop.py -- --variant-dir $OUT/$v
done
.venv/bin/python demo/voxel_diorama/locked/score.py --out $OUT
```

| Variant | Ratio (pre -> post) | Success (pre -> post) | House yaw error (post) | Stop (post) | Rounds | Cost |
| :--- | :---: | :---: | ---: | :--- | ---: | ---: |
| variant_01 | 2.056 -> 1.100 | no -> no | 45.0 deg | stall | 6 | $0.114 |
| variant_02 | 0.743 -> 0.916 | yes -> yes | 30.0 deg | stall | 6 | $0.076 |
| variant_03 | 1.064 -> 0.972 | no -> yes | 30.0 deg | budget | 5 | $0.088 |
| variant_04 | 1.069 -> 0.850 | no -> yes | 0.0 deg | budget | 5 | $0.096 |
| variant_05 | 1.000 -> 1.000 | no -> no | 10.0 deg | stall | 4 | $0.066 |

3/5 success (was 1/5), mean ratio 0.968 (was 1.186), total cost $0.439 (was
$0.250), served `deepseek-v4p1-flash-1214-ultrafast` on every turn. Honest
caveats: variant_01 still fails and its House yaw error worsened; variant_05
only found a House rotation so its position ratio stayed 1.000.
