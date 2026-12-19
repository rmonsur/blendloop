"""Fake BlendLoop render daemon for tests: same hardened newline-delimited
JSON-RPC protocol as addon/blendloop/worker_daemon.py, with no Blender dep.

CLI: python fake_daemon.py --port <p> --secret-file <path> [--log <path>]
Secret file JSON: {"token", "nonce", "out_dir"} (deleted at startup).
Env: FAKE_RENDER_DELAY (seconds per render), FAKE_MAX_LIFETIME_S (connection
deadline override for tests).

Special apply markers (test-only, never sent by production code):
  {"op": "crash"}                 -> process exits immediately (simulates crash)
  {"op": "sleep", "seconds": N}   -> daemon stalls before answering (timeout test)
"""

import argparse
import json
import os
import secrets
import signal
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from blendloop import worker_guard  # noqa: E402

RENDER_DELAY_ENV = "FAKE_RENDER_DELAY"
MAX_LIFETIME_ENV = "FAKE_MAX_LIFETIME_S"
IDLE_TIMEOUT_ENV = "FAKE_IDLE_TIMEOUT_S"


def log_line(log_path, entry):
    if not log_path:
        return
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


class FakeDaemon:
    def __init__(self, port, log_path, out_dir, token, nonce):
        self.port = port
        self.log_path = log_path
        self.out_dir = out_dir
        self.token = token
        self.nonce = nonce
        self.render_delay = float(os.environ.get(RENDER_DELAY_ENV, "0"))
        self.max_lifetime = float(
            os.environ.get(MAX_LIFETIME_ENV, str(worker_guard.CONN_MAX_LIFETIME_S))
        )
        self.idle_timeout = float(
            os.environ.get(IDLE_TIMEOUT_ENV, str(worker_guard.IDLE_TIMEOUT_S))
        )
        self.state = {"edits": []}
        self.stop = False
        self.server = None

    def log(self, entry):
        log_line(self.log_path, entry)

    def handle(self, request):
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}
        if not isinstance(params, dict):
            return {"id": request_id, "ok": False, "error": "invalid_params: expected object"}, False
        self.log({"method": method, "params": params})
        if method == "ping":
            result = {
                "pong": True,
                "pid": os.getpid(),
                "nonce": self.nonce,
                "engines": ["FAKE"],
            }
        elif method == "reset":
            self.state = {"edits": []}
            result = {"reset": True}
        elif method == "apply":
            edits = params.get("edits", [])
            for edit in edits:
                if isinstance(edit, dict) and edit.get("op") == "crash":
                    os._exit(1)
                if isinstance(edit, dict) and edit.get("op") == "sleep":
                    deadline = time.time() + float(edit.get("seconds", 60))
                    while time.time() < deadline and not self.stop:
                        time.sleep(0.05)
            self.state = {"edits": list(edits)}
            result = {"applied": len(edits)}
        elif method == "render":
            try:
                prefix = worker_guard.validate_out_prefix(params.get("out_prefix"), self.out_dir)
                width = worker_guard.clamp_int(
                    params.get("width", worker_guard.DEFAULT_DIMENSION),
                    worker_guard.MIN_DIMENSION,
                    worker_guard.MAX_DIMENSION,
                    "width",
                )
                height = worker_guard.clamp_int(
                    params.get("height", worker_guard.DEFAULT_DIMENSION),
                    worker_guard.MIN_DIMENSION,
                    worker_guard.MAX_DIMENSION,
                    "height",
                )
                worker_guard.clamp_int(
                    params.get("samples", worker_guard.DEFAULT_SAMPLES),
                    worker_guard.MIN_SAMPLES,
                    worker_guard.MAX_SAMPLES,
                    "samples",
                )
            except ValueError as exc:
                return {"id": request_id, "ok": False, "error": "ValueError: %s" % exc}, False
            time.sleep(self.render_delay)
            rgb_path = prefix + "_rgb.png"
            depth_path = prefix + "_depth.npy"
            with open(rgb_path, "wb") as handle:
                handle.write(b"fake-rgb")
            with open(depth_path, "wb") as handle:
                handle.write(b"fake-depth")
            result = {
                "rgb_path": rgb_path,
                "depth_path": depth_path,
                "render_ms": self.render_delay * 1000.0,
                "engine": "FAKE",
                "width": width,
                "height": height,
            }
        elif method == "shutdown":
            self.stop = True
            return {"id": request_id, "ok": True, "result": {"shutdown": True}}, True
        else:
            return {"id": request_id, "ok": False, "error": "unknown_method: %r" % (method,)}, False
        return {"id": request_id, "ok": True, "result": result}, False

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
        conn.settimeout(worker_guard.CONNECTION_POLL_S)
        challenge = secrets.token_hex(16)
        greeting = {
            "event": "challenge",
            "challenge": challenge,
            "proof": worker_guard.server_proof(self.token, challenge),
        }
        if not self._send(conn, greeting):
            return
        expected_proof = worker_guard.client_proof(self.token, challenge)
        authenticated = False
        deadline = time.time() + self.max_lifetime
        buffer = b""
        last_data = time.time()
        while not self.stop:
            now = time.time()
            if not authenticated and now > deadline:
                return
            if authenticated and not buffer and now - last_data > self.idle_timeout:
                return
            try:
                chunk = conn.recv(worker_guard.RECV_CHUNK_BYTES)
            except socket.timeout:
                if buffer and time.time() - last_data > worker_guard.PARTIAL_READ_TIMEOUT_S:
                    self._send(conn, {"id": None, "ok": False, "error": "request_timeout"})
                    return
                continue
            except OSError:
                return
            if not chunk:
                return
            last_data = time.time()
            buffer += chunk
            if len(buffer) > worker_guard.MAX_REQUEST_BYTES:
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
                    if not worker_guard.tokens_match(expected_proof, request.get("proof")):
                        self._send(conn, {"id": request.get("id"), "ok": False, "error": "unauthorized"})
                        return
                    authenticated = True
                response, should_exit = self.handle(request)
                if not self._send(conn, response) or should_exit:
                    return
                last_data = time.time()

    def run(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", self.port))
        self.server.listen(1)
        self.server.settimeout(worker_guard.CONNECTION_POLL_S)

        def _stop(signum, frame):
            self.stop = True
            try:
                self.server.close()
            except OSError:
                pass

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        self.log({"started": True, "pid": os.getpid(), "port": self.port})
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
                except Exception:
                    pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
        try:
            self.server.close()
        except OSError:
            pass


def load_secret(secret_file):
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
    parser.add_argument("--log", default=None)
    args = parser.parse_args(argv)
    try:
        token, nonce, out_dir = load_secret(args.secret_file)
    except (OSError, ValueError) as exc:
        sys.stderr.write("fake_daemon: cannot load secret file: %s\n" % exc)
        return 2
    FakeDaemon(args.port, args.log, out_dir, token, nonce).run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
