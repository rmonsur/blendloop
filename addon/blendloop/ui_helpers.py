"""Pure UI formatting/parsing helpers for the BlendLoop panel (no bpy)."""

import json
from typing import Any, Dict, Iterable, Optional, Tuple

DEFAULT_BUDGET_SECONDS = 60
BUDGET_OPTIONS = (15, 30, 60)
SCOPE_KEYS = ("placement", "lighting", "shape_keys", "materials")


def _mentions_locked(text: str, name: str) -> bool:
    lowered = name.lower()
    phrases = (
        "keep %s fixed" % lowered,
        "keep the %s fixed" % lowered,
        "lock %s" % lowered,
        "do not move %s" % lowered,
        "do not move the %s" % lowered,
        "%s stays fixed" % lowered,
        "%s is fixed" % lowered,
    )
    return any(phrase in text for phrase in phrases)


def parse_constraint_locks(
    constraint_text: str, object_names: Iterable[str], light_names: Iterable[str] = ()
) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Find `keep <name> fixed` / `lock <name>` / `do not move <name>` targets."""
    text = (constraint_text or "").lower()
    locked_objects = tuple(name for name in object_names if _mentions_locked(text, name))
    locked_lights = tuple(name for name in light_names if _mentions_locked(text, name))
    return locked_objects, locked_lights


def build_scope(
    placement: bool,
    lighting: bool,
    shape_keys: bool,
    materials: bool,
    allowed_objects: Optional[Iterable[str]] = None,
    allowed_lights: Optional[Iterable[str]] = None,
    constraint_text: str = "",
    object_names: Iterable[str] = (),
    light_names: Iterable[str] = (),
) -> Dict[str, Any]:
    locked_objects, locked_lights = parse_constraint_locks(
        constraint_text, object_names, light_names
    )
    return {
        "placement": bool(placement),
        "lighting": bool(lighting),
        "shape_keys": bool(shape_keys),
        "materials": bool(materials),
        "allowed_objects": None if allowed_objects is None else list(allowed_objects),
        "allowed_lights": None if allowed_lights is None else list(allowed_lights),
        "locked_objects": list(locked_objects),
        "locked_lights": list(locked_lights),
    }


def format_telemetry_pill(telemetry: Optional[Dict[str, Any]]) -> str:
    if not telemetry:
        return "BlendLoop idle"
    model = telemetry.get("served_model") or telemetry.get("requested_model") or "unknown"
    tps = float(telemetry.get("tps", 0.0) or 0.0)
    cache = float(telemetry.get("cache_hit_pct", 0.0) or 0.0)
    usd = float(telemetry.get("est_usd", 0.0) or 0.0)
    text = "%s · %.0f tok/s · %.0f%% cached · $%.4f est." % (model, tps, cache, usd)
    reference_usd = telemetry.get("est_usd_at_reference_price")
    if reference_usd is not None:
        text += " · Claude Opus 5.5 list $%.4f est." % float(reference_usd)
    return text


def served_model_changed(
    current: Optional[Dict[str, Any]], previous: Optional[Dict[str, Any]]
) -> bool:
    """True when the served model differs from the previous round's served model."""
    if not current or not previous:
        return False
    return str(current.get("served_model") or "") != str(previous.get("served_model") or "")


def format_candidate_label(v_score: float, is_best: bool = False, diff_lens: bool = False) -> str:
    prefix = "BEST " if is_best else ""
    suffix = " [diff]" if diff_lens else ""
    return "%sV=%.3f%s" % (prefix, float(v_score), suffix)


def audit_log_entry(
    result_summary: Dict[str, Any],
    applied_edits: Iterable[Dict[str, Any]],
    scope: Dict[str, Any],
    constraint_text: str,
    event: str = "apply_winner",
) -> Dict[str, Any]:
    return {
        "event": str(event),
        "edits": [dict(edit) for edit in applied_edits],
        "scope": dict(scope),
        "constraint": constraint_text,
        "best_v": result_summary.get("best_v"),
        "rounds_completed": result_summary.get("rounds_completed"),
        "model_mix": result_summary.get("model_mix", {}),
        "est_usd_total": result_summary.get("est_usd_total", 0.0),
        "rounds": result_summary.get("rounds", []),
    }


def audit_log_line(entry: Dict[str, Any]) -> str:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"))


def build_selection_scope(
    selected_names: Iterable[str],
    active_name: Optional[str],
    object_names: Iterable[str],
    light_names: Iterable[str],
    placement: bool,
    lighting: bool,
    shape_keys: bool,
    materials: bool,
    constraint_text: str = "",
) -> Dict[str, Any]:
    """Scope from Blender selection: Placement=selected objects, Lighting=selected
    lights or all lights, Shape Keys=active object, Materials=selected or all."""
    objects = list(object_names)
    lights = list(light_names)
    selected = list(selected_names)
    selected_objects = [name for name in selected if name in objects]
    selected_lights = [name for name in selected if name in lights]
    allowed_objects = set()
    if placement:
        allowed_objects.update(selected_objects)
    if shape_keys and active_name in objects:
        allowed_objects.add(active_name)
    if materials:
        allowed_objects.update(selected_objects if selected_objects else objects)
    allowed_lights = (selected_lights if selected_lights else lights) if lighting else []
    locked_objects, locked_lights = parse_constraint_locks(constraint_text, objects, lights)
    return {
        "placement": bool(placement),
        "lighting": bool(lighting),
        "shape_keys": bool(shape_keys),
        "materials": bool(materials),
        "allowed_objects": sorted(allowed_objects),
        "allowed_lights": list(allowed_lights),
        "locked_objects": list(locked_objects),
        "locked_lights": list(locked_lights),
    }
