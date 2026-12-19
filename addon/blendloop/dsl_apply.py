"""Atomic application of validated DSL edits against a bpy-like ctx.

apply_edits(edits, ctx, scope=None) preflights every edit against a SceneIndex
derived from ctx itself (real world-space bbox, shape-key bounds, material
sockets, light names) plus the caller's Scope, then applies with a rollback
journal so any failure mid-apply restores the scene untouched.
"""

from typing import Any, Dict, List, Sequence, Tuple

from .dsl_types import (
    ApplyResult,
    DEG_TO_RAD,
    OP_SET_LIGHT,
    OP_SET_MATERIAL_INPUT,
    OP_SET_SHAPE_KEY,
    OP_SET_TRANSFORM,
    SceneIndex,
    Scope,
)
from .dsl_validate import validate_edit

DEFAULT_BBOX_HALF_EXTENT = 1.0

JournalEntry = Tuple[Any, str, Any]


def _socket_arity(input_socket: Any) -> int:
    value = getattr(input_socket, "default_value", 0.0)
    if isinstance(value, (int, float)):
        return 1
    try:
        return len(value)
    except TypeError:
        return 1


def _shape_key_bounds(obj: Any) -> Dict[str, Tuple[float, float]]:
    data = getattr(obj, "data", None)
    shape_keys = getattr(data, "shape_keys", None)
    blocks = getattr(shape_keys, "key_blocks", None)
    if not blocks:
        return {}
    return {
        block.name: (float(block.slider_min), float(block.slider_max))
        for block in blocks
    }


def _material_index(obj: Any) -> Dict[str, Dict[str, Dict[str, int]]]:
    data = getattr(obj, "data", None)
    result = {}
    for material in getattr(data, "materials", ()) or ():
        if material is None:
            continue
        nodes = {}
        node_tree = getattr(material, "node_tree", None)
        if node_tree is not None:
            for node in node_tree.nodes:
                nodes[node.name] = {inp.name: _socket_arity(inp) for inp in node.inputs}
        result[material.name] = nodes
    return result


def _world_corners(obj: Any) -> List[Tuple[float, float, float]]:
    local = getattr(obj, "bound_box", None)
    if not local:
        local = [(0.0, 0.0, 0.0)]
    matrix = getattr(obj, "matrix_world", None)
    if matrix is None:
        loc = tuple(float(v) for v in obj.location)
        return [(p[0] + loc[0], p[1] + loc[1], p[2] + loc[2]) for p in local]
    return [
        (
            float(matrix[0][0] * p[0] + matrix[0][1] * p[1] + matrix[0][2] * p[2] + matrix[0][3]),
            float(matrix[1][0] * p[0] + matrix[1][1] * p[1] + matrix[1][2] * p[2] + matrix[1][3]),
            float(matrix[2][0] * p[0] + matrix[2][1] * p[1] + matrix[2][2] * p[2] + matrix[2][3]),
        )
        for p in local
    ]


def index_from_ctx(ctx: Any) -> SceneIndex:
    """Derive a SceneIndex from a bpy-like ctx (real bbox, sockets, bounds)."""
    objects = []
    lights = []
    shape_keys = {}
    materials = {}
    corners = []
    for obj in ctx.objects:
        obj_type = getattr(obj, "type", None)
        if obj_type == "LIGHT":
            lights.append(obj.name)
            continue
        if obj_type == "CAMERA":
            continue
        objects.append(obj.name)
        corners.extend(_world_corners(obj))
        bounds = _shape_key_bounds(obj)
        if bounds:
            shape_keys[obj.name] = bounds
        materials[obj.name] = _material_index(obj)
    if corners:
        bbox_min = tuple(min(c[i] for c in corners) for i in range(3))
        bbox_max = tuple(max(c[i] for c in corners) for i in range(3))
    else:
        half = DEFAULT_BBOX_HALF_EXTENT
        bbox_min = (-half, -half, -half)
        bbox_max = (half, half, half)
    return SceneIndex(
        objects=tuple(objects),
        lights=tuple(lights),
        shape_keys=shape_keys,
        materials=materials,
        bbox_min=bbox_min,
        bbox_max=bbox_max,
    )


def _find_material(ctx: Any, obj: Any, material_name: str) -> Any:
    data = getattr(obj, "data", None)
    for material in getattr(data, "materials", ()) or ():
        if material is not None and material.name == material_name:
            return material
    return ctx.materials[material_name]


def _radians(values: Sequence[float]) -> Tuple[float, float, float]:
    return tuple(float(v) * DEG_TO_RAD for v in values)


def _copy_value(value: Any) -> Any:
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return tuple(value)
    except TypeError:
        return value


def _set(target: Any, attr: str, value: Any, journal: List[JournalEntry]) -> None:
    old = _copy_value(getattr(target, attr))
    journal.append((target, attr, old))
    setattr(target, attr, value)


def _rollback(journal: List[JournalEntry]) -> None:
    for target, attr, old in reversed(journal):
        try:
            setattr(target, attr, old)
        except Exception:
            pass


def _apply_one(edit: Dict[str, Any], ctx: Any, journal: List[JournalEntry]) -> None:
    op = edit["op"]
    if op == OP_SET_TRANSFORM:
        obj = ctx.objects[edit["object"]]
        if "location" in edit:
            _set(obj, "location", tuple(float(v) for v in edit["location"]), journal)
        if "rotation_euler_deg" in edit:
            _set(obj, "rotation_euler", _radians(edit["rotation_euler_deg"]), journal)
        if "scale" in edit:
            _set(obj, "scale", tuple(float(v) for v in edit["scale"]), journal)
    elif op == OP_SET_LIGHT:
        light = ctx.lights[edit["light"]]
        data = light.data
        if "color" in edit:
            _set(data, "color", tuple(float(v) for v in edit["color"]), journal)
        if "energy" in edit:
            _set(data, "energy", float(edit["energy"]), journal)
        if "location" in edit:
            _set(light, "location", tuple(float(v) for v in edit["location"]), journal)
        if "rotation_euler_deg" in edit:
            _set(light, "rotation_euler", _radians(edit["rotation_euler_deg"]), journal)
    elif op == OP_SET_SHAPE_KEY:
        obj = ctx.objects[edit["object"]]
        key_block = obj.data.shape_keys.key_blocks[edit["key"]]
        _set(key_block, "value", float(edit["value"]), journal)
    elif op == OP_SET_MATERIAL_INPUT:
        material = _find_material(ctx, ctx.objects[edit["object"]], edit["material"])
        node = material.node_tree.nodes[edit["node"]]
        target = node.inputs[edit["input"]]
        value = edit["value"]
        if isinstance(value, (list, tuple)):
            new_value = tuple(float(v) for v in value)
        else:
            new_value = float(value)
        _set(target, "default_value", new_value, journal)
    else:
        raise ValueError("unknown op: %r" % (op,))


def apply_edits(edits: Sequence[Any], ctx: Any, scope: Any = None) -> ApplyResult:
    """Apply an edit list atomically against ctx, enforcing scope and bounds.

    scope defaults to all edit families enabled with no locks; pass the user's
    Scope to enforce allow-lists and locked targets.
    """
    if isinstance(edits, (str, bytes)) or not isinstance(edits, (list, tuple)):
        return ApplyResult(ok=False, errors=("schema: edits must be a list",))
    scope_obj = scope if isinstance(scope, Scope) else (Scope() if scope is None else Scope.from_dict(scope))
    index = index_from_ctx(ctx)
    all_errors = []
    for i, edit in enumerate(edits):
        errors = validate_edit(edit, index, scope_obj)
        all_errors.extend("edits[%d]: %s" % (i, e) for e in errors)
    if all_errors:
        return ApplyResult(ok=False, errors=tuple(all_errors), applied=0)
    journal: List[JournalEntry] = []
    try:
        for edit in edits:
            _apply_one(edit, ctx, journal)
    except Exception as exc:
        _rollback(journal)
        return ApplyResult(ok=False, errors=("apply_failed: %s" % exc,), applied=0)
    return ApplyResult(ok=True, applied=len(edits))
