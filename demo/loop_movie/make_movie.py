"""Render the loop movie's 3D frames from a logged loop.json (Blender 5.3, EEVEE).

    blender -b --python demo/loop_movie/make_movie.py -- \
        [--variant-dir demo/voxel_diorama/locked/out-post-freeze/variant_04] \
        [--out demo/loop_movie/out/variant_04.mp4] [--keep-frames]

Rebuilds the voxel scene with build_scene.build(START_SPEC + framing), replays
the logged rounds from replay.py (no model calls), renders 1920x1080 frames
with a slow 20-degree camera orbit, then hands the frames to composite.py
(.venv Python + Pillow + ffmpeg) for the heatmap inset, text overlay and final
cross-fade to the locked reference image.
"""

import argparse
import math
import os
import shutil
import subprocess
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(DEMO_DIR)
LOCKED_DIR = os.path.join(DEMO_DIR, "voxel_diorama", "locked")
for _path in (os.path.join(REPO, "addon"), REPO, os.path.join(DEMO_DIR, "voxel_diorama"), LOCKED_DIR, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import build_scene  # noqa: E402
import framing  # noqa: E402
import replay  # noqa: E402
import scene_spec  # noqa: E402

DEFAULT_VARIANT = os.path.join(DEMO_DIR, "voxel_diorama", "locked", "out-post-freeze", "variant_04")
DEFAULT_OUT = os.path.join(HERE, "out", "variant_04.mp4")
WIDTH = 1920
HEIGHT = 1080
SAMPLES = 8
GHOST_COLOR = (0.55, 0.82, 1.0, 1.0)
GHOST_ALPHA = 0.25


def _restore_paths():
    for path in (os.path.join(REPO, "addon"), REPO, os.path.join(DEMO_DIR, "voxel_diorama"), LOCKED_DIR, HERE):
        if path not in sys.path:
            sys.path.insert(0, path)


def _ghost_material():
    material = bpy.data.materials.new("BlendLoopGhost")
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = GHOST_COLOR
        bsdf.inputs["Alpha"].default_value = GHOST_ALPHA
        bsdf.inputs["Roughness"].default_value = 0.9
    if hasattr(material, "surface_render_method"):
        material.surface_render_method = "BLENDED"
    elif hasattr(material, "blend_method"):
        material.blend_method = "BLEND"
    material.use_backface_culling = False
    return material


def _make_ghost(name, material, scene):
    parent = bpy.data.objects[name]
    copies = []
    dup = parent.copy()
    if parent.data is not None:
        dup.data = parent.data.copy()
        dup.data.materials.clear()
        dup.data.materials.append(material)
    scene.collection.objects.link(dup)
    copies.append(dup)
    for child in list(bpy.data.objects):
        if child.parent == parent:
            child_dup = child.copy()
            if child.data is not None:
                child_dup.data = child.data.copy()
                child_dup.data.materials.clear()
                child_dup.data.materials.append(material)
            scene.collection.objects.link(child_dup)
            child_dup.parent = dup
            child_dup.matrix_parent_inverse = child.matrix_parent_inverse.copy()
            copies.append(child_dup)
    return copies


def _set_pose(obj, entry):
    location = entry.get("location", (0.0, 0.0, 0.0))
    rotation = entry.get("rotation_euler_deg", (0.0, 0.0, 0.0))
    scale = entry.get("scale", (1.0, 1.0, 1.0))
    obj.location = tuple(float(v) for v in location)
    obj.rotation_euler = tuple(math.radians(float(v)) for v in rotation)
    obj.scale = tuple(float(v) for v in scale)


def _vec(entry, field, default):
    values = entry.get(field, default)
    return tuple(float(v) for v in values)


def _lerp_pose(previous, target, progress):
    smooth = progress * progress * (3.0 - 2.0 * progress)
    return {
        "location": tuple(
            a + (b - a) * smooth
            for a, b in zip(_vec(previous, "location", (0, 0, 0)), _vec(target, "location", (0, 0, 0)))
        ),
        "rotation_euler_deg": tuple(
            a + (b - a) * smooth
            for a, b in zip(
                _vec(previous, "rotation_euler_deg", (0, 0, 0)),
                _vec(target, "rotation_euler_deg", (0, 0, 0)),
            )
        ),
        "scale": tuple(
            a + (b - a) * smooth
            for a, b in zip(_vec(previous, "scale", (1, 1, 1)), _vec(target, "scale", (1, 1, 1)))
        ),
    }


def _place_camera(camera, angle_deg):
    base = framing.CAMERA_LOCATION
    target = scene_spec.CAMERA_TARGET
    radians = math.radians(angle_deg)
    dx, dy = base[0] - target[0], base[1] - target[1]
    camera.location = (
        target[0] + dx * math.cos(radians) - dy * math.sin(radians),
        target[1] + dx * math.sin(radians) + dy * math.cos(radians),
        base[2],
    )
    build_scene._aim(camera, target)


def _apply_pose(rounds, start_snapshot, final_snapshot, ghosts, phase, index, progress):
    for ghost_objects in ghosts.values():
        for obj in ghost_objects:
            obj.hide_render = True
    if phase == replay.PHASE_INTRO:
        for name in scene_spec.MOVABLE_OBJECTS:
            _set_pose(bpy.data.objects[name], start_snapshot["objects"][name])
        return
    if phase == replay.PHASE_OUTRO:
        for name in scene_spec.MOVABLE_OBJECTS:
            _set_pose(bpy.data.objects[name], final_snapshot["objects"][name])
        return
    round_data = rounds[index]
    previous = round_data["previous"]["objects"]
    target = round_data["snapshot"]["objects"]
    changed = set(round_data["changed_objects"])
    for name in scene_spec.MOVABLE_OBJECTS:
        obj = bpy.data.objects[name]
        if name not in changed:
            _set_pose(obj, target[name])
        elif phase == replay.PHASE_GHOST:
            _set_pose(obj, previous[name])
            _set_pose(ghosts[name][0], target[name])
            for ghost in ghosts[name]:
                ghost.hide_render = False
        elif phase == replay.PHASE_SLIDE:
            _set_pose(obj, _lerp_pose(previous[name], target[name], progress))
        else:
            _set_pose(obj, target[name])


def _configure_scene(width, height, samples):
    scene = bpy.context.scene
    from blendloop import worker_engines

    scene.render.engine = worker_engines.pick_engine("eevee", worker_engines.discover_engines())
    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = samples
    render = scene.render
    render.resolution_x = width
    render.resolution_y = height
    render.resolution_percentage = 100
    render.fps = replay.FPS
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.use_file_extension = True
    render.film_transparent = False
    return scene


def _render_frames(variant_dir, frames_dir, width, height, samples, max_frames):
    loop, start_state = replay.load_variant(variant_dir)
    movie = replay.build_replay(loop, start_state)
    rounds = movie["rounds"]
    build_scene.build(framing.apply_framing(scene_spec.START_SPEC))
    _restore_paths()
    scene = _configure_scene(width, height, samples)
    camera = bpy.data.objects["Camera"]
    ghost_material = _ghost_material()
    ghosts = {
        name: _make_ghost(name, ghost_material, scene)
        for name in sorted({obj for r in rounds for obj in r["changed_objects"]})
    }
    duration = replay.total_duration(len(rounds))
    total_frames = replay.total_frames(len(rounds))
    if max_frames:
        total_frames = min(total_frames, int(max_frames))
    os.makedirs(frames_dir, exist_ok=True)
    for frame_index in range(total_frames):
        time_s = frame_index / replay.FPS
        phase, round_index, progress = replay.frame_phase(time_s, len(rounds))
        _place_camera(camera, replay.orbit_angle_deg(time_s, duration))
        _apply_pose(
            rounds, movie["start_snapshot"], movie["final_snapshot"], ghosts,
            phase, round_index, progress,
        )
        scene.frame_set(frame_index)
        scene.render.filepath = os.path.join(frames_dir, "frame_%04d.png" % frame_index)
        bpy.ops.render.render(write_still=True)
    print("FRAMES_OK %d -> %s" % (total_frames, frames_dir))
    return total_frames


def main(argv):
    parser = argparse.ArgumentParser(description="Render the BlendLoop loop movie")
    parser.add_argument("--variant-dir", default=DEFAULT_VARIANT)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--frames-dir", default=None)
    parser.add_argument("--width", type=int, default=WIDTH)
    parser.add_argument("--height", type=int, default=HEIGHT)
    parser.add_argument("--samples", type=int, default=SAMPLES)
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--keep-frames", action="store_true")
    args = parser.parse_args(argv)
    variant_dir = os.path.abspath(args.variant_dir)
    out_path = os.path.abspath(args.out)
    frames_dir = os.path.abspath(args.frames_dir or out_path + ".frames")
    if os.path.isdir(frames_dir):
        shutil.rmtree(frames_dir)
    _render_frames(variant_dir, frames_dir, args.width, args.height, args.samples, args.max_frames)
    if args.max_frames:
        print("SMOKE_ONLY max_frames=%d; skipping composite" % args.max_frames)
        return 0
    composite = os.path.join(HERE, "composite.py")
    venv_python = os.path.join(REPO, ".venv", "bin", "python")
    python = venv_python if os.path.isfile(venv_python) else sys.executable
    subprocess.run(
        [python, composite, "--variant-dir", variant_dir, "--frames-dir", frames_dir,
         "--out", out_path, "--fps", str(replay.FPS)],
        check=True,
    )
    if not args.keep_frames:
        shutil.rmtree(frames_dir, ignore_errors=True)
    print("MOVIE_OK %s" % out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
