"""BlendLoop warm worker daemon (runs inside Blender; imports bpy).

Spawned by worker_pool.WorkerPool:
    blender -b <scene.blend> --python worker_daemon.py -- --port <p> --out-dir <dir>

Env (set by the pool): BLENDLOOP_WORKER_TOKEN (required auth token),
BLENDLOOP_WORKER_NONCE (per-worker identity nonce), BLENDLOOP_OUT_DIR.
The daemon binds 127.0.0.1 only and requires the token on every request.

Protocol: newline-delimited JSON-RPC over TCP, one JSON object per line.
Request:  {"id": <int|str>, "method": "<name>", "params": {...}, "token": "<token>"}
Response: {"id": <id>, "ok": true, "result": {...}}
       or {"id": <id>, "ok": false, "error": "<message>"}

Methods:
  ping     params {} -> {"pong": true, "pid": int, "nonce": str, "engines": [str, ...]}
  reset    params {} -> {"reset": true}       restore baseline scene state
  apply    params {"edits": [...], "scope": {...}?} -> {"applied": int}
  render   params {"out_prefix": str, "width": 256, "height": 256,
                   "mode": "workbench"|"eevee", "samples": 8}
           -> {"rgb_path": str, "depth_path": str, "render_ms": float,
               "engine": str, "width": int, "height": int}
  shutdown params {} -> {"shutdown": true}, then the process exits.

Guards: token mismatch -> "unauthorized" and connection closed; out_prefix must
resolve inside --out-dir (no traversal/globs); width/height clamped to
16..2048, samples to 1..1024; request lines capped at 1 MiB; idle connections
close after IDLE_TIMEOUT_S and partial requests after PARTIAL_READ_TIMEOUT_S.
Per-candidate cycle: reset -> apply -> render. Renders are RGB PNG + float32
(H, W) Z-depth .npy (row 0 = top, background ~1e10, foreground metres).
"""

import argparse
import json
import os
import signal
import socket
import sys
import time

import bpy

# Run as a script by `blender --python`: put the add-on parent dir on sys.path
# so the daemon imports the same `blendloop` package Blender loads as an add-on.
_PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PACKAGE_PARENT not in sys.path:
    sys.path.insert(0, _PACKAGE_PARENT)
from blendloop import dsl  # noqa: E402
from blendloop.daemon_baseline import capture_baseline, restore_baseline  # noqa: E402
from blendloop.worker_guard import (  # noqa: E402
    CONNECTION_POLL_S,
    IDLE_TIMEOUT_S,
    MAX_REQUEST_BYTES,
    NONCE_ENV,
    OUT_DIR_ENV,
    PARTIAL_READ_TIMEOUT_S,
    TOKEN_ENV,
    tokens_match,
)
from blendloop.worker_render import SceneRenderer  # noqa: E402

HOST = "127.0.0.1"


def _log(message):
    print("[blendloop-daemon] %s" % message, flush=True)


class _BpyContext:
    def __init__(self):
        self.objects = bpy.data.objects
        self.materials = bpy.data.materials
        self.lights = {obj.name: obj for obj in bpy.data.objects if obj.type == "LIGHT"}


class WorkerDaemon:
    def __init__(self, port, out_dir, token, nonce):
        self.port = port
        self.out_dir = out_dir
        self.token = token
        self.nonce = nonce
        self.baseline = capture_baseline(bpy)
        self.renderer = SceneRenderer(out_dir)
        self.ctx = _BpyContext()
        self.stop = False
        self.server = None

    def handle(self, request):
        request_id = request.get("id")
        if not tokens_match(self.token, request.get("token")):
            return {"id": request_id, "ok": False, "error": "unauthorized"}, True
        method = request.get("method")
        params = request.get("params") or {}
        try:
            if not isinstance(params, dict):
                raise ValueError("invalid_params: expected object")
            if method == "ping":
                result = {
                    "pong": True,
                    "pid": os.getpid(),
                    "nonce": self.nonce,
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

    def _send(self, conn, response):
        try:
            conn.sendall((json.dumps(response) + "\n").encode("utf-8"))
            return True
        except OSError:
            return False

    def serve_connection(self, conn):
        conn.settimeout(CONNECTION_POLL_S)
        buffer = b""
        last_data = time.time()
        while not self.stop:
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                now = time.time()
                if buffer and now - last_data > PARTIAL_READ_TIMEOUT_S:
                    self._send(conn, {"id": None, "ok": False, "error": "request_timeout"})
                    return
                if not buffer and now - last_data > IDLE_TIMEOUT_S:
                    return
                continue
            except OSError:
                return
            if not chunk:
                return
            last_data = time.time()
            buffer += chunk
            if len(buffer) > MAX_REQUEST_BYTES:
                self._send(conn, {"id": None, "ok": False, "error": "request_too_large"})
                return
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                response, should_exit = self._decode_and_handle(line)
                if not self._send(conn, response) or should_exit:
                    return

    def _decode_and_handle(self, line):
        try:
            request = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            return {"id": None, "ok": False, "error": "invalid_json: %s" % exc}, False
        if not isinstance(request, dict):
            return {"id": None, "ok": False, "error": "invalid_request: expected object"}, False
        return self.handle(request)

    def serve(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((HOST, self.port))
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
        _log("listening on %s:%d pid=%d engines=%r" % (HOST, self.port, os.getpid(), self.renderer.engines))
        while not self.stop:
            try:
                conn, _addr = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                try:
                    self.serve_connection(conn)
                except Exception as exc:
                    _log("connection error: %s: %s" % (type(exc).__name__, exc))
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
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args(argv)
    token = os.environ.get(TOKEN_ENV, "")
    if not token:
        _log("missing %s; refusing to start" % TOKEN_ENV)
        return 2
    out_dir = args.out_dir or os.environ.get(OUT_DIR_ENV)
    if not out_dir or not os.path.isdir(out_dir):
        _log("missing or invalid output dir; refusing to start")
        return 2
    nonce = os.environ.get(NONCE_ENV, "")
    WorkerDaemon(args.port, out_dir, token, nonce).serve()
    return 0


if __name__ == "__main__":
    _ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    _CODE = main(_ARGV)
    if _CODE:
        sys.exit(_CODE)
