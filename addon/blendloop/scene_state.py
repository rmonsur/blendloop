"""Scene snapshot extraction (spec 5.3). Pure data; no bpy import.

The caller passes a scene-like object mirroring bpy:
    scene.objects          iterable of Object (.name, .type, .location,
                           .rotation_euler [radians], .scale, .dimensions,
                           .parent, .matrix_world, .bound_box, .data)
    scene.camera           active camera Object or None

Public seam:
    extract_scene(scene_like) -> SceneSnapshot
    project_bboxes(snapshot, camera) -> list[BBox2D]
    make_camera_projector(camera_state) -> callable (x, y, z) -> (u, v, depth)
    scene_index_from_snapshot(snapshot) -> dsl.SceneIndex

Screen convention matches bpy_extras.object_utils.world_to_camera_view for a
square render: u right, v up, both in [0, 1], depth > 0 in front of camera.
Quadrants Q1..Q9 are row-major from the top-left of the rendered image, so Q1
is top-left (high v) and Q9 is bottom-right (low v) -- the same convention as
verifier.quadrant_errors.
"""

from typing import Any, Dict, Optional, Sequence, Tuple

from .dsl_types import SceneIndex
from .projection import project_bboxes
from .scene_types import (
    DEFAULT_BBOX_HALF_EXTENT,
    RAD_TO_DEG,
    BBox2D,
    CameraState,
    LightState,
    ObjectState,
    SceneSnapshot,
    ShapeKeyState,
)

__all__ = [
    "BBox2D",
    "CameraState",
    "LightState",
    "ObjectState",
    "SceneSnapshot",
    "ShapeKeyState",
    "extract_scene",
    "make_camera_projector",
    "project_bboxes",
    "scene_index_from_snapshot",
]


def _vec3(values: Any) -> Tuple[float, float, float]:
    seq = list(values)
    return (float(seq[0]), float(seq[1]), float(seq[2]))


def _rotation_euler_deg(values: Any) -> Tuple[float, float, float]:
    x, y, z = _vec3(values)
    return (x * RAD_TO_DEG, y * RAD_TO_DEG, z * RAD_TO_DEG)


def _matvec(matrix: Any, point: Sequence[float]) -> Tuple[float, float, float]:
    x, y, z = point
    return (
        float(matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z + matrix[0][3]),
        float(matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z + matrix[1][3]),
        float(matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z + matrix[2][3]),
    )


def _world_corners(obj: Any) -> Tuple[Tuple[float, float, float], ...]:
    local = getattr(obj, "bound_box", None)
    if not local:
        local = [(0.0, 0.0, 0.0)]
    matrix = getattr(obj, "matrix_world", None)
    if matrix is None:
        loc = _vec3(obj.location)
        return tuple((p[0] + loc[0], p[1] + loc[1], p[2] + loc[2]) for p in local)
    return tuple(_matvec(matrix, point) for point in local)


def _shape_keys(obj: Any) -> Tuple[ShapeKeyState, ...]:
    data = getattr(obj, "data", None)
    shape_keys = getattr(data, "shape_keys", None)
    blocks = getattr(shape_keys, "key_blocks", None)
    if not blocks:
        return ()
    return tuple(
        ShapeKeyState(
            name=block.name,
            value=float(block.value),
            min=float(block.slider_min),
            max=float(block.slider_max),
        )
        for block in blocks
    )


def _socket_arity(input_socket: Any) -> int:
    value = getattr(input_socket, "default_value", 0.0)
    if isinstance(value, (int, float)):
        return 1
    try:
        return len(value)
    except TypeError:
        return 1


def _materials(obj: Any) -> Dict[str, Dict[str, Dict[str, int]]]:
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


def _extract_light(obj: Any) -> LightState:
    data = obj.data
    size = getattr(data, "size", None)
    if size is None:
        size = getattr(data, "shadow_soft_size", 0.0)
    return LightState(
        name=obj.name,
        type=str(getattr(data, "type", "POINT")),
        color=_vec3(data.color),
        energy=float(data.energy),
        location=_vec3(obj.location),
        rotation_euler_deg=_rotation_euler_deg(obj.rotation_euler),
        size=float(size),
    )


def _extract_object(obj: Any) -> ObjectState:
    corners = _world_corners(obj)
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    zs = [c[2] for c in corners]
    parent = getattr(obj, "parent", None)
    return ObjectState(
        name=obj.name,
        location=_vec3(obj.location),
        rotation_euler_deg=_rotation_euler_deg(obj.rotation_euler),
        scale=_vec3(obj.scale),
        dimensions=_vec3(obj.dimensions),
        parent=None if parent is None else parent.name,
        shape_keys=_shape_keys(obj),
        materials=_materials(obj),
        bbox_world_corners=corners,
        bbox_world_min=(min(xs), min(ys), min(zs)),
        bbox_world_max=(max(xs), max(ys), max(zs)),
    )


def _extract_camera(camera: Any) -> Optional[CameraState]:
    if camera is None:
        return None
    data = camera.data
    return CameraState(
        location=_vec3(camera.location),
        rotation_euler_deg=_rotation_euler_deg(camera.rotation_euler),
        lens_mm=float(data.lens),
        sensor_width=float(data.sensor_width),
    )


def extract_scene(scene_like: Any) -> SceneSnapshot:
    """Extract a pure-data snapshot from a bpy-like scene."""
    objects = []
    lights = []
    for obj in scene_like.objects:
        obj_type = getattr(obj, "type", "MESH")
        if obj_type == "LIGHT":
            lights.append(_extract_light(obj))
        elif obj_type == "CAMERA":
            continue
        else:
            objects.append(_extract_object(obj))
    if objects:
        bbox_min = tuple(min(o.bbox_world_min[i] for o in objects) for i in range(3))
        bbox_max = tuple(max(o.bbox_world_max[i] for o in objects) for i in range(3))
    else:
        half = DEFAULT_BBOX_HALF_EXTENT
        bbox_min = (-half, -half, -half)
        bbox_max = (half, half, half)
    return SceneSnapshot(
        objects=tuple(objects),
        lights=tuple(lights),
        camera=_extract_camera(getattr(scene_like, "camera", None)),
        bbox_min=bbox_min,
        bbox_max=bbox_max,
    )


def scene_index_from_snapshot(snapshot: SceneSnapshot) -> SceneIndex:
    """Build the dsl.SceneIndex used by validate() from a snapshot."""
    return SceneIndex(
        objects=tuple(obj.name for obj in snapshot.objects),
        lights=tuple(light.name for light in snapshot.lights),
        shape_keys={
            obj.name: {key.name: (key.min, key.max) for key in obj.shape_keys}
            for obj in snapshot.objects
            if obj.shape_keys
        },
        materials={obj.name: obj.materials for obj in snapshot.objects if obj.materials},
        bbox_min=snapshot.bbox_min,
        bbox_max=snapshot.bbox_max,
    )

from .projection import make_camera_projector  # noqa: E402  (re-export)
