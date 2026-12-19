"""Pure-data types for scene snapshots and 2D projections (spec 5.3)."""

import json
import math
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

RAD_TO_DEG = 180.0 / math.pi
DEFAULT_BBOX_HALF_EXTENT = 1.0
GRID_DIVISIONS = 3
QUADRANT_NAMES = tuple("Q%d" % i for i in range(1, GRID_DIVISIONS * GRID_DIVISIONS + 1))
EXCLUDED_OBJECT_TYPES = ("LIGHT", "CAMERA")


@dataclass(frozen=True)
class ShapeKeyState:
    name: str
    value: float
    min: float
    max: float


@dataclass(frozen=True)
class CameraState:
    location: Tuple[float, float, float]
    rotation_euler_deg: Tuple[float, float, float]
    lens_mm: float
    sensor_width: float


@dataclass(frozen=True)
class ObjectState:
    name: str
    location: Tuple[float, float, float]
    rotation_euler_deg: Tuple[float, float, float]
    scale: Tuple[float, float, float]
    dimensions: Tuple[float, float, float]
    parent: Optional[str]
    shape_keys: Tuple[ShapeKeyState, ...]
    materials: Dict[str, Dict[str, Tuple[str, ...]]]
    bbox_world_corners: Tuple[Tuple[float, float, float], ...]
    bbox_world_min: Tuple[float, float, float]
    bbox_world_max: Tuple[float, float, float]


@dataclass(frozen=True)
class LightState:
    name: str
    type: str
    color: Tuple[float, float, float]
    energy: float
    location: Tuple[float, float, float]
    rotation_euler_deg: Tuple[float, float, float]
    size: float


@dataclass(frozen=True)
class SceneSnapshot:
    objects: Tuple[ObjectState, ...]
    lights: Tuple[LightState, ...]
    camera: Optional[CameraState]
    bbox_min: Tuple[float, float, float]
    bbox_max: Tuple[float, float, float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "objects": [
                {
                    "name": obj.name,
                    "location": list(obj.location),
                    "rotation_euler_deg": list(obj.rotation_euler_deg),
                    "scale": list(obj.scale),
                    "dimensions": list(obj.dimensions),
                    "parent": obj.parent,
                    "shape_keys": [
                        {"name": key.name, "value": key.value, "min": key.min, "max": key.max}
                        for key in obj.shape_keys
                    ],
                    "materials": {
                        mat: {node: list(inputs) for node, inputs in nodes.items()}
                        for mat, nodes in obj.materials.items()
                    },
                    "bbox_world_corners": [list(corner) for corner in obj.bbox_world_corners],
                    "bbox_world_min": list(obj.bbox_world_min),
                    "bbox_world_max": list(obj.bbox_world_max),
                }
                for obj in self.objects
            ],
            "lights": [
                {
                    "name": light.name,
                    "type": light.type,
                    "color": list(light.color),
                    "energy": light.energy,
                    "location": list(light.location),
                    "rotation_euler_deg": list(light.rotation_euler_deg),
                    "size": light.size,
                }
                for light in self.lights
            ],
            "camera": None
            if self.camera is None
            else {
                "location": list(self.camera.location),
                "rotation_euler_deg": list(self.camera.rotation_euler_deg),
                "lens_mm": self.camera.lens_mm,
                "sensor_width": self.camera.sensor_width,
            },
            "bbox_min": list(self.bbox_min),
            "bbox_max": list(self.bbox_max),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"))


@dataclass(frozen=True)
class BBox2D:
    object: str
    u0: Optional[float]
    v0: Optional[float]
    u1: Optional[float]
    v1: Optional[float]
    quadrant: Optional[str]
    visible: bool
