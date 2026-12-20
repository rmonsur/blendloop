"""Stage 2 (Blender): run BlendLoop on the start scene with the two-view verifier.

    set -a; . ./.env.local; set +a
    blender -b --python demo/voxel_diorama/locked2/run_loop2.py -- --variant-dir <out/variant_XX>

Sees only the two reference PNGs (Camera + Camera2) and the start scene; never
touches the hidden answer data (tests/test_locked2.py scans this source).
Every candidate is rendered from both cameras and scored by verifier.score_views.
Writes final.png, start_state.json, final_state.json, loop.json and rounds/.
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
DEMO_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(DEMO_DIR))
for _path in (os.path.join(REPO, "addon"), REPO, DEMO_DIR, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import build_scene  # noqa: E402
import demo_metrics  # noqa: E402
import framing2  # noqa: E402
from blendloop import fireworks_client, runner, scene_state, worker_engines  # noqa: E402
from scene_spec import MOVABLE_OBJECTS, START_SPEC  # noqa: E402

DEFAULT_BUDGET_S = 60.0
MAX_TOKENS = 8192
EEVEE_SAMPLES = 8
CONSTRAINT = "keep the Island fixed"
TASK_TEXT = "Move the House, trees, lamp posts and rocks so both rendered views match the references."
ROUND_IMAGE_KEYS = (("candidate_render", "candidate"), ("heatmap", "heatmap"))
SECOND_CAMERA = "Camera2"


def render_still(scene, path):
    scene.render.engine = worker_engines.pick_engine("eevee", worker_engines.discover_engines())
    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = EEVEE_SAMPLES
    return runner.capture_current_render(scene, path)


def current_state(scene):
    return demo_metrics.state_from_snapshot_dict(scene_state.extract_scene(scene).to_dict())


def select_movable():
    for obj in bpy.data.objects:
        obj.select_set(False)
    for name in MOVABLE_OBJECTS:
        bpy.data.objects[name].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects.get("House")


def copy_round_images(result, rounds_dir):
    os.makedirs(rounds_dir, exist_ok=True)
    for record in result.rounds:
        for key, suffix in ROUND_IMAGE_KEYS:
            source = record.get(key)
            if source and os.path.exists(source):
                name = "r%d_%s.png" % (record["round_idx"], suffix)
                shutil.copyfile(source, os.path.join(rounds_dir, name))
                record[key] = "rounds/" + name


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)


def run(variant_dir, budget, effort, max_rounds):
    reference_png = os.path.join(variant_dir, "reference.png")
    reference2_png = os.path.join(variant_dir, "reference2.png")
    if not (os.path.exists(reference_png) and os.path.exists(reference2_png)):
        sys.stderr.write("run_loop2: two-view references missing in %s\n" % variant_dir)
        return 2
    api_key = fireworks_client.resolve_api_key()
    if not api_key:
        sys.stderr.write("run_loop2: BLENDLOOP_FW_KEY is not set; source .env.local first\n")
        return 2
    wall_start = time.perf_counter()
    build_scene.build(framing2.apply_framing(START_SPEC))
    write_json(os.path.join(variant_dir, "start_state.json"), current_state(bpy.context.scene))
    select_movable()
    settings = SimpleNamespace(
        reference_image=reference_png, second_reference_image=reference2_png,
        second_camera_name=SECOND_CAMERA,
        scope_placement=True, scope_lighting=False,
        scope_shape_keys=False, scope_materials=False, constraint=CONSTRAINT,
        budget_seconds=budget, micro_polish=True, model=fireworks_client.MODEL_AUTO,
        system="S2b-v2-two-view", reasoning_effort=effort,
    )
    prepared = runner.prepare_run(
        bpy.context.scene, settings, task_text=TASK_TEXT,
        work_dir=os.path.join(variant_dir, "tmp"),
        confirmed_reference_paths={
            os.path.realpath(reference_png), os.path.realpath(reference2_png),
        },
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
        sys.stderr.write("run_loop2: apply winner failed: %s\n" % "; ".join(applied.errors))
        return 2
    render_still(bpy.context.scene, os.path.join(variant_dir, "final.png"))
    write_json(os.path.join(variant_dir, "final_state.json"), current_state(bpy.context.scene))
    copy_round_images(result, os.path.join(variant_dir, "rounds"))
    loop = dict(result.to_dict(), budget_s=budget, reasoning_effort=effort, max_tokens=MAX_TOKENS,
                blender_version=bpy.app.version_string, task_text=TASK_TEXT,
                model_mix=result.model_mix, est_usd_total=result.est_usd_total,
                rounds_completed=result.rounds_completed, two_view=True,
                cameras=["Camera", SECOND_CAMERA],
                wall_clock_s=round(time.perf_counter() - wall_start, 1))
    write_json(os.path.join(variant_dir, "loop.json"), loop)
    shutil.rmtree(os.path.join(variant_dir, "tmp"), ignore_errors=True)
    print("LOOP_OK rounds=%d stop=%s V %.4f -> %.4f cost=$%.4f" % (
        result.rounds_completed, result.stop_reason, result.start_v, result.best_v, result.est_usd_total))
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description="Run BlendLoop with the two-view verifier")
    parser.add_argument("--variant-dir", required=True)
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET_S)
    parser.add_argument("--reasoning-effort", dest="effort", default="low")
    parser.add_argument("--max-rounds", type=int, default=None)
    args = parser.parse_args(argv)
    return run(os.path.abspath(args.variant_dir), args.budget, args.effort, args.max_rounds)


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
