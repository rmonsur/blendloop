"""2D camera projection of world bounding boxes (spec 5.3). Pure numpy math."""

import math
from typing import Any, Callable, Sequence, Tuple

from .scene_types import BBox2D, CameraState, GRID_DIVISIONS, QUADRANT_NAMES, SceneSnapshot


def make_camera_projector(camera: CameraState) -> Callable[[float, float, float], Tuple[float, float, float]]:
    """Pure-numpy pinhole projector matching world_to_camera_view on square frames."""
    loc = camera.location
    rx, ry, rz = (math.radians(a) for a in camera.rotation_euler_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    # World rotation R = Rz @ Ry @ Rx (Blender Euler XYZ).
    r00, r01, r02 = cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx
    r10, r11, r12 = sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx
    r20, r21, r22 = -sy, cy * sx, cy * cx
    focal = camera.lens_mm / camera.sensor_width

    def project(x: float, y: float, z: float) -> Tuple[float, float, float]:
        dx, dy, dz = x - loc[0], y - loc[1], z - loc[2]
        cam_x = r00 * dx + r10 * dy + r20 * dz
        cam_y = r01 * dx + r11 * dy + r21 * dz
        cam_z = r02 * dx + r12 * dy + r22 * dz
        depth = -cam_z
        if depth <= 0.0:
            return (float("nan"), float("nan"), depth)
        return (0.5 + focal * cam_x / depth, 0.5 + focal * cam_y / depth, depth)

    return project


def _resolve_projector(snapshot: SceneSnapshot, camera: Any) -> Callable[[float, float, float], Tuple[float, float, float]]:
    if callable(camera):
        return camera
    state = camera if isinstance(camera, CameraState) else snapshot.camera
    if state is None:
        raise ValueError("no camera available for projection")
    return make_camera_projector(state)


def _quadrant_name(u: float, v: float) -> str:
    col = min(GRID_DIVISIONS - 1, max(0, int(u * GRID_DIVISIONS)))
    row_from_top = min(GRID_DIVISIONS - 1, max(0, int((1.0 - v) * GRID_DIVISIONS)))
    return QUADRANT_NAMES[row_from_top * GRID_DIVISIONS + col]


def _clamp01(value: float) -> float:
    return min(1.0, max(0.0, value))


def project_bboxes(snapshot: SceneSnapshot, camera: Any) -> Sequence[BBox2D]:
    """Project each object's 8 world bbox corners to a normalized screen bbox."""
    projector = _resolve_projector(snapshot, camera)
    boxes = []
    for obj in snapshot.objects:
        projected = [projector(corner[0], corner[1], corner[2]) for corner in obj.bbox_world_corners]
        if any(not math.isfinite(u) or not math.isfinite(v) or depth <= 0.0 for u, v, depth in projected):
            boxes.append(BBox2D(obj.name, None, None, None, None, None, False))
            continue
        us = [u for u, _v, _d in projected]
        vs = [v for _u, v, _d in projected]
        raw_u0, raw_u1 = min(us), max(us)
        raw_v0, raw_v1 = min(vs), max(vs)
        if raw_u1 < 0.0 or raw_u0 > 1.0 or raw_v1 < 0.0 or raw_v0 > 1.0:
            boxes.append(BBox2D(obj.name, None, None, None, None, None, False))
            continue
        u0, u1 = _clamp01(raw_u0), _clamp01(raw_u1)
        v0, v1 = _clamp01(raw_v0), _clamp01(raw_v1)
        center_u, center_v = (u0 + u1) / 2.0, (v0 + v1) / 2.0
        boxes.append(BBox2D(obj.name, u0, v0, u1, v1, _quadrant_name(center_u, center_v), True))
    return boxes
