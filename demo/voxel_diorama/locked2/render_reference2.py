"""Stage 1 (Blender): render the two-view references from a LOCKED locked2 goal.

    blender -b --python demo/voxel_diorama/locked2/render_reference2.py -- --variant variant_01

Writes out/<variant>/reference.png (Camera), reference2.png (Camera2),
start.png, start2.png and reference_meta.json (lock hash and commit only).
"""

import argparse
import copy
import json
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(DEMO_DIR))
for _path in (os.path.join(REPO, "addon"), REPO, DEMO_DIR, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import build_scene  # noqa: E402
import framing2  # noqa: E402
import lockcheck2  # noqa: E402
from blendloop import runner, worker_engines  # noqa: E402
from scene_spec import START_SPEC  # noqa: E402

EEVEE_SAMPLES = 8


def goal_spec_from_variant(goal):
    """START_SPEC with the variant's object transforms and both locked cameras."""
    spec = copy.deepcopy(START_SPEC)
    for name, entry in goal["objects"].items():
        spec["objects"][name]["location"] = tuple(entry["location"])
        spec["objects"][name]["rotation_euler_deg"] = tuple(entry["rotation_euler_deg"])
    return framing2.apply_framing(spec)


def render_still(scene, path, camera_name=None):
    if camera_name:
        scene.camera = bpy.data.objects[camera_name]
    scene.render.engine = worker_engines.pick_engine("eevee", worker_engines.discover_engines())
    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = EEVEE_SAMPLES
    return runner.capture_current_render(scene, path)


def main(argv):
    parser = argparse.ArgumentParser(description="Render two-view references for a locked2 goal")
    parser.add_argument("--variant", required=True)
    parser.add_argument("--out", default=os.path.join(HERE, "out"))
    parser.add_argument("--allow-uncommitted", action="store_true")
    args = parser.parse_args(argv)

    try:
        locked = lockcheck2.verified_variant(args.variant, allow_uncommitted=args.allow_uncommitted)
    except lockcheck2.LockError as exc:
        sys.stderr.write("render_reference2: %s\n" % exc)
        return 2

    variant_dir = os.path.join(os.path.abspath(args.out), args.variant)
    os.makedirs(variant_dir, exist_ok=True)

    build_scene.build(goal_spec_from_variant(locked["goal"]))
    render_still(bpy.context.scene, os.path.join(variant_dir, "reference.png"), "Camera")
    render_still(bpy.context.scene, os.path.join(variant_dir, "reference2.png"), "Camera2")
    build_scene.build(framing2.apply_framing(START_SPEC))
    render_still(bpy.context.scene, os.path.join(variant_dir, "start.png"), "Camera")
    render_still(bpy.context.scene, os.path.join(variant_dir, "start2.png"), "Camera2")

    meta = {
        "variant": args.variant,
        "goal_sha256": locked["goal_sha256"],
        "lock_commit": locked["lock_commit"],
        "locked": not args.allow_uncommitted,
        "two_view": True,
        "cameras": ["Camera", "Camera2"],
        "blender_version": bpy.app.version_string,
    }
    with open(os.path.join(variant_dir, "reference_meta.json"), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=2, sort_keys=True)
    print("REFERENCE_OK %s locked=%s two_view=True" % (args.variant, meta["locked"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
