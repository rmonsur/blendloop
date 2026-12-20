"""Render + depth-pass helpers for the Blender worker daemon.

bpy is imported lazily inside methods so this module stays importable in the
.venv test environment (only worker_daemon.py imports bpy at top level).
"""

import os
import time

from .worker_engines import (
    clear_exrs,
    discover_engines,
    ensure_legacy_node_tree,
    find_exr,
    has_modern_compositor,
    pick_engine,
)
from .worker_guard import (
    DEFAULT_DIMENSION,
    DEFAULT_SAMPLES,
    MAX_DIMENSION,
    MAX_SAMPLES,
    MIN_DIMENSION,
    MIN_SAMPLES,
    clamp_int,
    validate_out_prefix,
)

DEPTH_ITEM_NAME = "Depth"


class DepthCompositor:
    """Writes the view-layer Z pass to EXR via whichever compositor API bpy has."""

    def __init__(self):
        import bpy

        self.scene = bpy.context.scene
        self.scene.render.use_compositing = True
        bpy.context.view_layer.use_pass_z = True
        self._modern = has_modern_compositor(self.scene)
        if self._modern:
            self._setup_modern()
        else:
            self._setup_legacy()

    def _setup_modern(self):
        import bpy

        tree = bpy.data.node_groups.new("BlendLoopDepth", "CompositorNodeTree")
        render_layers = tree.nodes.new("CompositorNodeRLayers")
        output = tree.nodes.new("CompositorNodeOutputFile")
        fmt = output.format
        if hasattr(fmt, "media_type"):
            fmt.media_type = "IMAGE"
        fmt.file_format = "OPEN_EXR"
        fmt.color_depth = "32"
        output.file_output_items.new("FLOAT", DEPTH_ITEM_NAME)
        tree.links.new(render_layers.outputs["Depth"], output.inputs[DEPTH_ITEM_NAME])
        self.scene.compositing_node_group = tree
        self._output = output

    def _setup_legacy(self):
        tree = ensure_legacy_node_tree(self.scene)
        tree.nodes.clear()
        render_layers = tree.nodes.new("CompositorNodeRLayers")
        output = tree.nodes.new("CompositorNodeOutputFile")
        output.format.file_format = "OPEN_EXR"
        output.format.color_depth = "32"
        tree.links.new(render_layers.outputs["Depth"], output.inputs[0])
        self._output = output

    def set_prefix(self, prefix):
        if self._modern:
            self._output.directory = os.path.dirname(prefix) or "."
            self._output.file_name = os.path.basename(prefix)
        else:
            # Legacy (3.6/4.x) File Output: base_path is a directory and each
            # slot path is a filename prefix; output is <dir>/<prefix>_<frame>.exr,
            # which matches find_exr(prefix) -> <dir>/<prefix>*.exr.
            self._output.base_path = (os.path.dirname(prefix) or ".") + os.sep
            self._output.file_slots[0].path = os.path.basename(prefix) + "_"


def _load_depth(exr_path, width, height):
    import bpy
    import numpy as np

    image = bpy.data.images.load(exr_path)
    try:
        channels = image.channels
        flat = np.empty(width * height * channels, dtype=np.float32)
        image.pixels.foreach_get(flat)
        return flat.reshape(height, width, channels)[::-1, :, 0].copy()
    finally:
        bpy.data.images.remove(image)


class SceneRenderer:
    """Applies validated render params and returns RGB PNG + depth .npy paths."""

    def __init__(self, out_dir):
        import bpy

        self.scene = bpy.context.scene
        self.default_camera = self.scene.camera
        self.out_dir = out_dir
        self.engines = discover_engines()
        self.compositor = DepthCompositor()
        render = self.scene.render
        render.resolution_percentage = 100
        render.image_settings.file_format = "PNG"
        render.image_settings.color_mode = "RGB"

    def render(self, params):
        import bpy
        import numpy as np

        out_prefix = validate_out_prefix(params.get("out_prefix"), self.out_dir)
        width = clamp_int(params.get("width", DEFAULT_DIMENSION), MIN_DIMENSION, MAX_DIMENSION, "width")
        height = clamp_int(params.get("height", DEFAULT_DIMENSION), MIN_DIMENSION, MAX_DIMENSION, "height")
        samples = clamp_int(params.get("samples", DEFAULT_SAMPLES), MIN_SAMPLES, MAX_SAMPLES, "samples")
        mode = params.get("mode", "workbench")
        camera_name = params.get("camera_name")
        if camera_name is not None:
            if not isinstance(camera_name, str) or not camera_name:
                raise ValueError("invalid camera_name")
            camera = bpy.data.objects.get(camera_name)
            if camera is None or camera.type != "CAMERA":
                raise ValueError("unknown camera: %r" % (camera_name,))
            self.scene.camera = camera
        else:
            self.scene.camera = self.default_camera
        render = self.scene.render
        render.resolution_x = width
        render.resolution_y = height
        engine = pick_engine(mode, self.engines)
        render.engine = engine
        if "EEVEE" in engine.upper() and hasattr(self.scene, "eevee"):
            self.scene.eevee.taa_render_samples = samples
        rgb_path = out_prefix + "_rgb.png"
        depth_path = out_prefix + "_depth.npy"
        depth_prefix = out_prefix + "_depth"
        clear_exrs(depth_prefix)
        self.compositor.set_prefix(depth_prefix)
        render.filepath = rgb_path
        started = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        render_ms = (time.perf_counter() - started) * 1000.0
        exr_path = find_exr(depth_prefix)
        if exr_path is None:
            raise RuntimeError("depth EXR was not written for %s" % out_prefix)
        np.save(depth_path, _load_depth(exr_path, width, height))
        try:
            os.remove(exr_path)
        except OSError:
            pass
        if not os.path.exists(rgb_path):
            raise RuntimeError("RGB PNG was not written for %s" % out_prefix)
        return {
            "rgb_path": rgb_path,
            "depth_path": depth_path,
            "render_ms": render_ms,
            "engine": engine,
            "width": width,
            "height": height,
        }
