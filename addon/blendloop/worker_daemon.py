"""BlendLoop warm worker daemon (runs inside Blender; imports bpy).

Spawned by worker_pool.WorkerPool:
    blender -b <scene.blend> --python worker_daemon.py -- --port <port> [--host 127.0.0.1]

Protocol: newline-delimited JSON-RPC over TCP, one JSON object per line.
Request:  {"id": <int|str>, "method": "<name>", "params": {...}}
Response: {"id": <id>, "ok": true, "result": {...}}
       or {"id": <id>, "ok": false, "error": "<message>"}

Methods:
  ping     params {} -> {"pong": true, "pid": int, "engines": [str, ...]}
  reset    params {} -> {"reset": true}       restore baseline scene state
  apply    params {"edits": [...], "scope": {...}?} -> {"applied": int}
  render   params {"out_prefix": str, "width": 256, "height": 256,
                   "mode": "workbench"|"eevee", "samples": 8}
           -> {"rgb_path": str, "depth_path": str, "render_ms": float,
               "engine": str, "width": int, "height": int}
  shutdown params {} -> {"shutdown": true}, then the process exits.

Per-candidate cycle: reset -> apply -> render. Renders are 256x256 RGB PNG
plus a float32 (H, W) Z-depth .npy (row 0 = top, background ~1e10, foreground
in metres). Engine IDs are discovered from bpy at runtime, never hard-coded.
"""

import argparse
import json
import os
import signal
import socket
import sys
import time

import bpy
import numpy as np

# Run as a script by `blender --python`: put the add-on parent dir on sys.path
# so the daemon imports the same `blendloop` package Blender loads as an add-on.
_PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PACKAGE_PARENT not in sys.path:
    sys.path.insert(0, _PACKAGE_PARENT)
from blendloop import dsl  # noqa: E402
from blendloop.daemon_baseline import capture_baseline, restore_baseline  # noqa: E402
from blendloop.worker_engines import (  # noqa: E402
    clear_exrs,
    discover_engines,
    find_exr,
    pick_engine,
)

RENDER_SIZE = 256
DEFAULT_EEVEE_SAMPLES = 8
CONNECTION_POLL_S = 0.5
DEPTH_ITEM_NAME = "Depth"


def _log(message):
    print("[blendloop-daemon] %s" % message, flush=True)


class DepthCompositor:
    """Writes the view-layer Z pass to EXR via whichever compositor API bpy has."""

    def __init__(self):
        self.scene = bpy.context.scene
        self.scene.render.use_compositing = True
        bpy.context.view_layer.use_pass_z = True
        self._modern = hasattr(self.scene, "compositing_node_group")
        if self._modern:
            self._setup_modern()
        else:
            self._setup_legacy()

    def _setup_modern(self):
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
        self.scene.use_nodes = True
        tree = self.scene.node_tree
        tree.nodes.clear()
        render_layers = tree.nodes.new("CompositorNodeRLayers")
        output = tree.nodes.new("CompositorNodeOutputFile")
        output.format.file_format = "OPEN_EXR"
        output.format.color_depth = "32"
        output.file_slots[0].path = "depth_"
        tree.links.new(render_layers.outputs["Depth"], output.inputs[0])
        self._output = output

    def set_prefix(self, prefix):
        if self._modern:
            self._output.directory = os.path.dirname(prefix) or "."
            self._output.file_name = os.path.basename(prefix)
        else:
            self._output.base_path = prefix


def _load_depth(exr_path, width, height):
    image = bpy.data.images.load(exr_path)
    try:
        channels = image.channels
        flat = np.empty(width * height * channels, dtype=np.float32)
        image.pixels.foreach_get(flat)
        return flat.reshape(height, width, channels)[::-1, :, 0].copy()
    finally:
        bpy.data.images.remove(image)


class SceneRenderer:
    def __init__(self):
        self.scene = bpy.context.scene
        self.engines = discover_engines()
        self.compositor = DepthCompositor()
        render = self.scene.render
        render.resolution_percentage = 100
        render.image_settings.file_format = "PNG"
        render.image_settings.color_mode = "RGB"

    def render(self, params):
        out_prefix = params["out_prefix"]
        width = int(params.get("width", RENDER_SIZE))
        height = int(params.get("height", RENDER_SIZE))
        mode = params.get("mode", "workbench")
        samples = int(params.get("samples", DEFAULT_EEVEE_SAMPLES))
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


class _BpyContext:
    def __init__(self):
        self.objects = bpy.data.objects
        self.materials = bpy.data.materials
        self.lights = {obj.name: obj for obj in bpy.data.objects if obj.type == "LIGHT"}


class WorkerDaemon:
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.baseline = capture_baseline(bpy)
        self.renderer = SceneRenderer()
        self.ctx = _BpyContext()
        self.stop = False
        self.server = None

    def handle(self, request):
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}
        try:
            if method == "ping":
                result = {
                    "pong": True,
                    "pid": os.getpid(),
                    "engines": list(self.renderer.engines),
                }
            elif method == "reset":
                restore_baseline(self.baseline, bpy)
                result = {"reset": True}
            elif method == "apply":
                applied = dsl.apply_edits(params.get("edits", []), self.ctx, params.get("scope"))
                if not applied.ok:
                    raise ValueError("; ".join(applied.errors))
                result = {"applied": applied.applied}
            elif method == "render":
                result = self.renderer.render(params)
            elif method == "shutdown":
                self.stop = True
                return {"id": request_id, "ok": True, "result": {"shutdown": True}}, True
            else:
                raise ValueError("unknown_method: %r" % (method,))
            return {"id": request_id, "ok": True, "result": result}, False
        except Exception as exc:
            return {"id": request_id, "ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, False

    def serve_connection(self, conn):
        conn.settimeout(CONNECTION_POLL_S)
        buffer = b""
        while not self.stop:
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            if not chunk:
                return
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                response, should_exit = self.handle(json.loads(line.decode("utf-8")))
                try:
                    conn.sendall((json.dumps(response) + "\n").encode("utf-8"))
                except OSError:
                    return
                if should_exit:
                    return

    def serve(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((self.host, self.port))
        self.server.listen(1)
        self.server.settimeout(CONNECTION_POLL_S)

        def _stop(signum, frame):
            self.stop = True
            try:
                self.server.close()
            except OSError:
                pass

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        _log("listening on %s:%d pid=%d engines=%r" % (self.host, self.port, os.getpid(), self.renderer.engines))
        while not self.stop:
            try:
                conn, _addr = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self.serve_connection(conn)
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
        try:
            self.server.close()
        except OSError:
            pass
        _log("stopped pid=%d" % os.getpid())


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)
    WorkerDaemon(args.host, args.port).serve()
    return 0


if __name__ == "__main__":
    _ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(_ARGV)
