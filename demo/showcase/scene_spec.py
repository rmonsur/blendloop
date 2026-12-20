"""Simple-shapes guard tower for the qualitative showcase (pure data, no bpy).

Blocked out from the user's voxel guard tower reference image. There is no
hidden goal: the reference is an image, so the run is scored only by the
verifier's pixel score (V) and reported as a qualitative before/after example.
"""

# Flat palette approximating the reference (RGB in [0, 1]).
STONE = (0.42, 0.44, 0.40)
STONE_DARK = (0.33, 0.35, 0.32)
STONE_LIGHT = (0.50, 0.52, 0.47)
WOOD = (0.52, 0.32, 0.14)
WOOD_DARK = (0.38, 0.23, 0.10)
WOOD_LIGHT = (0.62, 0.40, 0.18)
ROOF = (0.45, 0.16, 0.10)
ROOF_DARK = (0.34, 0.11, 0.07)
FLAG = (0.80, 0.08, 0.08)
POLE = (0.55, 0.55, 0.55)
LANTERN = (0.10, 0.10, 0.12)
LANTERN_GLOW = (1.0, 0.80, 0.25)
BACKDROP = (0.64, 0.62, 0.58)
FLOOR = (0.58, 0.56, 0.52)

# Block: (dx, dy, dz, width_x, height_z, depth_y, colour) relative to origin.
_TOWER_BASE = [
    (0.0, 0.0, 1.0, 2.4, 2.0, 2.4, STONE),
    (-1.15, -1.15, 1.05, 0.22, 2.1, 0.22, WOOD),
    (1.15, -1.15, 1.05, 0.22, 2.1, 0.22, WOOD),
    (-1.15, 1.15, 1.05, 0.22, 2.1, 0.22, WOOD),
    (1.15, 1.15, 1.05, 0.22, 2.1, 0.22, WOOD),
    (0.0, -1.21, 0.55, 0.7, 1.1, 0.08, WOOD_DARK),
    (0.0, 0.0, 2.05, 2.6, 0.15, 2.6, WOOD),
]
_TOWER_MID = [
    (0.0, 0.0, 0.75, 2.0, 1.5, 2.0, STONE_DARK),
    (-0.95, -0.95, 0.75, 0.16, 1.5, 0.16, WOOD),
    (0.95, -0.95, 0.75, 0.16, 1.5, 0.16, WOOD),
    (-0.95, 0.95, 0.75, 0.16, 1.5, 0.16, WOOD),
    (0.95, 0.95, 0.75, 0.16, 1.5, 0.16, WOOD),
    (0.0, 0.0, 1.55, 2.2, 0.12, 2.2, WOOD),
]
_LADDER = [
    (0.0, -0.22, 1.0, 0.08, 2.0, 0.08, WOOD_LIGHT),
    (0.0, 0.22, 1.0, 0.08, 2.0, 0.08, WOOD_LIGHT),
] + [
    (0.0, 0.0, 0.3 + 0.3 * i, 0.06, 0.06, 0.5, WOOD_LIGHT) for i in range(6)
]
_PLATFORM = [
    (0.0, 0.0, 0.0, 2.9, 0.18, 2.9, WOOD),
    (0.0, 0.0, -0.12, 3.0, 0.10, 3.0, WOOD_DARK),
    (-1.3, -1.3, 0.55, 0.14, 1.1, 0.14, WOOD),
    (1.3, -1.3, 0.55, 0.14, 1.1, 0.14, WOOD),
    (-1.3, 1.3, 0.55, 0.14, 1.1, 0.14, WOOD),
    (1.3, 1.3, 0.55, 0.14, 1.1, 0.14, WOOD),
    (0.0, -1.3, 1.05, 2.7, 0.10, 0.10, WOOD_LIGHT),
    (0.0, 1.3, 1.05, 2.7, 0.10, 0.10, WOOD_LIGHT),
    (-1.3, 0.0, 1.05, 0.10, 0.10, 2.7, WOOD_LIGHT),
    (1.3, 0.0, 1.05, 0.10, 0.10, 2.7, WOOD_LIGHT),
] + [
    (x, -1.3, 0.72, 0.07, 0.62, 0.07, WOOD) for x in (-0.8, -0.4, 0.0, 0.4, 0.8)
] + [
    (x, 1.3, 0.72, 0.07, 0.62, 0.07, WOOD) for x in (-0.8, -0.4, 0.0, 0.4, 0.8)
] + [
    (-1.3, y, 0.72, 0.07, 0.62, 0.07, WOOD) for y in (-0.8, -0.4, 0.0, 0.4, 0.8)
] + [
    (1.3, y, 0.72, 0.07, 0.62, 0.07, WOOD) for y in (-0.8, -0.4, 0.0, 0.4, 0.8)
]
_ROOF = [
    (-1.15, -1.15, 0.55, 0.16, 1.1, 0.16, WOOD),
    (1.15, -1.15, 0.55, 0.16, 1.1, 0.16, WOOD),
    (-1.15, 1.15, 0.55, 0.16, 1.1, 0.16, WOOD),
    (1.15, 1.15, 0.55, 0.16, 1.1, 0.16, WOOD),
    (0.0, 0.0, 1.30, 3.0, 0.22, 0.5, ROOF),
] + [
    (0.0, side * (0.25 + 0.5 * j), 1.18 - 0.20 * j, 3.0, 0.22, 0.5,
     ROOF if j % 2 == 0 else ROOF_DARK)
    for j in range(4) for side in (-1, 1)
]
_FLAG = [
    (0.0, 0.0, 0.5, 0.08, 1.0, 0.08, POLE),
    (0.25, 0.0, 0.85, 0.4, 0.28, 0.05, FLAG),
    (0.65, 0.0, 0.80, 0.4, 0.28, 0.05, FLAG),
    (0.45, 0.0, 0.55, 0.3, 0.22, 0.05, FLAG),
]
_LANTERN = [
    (0.0, 0.0, 0.50, 0.5, 0.08, 0.08, WOOD_DARK),
    (0.25, 0.0, 0.12, 0.28, 0.42, 0.28, LANTERN),
    (0.25, 0.0, 0.12, 0.20, 0.24, 0.30, LANTERN_GLOW),
    (0.25, 0.0, 0.36, 0.34, 0.08, 0.34, LANTERN),
]
_BACKDROP = [
    (0.0, 4.5, 5.5, 26.0, 15.0, 0.4, BACKDROP),
    (0.0, 0.0, -0.25, 26.0, 0.5, 18.0, FLOOR),
]

# Start pose is deliberately a little off in placement and lighting so the loop
# has something real to move and relight toward the reference image.
START_SPEC = {
    "objects": {
        "Backdrop": {"blocks": _BACKDROP, "location": (0.0, 0.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "TowerBase": {"blocks": _TOWER_BASE, "location": (0.0, 0.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "TowerMid": {"blocks": _TOWER_MID, "location": (0.28, 0.05, 2.1), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "Ladder": {"blocks": _LADDER, "location": (1.12, 0.25, 2.25), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "Platform": {"blocks": _PLATFORM, "location": (0.0, 0.22, 3.7), "rotation_euler_deg": (0.0, 0.0, 8.0)},
        "Roof": {"blocks": _ROOF, "location": (-0.28, 0.18, 5.15), "rotation_euler_deg": (0.0, 0.0, -6.0)},
        "Flag": {"blocks": _FLAG, "location": (0.15, 0.0, 6.5), "rotation_euler_deg": (0.0, 0.0, 25.0), "parent": "Roof"},
        "Lantern": {"blocks": _LANTERN, "location": (1.75, -0.55, 4.55), "rotation_euler_deg": (0.0, 0.0, 0.0)},
    },
    "lights": {
        "KeyLight": {"location": (3.0, -8.0, 6.5), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (0.82, 0.88, 1.0), "energy": 380.0},
        "FillLight": {"location": (-7.0, -4.0, 6.0), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (0.85, 0.90, 1.0), "energy": 160.0},
        "LanternLight": {"location": (1.75, -0.55, 4.7), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (1.0, 0.78, 0.3), "energy": 15.0},
    },
    "camera": {"location": (7.6, -10.2, 6.0), "lens_mm": 55.0, "sensor_width": 36.0},
}

CAMERA_TARGET = (0.0, 0.0, 3.5)
MOVABLE_OBJECTS = ("TowerBase", "TowerMid", "Ladder", "Platform", "Roof", "Lantern")
EDITABLE_LIGHTS = ("KeyLight", "FillLight", "LanternLight")
CONSTRAINT = "keep the Backdrop fixed"
TASK_TEXT = "Move the tower pieces and adjust the lights so the rendered scene matches the reference image."


def validate_spec(spec):
    """Fail fast on a malformed spec."""
    if not isinstance(spec, dict) or "objects" not in spec or "lights" not in spec:
        raise ValueError("spec must contain objects and lights")
    for name in MOVABLE_OBJECTS:
        if name not in spec["objects"]:
            raise ValueError("missing movable object %s" % name)
    for name, entry in spec["objects"].items():
        if not entry.get("blocks"):
            raise ValueError("object %s has no blocks" % name)
        for block in entry["blocks"]:
            if len(block) != 7:
                raise ValueError("bad block in %s: %r" % (name, block))
    for name, entry in spec["objects"].items():
        parent = entry.get("parent")
        if parent is not None:
            if parent not in spec["objects"] or parent == name:
                raise ValueError("bad parent %r for %s" % (parent, name))
            if name in MOVABLE_OBJECTS:
                raise ValueError("parented object %s must not be separately movable" % name)
    for name in EDITABLE_LIGHTS:
        if name not in spec["lights"]:
            raise ValueError("missing light %s" % name)
    return True
