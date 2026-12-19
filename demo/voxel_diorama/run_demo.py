"""Run the voxel diorama demo end-to-end (headless Blender + real Fireworks API).

Usage:
    set -a; . ./.env.local; set +a        # stages BLENDLOOP_FW_KEY
    blender -b --python demo/voxel_diorama/run_demo.py -- \
        [--budget 60] [--out demo/voxel_diorama/out] [--reasoning-effort low]

Flow: build the hidden goal scene and render the reference; build the start
scene; run the full BlendLoop loop (warm workers, Nexus Auto VLM, deterministic
verifier, micro-polish) against the reference; apply the winner; render the
final; compute exact 3D parameter error vs the hidden goal (position m,
rotation deg, light colour/energy) and save renders + instance/summary JSON.
"""

import argparse
import json
import math
import os
import shutil
import sys
import time
from types import SimpleNamespace

import bpy

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(os.path.dirname(_HERE))
for _path in (os.path.join(_REPO, "addon"), _REPO, _HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from blendloop import fireworks_client, runner, scene_state, worker_engines  # noqa: E402
import build_scene  # noqa: E402
import demo_metrics  # noqa: E402
import goal  # noqa: E402
import scene_spec  # noqa: E402

DEFAULT_BUDGET_S = 60
DEMO_MAX_TOKENS = 8192
ROUND_IMAGE_KEYS = (("candidate_render", "candidate"), ("heatmap", "heatmap"))
CONSTRAINT = "keep the Island fixed"


def _render_still(scene, path, engine_mode):
    scene.render.engine = worker_engines.pick_engine(engine_mode, worker_engines.discover_engines())
    if engine_mode == "eevee" and hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = 8
    return runner.capture_current_render(scene, path)


def _state_from_scene(scene):
    return demo_metrics.state_from_snapshot_dict(scene_state.extract_scene(scene).to_dict())


def _select_movable_objects():
    for obj in bpy.data.objects:
        obj.select_set(False)
    for name in scene_spec.MOVABLE_OBJECTS:
        bpy.data.objects[name].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects.get("House")


def _copy_round_images(result, rounds_dir):
    os.makedirs(rounds_dir, exist_ok=True)
    for record in result.rounds:
        index = record["round_idx"]
        for key, suffix in ROUND_IMAGE_KEYS:
            source = record.get(key)
            if not source or not os.path.exists(source):
                continue
            destination = os.path.join(rounds_dir, "r%d_%s.png" % (index, suffix))
            shutil.copyfile(source, destination)
            record[key] = "rounds/r%d_%s.png" % (index, suffix)


def main(argv):
    parser = argparse.ArgumentParser(description="Run the voxel diorama demo")
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET_S)
    parser.add_argument("--out", default=os.path.join(_HERE, "out"))
    parser.add_argument("--reasoning-effort", dest="reasoning_effort", default=None)
    parser.add_argument("--max-rounds", dest="max_rounds", type=int, default=None)
    args = parser.parse_args(argv)

    out_dir = os.path.abspath(args.out)
    tmp_dir = os.path.join(out_dir, "tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    api_key = fireworks_client.resolve_api_key()
    if not api_key:
        sys.stderr.write("run_demo: BLENDLOOP_FW_KEY is not set; source .env.local first\n")
        return 2
    wall_start = time.perf_counter()

    # 1) Hidden goal scene -> reference render + exact goal state.
    build_scene.build(goal.GOAL_SPEC)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(tmp_dir, "goal.blend"))
    reference_png = os.path.join(out_dir, "reference.png")
    _render_still(bpy.context.scene, reference_png, "eevee")
    goal_state = _state_from_scene(bpy.context.scene)

    # 2) Start scene -> start render + exact start state.
    build_scene.build(scene_spec.START_SPEC)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(tmp_dir, "start.blend"))
    start_png = os.path.join(out_dir, "start.png")
    _render_still(bpy.context.scene, start_png, "eevee")
    start_state = _state_from_scene(bpy.context.scene)

    # 3) Run the BlendLoop loop (placement + lighting, warm workers, verifier).
    _select_movable_objects()
    settings = SimpleNamespace(
        reference_image=reference_png,
        scope_placement=True,
        scope_lighting=True,
        scope_shape_keys=False,
        scope_materials=False,
        constraint=CONSTRAINT,
        budget_seconds=args.budget,
        micro_polish=True,
        model=fireworks_client.MODEL_AUTO,
        system="demo",
        reasoning_effort=args.reasoning_effort,
    )
    prepared = runner.prepare_run(
        bpy.context.scene,
        settings,
        task_text=demo_metrics.EDIT_DESCRIPTION,
        work_dir=os.path.join(tmp_dir, "run"),
        confirmed_reference_paths={os.path.realpath(reference_png)},
    )
    rounds_seen = []

    def on_round(record, entries):
        rounds_seen.append(dict(record))

    effort = args.reasoning_effort or os.environ.get(fireworks_client.REASONING_EFFORT_ENV, "") or None
    transport = fireworks_client.make_urllib_transport()

    def demo_proposer(prefix_arg, tail_arg):
        return fireworks_client.propose(
            prefix_arg,
            tail_arg,
            transport,
            api_key=api_key,
            model=settings.model,
            max_tokens=DEMO_MAX_TOKENS,
            retry_on_parse_error=False,
            reasoning_effort=effort,
        )

    state = runner.execute_run(
        prepared,
        api_key=api_key,
        proposer=demo_proposer,
        max_rounds=args.max_rounds,
        on_round=on_round,
    )
    result = state["result"]

    # 4) Apply the winner, render the final, compute exact 3D parameter error.
    applied = runner.apply_edits_to_scene(result.best_edits, state["scope"])
    if not applied.ok:
        sys.stderr.write("run_demo: apply winner failed: %s\n" % "; ".join(applied.errors))
        return 2
    final_png = os.path.join(out_dir, "final.png")
    _render_still(bpy.context.scene, final_png, "eevee")
    final_state = _state_from_scene(bpy.context.scene)

    start_errors = demo_metrics.param_errors(goal_state, start_state)
    final_errors = demo_metrics.param_errors(goal_state, final_state)
    ratio = demo_metrics.improvement_ratio(start_errors, final_errors)
    demo_success = demo_metrics.success(start_errors, final_errors)

    _copy_round_images(result, os.path.join(out_dir, "rounds"))
    record = demo_metrics.build_instance_record(
        loop_result=result,
        start_errors=start_errors,
        final_errors=final_errors,
        images={"start": "start.png", "reference": "reference.png", "final": "final.png"},
        meta={
            "budget_s": args.budget,
            "blender_version": bpy.app.version_string,
            "wall_clock_s": round(time.perf_counter() - wall_start, 1),
            "reasoning_effort": effort,
            "max_tokens": DEMO_MAX_TOKENS,
            "movable_objects": list(scene_spec.MOVABLE_OBJECTS),
            "constraint": CONSTRAINT,
        },
    )
    with open(os.path.join(out_dir, "voxel_diorama.json"), "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True)
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(demo_metrics.build_summary([record]), handle, indent=2, sort_keys=True)

    last = result.rounds[-1] if result.rounds else {}
    print("DEMO_ROUNDS %d STOP %s" % (result.rounds_completed, result.stop_reason))
    print("DEMO_V_START %.4f V_FINAL %.4f" % (result.start_v, result.best_v))
    print("DEMO_ERR_START " + json.dumps(start_errors, sort_keys=True))
    print("DEMO_ERR_FINAL " + json.dumps(final_errors, sort_keys=True))
    print("DEMO_BEST_EDITS " + json.dumps([dict(edit) for edit in result.best_edits], sort_keys=True))
    print("DEMO_RATIO %.4f SUCCESS %s" % (ratio, demo_success))
    print("DEMO_COST_USD %.6f CACHE_PCT %.1f MODEL_MIX %s" % (
        result.est_usd_total,
        (last.get("cache_hit_pct", 0.0) if last else 0.0),
        json.dumps(result.model_mix, sort_keys=True),
    ))
    print("DEMO_WALL_S %.1f" % (time.perf_counter() - wall_start))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]))
