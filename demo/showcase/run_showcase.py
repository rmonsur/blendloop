"""Run BlendLoop on the showcase guard tower against the user's reference image.

    set -a; . ./.env.local; set +a
    blender -b --python demo/showcase/run_showcase.py -- [--budget 60] [--out demo/showcase]

Qualitative example only: the reference is an external voxel image (no hidden
goal and no success claim), so there is no 3D parameter score. The
deterministic verifier V on the 256x256 center-cropped reference is reported
before and after.
"""

import argparse
import json
import os
import shutil
import sys
import time
from types import SimpleNamespace

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _path in (os.path.join(REPO, "addon"), REPO, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import build_scene  # noqa: E402
import scene_spec  # noqa: E402
from blendloop import fireworks_client, runner, scene_state  # noqa: E402

DEFAULT_BUDGET_S = 60.0
MAX_TOKENS = 8192
ROUND_IMAGE_KEYS = (("candidate_render", "candidate"), ("heatmap", "heatmap"))


def current_state(scene):
    snapshot = scene_state.extract_scene(scene).to_dict()
    return {
        "objects": {
            obj["name"]: {
                "location": [float(v) for v in obj["location"]],
                "rotation_euler_deg": [float(v) for v in obj["rotation_euler_deg"]],
            }
            for obj in snapshot.get("objects", [])
        },
        "lights": {
            light["name"]: {
                "location": [float(v) for v in light["location"]],
                "rotation_euler_deg": [float(v) for v in light["rotation_euler_deg"]],
                "color": [float(v) for v in light["color"]],
                "energy": float(light["energy"]),
            }
            for light in snapshot.get("lights", [])
        },
    }


def select_editable():
    for obj in bpy.data.objects:
        obj.select_set(False)
    for name in scene_spec.MOVABLE_OBJECTS + scene_spec.EDITABLE_LIGHTS:
        obj = bpy.data.objects.get(name)
        if obj is not None:
            obj.select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects.get("TowerBase")


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)


def copy_round_images(result, rounds_dir):
    os.makedirs(rounds_dir, exist_ok=True)
    for record in result.rounds:
        for key, suffix in ROUND_IMAGE_KEYS:
            source = record.get(key)
            if source and os.path.exists(source):
                name = "r%d_%s.png" % (record["round_idx"], suffix)
                shutil.copyfile(source, os.path.join(rounds_dir, name))
                record[key] = "rounds/" + name


def write_log(path, result, start_state, final_state, notes):
    lines = [
        "BlendLoop showcase run (qualitative example; no hidden 3D goal; no success claim)",
        "reference: %s" % notes["reference"],
        "start V %.4f -> final V %.4f (ratio %.4f), stop=%s, rounds=%d, cost=$%.4f" % (
            result.start_v, result.best_v,
            (result.best_v / result.start_v) if result.start_v else 0.0,
            result.stop_reason, result.rounds_completed, result.est_usd_total,
        ),
    ]
    for record in result.rounds:
        candidates = (record.get("dsl") or {}).get("candidates") or [{}]
        rationale = candidates[0].get("rationale", "") if candidates else ""
        lines.append(
            "round %d: served=%s ttft_ms=%.0f tps=%.1f V=%.4f invalid_json=%d polish_ms=%.0f rationale=%s" % (
                record["round_idx"], record.get("served_model", ""), record.get("ttft_ms", 0.0),
                record.get("tps", 0.0), record.get("v_score", 0.0),
                record.get("invalid_json_count", 0), record.get("polish_ms", 0.0), rationale,
            )
        )
    lines.append("winning edits: " + json.dumps([dict(edit) for edit in result.best_edits], sort_keys=True))
    lines.append("start state: " + json.dumps(start_state, sort_keys=True))
    lines.append("final state: " + json.dumps(final_state, sort_keys=True))
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def run(out_dir, budget, effort, max_rounds):
    os.makedirs(out_dir, exist_ok=True)
    reference_png = os.path.join(out_dir, "reference.png")
    if not os.path.exists(reference_png):
        sys.stderr.write("run_showcase: %s missing\n" % reference_png)
        return 2
    api_key = fireworks_client.resolve_api_key()
    if not api_key:
        sys.stderr.write("run_showcase: BLENDLOOP_FW_KEY is not set; source .env.local first\n")
        return 2
    wall_start = time.perf_counter()
    build_scene.build(scene_spec.START_SPEC)
    start_state = current_state(bpy.context.scene)
    write_json(os.path.join(out_dir, "start_state.json"), start_state)
    build_scene.render_still(bpy.context.scene, os.path.join(out_dir, "start.png"))
    select_editable()
    settings = SimpleNamespace(
        reference_image=reference_png, scope_placement=True, scope_lighting=True,
        scope_shape_keys=False, scope_materials=False, constraint=scene_spec.CONSTRAINT,
        budget_seconds=budget, micro_polish=True, model=fireworks_client.MODEL_AUTO,
        system="showcase", reasoning_effort=effort,
    )
    prepared = runner.prepare_run(
        bpy.context.scene, settings, task_text=scene_spec.TASK_TEXT,
        work_dir=os.path.join(out_dir, "tmp"),
        confirmed_reference_paths={os.path.realpath(reference_png)},
    )
    transport = fireworks_client.make_urllib_transport()

    def proposer(prefix_arg, tail_arg):
        return fireworks_client.propose(
            prefix_arg, tail_arg, transport, api_key=api_key, model=settings.model,
            max_tokens=MAX_TOKENS, retry_on_parse_error=False, reasoning_effort=effort,
        )

    state = runner.execute_run(prepared, api_key=api_key, proposer=proposer, max_rounds=max_rounds)
    result = state["result"]
    applied = runner.apply_edits_to_scene(result.best_edits, state["scope"])
    if not applied.ok:
        sys.stderr.write("run_showcase: apply winner failed: %s\n" % "; ".join(applied.errors))
        return 2
    build_scene.render_still(bpy.context.scene, os.path.join(out_dir, "final.png"))
    final_state = current_state(bpy.context.scene)
    write_json(os.path.join(out_dir, "final_state.json"), final_state)
    copy_round_images(result, os.path.join(out_dir, "rounds"))
    ratio = (result.best_v / result.start_v) if result.start_v else None
    notes = {
        "reference": "reference.png (user's voxel guard tower image, 2720x1530 RGB; verifier uses the 256x256 center crop)",
        "qualitative": True,
        "no_hidden_goal": True,
        "success_claim": False,
        "score_note": "No 3D parameter score exists for an external reference image; V is the deterministic pixel + heatmap verifier score (lower is better).",
        "blender_version": bpy.app.version_string,
    }
    write_log(os.path.join(out_dir, "run_log.txt"), result, start_state, final_state, notes)
    record = dict(
        result.to_dict(),
        budget_s=budget, reasoning_effort=effort, max_tokens=MAX_TOKENS,
        blender_version=bpy.app.version_string, task_text=scene_spec.TASK_TEXT,
        constraint=scene_spec.CONSTRAINT, notes=notes,
        improvement_ratio=ratio,
        images={"reference": "reference.png", "start": "start.png", "final": "final.png"},
        wall_clock_s=round(time.perf_counter() - wall_start, 1),
    )
    write_json(os.path.join(out_dir, "showcase.json"), record)
    shutil.rmtree(os.path.join(out_dir, "tmp"), ignore_errors=True)
    print("SHOWCASE_OK rounds=%d stop=%s V %.4f -> %.4f ratio=%.4f cost=$%.4f" % (
        result.rounds_completed, result.stop_reason, result.start_v, result.best_v,
        ratio or 0.0, result.est_usd_total))
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description="Run BlendLoop on the showcase guard tower")
    parser.add_argument("--out", default=HERE)
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET_S)
    parser.add_argument("--reasoning-effort", dest="effort", default="low")
    parser.add_argument("--max-rounds", type=int, default=None)
    args = parser.parse_args(argv)
    return run(os.path.abspath(args.out), args.budget, args.effort, args.max_rounds)


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
