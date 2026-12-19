"""Voxel diorama scene specification (pure data, no bpy).

The diorama is built from blocky cubes in our own flat colour palette. Each
semantic object (tree, house, lamp post, rock) is a group of cubes parented to
a single object so BlendLoop's `set_transform` moves the whole group; lighting
is ordinary Blender lights (`set_light`). GOAL_SPEC is the hidden goal state:
the same diorama with several objects moved/rotated and the lighting changed
to a sunset mood. It is written by us, so 3D parameter error is measured
exactly the same way BlenderGym does (position error m, rotation deg, light
colour/energy error) - and it is never visible to the loop.
"""

# Own flat voxel-style palette (RGB in [0, 1]).
GRASS = (0.373, 0.616,0.353)
PATH = (0.839,0.749,0.569)
TRUNK = (0.545,0.353,0.169)
LEAF = (0.216,0.502,0.325)
WALL = (0.788,0.447,0.302)
ROOF = (0.478,0.290,0.196)
DOOR = (0.290,0.204,0.157)
POST = (0.420,0.420,0.420)
LAMP_HEAD = (1.000,0.851,0.627)
ROCK = (0.604,0.604,0.604)

# Block: (dx, dy, dz, width_x, height_z, depth_y, colour) relative to the object origin
# (Blender is Z-up, so height is the Z extent and depth is the Y extent).
_ISLAND_BLOCKS = [
    (0.0, 0.0, -0.6, 11.0, 1.2, 11.0, GRASS),
    (0.0, -3.4, 0.05, 7.0, 0.2, 1.2, PATH),
]
_TREE_BLOCKS = [
    (0.0, 0.0, 2.2, 1.8, 1.2, 1.8, LEAF),
    (0.0, 0.0, 0.8, 0.6, 1.6, 0.6, TRUNK),
    (0.0, 0.0, 3.2, 1.2, 0.8, 1.2, LEAF),
    (0.0, 0.0, 3.8, 0.7, 0.5, 0.7, LEAF),
]
_HOUSE_BLOCKS = [
    (0.0, 0.0, 1.5, 3.2, 2.2, 3.0, WALL),
    (0.0, 0.0, 3.3, 3.6, 1.0, 3.6, ROOF),
    (0.0, -1.15, 1.1, 0.9, 1.6, 0.2, DOOR),
]
_LAMP_BLOCKS = [
    (0.0, 0.0, 2.6, 0.8, 0.6, 0.8, LAMP_HEAD),
    (0.0, 0.0, 1.2, 0.25, 2.4, 0.25, POST),
]
_ROCK1_BLOCKS = [(0.0, 0.0, 0.45, 0.9, 0.7, 0.9, ROCK)]
_ROCK2_BLOCKS = [(0.0, 0.0, 0.35, 0.7, 0.5, 0.7, ROCK)]

CAMERA_LOCATION = (19.0, -18.0, 14.0)
CAMERA_TARGET = (0.0, 0.0, 1.5)
CAMERA_LENS_MM = 50.0
CAMERA_SENSOR_WIDTH = 36.0

START_SPEC = {
    "objects": {
        "Island": {"blocks": _ISLAND_BLOCKS, "location": (0.0, 0.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "Tree1": {"blocks": _TREE_BLOCKS, "location": (-3.2, 1.8, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "Tree2": {"blocks": _TREE_BLOCKS, "location": (3.4, 2.6, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "House": {"blocks": _HOUSE_BLOCKS, "location": (0.5, -2.2, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "LampPost1": {"blocks": _LAMP_BLOCKS, "location": (-2.5, -3.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "LampPost2": {"blocks": _LAMP_BLOCKS, "location": (2.6, -3.4, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "Rock1": {"blocks": _ROCK1_BLOCKS, "location": (3.8, -1.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "Rock2": {"blocks": _ROCK2_BLOCKS, "location": (-4.0, -1.2, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
    },
    "lights": {
        "KeyLight": {"location": (8.0, -7.0, 9.0), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (1.0, 0.95, 0.9), "energy": 2600.0},
        "LampLight1": {"location": (-2.5, -3.0, 2.8), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (1.0, 0.8, 0.55), "energy": 140.0},
        "LampLight2": {"location": (2.6, -3.4, 2.8), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (1.0, 0.8, 0.55), "energy": 140.0},
    },
    "camera": {"location": CAMERA_LOCATION, "lens_mm": CAMERA_LENS_MM, "sensor_width": CAMERA_SENSOR_WIDTH},
}

# Hidden goal: moved/rotated objects + sunset lighting. Same names, same blocks.
GOAL_SPEC = {
    "objects": {
        "Island": {"blocks": _ISLAND_BLOCKS, "location": (0.0, 0.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "Tree1": {"blocks": _TREE_BLOCKS, "location": (-1.4, 2.6, 0.0), "rotation_euler_deg": (0.0, 0.0, 90.0)},
        "Tree2": {"blocks": _TREE_BLOCKS, "location": (4.4, 1.6, 0.0), "rotation_euler_deg": (0.0, 0.0, 45.0)},
        "House": {"blocks": _HOUSE_BLOCKS, "location": (-1.6, -3.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 15.0)},
        "LampPost1": {"blocks": _LAMP_BLOCKS, "location": (-2.5, -3.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
        "LampPost2": {"blocks": _LAMP_BLOCKS, "location": (4.2, -3.8, 0.0), "rotation_euler_deg": (0.0, 0.0, -20.0)},
        "Rock1": {"blocks": _ROCK1_BLOCKS, "location": (2.2, -0.2, 0.0), "rotation_euler_deg": (0.0, 0.0, 30.0)},
        "Rock2": {"blocks": _ROCK2_BLOCKS, "location": (-4.0, -1.2, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
    },
    "lights": {
        "KeyLight": {"location": (11.0, -5.0, 5.5), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (1.0, 0.52, 0.26), "energy": 3600.0},
        "LampLight1": {"location": (-2.5, -3.0, 2.8), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (1.0, 0.72, 0.4), "energy": 220.0},
        "LampLight2": {"location": (4.2, -3.8, 2.8), "rotation_euler_deg": (0.0, 0.0, 0.0), "color": (1.0, 0.75, 0.45), "energy": 90.0},
    },
    "camera": {"location": CAMERA_LOCATION, "lens_mm": CAMERA_LENS_MM, "sensor_width": CAMERA_SENSOR_WIDTH},
}

MOVABLE_OBJECTS = ("Tree1", "Tree2", "House", "LampPost1", "LampPost2", "Rock1", "Rock2")


def state_of(spec):
    """Strip blocks/build info -> the editable state dict used for param error."""
    return {
        "objects": {
            name: {
                "location": tuple(float(v) for v in entry["location"]),
                "rotation_euler_deg": tuple(float(v) for v in entry["rotation_euler_deg"]),
            }
            for name, entry in spec["objects"].items()
        },
        "lights": {
            name: {
                "location": tuple(float(v) for v in entry["location"]),
                "rotation_euler_deg": tuple(float(v) for v in entry["rotation_euler_deg"]),
                "color": tuple(float(v) for v in entry["color"]),
                "energy": float(entry["energy"]),
            }
            for name, entry in spec["lights"].items()
        },
    }


def validate_spec(spec):
    """Fail fast on an unusable diorama spec."""
    if not isinstance(spec, dict) or "objects" not in spec or "lights" not in spec:
        raise ValueError("spec must contain 'objects' and 'lights'")
    for name, entry in spec["objects"].items():
        if not entry.get("blocks"):
            raise ValueError("object %r has no blocks" % name)
        if len(entry["location"]) != 3 or len(entry["rotation_euler_deg"]) != 3:
            raise ValueError("object %r needs 3-vectors for location/rotation" % name)
        for block in entry["blocks"]:
            if len(block) != 7:
                raise ValueError("object %r has a malformed block %r" % (name, block[:1]))
    for name, entry in spec["lights"].items():
        for field in ("location", "rotation_euler_deg", "color"):
            if len(entry[field]) != 3:
                raise ValueError("light %r field %r must be a 3-vector" % (name, field))
        if float(entry["energy"]) < 0:
            raise ValueError("light %r energy must be >= 0" % name)
    return spec
