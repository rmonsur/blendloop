"""Static parser for BlenderGym hidden goal.py scripts (never executes them).

Public seam:
    parse_goal_script(source: str) -> dict

Returns the normalized state shape documented in bench/param_error.py:
    {"objects": {...}, "lights": {...}, "shape_keys": {...}}

Only literal assignments are read; comments, helper functions and
unrecognized expressions are ignored. Placement/Lighting goals in the dataset
use four forms: ``alias = bpy.data.objects['Name']``, ``alias.location = (...)``,
``alias.data.energy = e`` and ``alias.data.color = (...)``.
"""

import ast
import math
from typing import Any, Dict, List, Optional, Tuple

RADIANS_TO_DEGREES = 180.0 / math.pi


def as_scalar(value: Any) -> Optional[float]:
    """Finite real number (rejects bool, strings, NaN, inf, overflowing ints)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def as_vector(value: Any, length: int) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    result: List[float] = []
    for item in value:
        number = as_scalar(item)
        if number is None:
            return None
        result.append(number)
    return result


# ---------------------------------------------------------------------------
# Static goal.py parser (never executes the hidden script)
# ---------------------------------------------------------------------------

def _literal(node: ast.AST) -> Optional[Any]:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError, OverflowError):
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
        scalar = as_scalar(literal)
        if kind == "keyblock":
            if attributes == ["value"] and scalar is not None:
                shape_keys[owner] = scalar
            continue
        if kind == "alias" and owner in keyblock_aliases:
            if attributes == ["value"] and scalar is not None:
                shape_keys[keyblock_aliases[owner]] = scalar
            continue

        if kind == "object":
            name = owner
        elif kind == "alias" and owner in object_aliases:
            name = object_aliases[owner]
        else:
            continue

        entry = props.setdefault(name, {})
        if attributes == ["location"]:
            vector = as_vector(literal, 3)
            if vector is not None:
                entry["location"] = vector
        elif attributes == ["rotation_euler"]:
            vector = as_vector(literal, 3)
            if vector is not None:
                entry["rotation_euler_deg"] = [angle * RADIANS_TO_DEGREES for angle in vector]
        elif attributes == ["rotation_euler_deg"]:
            vector = as_vector(literal, 3)
            if vector is not None:
                entry["rotation_euler_deg"] = vector
        elif attributes == ["scale"]:
            vector = as_vector(literal, 3)
            if vector is not None:
                entry["scale"] = vector
        elif attributes == ["data", "energy"]:
            if scalar is not None:
                entry["energy"] = scalar
        elif attributes == ["data", "color"]:
            vector = as_vector(literal, 3)
            if vector is not None:
                entry["color"] = vector

    objects: Dict[str, Dict[str, Any]] = {}
    lights: Dict[str, Dict[str, Any]] = {}
    for name, entry in props.items():
        if not entry:
            continue
        if "energy" in entry or "color" in entry:
            lights[name] = entry
        else:
            objects[name] = entry
    return {"objects": objects, "lights": lights, "shape_keys": shape_keys}
