"""B6: held-out novel-view consistency check (runs inside Blender 3.6).

For each results instance, renders the goal scene and the loop's final scene
(start.py + best edits) from a camera pose the loop never saw (the primary
camera rotated around the scene centre), then stores in the instance JSON:

    "b6_heldout": {"photometric": <MSE on RGB>, "silhouette_iou": <IoU>}

Usage (from the repo root):

    blender -b --factory-startup --disable-autoexec --python bench/heldout_view.py -- \
        --results-dir bench/results [--instances placement11,lighting8]

bpy is imported lazily so the pure metric helpers import in .venv for tests.
"""

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (str(REPO_ROOT), str(REPO_ROOT / "addon")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from bench.bench_common import INSTANCES_DIR, atomic_write_json  # noqa: E402
from bench.export_metadata import edits_to_bpy_code  # noqa: E402

DEFAULT_RESULTS_DIR = "bench/results"
NOVEL_AZIMUTH_DEG = 35.0
NOVEL_ELEVATION_DEG = 12.0
RENDER_SIZE = 256
EEVEE_SAMPLES = 8
ALPHA_THRESHOLD = 0.5
CAMERA_NAME = "BlendLoopHeldoutCam"


def photometric_mse(rgb_a: Any, rgb_b: Any) -> float:
    """Mean squared error between two float RGB arrays in [0, 1] (same shape)."""
    import numpy as np

    a = np.asarray(rgb_a, dtype=np.float64)[:, :, :3]
    b = np.asarray(rgb_b, dtype=np.float64)[:, :, :3]
    if a.shape != b.shape:
        raise ValueError("image shapes differ: %r vs %r" % (a.shape, b.shape))
    return float(np.mean((a - b) ** 2))


def silhouette_iou(mask_a: Any, mask_b: Any) -> float:
    """IoU of two boolean silhouette masks (1.0 when both are empty)."""
    import numpy as np

    a = np.asarray(mask_a, dtype=bool)
    b = np.asarray(mask_b, dtype=bool)
    if a.shape != b.shape:
        raise ValueError("mask shapes differ: %r vs %r" % (a.shape, b.shape))
    union = int(np.logical_or(a, b).sum())
    if union == 0:
        return 1.0
    intersection = int(np.logical_and(a, b).sum())
    return float(intersection) / float(union)


def novel_camera_location(
    camera_location: Sequence[float],
    target: Sequence[float],
    azimuth_deg: float = NOVEL_AZIMUTH_DEG,
    elevation_deg: float = NOVEL_ELEVATION_DEG,
) -> Tuple[float, float, float]:
    """Rotate the camera around the vertical axis through target by azimuth,
    then raise it by elevation (keeps the same distance)."""
    dx = float(camera_location[0]) - float(target[0])
    dy = float(camera_location[1]) - float(target[1])
    dz = float(camera_location[2]) - float(target[2])
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    if distance <= 0.0:
        return (float(target[0]), float(target[1]), float(target[2]) + 1.0)
    base_azimuth = math.atan2(dy, dx)
    azimuth = base_azimuth + math.radians(azimuth_deg)
    elevation = math.radians(elevation_deg)
    new_horizontal = distance * math.cos(elevation)
    new_dz = distance * math.sin(elevation)
    return (
        float(target[0]) + new_horizontal * math.cos(azimuth),
        float(target[1]) + new_horizontal * math.sin(azimuth),
        float(target[2]) + new_dz,
    )


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="B6 held-out novel-view check")
    parser.add_argument("--results-dir", default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--instances", default=None, help="comma-separated results instance ids")
    return parser.parse_args(list(argv))


def _configure_render(scene: Any, output_path: str) -> None:
    import bpy

    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = EEVEE_SAMPLES
    scene.render.resolution_x = RENDER_SIZE
    scene.render.resolution_y = RENDER_SIZE
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = output_path
    bpy.ops.render.render(write_still=True)


def _read_rgba(path: str) -> Any:
    import bpy
    import numpy as np

    image = bpy.data.images.load(path, check_existing=False)
    try:
        width, height = image.size
        pixels = np.array(image.pixels[:], dtype=np.float64).reshape(height, width, 4)
        return pixels[::-1]  # Blender stores bottom-up; flip to row 0 = top
    finally:
        bpy.data.images.remove(image)


def _install_novel_camera(scene: Any) -> None:
    import bpy
    from mathutils import Vector

    primary = scene.camera
    if primary is None:
        for obj in bpy.data.objects:
            if obj.type == "CAMERA":
                primary = obj
                break
    if primary is None:
        raise RuntimeError("scene has no camera for held-out view")
    corners = [obj.matrix_world.translation for obj in bpy.data.objects if obj.type == "MESH"]
    if corners:
        target = sum(corners, Vector((0.0, 0.0, 0.0))) / len(corners)
    else:
        target = Vector((0.0, 0.0, 0.0))
    location = novel_camera_location(tuple(primary.matrix_world.translation), tuple(target))
    data = bpy.data.cameras.new(CAMERA_NAME)
    data.lens = primary.data.lens
    data.sensor_width = primary.data.sensor_width
    camera = bpy.data.objects.new(CAMERA_NAME, data)
    bpy.context.collection.objects.link(camera)
    camera.location = Vector(location)
    direction = Vector(target) - Vector(location)
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera


def _render_pair(instance_dir: Path, best_edits: List[Dict[str, Any]]) -> Tuple[Any, Any]:
    import bpy

    start_source = (instance_dir / "start.py").read_text(encoding="utf-8")
    goal_source = (instance_dir / "goal.py").read_text(encoding="utf-8")
    blend_path = str(instance_dir / "blender_file.blend")
    temp_dir = tempfile.mkdtemp(prefix="blendloop_heldout_")
    goal_png = str(Path(temp_dir) / "goal.png")
    final_png = str(Path(temp_dir) / "final.png")

    bpy.ops.wm.open_mainfile(filepath=blend_path)
    exec(compile(start_source, str(instance_dir / "start.py"), "exec"), {"__name__": "__main__"})
    exec(compile(goal_source, str(instance_dir / "goal.py"), "exec"), {"__name__": "__main__"})
    bpy.context.view_layer.update()
    _install_novel_camera(bpy.context.scene)
    _configure_render(bpy.context.scene, goal_png)

    bpy.ops.wm.open_mainfile(filepath=blend_path)
    exec(compile(start_source, str(instance_dir / "start.py"), "exec"), {"__name__": "__main__"})
    if best_edits:
        code = edits_to_bpy_code(best_edits)
        exec(compile(code, "<best_edits>", "exec"), {"__name__": "__main__", "bpy": bpy})
    bpy.context.view_layer.update()
    _install_novel_camera(bpy.context.scene)
    _configure_render(bpy.context.scene, final_png)
    return _read_rgba(goal_png), _read_rgba(final_png)


def evaluate_instance(record: Dict[str, Any]) -> Optional[Dict[str, float]]:
    source = record.get("source") or {}
    instance_dir = source.get("instance_dir_path")
    if not instance_dir or not Path(instance_dir).is_dir():
        return None
    goal_rgba, final_rgba = _render_pair(Path(instance_dir), list(record.get("best_edits") or []))
    return {
        "photometric": round(photometric_mse(goal_rgba, final_rgba), 6),
        "silhouette_iou": round(
            silhouette_iou(goal_rgba[:, :, 3] > ALPHA_THRESHOLD, final_rgba[:, :, 3] > ALPHA_THRESHOLD), 6
        ),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    raw_args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else (argv or [])
    args = parse_args(raw_args)
    results_dir = Path(args.results_dir).resolve()
    instances_dir = results_dir / INSTANCES_DIR
    wanted = None
    if args.instances:
        wanted = {item.strip() for item in args.instances.split(",") if item.strip()}
    for path in sorted(instances_dir.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if wanted is not None and record.get("instance_id") not in wanted:
            continue
        if not record.get("best_edits") and record.get("system") not in ("S2a", "S2b", "S2b-v2", "S3", "S4"):
            continue
        try:
            result = evaluate_instance(record)
        except Exception as error:  # one bad scene must not stop the batch
            print("[heldout] %s failed: %s" % (record.get("instance_id"), error))
            continue
        if result is None:
            print("[heldout] %s has no source instance dir; skipped" % record.get("instance_id"))
            continue
        record["b6_heldout"] = result
        atomic_write_json(path, record)
        print("[heldout] %s %s" % (record.get("instance_id"), result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
