"""Shared pure helpers for the bench runner and metadata exporter (no bpy).

- BlenderGym instance ids ("placement11") <-> results ids ("placement_0011")
- SceneSnapshot dict -> normalized param_error state; pure edit application
- Family-specific B2 error summaries and scope construction
- Per-instance results record assembly (site/README.md v1 schema)
"""

import copy
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .goal_parser import parse_goal_script
from .param_error import ParamErrors, improvement_ratio

RESULTS_SCHEMA_VERSION = 1
ASSETS_DIR = "assets"
INSTANCES_DIR = "instances"
ID_PATTERN = re.compile(r"^([a-z_]+)_(\d+)$")
BLENDER_ID_PATTERN = re.compile(r"^([a-z]+)(\d+)$")
TASK_TO_FAMILY = {
    "placement": "placement",
    "lighting": "lighting",
    "blendshape": "blend_shapes",
}
FAMILY_TO_TASK = {family: task for task, family in TASK_TO_FAMILY.items()}
TASK_FAMILY_EDIT_TEXT = {
    "placement": "Move the in-scope objects so the rendered scene matches the reference image.",
    "lighting": "Adjust the in-scope lights so the rendered scene matches the reference image.",
    "blend_shapes": "Adjust the shape keys so the rendered model matches the reference image.",
}
SUPPORTED_FAMILIES = ("placement", "lighting", "blend_shapes")


def task_family_from_id(blender_instance_id: str) -> str:
    """'placement11' -> 'placement'; 'blendshape3' -> 'blend_shapes'."""
    match = BLENDER_ID_PATTERN.match(blender_instance_id)
    if not match:
        raise ValueError("unrecognized BlenderGym instance id: %r" % (blender_instance_id,))
    task = match.group(1)
    if task not in TASK_TO_FAMILY:
        raise ValueError("unsupported task family: %r" % (task,))
    return TASK_TO_FAMILY[task]


def blender_index_from_id(blender_instance_id: str) -> int:
    match = BLENDER_ID_PATTERN.match(blender_instance_id)
    if not match:
        raise ValueError("unrecognized BlenderGym instance id: %r" % (blender_instance_id,))
    return int(match.group(2))


def instance_id_for(task_or_family: str, index: int) -> str:
    """('placement', 11) -> 'placement_0011'; ('blendshape', 3) -> 'blend_shapes_0003'."""
    family = TASK_TO_FAMILY.get(task_or_family, task_or_family)
    return "%s_%04d" % (family, int(index))


def parse_instance_id(instance_id: str) -> Tuple[str, int]:
    match = ID_PATTERN.match(instance_id)
    if not match:
        raise ValueError("unrecognized results instance id: %r" % (instance_id,))
    return match.group(1), int(match.group(2))


def asset_paths(instance_id: str) -> Dict[str, str]:
    return {
        "start": "%s/%s_start.png" % (ASSETS_DIR, instance_id),
        "goal": "%s/%s_goal.png" % (ASSETS_DIR, instance_id),
        "final": "%s/%s_final.png" % (ASSETS_DIR, instance_id),
    }


def round_asset_paths(instance_id: str, round_idx: int) -> Dict[str, str]:
    return {
        "candidate": "%s/%s_r%d_candidate.png" % (ASSETS_DIR, instance_id, round_idx),
        "heatmap": "%s/%s_r%d_heatmap.png" % (ASSETS_DIR, instance_id, round_idx),
    }


def normalized_state_from_snapshot(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """SceneSnapshot.to_dict() -> normalized param_error state."""
    objects: Dict[str, Dict[str, Any]] = {}
    shape_keys: Dict[str, float] = {}
    for obj in snapshot.get("objects") or []:
        entry: Dict[str, Any] = {}
        for field in ("location", "rotation_euler_deg", "scale"):
            if field in obj and obj[field] is not None:
                entry[field] = [float(v) for v in obj[field]]
        objects[obj["name"]] = entry
        for key in obj.get("shape_keys") or []:
            shape_keys[key["name"]] = float(key["value"])
    lights: Dict[str, Dict[str, Any]] = {}
    for light in snapshot.get("lights") or []:
        lights[light["name"]] = {
            "color": [float(v) for v in light["color"]],
            "energy": float(light["energy"]),
            "location": [float(v) for v in light["location"]],
            "rotation_euler_deg": [float(v) for v in light["rotation_euler_deg"]],
        }
    return {"objects": objects, "lights": lights, "shape_keys": shape_keys}


def apply_edits_to_state(
    state: Dict[str, Any], edits: Sequence[Dict[str, Any]]
) -> Dict[str, Any]:
    """Return a new normalized state with validated DSL edits applied."""
    result = copy.deepcopy(state)
    objects = result.setdefault("objects", {})
    lights = result.setdefault("lights", {})
    shape_keys = result.setdefault("shape_keys", {})
    for edit in edits:
        op = edit.get("op")
        if op == "set_transform":
            entry = objects.setdefault(edit["object"], {})
            for field in ("location", "rotation_euler_deg", "scale"):
                if field in edit:
                    entry[field] = [float(v) for v in edit[field]]
        elif op == "set_light":
            entry = lights.setdefault(edit["light"], {})
            for field in ("color", "energy", "location", "rotation_euler_deg"):
                if field in edit:
                    value = edit[field]
                    entry[field] = (
                        [float(v) for v in value] if isinstance(value, (list, tuple)) else float(value)
                    )
        elif op == "set_shape_key":
            shape_keys[edit["key"]] = float(edit["value"])
    return result


def param_error_summary(errors: ParamErrors, task_family: str) -> Dict[str, Any]:
    """Family-specific B2 summary (scalars are sums over entities)."""
    family = TASK_TO_FAMILY.get(task_family, task_family)
    summary: Dict[str, Any] = {}
    if family == "placement":
        summary["position_error_m"] = sum(errors.placement_position_m.values())
        summary["rotation_error_deg"] = sum(errors.placement_rotation_deg.values())
    elif family == "lighting":
        summary["color_rgb_distance"] = sum(errors.light_color_rgb_distance.values())
        summary["energy_rel_pct"] = sum(errors.light_energy_rel_pct.values())
        summary["position_error_m"] = sum(errors.light_position_m.values())
        summary["rotation_error_deg"] = sum(errors.light_rotation_deg.values())
    elif family == "blend_shapes":
        summary["shape_key_abs_error"] = sum(errors.shape_key_abs.values())
    else:
        raise ValueError("unsupported task family: %r" % (task_family,))
    summary["total"] = float(sum(summary.values()))
    summary["missing"] = list(errors.missing)
    return summary


def scope_for_family(task_family: str, start_script_source: str) -> Dict[str, Any]:
    """Build the dsl scope dict for a BlenderGym instance from its start.py."""
    family = TASK_TO_FAMILY.get(task_family, task_family)
    parsed = parse_goal_script(start_script_source)
    object_names = list(parsed["objects"].keys())
    light_names = list(parsed["lights"].keys())
    scope = {
        "placement": False,
        "lighting": False,
        "shape_keys": False,
        "materials": False,
        "allowed_objects": None,
        "allowed_lights": None,
        "locked_objects": [],
        "locked_lights": [],
    }
    if family == "placement":
        scope["placement"] = True
        scope["allowed_objects"] = object_names
    elif family == "lighting":
        scope["lighting"] = True
        scope["allowed_lights"] = light_names
    elif family == "blend_shapes":
        scope["shape_keys"] = True
    return scope


def build_instance_record(
    instance_id: str,
    task_family: str,
    edit_description: str,
    system: str,
    blender_version: str,
    wall_clock_budget_s: float,
    images: Dict[str, str],
    rounds: Sequence[Dict[str, Any]],
    final: Dict[str, Any],
    start_errors: ParamErrors,
    final_errors: ParamErrors,
    source: Optional[Dict[str, str]] = None,
    b1: Optional[Dict[str, Any]] = None,
    b6_heldout: Optional[Dict[str, Any]] = None,
    race: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Assemble the site/README.md v1 per-instance JSON record."""
    start_summary = param_error_summary(start_errors, task_family)
    final_summary = param_error_summary(final_errors, task_family)
    ratio = improvement_ratio(start_summary["total"], final_summary["total"])
    success = bool(final_errors.is_valid and ratio < 1.0)
    record: Dict[str, Any] = {
        "results_schema_version": RESULTS_SCHEMA_VERSION,
        "instance_id": instance_id,
        "task_family": task_family,
        "edit_description": edit_description,
        "system": system,
        "blender_version": blender_version,
        "wall_clock_budget_s": float(wall_clock_budget_s),
        "images": dict(images),
        "rounds": [dict(round_record) for round_record in rounds],
        "final": dict(final),
        "param_errors": {"start": start_summary, "final": final_summary},
        "improvement_ratio": ratio,
        "success": success,
        "b1": b1,
        "b6_heldout": b6_heldout,
        "per_system": {},
        "race": race,
    }
    if source is not None:
        record["source"] = dict(source)
    return record


def _round_telemetry(rounds: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    prompt_tokens = 0
    cached_tokens = 0
    invalid_rounds = 0
    model_mix: Dict[str, int] = {}
    for round_record in rounds or []:
        prompt_tokens += int(round_record.get("prompt_tokens") or 0)
        cached_tokens += int(round_record.get("cached_tokens") or 0)
        if int(round_record.get("invalid_json_count") or 0) > 0:
            invalid_rounds += 1
        served = round_record.get("served_model")
        if served:
            model_mix[served] = model_mix.get(served, 0) + 1
    return {
        "rounds_total": len(rounds or []),
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached_tokens,
        "invalid_rounds": invalid_rounds,
        "model_mix": model_mix,
    }


def _ablation_row(record: Dict[str, Any]) -> Dict[str, Any]:
    b1 = record.get("b1") or {}
    return {
        "b1_photometric": b1.get("photometric") if isinstance(b1, dict) else None,
        "b1_clip": b1.get("clip_similarity") if isinstance(b1, dict) else None,
        "improvement_ratio": record.get("improvement_ratio"),
        "success": record.get("success"),
        "est_usd_total": (record.get("final") or {}).get("est_usd_total"),
        "final_param_error": ((record.get("param_errors") or {}).get("final") or {}).get("total"),
        "best_edits": list(record.get("best_edits") or []),
        "stop_reason": record.get("stop_reason"),
        "rounds": (record.get("final") or {}).get("rounds_completed"),
        "b6_heldout": record.get("b6_heldout"),
        "telemetry": _round_telemetry(record.get("rounds") or []),
    }


def merge_system_record(existing: Dict[str, Any], new_record: Dict[str, Any]) -> Dict[str, Any]:
    """Add an ablation system's compact row to an existing headline record."""
    merged = copy.deepcopy(existing)
    per_system = merged.setdefault("per_system", {})
    headline_system = merged.get("system")
    if headline_system and headline_system not in per_system:
        per_system[headline_system] = _ablation_row(merged)
    new_system = new_record.get("system")
    if new_system:
        per_system[new_system] = _ablation_row(new_record)
    return merged


def atomic_write_json(path: Any, payload: Any) -> None:
    """Write JSON atomically (temp file in the same directory + os.replace)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
