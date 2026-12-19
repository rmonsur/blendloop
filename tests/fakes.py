"""Fakes mirroring the bpy attribute surface used by BlendLoop engine seams.

These are deliberately tiny: they model only the attributes the engine modules
read or write, matching real bpy semantics (name-indexed collections that
iterate over items, tuple-assignable vectors, radians on rotation_euler).
"""

import math


class NameCollection:
    """Mimics bpy_prop_collection: iterate items, index by name."""

    def __init__(self, items=()):
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, key):
        if isinstance(key, str):
            for item in self._items:
                if item.name == key:
                    return item
            raise KeyError(key)
        return self._items[key]

    def __contains__(self, key):
        if isinstance(key, str):
            return any(item.name == key for item in self._items)
        return key in self._items

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def add(self, item):
        self._items.append(item)
        return item


class FakeInput:
    def __init__(self, name, default_value=0.0):
        self.name = name
        self.default_value = default_value


class FakeNode:
    def __init__(self, name, inputs=()):
        self.name = name
        self.inputs = NameCollection(inputs)


class FakeNodeTree:
    def __init__(self, nodes=()):
        self.nodes = NameCollection(nodes)


class FakeMaterial:
    def __init__(self, name, node_tree=None):
        self.name = name
        self.node_tree = node_tree


class FakeShapeKeyBlock:
    def __init__(self, name, value=0.0, slider_min=0.0, slider_max=1.0):
        self.name = name
        self.value = value
        self.slider_min = slider_min
        self.slider_max = slider_max


class FakeShapeKeys:
    def __init__(self, key_blocks=()):
        self.key_blocks = NameCollection(key_blocks)


class FakeMeshData:
    def __init__(self, materials=(), shape_keys=None):
        self.materials = NameCollection(materials)
        self.shape_keys = shape_keys


class FakeLightData:
    def __init__(self, type="POINT", color=(1.0, 1.0, 1.0), energy=1000.0, size=0.25):
        self.type = type
        self.color = tuple(color)
        self.energy = energy
        self.size = size


class FakeCameraData:
    def __init__(self, lens=50.0, sensor_width=36.0):
        self.lens = lens
        self.sensor_width = sensor_width


class FakeObject:
    def __init__(
        self,
        name,
        type="MESH",
        data=None,
        location=(0.0, 0.0, 0.0),
        rotation_euler=(0.0, 0.0, 0.0),
        scale=(1.0, 1.0, 1.0),
        parent=None,
        dimensions=(1.0, 1.0, 1.0),
        bound_box=None,
        matrix_world=None,
    ):
        self.name = name
        self.type = type
        self.data = data
        self.location = tuple(float(v) for v in location)
        self.rotation_euler = tuple(float(v) for v in rotation_euler)
        self.scale = tuple(float(v) for v in scale)
        self.parent = parent
        self.dimensions = tuple(float(v) for v in dimensions)
        self.bound_box = bound_box
        self.matrix_world = matrix_world


class FakeScene:
    def __init__(self, objects=(), camera=None):
        self.objects = NameCollection(objects)
        self.camera = camera


class FakeContext:
    """Mirrors bpy.data: objects (incl. lights) and materials by name."""

    def __init__(self, objects=(), lights=None, materials=()):
        self.objects = NameCollection(objects)
        self.lights = {} if lights is None else dict(lights)
        self.materials = NameCollection(materials)


def identity_matrix():
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def translation_matrix(x, y, z):
    m = identity_matrix()
    m[0][3], m[1][3], m[2][3] = float(x), float(y), float(z)
    return m


def euler_xyz_matrix(rx, ry, rz):
    """Rotation matrix R = Rz @ Ry @ Rx for Euler XYZ radians (mathutils convention)."""
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx, 0.0],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx, 0.0],
        [-sy, cy * sx, cy * cx, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def box_corners(sx, sy, sz):
    """8 local corners of an axis-aligned box centered at the origin."""
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    return [
        (-hx, -hy, -hz),
        (hx, -hy, -hz),
        (hx, hy, -hz),
        (-hx, hy, -hz),
        (-hx, -hy, hz),
        (hx, -hy, hz),
        (hx, hy, hz),
        (-hx, hy, hz),
    ]
