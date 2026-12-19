"""Exact 3D parameter error + demo record builders for the voxel diorama.

Pure stdlib; states are the dicts produced by scene_spec.state_of() or
scene_state.extract_scene().to_dict(). Energy error is relative to the
BRIGHTEST goal light (never zero), so a light that should be off does not
explode into millions of percent.
"""

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

DEGREES_IN_CIRCLE = 360.0
EPSILON = 1e-9
INSTANCE_ID = "voxel_diorama"
TASK_FAMILY = "demo"
SYSTEM = "BlendLoop demo"
EDIT_DESCRIPTION = "Move the House, trees, lamp posts and rocks to match the reference, and match the warm sunset lighting."


def state_from_snapshot_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """Convert SceneSnapshot.to_dict() (lists) -> keyed editable state dicts."""
    return {
        "objects": {
            obj["name"]: {
                "location": tuple(float(v) for v in obj["location"]),
                "rotation_euler_deg": tuple(float(v) for v in obj["rotation_euler_deg"]),
            }
            for obj in data.get("objects", [])
        },
        "lights": {
            light["name"]: {
                "location": tuple(float(v) for v in light["location"]),
                "rotation_euler_deg": tuple(float(v) for v in light["rotation_euler_deg"]),
                "color": tuple(float(v) for v in light["color"]),
                "energy": float(light["energy"]),
            }
            for light in data.get("lights", [])
        },
    }


def _vec3(value) -> Tuple[float, float, float]:
    return (float(value[0]), float(value[1]), float(value[2]))


def _angle_diff(a: float, b: float) -> float:
    diff = abs(float(a) - float(b)) % DEGREES_IN_CIRCLE
    return min(diff, DEGREES_IN_CIRCLE - diff)


def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _object_errors(goal_objects, final_objects):
    positions = []
    rotations = []
    for name, goal_entry in goal_objects.items():
        final_entry = final_objects.get(name)
        if final_entry is None:
            continue
        goal_loc = _vec3(goal_entry["location"])
        final_loc = _vec3(final_entry["location"])
        positions.append(math.dist(goal_loc, final_loc))
        rotations.append(
            _mean([_angle_diff(g, f) for g, f in zip(goal_entry["rotation_euler_deg"], final_entry["rotation_euler_deg"])])
        )
    return _mean(positions), _mean(rotations)


def _light_errors(goal_lights, final_lights):
    brightest_goal = max((float(entry["energy"]) for entry in goal_lights.values()), default=0.0)
    reference = max(brightest_goal, EPSILON)
    colors = []
    energies = []
    for name, goal_entry in goal_lights.items():
        final_entry = final_lights.get(name)
        if final_entry is None:
            continue
        colors.append(math.dist(_vec3(goal_entry["color"]), _vec3(final_entry["color"])))
        energies.append(abs(float(final_entry["energy"]) - float(goal_entry["energy"])) / reference * 100.0)
    return _mean(colors), _mean(energies)


def param_errors(goal_state: Dict[str, Any], final_state: Dict[str, Any]) -> Dict[str, float]:
    """Flat error dict: object position/rotation + light colour/energy (vs goal)."""
    position_m, rotation_deg = _object_errors(goal_state["objects"], final_state["objects"])
    color_distance, energy_pct = _light_errors(goal_state["lights"], final_state["lights"])
    return {
        "position_error_m": position_m,
        "rotation_error_deg": rotation_deg,
        "color_rgb_distance": color_distance,
        "energy_rel_pct": energy_pct,
    }


def aggregate_error(errors: Dict[str, float]) -> float:
    return _mean([float(errors[key]) for key in ("position_error_m", "rotation_error_deg", "color_rgb_distance", "energy_rel_pct")])


def improvement_ratio(start_errors: Dict[str, float], final_errors: Dict[str, float]) -> float:
    start_total = aggregate_error(start_errors)
    final_total = aggregate_error(final_errors)
    return final_total / max(start_total, EPSILON)


def success(start_errors: Dict[str, float], final_errors: Dict[str, float]) -> bool:
    return improvement_ratio(start_errors, final_errors) < 1.0


def build_instance_record(loop_result, start_errors, final_errors, images, meta) -> Dict[str, Any]:
    fields = loop_result.to_instance_fields()
    return {
        "results_schema_version": 1,
        "instance_id": INSTANCE_ID,
        "task_family": TASK_FAMILY,
        "edit_description": EDIT_DESCRIPTION,
        "system": SYSTEM,
        "blender_version": meta.get("blender_version"),
        "wall_clock_budget_s": meta.get("budget_s"),
        "images": dict(images),
        "rounds": fields["rounds"],
        "final": dict(
            fields["final"],
            start_V=float(loop_result.start_v),
            stop_reason=loop_result.stop_reason,
            prefix_hash=loop_result.prefix_hash,
        ),
        "param_errors": {"start": dict(start_errors), "final": dict(final_errors)},
        "improvement_ratio": improvement_ratio(start_errors, final_errors),
        "success": success(start_errors, final_errors),
        "demo": dict(meta),
    }


def build_summary(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    record = records[0]
    return {
        "results_schema_version": 1,
        "run_id": "blendloop-voxel-demo",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_instances": len(records),
        "instance_ids": [item["instance_id"] for item in records],
        "improvement_ratio": record["improvement_ratio"],
        "success": bool(record["success"]),
        "est_usd_total": float(record["final"].get("est_usd_total", 0.0)),
        "rounds_completed": int(record["final"].get("rounds_completed", 0)),
    }
