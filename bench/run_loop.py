"""Headless BlendLoop bench runner for S2a / S2b / S3 / S4 (Blender 3.6).

Usage: blender -b --factory-startup --disable-autoexec --python bench/run_loop.py -- \
    --system S2b --instances placement11,lighting8 --results-dir bench/results --budget 60

Drives blendloop.runner.prepare_run/execute_run (warm pool + loop.run_loop),
writes results instances/assets, resumes unless --force, stops on HTTP 429.
bpy is imported lazily so the pure helpers import in .venv for tests.
"""

import copy
import json
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
ADDON_DIR = REPO_ROOT / "addon"
for _path in (str(REPO_ROOT), str(ADDON_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from bench.bench_common import (  # noqa: E402
    ASSETS_DIR,
    INSTANCES_DIR,
    TASK_FAMILY_EDIT_TEXT,
    apply_edits_to_state,
    asset_paths,
    atomic_write_json,
    blender_index_from_id,
    build_instance_record,
    merge_system_record,
    instance_id_for,
    normalized_state_from_snapshot,
    param_error_summary,
    round_asset_paths,
    scope_for_family,
    task_family_from_id,
)
from bench.goal_parser import parse_goal_script  # noqa: E402
from bench.param_error import param_errors  # noqa: E402
from bench.runner_support import (  # noqa: E402,F401  (re-exported for tests)
    LAST_FINISHED_FILENAME,
    RACE_SYSTEMS,
    REASONING_EFFORT_ENV,
    asset_prefix,
    build_race_block,
    SYSTEM_CA_BUNDLES,
    configure_ssl_trust,
    parse_args,
    plan_instance_write,
    race_series_point,
    resolve_instances,
    system_settings,
)

REFERENCE_SIZE = 256


def _copy_file(source: Any, target: Path) -> bool:
    if not source:
        return False
    source_path = Path(str(source))
    if not source_path.is_file():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_path, target)
    return True


def _save_resized_png(source: Path, target: Path) -> bool:
    """Write a 256x256 PNG copy of an image (consistent wipe-slider layers)."""
    if not source.is_file():
        return False
    from blendloop import image_ops, png_io

    rgb = png_io.read_png_rgb(str(source))
    small = image_ops.to_uint8(image_ops.prepare_reference(rgb, size=REFERENCE_SIZE))
    target.parent.mkdir(parents=True, exist_ok=True)
    png_io.write_png_rgb(str(target), small)
    return True

def _load_scene(instance_dir: Path) -> str:
    """Open the base .blend, execute start.py, return its source text."""
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(instance_dir / "blender_file.blend"))
    start_source = (instance_dir / "start.py").read_text(encoding="utf-8")
    exec(compile(start_source, str(instance_dir / "start.py"), "exec"), {"__name__": "__main__"})
    bpy.context.view_layer.update()
    return start_source


def run_instance(
    blender_id: str, args: Any, system: str, settings: Dict[str, Any]
) -> Dict[str, Any]:
    """Run the loop on one BlenderGym instance and return its results record."""
    import bpy
    from blendloop import runner, scene_state

    configure_ssl_trust()
    effort = getattr(args, "reasoning_effort", "low")
    if effort:
        os.environ[REASONING_EFFORT_ENV] = str(effort)

    bench_data = Path(args.bench_data).resolve()
    results_dir = Path(args.results_dir).resolve()
    instance_dir = bench_data / blender_id
    task = task_family_from_id(blender_id)
    site_id = instance_id_for(task, blender_index_from_id(blender_id))
    start_source = _load_scene(instance_dir)
    snapshot = scene_state.extract_scene(bpy.context.scene)
    start_state = normalized_state_from_snapshot(snapshot.to_dict())
    goal_state = parse_goal_script((instance_dir / "goal.py").read_text(encoding="utf-8"))
    scope = scope_for_family(task, start_source)
    reference_path = instance_dir / "renders" / "goal" / args.reference_camera
    if not reference_path.is_file():
        raise FileNotFoundError("reference render missing: %s" % reference_path)

    work_root = results_dir / ".work"
    work_root.mkdir(parents=True, exist_ok=True)
    work_dir = tempfile.mkdtemp(prefix="%s_%s_" % (site_id, system), dir=str(work_root))
    series: List[List[float]] = []
    started = time.monotonic()
    start_total = param_error_summary(param_errors(goal_state, start_state), task)["total"]
    series.append(race_series_point(0.0, start_total))

    def on_round(round_record: Dict[str, Any], _filmstrip: Any) -> None:
        edits = ((round_record.get("dsl") or {}).get("candidates") or [{}])[0].get("edits") or []
        state = apply_edits_to_state(start_state, edits)
        total = param_error_summary(param_errors(goal_state, state), task)["total"]
        series.append(race_series_point(time.monotonic() - started, total))

    settings_obj = types.SimpleNamespace(
        reference_image=str(reference_path), scope_placement=scope["placement"],
        scope_lighting=scope["lighting"], scope_shape_keys=scope["shape_keys"],
        scope_materials=False, constraint="", budget_seconds=float(args.budget),
        micro_polish=bool(settings["polish"]), model=settings["model"], system=system,
    )
    try:
        prepared = runner.prepare_run(
            bpy.context.scene, settings_obj, task_text=TASK_FAMILY_EDIT_TEXT[task],
            work_dir=work_dir,
            confirmed_reference_paths={os.path.realpath(str(reference_path))},
        )
        prepared["scope"] = scope
        allowed = scope.get("allowed_objects")
        prepared["bboxes"] = [
            b for b in scene_state.project_bboxes(prepared["snapshot"], None)
            if b.visible and (allowed is None or b.object in allowed)
        ]
        output = runner.execute_run(
            prepared,
            max_rounds=args.max_rounds,
            wall_clock_budget_s=float(args.budget),
            polish_enabled=bool(settings["polish"]),
            on_round=on_round,
            fast_lane=bool(settings.get("fast_lane", False)),
        )
        return _collect_output(
            output, blender_id, site_id, task, args, system, settings, instance_dir,
            reference_path, results_dir, start_state, goal_state, series,
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _collect_output(
    output: Dict[str, Any], blender_id: str, site_id: str, task: str, args: Any,
    system: str, settings: Dict[str, Any], instance_dir: Path, reference_path: Path,
    results_dir: Path, start_state: Dict[str, Any], goal_state: Dict[str, Any],
    series: List[List[float]],
) -> Dict[str, Any]:
    import bpy

    result = output["result"]
    final_state = apply_edits_to_state(start_state, result.best_edits)
    start_errors = param_errors(goal_state, start_state)
    final_errors = param_errors(goal_state, final_state)
    existing_path = results_dir / INSTANCES_DIR / ("%s.json" % site_id)
    existing_record = None
    try:
        existing_record = json.loads(existing_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        existing_record = None
    prefix = asset_prefix(site_id, system, existing_record)
    images = asset_paths(prefix)
    _copy_file(result.start_render, results_dir / images["start"])
    _copy_file(result.final_render, results_dir / images["final"])
    if prefix == site_id:
        _save_resized_png(reference_path, results_dir / images["goal"])
    else:  # ablation run: reuse the headline's goal image
        _copy_file(results_dir / asset_paths(site_id)["goal"], results_dir / images["goal"])

    rounds: List[Dict[str, Any]] = []
    for round_record in result.rounds:
        item = copy.deepcopy(round_record)
        idx = int(item.get("round_idx", len(rounds)))
        paths = round_asset_paths(prefix, idx)
        if _copy_file(item.get("candidate_render"), results_dir / paths["candidate"]):
            item["candidate_render"] = paths["candidate"]
        if _copy_file(item.get("heatmap"), results_dir / paths["heatmap"]):
            item["heatmap"] = paths["heatmap"]
        rounds.append(item)

    race = None
    if system in RACE_SYSTEMS:
        race = build_race_block(system, settings["model"], args.budget, result.rounds_completed, series)
    record = build_instance_record(
        instance_id=site_id,
        task_family=task,
        edit_description=TASK_FAMILY_EDIT_TEXT[task],
        system=system,
        blender_version=bpy.app.version_string.split()[0],
        wall_clock_budget_s=args.budget,
        images=images,
        rounds=rounds,
        final=result.final,
        start_errors=start_errors,
        final_errors=final_errors,
        source={
            "instance_dir_path": str(instance_dir),
            "blender_file_path": str(instance_dir / "blender_file.blend"),
            "start_script_path": str(instance_dir / "start.py"),
            "goal_script_path": str(instance_dir / "goal.py"),
            "reference_image_path": str(reference_path), "blender_instance_id": blender_id,
        },
        race=race,
    )
    record["blender_instance_id"] = blender_id
    record["start_state"] = start_state
    record["best_edits"] = [copy.deepcopy(dict(edit)) for edit in result.best_edits]
    record["stop_reason"] = result.stop_reason
    record["start_v"] = result.start_v
    return record


def main(argv: Optional[Sequence[str]] = None) -> int:
    from blendloop.fireworks_client import RateLimitError, TransportError

    raw_args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else (argv or [])
    args = parse_args(raw_args)
    results_dir = Path(args.results_dir).resolve()
    (results_dir / INSTANCES_DIR).mkdir(parents=True, exist_ok=True)
    (results_dir / ASSETS_DIR).mkdir(parents=True, exist_ok=True)
    settings = system_settings(args.system, args)
    instances = resolve_instances(args.instances, args.bench_data)
    print("[bench] system=%s model=%s polish=%s instances=%d" % (
        args.system, settings["model"], settings["polish"], len(instances)))
    last_finished = None
    for blender_id in instances:
        site_id = instance_id_for(
            task_family_from_id(blender_id), blender_index_from_id(blender_id)
        )
        existing_path = results_dir / INSTANCES_DIR / ("%s.json" % site_id)
        if existing_path.is_file() and not args.force:
            try:
                existing = json.loads(existing_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                existing = {}
            already_done = existing.get("system") == args.system or args.system in (
                existing.get("per_system") or {}
            )
            if already_done:
                print("[bench] skip existing %s (%s)" % (site_id, args.system))
                last_finished = site_id
                continue
        try:
            record = run_instance(blender_id, args, args.system, settings)
        except (RateLimitError, TransportError) as error:
            atomic_write_json(results_dir / LAST_FINISHED_FILENAME, {
                "system": args.system, "last_finished": last_finished,
                "stopped_on": site_id, "reason": "rate_limit" if isinstance(error, RateLimitError) else "transport_error", "error": str(error),
            })
            print("[bench] API/network error on %s; stopping cleanly (resumable)" % site_id)
            return 2
        action, payload = plan_instance_write(results_dir, record, args.system, args.force)
        if action == "skip":
            print("[bench] skip %s (already has %s)" % (site_id, args.system))
        else:
            atomic_write_json(existing_path, payload)
            print("[bench] %s %s rounds=%d ratio=%.3f success=%s" % (
                action, site_id, record["final"]["rounds_completed"],
                record["improvement_ratio"], record["success"]))
        last_finished = site_id
        atomic_write_json(results_dir / LAST_FINISHED_FILENAME, {
            "system": args.system, "last_finished": last_finished, "stopped_on": None,
        })
    print("[bench] done; last_finished=%s" % last_finished)
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
