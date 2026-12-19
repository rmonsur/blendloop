"""Types, constants and scalar checks shared by the safe edit DSL."""

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

SCALE_MIN = 0.05
SCALE_MAX = 20.0
ENERGY_MIN = 0.0
ENERGY_MAX = 1e5
COLOR_MIN = 0.0
COLOR_MAX = 1.0
BBOX_MARGIN_RATIO = 0.5
MAX_MATERIAL_VALUE_LEN = 4
DEG_TO_RAD = math.pi / 180.0

OP_SET_TRANSFORM = "set_transform"
OP_SET_LIGHT = "set_light"
OP_SET_SHAPE_KEY = "set_shape_key"
OP_SET_MATERIAL_INPUT = "set_material_input"
VALID_OPS = (OP_SET_TRANSFORM, OP_SET_LIGHT, OP_SET_SHAPE_KEY, OP_SET_MATERIAL_INPUT)

ALLOWED_FIELDS = {
    OP_SET_TRANSFORM: frozenset(("op", "object", "location", "rotation_euler_deg", "scale")),
    OP_SET_LIGHT: frozenset(("op", "light", "color", "energy", "location", "rotation_euler_deg")),
    OP_SET_SHAPE_KEY: frozenset(("op", "object", "key", "value")),
    OP_SET_MATERIAL_INPUT: frozenset(("op", "object", "material", "node", "input", "value")),
}


@dataclass(frozen=True)
class SceneIndex:
    """Scene facts the validator needs, extracted from a SceneSnapshot."""

    objects: Tuple[str, ...]
    lights: Tuple[str, ...]
    shape_keys: Dict[str, Dict[str, Tuple[float, float]]] = field(default_factory=dict)
    materials: Dict[str, Dict[str, Dict[str, Dict[str, int]]]] = field(default_factory=dict)
    bbox_min: Tuple[float, float, float] = (-1.0, -1.0, -1.0)
    bbox_max: Tuple[float, float, float] = (1.0, 1.0, 1.0)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SceneIndex":
        shape_keys = {
            obj: {key: (float(bounds[0]), float(bounds[1])) for key, bounds in keys.items()}
            for obj, keys in dict(data.get("shape_keys", {})).items()
        }
        materials = {
            obj: {
                mat: {
                    node: {name: int(arity) for name, arity in inputs.items()}
                    for node, inputs in nodes.items()
                }
                for mat, nodes in mats.items()
            }
            for obj, mats in dict(data.get("materials", {})).items()
        }
        return cls(
            objects=tuple(data.get("objects", ())),
            lights=tuple(data.get("lights", ())),
            shape_keys=shape_keys,
            materials=materials,
            bbox_min=tuple(float(v) for v in data.get("bbox_min", (-1.0, -1.0, -1.0))),
            bbox_max=tuple(float(v) for v in data.get("bbox_max", (1.0, 1.0, 1.0))),
        )

    def location_bounds(self) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
        lows = []
        highs = []
        for lo, hi in zip(self.bbox_min, self.bbox_max):
            margin = BBOX_MARGIN_RATIO * (hi - lo)
            lows.append(lo - margin)
            highs.append(hi + margin)
        return tuple(lows), tuple(highs)


@dataclass(frozen=True)
class Scope:
    """User scope checkboxes plus optional allow-lists and locked targets."""

    placement: bool = True
    lighting: bool = True
    shape_keys: bool = True
    materials: bool = True
    allowed_objects: Optional[Tuple[str, ...]] = None
    allowed_lights: Optional[Tuple[str, ...]] = None
    locked_objects: Tuple[str, ...] = ()
    locked_lights: Tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Scope":
        def _names(key: str) -> Optional[Tuple[str, ...]]:
            value = data.get(key)
            return None if value is None else tuple(value)

        return cls(
            placement=bool(data.get("placement", True)),
            lighting=bool(data.get("lighting", True)),
            shape_keys=bool(data.get("shape_keys", True)),
            materials=bool(data.get("materials", True)),
            allowed_objects=_names("allowed_objects"),
            allowed_lights=_names("allowed_lights"),
            locked_objects=tuple(data.get("locked_objects", ())),
            locked_lights=tuple(data.get("locked_lights", ())),
        )


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: Tuple[str, ...] = ()
    edits: Tuple[Dict[str, Any], ...] = ()


@dataclass(frozen=True)
class ApplyResult:
    ok: bool
    errors: Tuple[str, ...] = ()
    applied: int = 0


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def vector_errors(value: Any, length: int, name: str) -> list:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return ["schema: %s must be %d numbers" % (name, length)]
    if not all(is_number(v) for v in value):
        return ["schema: %s must be %d numbers" % (name, length)]
    if not all(math.isfinite(v) for v in value):
        return ["non_finite: %s" % name]
    return []


def in_bounds_errors(
    vec: Sequence[float], lo: Sequence[float], hi: Sequence[float], name: str
) -> list:
    if all(lo[i] <= vec[i] <= hi[i] for i in range(len(vec))):
        return []
    return ["out_of_bounds: %s" % name]


def location_errors(value: Any, index: SceneIndex, name: str) -> list:
    errors = vector_errors(value, 3, name)
    if errors:
        return errors
    lo, hi = index.location_bounds()
    return in_bounds_errors(value, lo, hi, name)


def socket_arity(input_socket: Any) -> int:
    """Component count of a bpy-like node input socket (1 for scalar sockets)."""
    value = getattr(input_socket, "default_value", 0.0)
    if isinstance(value, (int, float)):
        return 1
    try:
        return len(value)
    except TypeError:
        return 1


def world_corners(obj: Any) -> list:
    """World-space bbox corners of a bpy-like object (bound_box + matrix_world)."""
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


def material_socket_arities(node_inputs):
    """Map socket name -> component count; the first socket wins on duplicate names.

    Blender nodes (Mix, Math, ...) can have several inputs with the same name
    (e.g. three 'Value' sockets or float + vector 'Factor'); keying by name
    alone would let a later socket overwrite the earlier one's arity.
    """
    arities = {}
    for input_socket in node_inputs:
        name = input_socket.name
        if name not in arities:
            arities[name] = socket_arity(input_socket)
    return arities


def find_input_socket(node_inputs, name):
    """Return the first input socket with this name (matching material_socket_arities)."""
    for input_socket in node_inputs:
        if input_socket.name == name:
            return input_socket
    raise KeyError(name)
