"""Build the showcase guard tower in Blender (bpy; run headless via blender -b).

Usage:
    blender -b --python demo/showcase/build_scene.py -- --blend /tmp/showcase.blend \
        [--render /tmp/start.png]

Blocks are simple shapes from scene_spec.py; each semantic tower piece is a
group of cubes parented to one origin-anchored block so set_transform moves it.
"""

import argparse
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scene_spec  # noqa: E402

AREA_LIGHT_SIZE = 4.0
WORLD_COLOR = (0.36, 0.35, 0.33, 1.0)
WORLD_STRENGTH = 1.0
RENDER_SIZE = 256


def _flat_material(color, cache):
    key = tuple(round(float(c), 4) for c in color)
    if key in cache:
        return cache[key]
    material = bpy.data.materials.new("BlendLoopShowcase")
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
        bsdf.inputs["Roughness"].default_value = 0.9
        bsdf.inputs["Metallic"].default_value = 0.0
    cache[key] = material
    return material


def _add_box(name, size_whd, center, color, cache, scene):
    import bmesh
    from mathutils import Vector

    width, height, depth = size_whd
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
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
                parent = _add_box(name, (width, height, depth), local_center, color, cache, scene)
                parent.location = origin
                parent.rotation_euler = tuple(math.radians(a) for a in entry["rotation_euler_deg"])
            else:
                child = _add_box("%s.b%02d" % (name, index), (width, height, depth), local_center, color, cache, scene)
                child.parent = parent
                child.matrix_parent_inverse = Matrix.Identity(4)


def _apply_parenting(spec, scene):
    """Parent objects with a 'parent' key while keeping their start world pose."""
    import bpy

    bpy.context.view_layer.update()
    for name, entry in spec["objects"].items():
        parent_name = entry.get("parent")
        if not parent_name:
            continue
        child = bpy.data.objects[name]
        parent = bpy.data.objects[parent_name]
        child.parent = parent
        child.matrix_parent_inverse = parent.matrix_world.inverted()
    bpy.context.view_layer.update()


def _build_lights(spec, scene):
    for name, entry in spec["lights"].items():
        light_type = "POINT" if name == "LanternLight" else "AREA"
        light_data = bpy.data.lights.new(name, light_type)
        light_data.color = tuple(float(v) for v in entry["color"])
        light_data.energy = float(entry["energy"])
        if light_type == "AREA":
            light_data.size = AREA_LIGHT_SIZE
        obj = bpy.data.objects.new(name, light_data)
        scene.collection.objects.link(obj)
        obj.location = tuple(float(v) for v in entry["location"])
        obj.rotation_euler = tuple(math.radians(a) for a in entry["rotation_euler_deg"])
        _aim(obj, scene_spec.CAMERA_TARGET)


def _build_camera(spec, scene):
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = float(spec["camera"]["lens_mm"])
    cam_data.sensor_width = float(spec["camera"]["sensor_width"])
    cam = bpy.data.objects.new("Camera", cam_data)
    scene.collection.objects.link(cam)
    cam.location = tuple(float(v) for v in spec["camera"]["location"])
    _aim(cam, scene_spec.CAMERA_TARGET)
    scene.camera = cam


def build(spec, scene=None):
    """Rebuild the whole showcase scene from a spec dict."""
    scene_spec.validate_spec(spec)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = scene or bpy.context.scene
    cache = {}
    _build_objects(spec, cache, scene)
    _apply_parenting(spec, scene)
    _build_lights(spec, scene)
    _build_camera(spec, scene)
    world = bpy.data.worlds.new("BlendLoopShowcaseWorld")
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


def render_still(scene, path, engine_mode="eevee"):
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
    parser = argparse.ArgumentParser(description="Build the showcase guard tower")
    parser.add_argument("--blend", required=True)
    parser.add_argument("--render", default=None)
    args = parser.parse_args(argv)
    scene = build(scene_spec.START_SPEC)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(args.blend))
    if args.render:
        render_still(scene, os.path.abspath(args.render))
    print("SHOWCASE_BUILT %s" % os.path.abspath(args.blend))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
