"""Atomic application of validated DSL edits against a bpy-like ctx."""

from typing import Any, Dict, Sequence, Tuple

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

PERMISSIVE_SCOPE = Scope()
UNBOUNDED = float("inf")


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


def _material_index(obj: Any) -> Dict[str, Dict[str, Tuple[str, ...]]]:
    data = getattr(obj, "data", None)
    result = {}
    for material in getattr(data, "materials", ()) or ():
        if material is None:
            continue
        nodes = {}
        node_tree = getattr(material, "node_tree", None)
        if node_tree is not None:
            for node in node_tree.nodes:
                nodes[node.name] = tuple(inp.name for inp in node.inputs)
        result[material.name] = nodes
    return result


def index_from_ctx(ctx: Any) -> SceneIndex:
    """Derive a SceneIndex from a bpy-like ctx for apply-time preflight."""
    objects = []
    lights = []
    shape_keys = {}
    materials = {}
    for obj in ctx.objects:
        if getattr(obj, "type", None) == "LIGHT":
            lights.append(obj.name)
            continue
        objects.append(obj.name)
        bounds = _shape_key_bounds(obj)
        if bounds:
            shape_keys[obj.name] = bounds
        materials[obj.name] = _material_index(obj)
    return SceneIndex(
        objects=tuple(objects),
        lights=tuple(lights),
        shape_keys=shape_keys,
        materials=materials,
        bbox_min=(-UNBOUNDED, -UNBOUNDED, -UNBOUNDED),
        bbox_max=(UNBOUNDED, UNBOUNDED, UNBOUNDED),
    )


def _find_material(ctx: Any, obj: Any, material_name: str) -> Any:
    data = getattr(obj, "data", None)
    for material in getattr(data, "materials", ()) or ():
        if material is not None and material.name == material_name:
            return material
    return ctx.materials[material_name]


def _radians(values: Sequence[float]) -> Tuple[float, float, float]:
    return tuple(float(v) * DEG_TO_RAD for v in values)


def _apply_one(edit: Dict[str, Any], ctx: Any) -> None:
    op = edit["op"]
    if op == OP_SET_TRANSFORM:
        obj = ctx.objects[edit["object"]]
        if "location" in edit:
            obj.location = tuple(float(v) for v in edit["location"])
        if "rotation_euler_deg" in edit:
            obj.rotation_euler = _radians(edit["rotation_euler_deg"])
        if "scale" in edit:
            obj.scale = tuple(float(v) for v in edit["scale"])
    elif op == OP_SET_LIGHT:
        light = ctx.lights[edit["light"]]
        data = light.data
        if "color" in edit:
            data.color = tuple(float(v) for v in edit["color"])
        if "energy" in edit:
            data.energy = float(edit["energy"])
        if "location" in edit:
            light.location = tuple(float(v) for v in edit["location"])
        if "rotation_euler_deg" in edit:
            light.rotation_euler = _radians(edit["rotation_euler_deg"])
    elif op == OP_SET_SHAPE_KEY:
        obj = ctx.objects[edit["object"]]
        obj.data.shape_keys.key_blocks[edit["key"]].value = float(edit["value"])
    elif op == OP_SET_MATERIAL_INPUT:
        material = _find_material(ctx, ctx.objects[edit["object"]], edit["material"])
        node = material.node_tree.nodes[edit["node"]]
        target = node.inputs[edit["input"]]
        value = edit["value"]
        if isinstance(value, (list, tuple)):
            target.default_value = tuple(float(v) for v in value)
        else:
            target.default_value = float(value)
    else:
        raise ValueError("unknown op: %r" % (op,))


def apply_edits(edits: Sequence[Any], ctx: Any) -> ApplyResult:
    """Apply an edit list atomically: preflight all, then mutate ctx."""
    if isinstance(edits, (str, bytes)) or not isinstance(edits, (list, tuple)):
        return ApplyResult(ok=False, errors=("schema: edits must be a list",))
    index = index_from_ctx(ctx)
    all_errors = []
    for i, edit in enumerate(edits):
        errors = validate_edit(edit, index, PERMISSIVE_SCOPE)
        all_errors.extend("edits[%d]: %s" % (i, e) for e in errors)
    if all_errors:
        return ApplyResult(ok=False, errors=tuple(all_errors), applied=0)
    for edit in edits:
        _apply_one(edit, ctx)
    return ApplyResult(ok=True, applied=len(edits))
