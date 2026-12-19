"""B2/B3: 3D parameter error against BlenderGym's hidden goal scripts.

Pure Python (stdlib only) so it runs in .venv and inside Blender.

Public seam (see docs/CHECKLIST.md):
    parse_goal_script(source: str) -> dict          static AST parse of goal.py
    param_errors(goal_state, final_state) -> ParamErrors
    improvement_ratio(start_error, final_error) -> float   (< 1.0 = success)

Normalized state shape (all keys optional):
    {
      "objects":    {name: {"location": [x, y, z], "rotation_euler_deg": [rx, ry, rz],
                            "scale": [sx, sy, sz]}},
      "lights":     {name: {"color": [r, g, b], "energy": float,
                            "location": [x, y, z], "rotation_euler_deg": [rx, ry, rz]}},
      "shape_keys": {key_block_name: value},
    }

Error definitions (hand-worked in tests/test_param_error.py):
    placement position (m)   Euclidean distance between locations
    placement rotation (deg) angle between orientations R_goal^T R_final
    light color RGB distance Euclidean distance between RGB triples
    light energy rel %       |final - goal| / max(|goal|, EPS) * 100
    light position (m)       Euclidean distance between locations
    light rotation (deg)     angle between orientations
    shape-key absolute error |final - goal|
"""

import ast
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

EPS = 1e-9
RADIANS_TO_DEGREES = 180.0 / math.pi
DEGREES_TO_RADIANS = math.pi / 180.0


@dataclass(frozen=True)
class ParamErrors:
    """Per-parameter errors keyed by object/light/key-block name."""

    placement_position_m: Dict[str, float] = field(default_factory=dict)
    placement_rotation_deg: Dict[str, float] = field(default_factory=dict)
    light_color_rgb_distance: Dict[str, float] = field(default_factory=dict)
    light_energy_rel_pct: Dict[str, float] = field(default_factory=dict)
    light_position_m: Dict[str, float] = field(default_factory=dict)
    light_rotation_deg: Dict[str, float] = field(default_factory=dict)
    shape_key_abs: Dict[str, float] = field(default_factory=dict)

    @property
    def total(self) -> float:
        """Sum of every per-parameter error (scalar objective for ratios)."""
        return sum(
            sum(values.values())
            for values in (
                self.placement_position_m,
                self.placement_rotation_deg,
                self.light_color_rgb_distance,
                self.light_energy_rel_pct,
                self.light_position_m,
                self.light_rotation_deg,
                self.shape_key_abs,
            )
        )


def _as_vector(value: Any, length: int) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    result: List[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        number = float(item)
        if not math.isfinite(number):
            return None
        result.append(number)
    return result


def _euclidean(a: List[float], b: List[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _euler_deg_to_matrix(euler_deg: List[float]) -> List[List[float]]:
    """Blender XYZ Euler (degrees) -> 3x3 rotation matrix R = Rz @ Ry @ Rx."""
    rx, ry, rz = (angle * DEGREES_TO_RADIANS for angle in euler_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]


def _rotation_angle_deg(goal_deg: List[float], final_deg: List[float]) -> float:
    """Geodesic angle between two orientations, in degrees."""
    r1 = _euler_deg_to_matrix(goal_deg)
    r2 = _euler_deg_to_matrix(final_deg)
    trace = 0.0
    for row in range(3):
        for col in range(3):
            trace += r1[row][col] * r2[row][col]  # trace(R1^T R2)
    cosine = max(-1.0, min(1.0, (trace - 1.0) / 2.0))
    if cosine >= 1.0 - 1e-9:
        return 0.0
    return math.acos(cosine) * RADIANS_TO_DEGREES


def param_errors(goal_state: Dict[str, Any], final_state: Dict[str, Any]) -> ParamErrors:
    """Compute B2 parameter errors between a goal state and a final state."""
    goal_objects = goal_state.get("objects") or {}
    final_objects = final_state.get("objects") or {}
    goal_lights = goal_state.get("lights") or {}
    final_lights = final_state.get("lights") or {}
    goal_keys = goal_state.get("shape_keys") or {}
    final_keys = final_state.get("shape_keys") or {}

    placement_position: Dict[str, float] = {}
    placement_rotation: Dict[str, float] = {}
    light_color: Dict[str, float] = {}
    light_energy: Dict[str, float] = {}
    light_position: Dict[str, float] = {}
    light_rotation: Dict[str, float] = {}
    shape_keys: Dict[str, float] = {}

    for name, goal_obj in goal_objects.items():
        final_obj = final_objects.get(name)
        if final_obj is None:
            continue
        goal_loc = _as_vector(goal_obj.get("location"), 3)
        final_loc = _as_vector(final_obj.get("location"), 3)
        if goal_loc is not None and final_loc is not None:
            placement_position[name] = _euclidean(goal_loc, final_loc)
        goal_rot = _as_vector(goal_obj.get("rotation_euler_deg"), 3)
        if goal_rot is not None:
            final_rot = _as_vector(final_obj.get("rotation_euler_deg"), 3) or [0.0, 0.0, 0.0]
            placement_rotation[name] = _rotation_angle_deg(goal_rot, final_rot)

    for name, goal_light in goal_lights.items():
        final_light = final_lights.get(name)
        if final_light is None:
            continue
        goal_color = _as_vector(goal_light.get("color"), 3)
        final_color = _as_vector(final_light.get("color"), 3)
        if goal_color is not None and final_color is not None:
            light_color[name] = _euclidean(goal_color, final_color)
        goal_energy = goal_light.get("energy")
        final_energy = final_light.get("energy")
        if isinstance(goal_energy, (int, float)) and isinstance(final_energy, (int, float)):
            light_energy[name] = (
                abs(float(final_energy) - float(goal_energy))
                / max(abs(float(goal_energy)), EPS)
                * 100.0
            )
        goal_loc = _as_vector(goal_light.get("location"), 3)
        final_loc = _as_vector(final_light.get("location"), 3)
        if goal_loc is not None and final_loc is not None:
            light_position[name] = _euclidean(goal_loc, final_loc)
        goal_rot = _as_vector(goal_light.get("rotation_euler_deg"), 3)
        if goal_rot is not None:
            final_rot = _as_vector(final_light.get("rotation_euler_deg"), 3) or [0.0, 0.0, 0.0]
            light_rotation[name] = _rotation_angle_deg(goal_rot, final_rot)

    for name, goal_value in goal_keys.items():
        final_value = final_keys.get(name)
        if isinstance(goal_value, (int, float)) and isinstance(final_value, (int, float)):
            shape_keys[name] = abs(float(final_value) - float(goal_value))

    return ParamErrors(
        placement_position_m=placement_position,
        placement_rotation_deg=placement_rotation,
        light_color_rgb_distance=light_color,
        light_energy_rel_pct=light_energy,
        light_position_m=light_position,
        light_rotation_deg=light_rotation,
        shape_key_abs=shape_keys,
    )


def improvement_ratio(start_error: float, final_error: float) -> float:
    """B3: error(final) / error(start). Strictly below 1.0 counts as success."""
    if start_error <= 0.0:
        return 1.0 if final_error <= 0.0 else float("inf")
    return float(final_error) / float(start_error)


# ---------------------------------------------------------------------------
# Static goal.py parser (never executes the hidden script)
# ---------------------------------------------------------------------------

def _literal(node: ast.AST) -> Optional[Any]:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return None


def _subscript_key(node: ast.AST) -> Optional[str]:
    """Return the string key of ``something['Name']``."""
    if isinstance(node, ast.Subscript):
        key = _literal(node.slice)
        if isinstance(key, str):
            return key
    return None


def _resolve_object_alias(node: ast.AST) -> Optional[str]:
    """``bpy.data.objects['Chair']`` -> 'Chair'."""
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
        if node.value.attr == "objects" and isinstance(node.value.value, ast.Attribute):
            if node.value.value.attr == "data" and isinstance(node.value.value.value, ast.Name):
                if node.value.value.value.id == "bpy":
                    return _subscript_key(node)
    return None


def _resolve_keyblock_alias(node: ast.AST) -> Optional[str]:
    """``bpy.data.shape_keys['Key'].key_blocks['Smile']`` -> 'Smile'."""
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
        if node.value.attr == "key_blocks":
            base = node.value.value
            if isinstance(base, ast.Subscript) and isinstance(base.value, ast.Attribute):
                if base.value.attr == "shape_keys" and isinstance(base.value.value, ast.Attribute):
                    if base.value.value.attr == "data" and isinstance(base.value.value.value, ast.Name):
                        if base.value.value.value.id == "bpy":
                            return _subscript_key(node)
    return None


def _target_parts(target: ast.AST) -> Optional[Tuple[str, str, List[str]]]:
    """Split ``a.b.c`` into (kind, name, ['b', 'c']).

    kind is 'alias' for a plain Name base, 'object' for
    ``bpy.data.objects['Name'].attr`` and 'keyblock' for
    ``bpy.data.shape_keys['Key'].key_blocks['Smile'].attr``.
    """
    attributes: List[str] = []
    node = target
    while isinstance(node, ast.Attribute):
        attributes.insert(0, node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return "alias", node.id, attributes
    if isinstance(node, ast.Subscript):
        resolved_object = _resolve_object_alias(node)
        if resolved_object is not None:
            return "object", resolved_object, attributes
        resolved_key = _resolve_keyblock_alias(node)
        if resolved_key is not None:
            return "keyblock", resolved_key, attributes
    return None


def _iter_assignments(tree: ast.AST):
    """Yield (target, value) for every Assign node, recursing into blocks."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            yield node.targets[0], node.value


def parse_goal_script(source: str) -> Dict[str, Any]:
    """Statically parse a BlenderGym goal.py into a normalized state dict."""
    tree = ast.parse(source)
    object_aliases: Dict[str, str] = {}
    keyblock_aliases: Dict[str, str] = {}
    props: Dict[str, Dict[str, Any]] = {}
    shape_keys: Dict[str, float] = {}

    for target, value in _iter_assignments(tree):
        if isinstance(target, ast.Name):
            resolved_object = _resolve_object_alias(value)
            if resolved_object is not None:
                object_aliases[target.id] = resolved_object
                continue
            resolved_key = _resolve_keyblock_alias(value)
            if resolved_key is not None:
                keyblock_aliases[target.id] = resolved_key
                continue
            continue

        parts = _target_parts(target)
        if parts is None:
            continue
        kind, owner, attributes = parts
        if not attributes:
            continue

        literal = _literal(value)
        if kind == "keyblock":
            if attributes == ["value"] and isinstance(literal, (int, float)) and not isinstance(literal, bool):
                shape_keys[owner] = float(literal)
            continue
        if kind == "alias" and owner in keyblock_aliases:
            if attributes == ["value"] and isinstance(literal, (int, float)) and not isinstance(literal, bool):
                shape_keys[keyblock_aliases[owner]] = float(literal)
            continue

        if kind == "object":
            name = owner
        elif kind == "alias" and owner in object_aliases:
            name = object_aliases[owner]
        else:
            continue

        entry = props.setdefault(name, {})
        if attributes == ["location"]:
            vector = _as_vector(literal, 3)
            if vector is not None:
                entry["location"] = vector
        elif attributes == ["rotation_euler"]:
            vector = _as_vector(literal, 3)
            if vector is not None:
                entry["rotation_euler_deg"] = [angle * RADIANS_TO_DEGREES for angle in vector]
        elif attributes == ["rotation_euler_deg"]:
            vector = _as_vector(literal, 3)
            if vector is not None:
                entry["rotation_euler_deg"] = vector
        elif attributes == ["scale"]:
            vector = _as_vector(literal, 3)
            if vector is not None:
                entry["scale"] = vector
        elif attributes == ["data", "energy"]:
            if isinstance(literal, (int, float)) and not isinstance(literal, bool):
                entry["energy"] = float(literal)
        elif attributes == ["data", "color"]:
            vector = _as_vector(literal, 3)
            if vector is not None:
                entry["color"] = vector

    objects: Dict[str, Dict[str, Any]] = {}
    lights: Dict[str, Dict[str, Any]] = {}
    for name, entry in props.items():
        if "energy" in entry or "color" in entry:
            lights[name] = entry
        else:
            objects[name] = entry
    return {"objects": objects, "lights": lights, "shape_keys": shape_keys}
