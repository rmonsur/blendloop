"""Export the voxel island (START_SPEC + locked framing) to GLB for site/play.

    blender -b --python demo/voxel_diorama/export_gltf.py -- \
        [--out site/play/assets/voxel_island.glb]

The scene is rebuilt with the same build_scene.build() used by the locked
pipeline, then all mesh objects (Island + the 7 movable groups) are exported
with the Blender glTF exporter in Y-up mode for three.js.
"""

import argparse
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _path in (os.path.join(REPO, "addon"), REPO, HERE, os.path.join(HERE, "locked")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import build_scene  # noqa: E402
import framing  # noqa: E402
import scene_spec  # noqa: E402

DEFAULT_OUT = os.path.join(REPO, "site", "play", "assets", "voxel_island.glb")


def main(argv):
    parser = argparse.ArgumentParser(description="Export the voxel diorama to GLB")
    parser.add_argument("--out", default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    build_scene.build(framing.apply_framing(scene_spec.START_SPEC))
    for obj in bpy.data.objects:
        obj.select_set(obj.type == "MESH")
    bpy.context.view_layer.objects.active = bpy.data.objects.get("Island")
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_cameras=False,
        export_lights=False,
    )
    print("GLTF_OK %s %.1f KB" % (out_path, os.path.getsize(out_path) / 1024.0))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
