"""Fake BlendLoop render daemon for tests: same newline-delimited JSON-RPC
protocol as addon/blendloop/worker_daemon.py, but with no Blender dependency.

CLI: python fake_daemon.py --port <p> [--log <path>]
Env: FAKE_RENDER_DELAY (seconds per render, default 0)

Special apply markers (test-only, never sent by production code):
  {"op": "crash"}                 -> process exits immediately (simulates crash)
  {"op": "sleep", "seconds": N}   -> daemon stalls before answering (timeout test)
"""

import argparse
import json
import os
import signal
import socket
import sys
import time

RENDER_DELAY_ENV = "FAKE_RENDER_DELAY"


def log_line(log_path, entry):
    if not log_path:
        return
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


class FakeDaemon:
    def __init__(self, port, log_path):
        self.port = port
        self.log_path = log_path
        self.render_delay = float(os.environ.get(RENDER_DELAY_ENV, "0"))
        self.state = {"edits": []}
        self.stop = False
        self.server = None

    def log(self, entry):
        log_line(self.log_path, entry)

    def handle(self, request):
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}
        self.log({"method": method, "params": params})
        if method == "ping":
            result = {"pong": True, "pid": os.getpid(), "engines": ["FAKE"]}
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
            prefix = params["out_prefix"]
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
                "width": int(params.get("width", 256)),
                "height": int(params.get("height", 256)),
            }
        elif method == "shutdown":
            self.stop = True
            return {"id": request_id, "ok": True, "result": {"shutdown": True}}, True
        else:
            return {"id": request_id, "ok": False, "error": "unknown_method: %r" % (method,)}, False
        return {"id": request_id, "ok": True, "result": result}, False

    def serve_connection(self, conn):
        conn.settimeout(0.5)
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

    def run(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", self.port))
        self.server.listen(1)
        self.server.settimeout(0.5)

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


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--log", default=None)
    args = parser.parse_args(argv)
    FakeDaemon(args.port, args.log).run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
