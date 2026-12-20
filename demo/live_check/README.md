# Live add-on rehearsals (post-freeze, demo only)

**These are post-freeze demo rehearsals, not benchmark results.** They do not
change `bench/results/`, and they are not part of the pre-registered 30-task
evaluation. They check that the packaged add-on runs end to end through its
own operator path on the two most repeatable benchmark tasks, for the live
demo.

## Setup

- Blender 5.3.1, clean profile (`BLENDER_USER_CONFIG` and `BLENDER_USER_SCRIPTS`
  pointed at empty temp directories per task).
- Packaged add-on `dist/blendloop-addon.zip` installed and enabled, then the
  task's `blender_file.blend` opened and its `start.py` executed.
- Reference: the task's goal render `renders/goal/render1.png`.
- Scope: the task's own family (Placement for `placement11`, Lighting for
  `lighting8`); the in-scope objects or lights were selected before Run.
- Budget 60 s, model `auto`, micro-polish on, fast lane off, no second camera
  (the add-on has no fast-lane or second-camera controls; its operator uses the
  defaults).
- `reasoning_effort` was set to `low` through `BLENDLOOP_REASONING_EFFORT`,
  the same control the benchmark used.
- Each task was run 3 times through `bpy.ops.blendloop.run` (the add-on
  operator path). `run_live_check.py` records the run; no scene edits are
  applied to the live scene, so each repeat starts from the same start scene.
- 3D error is computed against the hidden goal with `bench/goal_parser.py` and
  `bench/param_error.py` (same functions as the benchmark). Ratio = final 3D
  error / start 3D error (below 1.0 = closer to the goal).

## Results

| Task | Run | Stop reason | Rounds | Served models | Cost | 3D ratio |
| :--- | ---: | :--- | ---: | :--- | ---: | ---: |
| placement_0011 | 1 | budget | 3 | ultrafast x2, glm-5p3-flash x1 | $0.0238 | 0.265 |
| placement_0011 | 2 | stall | 4 | ultrafast x4 | $0.0304 | 0.093 |
| placement_0011 | 3 | budget | 4 | ultrafast x4 | $0.0293 | 0.087 |
| lighting_0008 | 1 | stall | 5 | ultrafast x4, glm-5p3-flash x1 | $0.0284 | 0.192 |
| lighting_0008 | 2 | budget | 6 | ultrafast x4, glm-5p3-flash x2 | $0.0240 | 0.328 |
| lighting_0008 | 3 | budget | 6 | ultrafast x6 | $0.0258 | 0.254 |

`ultrafast` is `deepseek-v4p1-flash-1214-ultrafast`. Auto routed some turns to
`glm-5p3-flash`, which the add-on logged and counted.

**Ball inside the basket (placement_0011):** yes in all 3 runs. Final ball
locations were (0.19, -0.19, 0.37), (0.125, -0.09, 0.045), and (0.13, -0.03,
0.07); the Basket world bounding box spans about 1.65 m around the origin, and
all three ball centers lie inside it. Run 1 also scaled the ball 2x and rotated
it 70 degrees; it still ended inside the basket.

Full per-run records are in `placement_0011/run_{1,2,3}.json` and
`lighting_0008/run_{1,2,3}.json` (settings, edits, start and final 3D error
components, served models, cost). Re-run with:

```bash
set -a; . ./.env.local; set +a
BLENDLOOP_REASONING_EFFORT=low BLENDER_USER_CONFIG=/tmp/live_cfg BLENDER_USER_SCRIPTS=/tmp/live_scripts \
  blender -b --python demo/live_check/run_live_check.py -- \
  --zip dist/blendloop-addon.zip --instance-dir BlenderGym-Open/bench_data/placement11 \
  --task placement --out-dir demo/live_check --repeats 3
```
