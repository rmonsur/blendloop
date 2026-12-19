"""Validation rules for the safe edit DSL (spec 5.2)."""

import json
import math
from typing import Any, Mapping

from .dsl_types import (
    ALLOWED_FIELDS,
    COLOR_MAX,
    COLOR_MIN,
    ENERGY_MAX,
    ENERGY_MIN,
    MAX_MATERIAL_VALUE_LEN,
    OP_SET_LIGHT,
    OP_SET_MATERIAL_INPUT,
    OP_SET_SHAPE_KEY,
    OP_SET_TRANSFORM,
    SCALE_MAX,
    SCALE_MIN,
    VALID_OPS,
    SceneIndex,
    Scope,
    ValidationResult,
    in_bounds_errors,
    is_number,
    location_errors,
    vector_errors,
)


def _validate_transform(edit: Mapping[str, Any], index: SceneIndex, scope: Scope) -> list:
    errors = []
    name = edit.get("object")
    if not isinstance(name, str):
        return ["schema: object must be a string"]
    if not scope.placement:
        errors.append("scope_disabled: placement")
    if name not in index.objects:
        errors.append("unknown_object: %s" % name)
    if scope.allowed_objects is not None and name not in scope.allowed_objects:
        errors.append("out_of_scope_object: %s" % name)
    if name in scope.locked_objects:
        errors.append("locked_object: %s" % name)
    fields = [k for k in ("location", "rotation_euler_deg", "scale") if k in edit]
    if not fields:
        errors.append("empty_edit: %s" % OP_SET_TRANSFORM)
    for key in fields:
        label = "%s.%s" % (name, key)
        if key == "location":
            errors.extend(location_errors(edit[key], index, label))
        elif key == "rotation_euler_deg":
            errors.extend(vector_errors(edit[key], 3, label))
        else:
            vec_errors = vector_errors(edit[key], 3, label)
            errors.extend(vec_errors)
            if not vec_errors:
                errors.extend(in_bounds_errors(edit[key], [SCALE_MIN] * 3, [SCALE_MAX] * 3, label))
    return errors


def _validate_light(edit: Mapping[str, Any], index: SceneIndex, scope: Scope) -> list:
    errors = []
    name = edit.get("light")
    if not isinstance(name, str):
        return ["schema: light must be a string"]
    if not scope.lighting:
        errors.append("scope_disabled: lighting")
    if name not in index.lights:
        errors.append("unknown_light: %s" % name)
    if scope.allowed_lights is not None and name not in scope.allowed_lights:
        errors.append("out_of_scope_light: %s" % name)
    if name in scope.locked_lights:
        errors.append("locked_light: %s" % name)
    fields = [k for k in ("color", "energy", "location", "rotation_euler_deg") if k in edit]
    if not fields:
        errors.append("empty_edit: %s" % OP_SET_LIGHT)
    for key in fields:
        label = "%s.%s" % (name, key)
        if key == "color":
            vec_errors = vector_errors(edit[key], 3, label)
            errors.extend(vec_errors)
            if not vec_errors:
                errors.extend(in_bounds_errors(edit[key], [COLOR_MIN] * 3, [COLOR_MAX] * 3, label))
        elif key == "energy":
            value = edit[key]
            if not is_number(value):
                errors.append("schema: %s must be a number" % label)
            elif not _finite(value):
                errors.append("non_finite: %s" % label)
            elif not ENERGY_MIN <= value <= ENERGY_MAX:
                errors.append("out_of_bounds: %s" % label)
        elif key == "location":
            errors.extend(location_errors(edit[key], index, label))
        else:
            errors.extend(vector_errors(edit[key], 3, label))
    return errors


def _validate_shape_key(edit: Mapping[str, Any], index: SceneIndex, scope: Scope) -> list:
    errors = []
    name = edit.get("object")
    key = edit.get("key")
    if not isinstance(name, str):
        return ["schema: object must be a string"]
    if not isinstance(key, str):
        return ["schema: key must be a string"]
    if not scope.shape_keys:
        errors.append("scope_disabled: shape_keys")
    if name not in index.objects:
        errors.append("unknown_object: %s" % name)
    if scope.allowed_objects is not None and name not in scope.allowed_objects:
        errors.append("out_of_scope_object: %s" % name)
    if name in scope.locked_objects:
        errors.append("locked_object: %s" % name)
    bounds = index.shape_keys.get(name, {}).get(key)
    if bounds is None:
        errors.append("unknown_key: %s.%s" % (name, key))
    value = edit.get("value")
    if not is_number(value):
        errors.append("schema: value must be a number")
    elif not _finite(value):
        errors.append("non_finite: %s.%s" % (name, key))
    elif bounds is not None and not bounds[0] <= value <= bounds[1]:
        errors.append("out_of_bounds: %s.%s" % (name, key))
    return errors


def _validate_material_input(edit: Mapping[str, Any], index: SceneIndex, scope: Scope) -> list:
    errors = []
    names = [edit.get(k) for k in ("object", "material", "node", "input")]
    if not all(isinstance(n, str) for n in names):
        return ["schema: object, material, node, input must be strings"]
    name, material, node, input_name = names
    if not scope.materials:
        errors.append("scope_disabled: materials")
    if name not in index.objects:
        errors.append("unknown_object: %s" % name)
    if scope.allowed_objects is not None and name not in scope.allowed_objects:
        errors.append("out_of_scope_object: %s" % name)
    if name in scope.locked_objects:
        errors.append("locked_object: %s" % name)
    nodes = index.materials.get(name, {}).get(material)
    arity = None
    if nodes is None:
        errors.append("unknown_material: %s.%s" % (name, material))
    elif node not in nodes:
        errors.append("unknown_node: %s.%s" % (material, node))
    elif input_name not in nodes[node]:
        errors.append("unknown_input: %s.%s" % (node, input_name))
    else:
        arity = int(nodes[node][input_name])
    value = edit.get("value")
    label = "%s.%s.%s" % (name, material, input_name)
    is_color = "color" in input_name.lower()
    if arity == 1:
        if not is_number(value):
            errors.append("schema: %s expects a single number" % label)
        elif not _finite(value):
            errors.append("non_finite: %s" % label)
        elif is_color and not COLOR_MIN <= value <= COLOR_MAX:
            errors.append("out_of_bounds: %s" % label)
    elif arity is not None and arity > 1:
        if not isinstance(value, (list, tuple)) or len(value) != arity:
            errors.append("schema: %s expects %d numbers" % (label, arity))
        elif not all(is_number(v) for v in value):
            errors.append("schema: %s expects %d numbers" % (label, arity))
        elif not all(_finite(v) for v in value):
            errors.append("non_finite: %s" % label)
        elif is_color and not all(COLOR_MIN <= v <= COLOR_MAX for v in value):
            errors.append("out_of_bounds: %s" % label)
    else:
        # Unknown target already reported; still reject malformed value shapes.
        if is_number(value):
            if not _finite(value):
                errors.append("non_finite: %s" % label)
        elif isinstance(value, (list, tuple)) and 1 <= len(value) <= MAX_MATERIAL_VALUE_LEN:
            if not all(is_number(v) for v in value):
                errors.append("schema: %s value must be numeric" % label)
            elif not all(_finite(v) for v in value):
                errors.append("non_finite: %s" % label)
        else:
            errors.append("schema: %s value must be a number or list of numbers" % label)
    return errors


def _finite(value: float) -> bool:
    return math.isfinite(value)


_VALIDATORS = {
    OP_SET_TRANSFORM: _validate_transform,
    OP_SET_LIGHT: _validate_light,
    OP_SET_SHAPE_KEY: _validate_shape_key,
    OP_SET_MATERIAL_INPUT: _validate_material_input,
}


def validate_edit(edit: Any, index: SceneIndex, scope: Scope) -> list:
    if not isinstance(edit, dict):
        return ["schema: edit must be an object"]
    op = edit.get("op")
    if not isinstance(op, str) or op not in VALID_OPS:
        return ["unknown_op: %r" % (op,)]
    errors = ["unknown_field: %s" % k for k in sorted(set(edit) - ALLOWED_FIELDS[op])]
    errors.extend(_VALIDATORS[op](edit, index, scope))
    return errors


def validate(candidate_json: Any, scene_index: Any, scope: Any) -> ValidationResult:
    """Validate one candidate (JSON string or dict) against scene and scope."""
    index = scene_index if isinstance(scene_index, SceneIndex) else SceneIndex.from_dict(scene_index)
    scope_obj = scope if isinstance(scope, Scope) else Scope.from_dict(scope)
    if isinstance(candidate_json, str):
        try:
            candidate = json.loads(candidate_json)
        except (ValueError, TypeError) as exc:
            return ValidationResult(ok=False, errors=("invalid_json: %s" % exc,))
    else:
        candidate = candidate_json
    if not isinstance(candidate, dict):
        return ValidationResult(ok=False, errors=("schema: candidate must be an object",))
    edits = candidate.get("edits")
    if not isinstance(edits, list):
        return ValidationResult(ok=False, errors=("schema: candidate.edits must be a list",))
    all_errors = []
    normalized = []
    for i, edit in enumerate(edits):
        errors = validate_edit(edit, index, scope_obj)
        all_errors.extend("edits[%d]: %s" % (i, e) for e in errors)
        if not errors:
            normalized.append({k: edit[k] for k in ALLOWED_FIELDS[edit["op"]] if k in edit})
    if all_errors:
        return ValidationResult(ok=False, errors=tuple(all_errors))
    return ValidationResult(ok=True, edits=tuple(normalized))


def _parse_response(raw_text: Any):
    if not isinstance(raw_text, str):
        return None, "invalid_json: response must be a string"
    try:
        payload = json.loads(raw_text)
    except (ValueError, TypeError) as exc:
        return None, "invalid_json: %s" % exc
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(candidates, list) or not candidates:
        return None, 'schema: response must be {"candidates": [...]} with at least one candidate'
    return candidates, None


def _parse_and_validate(raw_text: Any, index: SceneIndex, scope: Scope):
    candidates, parse_error = _parse_response(raw_text)
    if parse_error:
        return [], [parse_error], 1
    valid = []
    errors = []
    invalid = 0
    for i, candidate in enumerate(candidates):
        result = validate(candidate, index, scope)
        if result.ok:
            valid.append(result.edits)
        else:
            invalid += 1
            errors.extend("candidates[%d]: %s" % (i, e) for e in result.errors)
    return valid, errors, invalid


def validate_with_retry(raw_text: Any, scene_index: Any, scope: Any, retry_fn: Any = None):
    """Parse and validate a model response, retrying once with the error text.

    Returns (valid_candidates, invalid_count): each valid candidate is a tuple
    of normalized edit dicts; invalid_count counts candidates (or an unparseable
    response as 1) that stayed invalid after the single optional retry.
    """
    index = scene_index if isinstance(scene_index, SceneIndex) else SceneIndex.from_dict(scene_index)
    scope_obj = scope if isinstance(scope, Scope) else Scope.from_dict(scope)
    valid, errors, invalid = _parse_and_validate(raw_text, index, scope_obj)
    if not errors or retry_fn is None:
        return valid, invalid
    retry_text = retry_fn("; ".join(errors))
    valid, _retry_errors, invalid = _parse_and_validate(retry_text, index, scope_obj)
    return valid, invalid
