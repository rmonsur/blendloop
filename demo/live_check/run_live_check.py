"""Run the packaged add-on through its operator path on one BlenderGym task.

Usage (inside Blender 5.3.1, clean profile, BLENDLOOP_FW_KEY set):
    blender -b --python demo/live_check/run_live_check.py -- \
        --zip dist/blendloop-addon.zip --instance-dir BlenderGym-Open/bench_data/placement11 \
        --task placement --out-dir demo/live_check --repeats 3

Each run uses the task's goal render as the reference, the task's own scope,
a 60 s budget, model auto, and the add-on defaults (fast lane off, no second
camera). Results are saved as JSON under out_dir/<instance_id>/run_N.json.
These are demo rehearsals, not benchmark results.
"""

import argparse
import json
import os
import sys
import time
from mathutils import Vector

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _path in (REPO, os.path.join(REPO, "addon")):
    if _path not in sys.path:
        sys.path.insert(0, _path)


def _parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Live add-on rehearsal on one BlenderGym task")
    parser.add_argument("--zip", required=True)
    parser.add_argument("--instance-dir", required=True)
    parser.add_argument("--task", required=True, choices=("placement", "lighting"))
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--repeats", type=int, default=3)
    return parser.parse_args(argv)


def _select_scope(scope):
    for obj in bpy.data.objects:
        obj.select_set(False)
    names = scope.get("allowed_objects") if scope.get("placement") else scope.get("allowed_lights")
    names = list(names or [])
    selected = []
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj is not None:
            obj.select_set(True)
            selected.append(obj)
    if selected:
        bpy.context.view_layer.objects.active = selected[0]
    return names


def _basket_check(final_state, basket_world_min, basket_world_max, basket_start_loc):
    ball = (final_state.get("objects") or {}).get("Soccer Ball")
    basket = (final_state.get("objects") or {}).get("Basket")
    if not ball or not basket:
        return None
    bx, by, bz = [float(v) for v in ball.get("location", [0, 0, 0])]
    kx, ky, kz = [float(v) for v in basket.get("location", [0, 0, 0])]
    dx, dy, dz = kx - basket_start_loc[0], ky - basket_start_loc[1], kz - basket_start_loc[2]
    min_x, max_x = basket_world_min[0] + dx, basket_world_max[0] + dx
    min_y, max_y = basket_world_min[1] + dy, basket_world_max[1] + dy
    min_z, max_z = basket_world_min[2] + dz, basket_world_max[2] + dz
    center_inside = min_x <= bx <= max_x and min_y <= by <= max_y and min_z <= bz <= max_z
    return {
        "ball_location": [round(bx, 4), round(by, 4), round(bz, 4)],
        "basket_center": [round(kx, 4), round(ky, 4), round(kz, 4)],
        "inside_basket_bbox": bool(center_inside),
    }


def main():
    args = _parse_args()
    instance_dir = os.path.abspath(args.instance_dir)
    out_dir = os.path.abspath(args.out_dir)
    instance_id = os.path.basename(instance_dir)
    site_id = "%s_%04d" % (
        args.task, int("".join(ch for ch in instance_id if ch.isdigit()))
    )
    run_dir = os.path.join(out_dir, site_id)
    os.makedirs(run_dir, exist_ok=True)

    bpy.ops.preferences.addon_install(filepath=os.path.abspath(args.zip), overwrite=True)
    bpy.ops.preferences.addon_enable(module="blendloop")
    bpy.ops.wm.open_mainfile(filepath=os.path.join(instance_dir, "blender_file.blend"))
    start_source = open(os.path.join(instance_dir, "start.py"), encoding="utf-8").read()
    exec(compile(start_source, os.path.join(instance_dir, "start.py"), "exec"), {"__name__": "__main__"})
    bpy.context.view_layer.update()

    from bench.bench_common import (
        apply_edits_to_state,
        normalized_state_from_snapshot,
        param_error_summary,
        scope_for_family,
    )
    from bench.goal_parser import parse_goal_script
    from bench.param_error import improvement_ratio, param_errors
    from blendloop import panel_state, scene_state

    scene = bpy.context.scene
    scope = scope_for_family(args.task, start_source)
    selected = _select_scope(scope)
    settings = scene.blendloop_settings
    settings.scope_placement = bool(scope["placement"])
    settings.scope_lighting = bool(scope["lighting"])
    settings.scope_shape_keys = False
    settings.scope_materials = False
    settings.budget_seconds = "60"
    settings.micro_polish = True
    settings.model = "auto"
    settings.constraint = ""
    reference_path = os.path.join(instance_dir, "renders", "goal", "render1.png")
    confirm = bpy.ops.blendloop.confirm_reference(filepath=reference_path)
    if "FINISHED" not in confirm:
        raise RuntimeError("confirm_reference failed: %s" % (confirm,))

    start_state = normalized_state_from_snapshot(scene_state.extract_scene(scene).to_dict())
    goal_state = parse_goal_script(open(os.path.join(instance_dir, "goal.py"), encoding="utf-8").read())
    start_summary = param_error_summary(param_errors(goal_state, start_state), args.task)

    basket_start = None
    basket_min = basket_max = None
    if site_id == "placement_0011":
        basket_obj = bpy.data.objects["Basket"]
        basket_start = tuple(float(v) for v in basket_obj.matrix_world.translation)
        corners = [basket_obj.matrix_world @ Vector(c) for c in basket_obj.bound_box]
        basket_min = tuple(min(c[i] for c in corners) for i in range(3))
        basket_max = tuple(max(c[i] for c in corners) for i in range(3))

    print("LIVE_SETUP %s scope=%s selected=%s reference=%s start_total=%.6f" % (
        site_id, args.task, selected, reference_path, start_summary["total"]))

    runs = []
    for index in range(1, args.repeats + 1):
        started = time.perf_counter()
        operator_result = bpy.ops.blendloop.run('EXEC_DEFAULT')
        wall_s = round(time.perf_counter() - started, 1)
        state = panel_state.STATE
        run = state.get("run")
        record = {
            "site_id": site_id,
            "blender_instance_id": instance_id,
            "task_family": args.task,
            "run": index,
            "operator_result": sorted(operator_result),
            "wall_s": wall_s,
            "status": state.get("status"),
            "error": state.get("error"),
            "settings": {
                "scope": args.task,
                "selected": selected,
                "budget_seconds": 60,
                "model": "auto",
                "reasoning_effort_env": os.environ.get("BLENDLOOP_REASONING_EFFORT", ""),
                "micro_polish": True,
                "fast_lane": False,
                "second_camera": None,
            },
        }
        if run is None:
            record["finished"] = False
        else:
            result = run["result"]
            edits = [dict(edit) for edit in result.best_edits]
            final_state = apply_edits_to_state(start_state, edits)
            final_summary = param_error_summary(param_errors(goal_state, final_state), args.task)
            ratio = improvement_ratio(start_summary["total"], final_summary["total"])
            record.update({
                "finished": True,
                "stop_reason": result.stop_reason,
                "rounds_completed": result.rounds_completed,
                "served_models": dict(result.model_mix),
                "est_usd_total": result.est_usd_total,
                "start_v": result.start_v,
                "best_v": result.best_v,
                "best_edits": edits,
                "start_param_error": start_summary,
                "final_param_error": final_summary,
                "improvement_ratio": ratio,
                "success": bool(ratio < 1.0 and final_summary.get("missing") == []),
            })
            if site_id == "placement_0011":
                record["basket"] = _basket_check(final_state, basket_min, basket_max, basket_start)
        with open(os.path.join(run_dir, "run_%d.json" % index), "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2, sort_keys=True)
        runs.append(record)
        print("LIVE_RUN %s #%d stop=%s rounds=%s ratio=%s models=%s cost=%s" % (
            site_id, index, record.get("stop_reason"), record.get("rounds_completed"),
            record.get("improvement_ratio"), record.get("served_models"), record.get("est_usd_total")))
    summary_path = os.path.join(run_dir, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as handle:
        json.dump({"site_id": site_id, "task_family": args.task, "runs": runs}, handle, indent=2, sort_keys=True)
    print("LIVE_DONE %s %d runs" % (site_id, len(runs)))


if __name__ == "__main__":
    main()
