"""Two-camera framing for the locked2 voxel set (pure stdlib, no bpy).

Same primary camera as locked/framing.py plus a second fixed camera on the
opposite side so a placement that only looks right from one view is penalised
by the second view. Goals are checked for visibility from both cameras.
"""

import copy
import math
from typing import Dict, Tuple

CAMERA_LOCATION = (10.0, -10.0, 18.0)
CAMERA2_LOCATION = (-11.0, -9.0, 17.0)
CAMERA_LENS_MM = 45.0
CAMERAS = {"Camera": CAMERA_LOCATION, "Camera2": CAMERA2_LOCATION}
HOUSE_HALF_M = 1.8          # half of the 3.6 m roof footprint
HOUSE_TOP_M = 3.8           # roof top height
VISIBLE_HEIGHT_FRACTION = 0.6
RAY_STEPS = 400
OBJECT_TOP_M: Dict[str, float] = {
    "House": 3.8, "Tree1": 4.05, "Tree2": 4.05, "LampPost1": 2.9,
    "LampPost2": 2.9, "Rock1": 0.8, "Rock2": 0.6,
}


def apply_framing(spec: dict) -> dict:
    """Return a copy of a scene spec with both locked cameras."""
    framed = copy.deepcopy(spec)
    framed["camera"] = dict(framed["camera"], location=CAMERA_LOCATION, lens_mm=CAMERA_LENS_MM)
    framed["second_camera"] = dict(
        framed["camera"], location=CAMERA2_LOCATION, lens_mm=CAMERA_LENS_MM
    )
    return framed


def _inside_house(x: float, y: float, z: float, house_xy: Tuple[float, float], house_yaw_deg: float) -> bool:
    yaw = math.radians(-house_yaw_deg)
    dx, dy = x - house_xy[0], y - house_xy[1]
    local_x = dx * math.cos(yaw) - dy * math.sin(yaw)
    local_y = dx * math.sin(yaw) + dy * math.cos(yaw)
    return abs(local_x) <= HOUSE_HALF_M and abs(local_y) <= HOUSE_HALF_M and z <= HOUSE_TOP_M


def hidden_by_house(name: str, xy: Tuple[float, float], house_xy: Tuple[float, float], house_yaw_deg: float, camera_location: Tuple[float, float, float] = CAMERA_LOCATION) -> bool:
    """True if the line from that camera to the object's upper body hits the House."""
    if name == "House":
        return False
    target = (xy[0], xy[1], OBJECT_TOP_M[name] * VISIBLE_HEIGHT_FRACTION)
    for step in range(1, RAY_STEPS):
        t = step / RAY_STEPS
        point = tuple(camera_location[i] + t * (target[i] - camera_location[i]) for i in range(3))
        if _inside_house(point[0], point[1], point[2], house_xy, house_yaw_deg):
            return True
    return False


def all_visible(positions: Dict[str, Tuple[float, float]], house_yaw_deg: float) -> bool:
    """Every object in `positions` is visible past the House from both cameras."""
    house_xy = positions["House"]
    for camera in CAMERAS.values():
        if any(hidden_by_house(name, xy, house_xy, house_yaw_deg, camera) for name, xy in positions.items()):
            return False
    return True
