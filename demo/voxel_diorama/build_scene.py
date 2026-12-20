"""Build the voxel diorama inside Blender (bpy; run headless via blender -b).

Usage:
    blender -b --python build_scene.py -- --state start --blend /tmp/start.blend \
        [--render /tmp/render.png] [--engine eevee]

Each semantic object (tree, house, lamp post, rock) is a group of blocky cubes
parented to one object, so `set_transform` moves the whole group. Flat colours
from scene_spec (our own voxel-style palette).
"""

import argparse
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goal  # noqa: E402
import scene_spec  # noqa: E402

AREA_LIGHT_SIZE = 5.0
WORLD_COLOR = (0.08, 0.10, 0.14, 1.0)
WORLD_STRENGTH = 1.0
RENDER_SIZE = 256


def _flat_material(color, cache):
    key = tuple(round(float(c), 4) for c in color)
    if key in cache:
        return cache[key]
    material = bpy.data.materials.new("BlendLoopVoxel")
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
        bsdf.inputs["Roughness"].default_value = 0.9
        bsdf.inputs["Metallic"].default_value = 0.0
    cache[key] = material
    return material


def _add_box(name, size_whd, center, color, cache, scene):
    """Create a cube mesh sized in geometry (object scale stays 1, clean bboxes)."""
    import bmesh
    from mathutils import Vector

    width, height, depth = size_whd
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    # Block tuples are (width_x, height_z, depth_y): Blender is Z-up.
    bmesh.ops.scale(bm, vec=Vector((width, depth, height)), verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(center), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(_flat_material(color, cache))
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def _aim(obj, target):
    import mathutils

    direction = mathutils.Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _build_objects(spec, cache, scene):
    from mathutils import Matrix

    for name, entry in spec["objects"].items():
        origin = tuple(float(v) for v in entry["location"])
        parent = None
        for index, block in enumerate(entry["blocks"]):
            dx, dy, dz, width, height, depth, color = block
            local_center = (dx, dy, dz)
            if index == 0:
                # Parent block: origin stays at the object's ground anchor so
                # set_transform moves/rotates the whole group around it.
                parent = _add_box(name, (width, height, depth), local_center, color, cache, scene)
                parent.location = origin
                parent.rotation_euler = tuple(math.radians(a) for a in entry["rotation_euler_deg"])
            else:
                child = _add_box("%s.b%02d" % (name, index), (width, height, depth), local_center, color, cache, scene)
                child.parent = parent
                child.matrix_parent_inverse = Matrix.Identity(4)


def _build_lights(spec, scene):
    for name, entry in spec["lights"].items():
        is_lamp = name.startswith("Lamp")
        light_type = "POINT" if is_lamp else "AREA"
        light_data = bpy.data.lights.new(name, light_type)
        light_data.color = tuple(float(v) for v in entry["color"])
        light_data.energy = float(entry["energy"])
        if light_type == "AREA":
            light_data.size = AREA_LIGHT_SIZE
        obj = bpy.data.objects.new(name, light_data)
        scene.collection.objects.link(obj)
        obj.location = tuple(float(v) for v in entry["location"])
        obj.rotation_euler = tuple(math.radians(a) for a in entry["rotation_euler_deg"])


def _build_camera(spec, scene):
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = float(spec["camera"]["lens_mm"])
    cam_data.sensor_width = float(spec["camera"]["sensor_width"])
    cam = bpy.data.objects.new("Camera", cam_data)
    scene.collection.objects.link(cam)
    cam.location = tuple(float(v) for v in spec["camera"]["location"])
    _aim(cam, scene_spec.CAMERA_TARGET)
    scene.camera = cam
    second = spec.get("second_camera")
    if second:
        cam2_data = bpy.data.cameras.new("Camera2")
        cam2_data.lens = float(second["lens_mm"])
        cam2_data.sensor_width = float(second["sensor_width"])
        cam2 = bpy.data.objects.new("Camera2", cam2_data)
        scene.collection.objects.link(cam2)
        cam2.location = tuple(float(v) for v in second["location"])
        _aim(cam2, scene_spec.CAMERA_TARGET)


def build(spec, scene=None):
    """Rebuild the whole scene from a spec dict; returns the Blender scene."""
    scene_spec.validate_spec(spec)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = scene or bpy.context.scene
    cache = {}
    _build_objects(spec, cache, scene)
    _build_lights(spec, scene)
    _build_camera(spec, scene)
    key = bpy.data.objects.get("KeyLight")
    if key is not None:
        _aim(key, scene_spec.CAMERA_TARGET)
    world = bpy.data.worlds.new("BlendLoopWorld")
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs[0].default_value = WORLD_COLOR
        background.inputs[1].default_value = WORLD_STRENGTH
    scene.world = world
    render = scene.render
    render.resolution_x = RENDER_SIZE
    render.resolution_y = RENDER_SIZE
    render.resolution_percentage = 100
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    return scene


def _render(scene, path, engine_mode):
    # read_factory_settings() can truncate sys.path: re-add the repo root first.
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    addon_dir = os.path.join(repo_root, "addon")
    if addon_dir not in sys.path:
        sys.path.insert(0, addon_dir)
    from blendloop import runner, worker_engines

    scene.render.engine = worker_engines.pick_engine(engine_mode, worker_engines.discover_engines())
    if engine_mode == "eevee" and hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = 8
    return runner.capture_current_render(scene, path)


def main(argv):
    parser = argparse.ArgumentParser(description="Build the voxel diorama scene")
    parser.add_argument("--state", choices=("start", "goal"), default="start")
    parser.add_argument("--blend", required=True)
    parser.add_argument("--render", default=None)
    parser.add_argument("--engine", choices=("eevee", "workbench"), default="eevee")
    args = parser.parse_args(argv)
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    addon_dir = os.path.join(repo_root, "addon")
    if addon_dir not in sys.path:
        sys.path.insert(0, addon_dir)
    spec = scene_spec.START_SPEC if args.state == "start" else goal.GOAL_SPEC
    scene = build(spec)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(args.blend))
    if args.render:
        _render(scene, os.path.abspath(args.render), args.engine)
    print("BUILT %s %s" % (args.state, os.path.abspath(args.blend)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]))
