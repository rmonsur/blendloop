"""Score a hand-edited guard tower with the exact verifier the loop uses (no API key).

Manual-baseline helper: a person fixes the guard tower by hand in Blender,
saves the .blend, and this script reports its verifier score V against
reference.png. It runs BlendLoop's own pipeline (same worker render, same
reference crop, same verifier) with zero model rounds, so the number is
directly comparable with the loop's start V (1.1050) and run 2 final V
(1.0604). Lower V is better.

    blender -b my_tower.blend --python demo/showcase/score_manual.py -- [--elapsed-s 312]
    blender -b --python demo/showcase/score_manual.py -- --from-start   # sanity check

With --elapsed-s the result is appended to bench/manual_baseline/results.jsonl.
"""

import argparse
import datetime
import json
import os
import sys
import tempfile
from types import SimpleNamespace

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _path in (os.path.join(REPO, "addon"), REPO, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import build_scene  # noqa: E402
import scene_spec  # noqa: E402
from blendloop import runner  # noqa: E402

REFERENCE = os.path.join(HERE, "reference.png")
RESULTS = os.path.join(REPO, "bench", "manual_baseline", "results.jsonl")
LOOP_RUN2 = os.path.join(HERE, "run2", "showcase.json")
SCHEMA = "blendloop-manual-baseline-v1"


def _no_model(prefix, tail):
    raise RuntimeError("score_manual makes no model calls")


def score_current_scene():
    for obj in bpy.data.objects:
        obj.select_set(False)
    for name in scene_spec.MOVABLE_OBJECTS + scene_spec.EDITABLE_LIGHTS:
        obj = bpy.data.objects.get(name)
        if obj is not None:
            obj.select_set(True)
    settings = SimpleNamespace(
        reference_image=REFERENCE, scope_placement=True, scope_lighting=True,
        scope_shape_keys=False, scope_materials=False, constraint=scene_spec.CONSTRAINT,
        budget_seconds=60.0, micro_polish=False, system="manual",
    )
    prepared = runner.prepare_run(
        bpy.context.scene, settings, task_text=scene_spec.TASK_TEXT,
        work_dir=tempfile.mkdtemp(prefix="blendloop_manual_"),
        confirmed_reference_paths={os.path.realpath(REFERENCE)},
    )
    state = runner.execute_run(prepared, proposer=_no_model, max_rounds=0, polish_enabled=False)
    return float(state["result"].start_v)


def main(argv):
    parser = argparse.ArgumentParser(description="Score a hand-edited guard tower")
    parser.add_argument("--from-start", action="store_true", help="build the untouched start scene first")
    parser.add_argument("--elapsed-s", type=float, default=None, help="your stopwatch time, to log the attempt")
    parser.add_argument("--person", default="builder", help="label only; never a real name or email")
    args = parser.parse_args(argv)
    if args.from_start:
        build_scene.build(scene_spec.START_SPEC)
    value = score_current_scene()
    with open(LOOP_RUN2, encoding="utf-8") as handle:
        loop = json.load(handle)
    loop_v = float(loop["best_v"] if "best_v" in loop else loop["final_v"])
    print("MANUAL_SCORE V=%.4f  (start 1.1050, BlendLoop run 2 final %.4f): %s" % (
        value, loop_v, "matched or beat BlendLoop" if value <= loop_v else "not yet as close as BlendLoop"))
    if args.elapsed_s is not None:
        os.makedirs(os.path.dirname(RESULTS), exist_ok=True)
        record = {
            "schema": SCHEMA, "task": "guard_tower", "tool": "blender_gui", "person": args.person,
            "elapsed_s": args.elapsed_s, "verifier_v": round(value, 4), "start_v": 1.105,
            "blendloop_final_v": round(loop_v, 4), "matched_blendloop": value <= loop_v,
            "blender_version": bpy.app.version_string,
            "finished_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with open(RESULTS, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
