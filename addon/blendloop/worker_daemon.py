"""BlendLoop warm worker daemon (runs inside Blender; imports bpy).

Spawned by worker_pool.WorkerPool:
    blender -b <scene.blend> --python worker_daemon.py -- --port <p> --secret-file <path>

The secret file (0600, in a 0700 dir owned by the pool) contains JSON
{"token", "nonce", "out_dir"}; the daemon reads and deletes it at startup and
keeps the values in memory only. It binds 127.0.0.1 only.

Handshake (per connection): the daemon first sends
    {"event": "challenge", "challenge": str, "proof": str}
The greeting carries only the challenge and the server's proof
HMAC_SHA256(token, "server|" + challenge) (the client verifies it, so only the
real daemon passes); pid + nonce are returned in the ping result after
authentication. The client answers the first request with its own
domain-separated credential "proof": HMAC_SHA256(token, "client|" + challenge)
(never the raw token, so the greeting proof cannot be reflected). A wrong or
missing proof returns {"ok": false, "error": "unauthorized"} and closes the
connection; subsequent requests on that connection are authenticated.

Protocol: newline-delimited JSON-RPC over TCP, one JSON object per line.
Request:  {"id": <int|str>, "method": "<name>", "params": {...}, "proof": str?}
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

Guards: out_prefix must resolve inside out_dir (no traversal/globs);
width/height clamped to 16..2048, samples to 1..1024; request lines capped at
1 MiB; malformed JSON never kills the daemon; unauthenticated connections have
an absolute lifetime deadline (CONN_MAX_LIFETIME_S) so slowloris peers are
closed even if they drip bytes; authenticated connections use a long idle
timeout (IDLE_TIMEOUT_S) and the pool reconnects transparently if one closes.
Per-candidate cycle: reset -> apply -> render. Renders are RGB PNG + float32
(H, W) Z-depth .npy (row 0 = top, background ~1e10, foreground metres).
"""

import argparse
import json
import os
import secrets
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
    CONN_MAX_LIFETIME_S,
    IDLE_TIMEOUT_S,
    MAX_REQUEST_BYTES,
    PARTIAL_READ_TIMEOUT_S,
    RECV_CHUNK_BYTES,
    client_proof,
    server_proof,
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
                failures = restore_baseline(self.baseline, bpy)
                if failures:
                    _log("reset skipped %d socket(s): %s" % (len(failures), "; ".join(failures[:3])))
                result = {"reset": True, "skipped_sockets": len(failures)}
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

    def _decode_line(self, line):
        try:
            request = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            return None, {"id": None, "ok": False, "error": "invalid_json: %s" % exc}
        if not isinstance(request, dict):
            return None, {"id": None, "ok": False, "error": "invalid_request: expected object"}
        return request, None

    def serve_connection(self, conn):
        conn.settimeout(CONNECTION_POLL_S)
        challenge = secrets.token_hex(16)
        greeting = {
            "event": "challenge",
            "challenge": challenge,
            "proof": server_proof(self.token, challenge),
        }
        if not self._send(conn, greeting):
            return
        expected_proof = client_proof(self.token, challenge)
        authenticated = False
        deadline = time.time() + CONN_MAX_LIFETIME_S
        buffer = b""
        last_data = time.time()
        while not self.stop:
            now = time.time()
            if not authenticated and now > deadline:
                return
            if authenticated and not buffer and now - last_data > IDLE_TIMEOUT_S:
                return
            try:
                chunk = conn.recv(RECV_CHUNK_BYTES)
            except socket.timeout:
                if buffer and time.time() - last_data > PARTIAL_READ_TIMEOUT_S:
                    self._send(conn, {"id": None, "ok": False, "error": "request_timeout"})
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
                request, error_response = self._decode_line(line)
                if error_response is not None:
                    if not self._send(conn, error_response):
                        return
                    continue
                if not authenticated:
                    if not tokens_match(expected_proof, request.get("proof")):
                        self._send(conn, {"id": request.get("id"), "ok": False, "error": "unauthorized"})
                        return
                    authenticated = True
                response, should_exit = self.handle(request)
                if not self._send(conn, response) or should_exit:
                    return
                last_data = time.time()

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


def load_secret(secret_file):
    """Read the pool-written secret JSON and delete the file immediately."""
    with open(secret_file, "r", encoding="utf-8") as handle:
        secret = json.load(handle)
    try:
        os.remove(secret_file)
    except OSError:
        pass
    token = str(secret.get("token", ""))
    nonce = str(secret.get("nonce", ""))
    out_dir = str(secret.get("out_dir", ""))
    if not token or not out_dir or not os.path.isdir(out_dir):
        raise ValueError("invalid secret file contents")
    return token, nonce, out_dir


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--secret-file", required=True)
    args = parser.parse_args(argv)
    try:
        token, nonce, out_dir = load_secret(args.secret_file)
    except (OSError, ValueError) as exc:
        _log("cannot load secret file: %s" % exc)
        return 2
    WorkerDaemon(args.port, out_dir, token, nonce).serve()
    return 0


if __name__ == "__main__":
    _ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    _CODE = main(_ARGV)
    if _CODE:
        sys.exit(_CODE)
