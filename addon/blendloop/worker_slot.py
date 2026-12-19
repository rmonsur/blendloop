"""One warm worker slot: process handle + authenticated newline-JSON socket.

Handshake: the daemon greets with {event: challenge, challenge, proof}; the
client verifies proof = HMAC_SHA256(token, "server|" + challenge). Only the
first request on a connection carries the client's own credential
proof = HMAC_SHA256(token, "client|" + challenge) (domain-separated, never the
raw token); later requests ride the authenticated connection. The post-auth
ping result's pid + per-worker nonce are checked against the spawned child.
request() reconnects transparently (fresh handshake) if the daemon closed an
idle socket.
"""

import itertools
import json
import socket
import threading
import time
from typing import Any, Dict, Optional

from .worker_guard import RECV_CHUNK_BYTES, client_proof, server_proof, tokens_match

SHUTDOWN_GRACE_S = 5.0
CONNECT_RETRY_S = 0.05
RECONNECT_TIMEOUT_S = 5.0


class WorkerError(RuntimeError):
    """Base error for worker pool failures."""


class WorkerTimeoutError(WorkerError):
    """Raised when a worker exceeds the per-job socket timeout."""


class WorkerSlot:
    """One warm worker: process handle + persistent newline-JSON socket."""

    def __init__(
        self,
        index: int,
        proc: Any,
        host: str,
        port: int,
        timeout: float,
        token: str,
        nonce: str,
    ):
        self.index = index
        self.proc = proc
        self.host = host
        self.port = port
        self.timeout = timeout
        self.token = token
        self.nonce = nonce
        self.sock = None
        self.buffer = b""
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _identity_ok(self, payload: Dict[str, Any]) -> bool:
        expected_pid = getattr(self.proc, "pid", None)
        return payload.get("pid") == expected_pid and tokens_match(self.nonce, payload.get("nonce"))

    def connect(self, startup_timeout: float) -> "WorkerSlot":
        deadline = time.time() + startup_timeout
        last_error = None
        while time.time() < deadline:
            if not self.is_alive():
                raise WorkerError("worker %d exited during startup (code %r)" % (self.index, self.proc.poll()))
            try:
                sock = socket.create_connection((self.host, self.port), timeout=1.0)
            except OSError as exc:
                last_error = exc
                time.sleep(CONNECT_RETRY_S)
                continue
            sock.settimeout(self.timeout)
            self.sock = sock
            self.buffer = b""
            try:
                greeting = json.loads(self._read_line().decode("utf-8"))
            except (OSError, ValueError) as exc:
                last_error = exc
                self.close()
                time.sleep(CONNECT_RETRY_S)
                continue
            challenge = greeting.get("challenge")
            greeting_proof = greeting.get("proof")
            if (
                greeting.get("event") != "challenge"
                or not isinstance(challenge, str)
                or not tokens_match(server_proof(self.token, challenge), greeting_proof)
            ):
                self.close()
                raise WorkerError(
                    "worker %d identity handshake failed on port %d (possible port hijack)"
                    % (self.index, self.port)
                )
            proof = client_proof(self.token, challenge)
            try:
                pong = self.request("ping", {}, proof=proof)
            except WorkerError as exc:
                last_error = exc
                self.close()
                time.sleep(CONNECT_RETRY_S)
                continue
            if not self._identity_ok(pong):
                self.close()
                raise WorkerError(
                    "worker %d ping identity check failed on port %d" % (self.index, self.port)
                )
            return self
        raise WorkerError("worker %d failed to start on port %d: %s" % (self.index, self.port, last_error))

    def _read_line(self) -> bytes:
        while b"\n" not in self.buffer:
            chunk = self.sock.recv(RECV_CHUNK_BYTES)
            if not chunk:
                raise OSError("connection closed by worker")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line

    def _exchange(self, data: bytes, method: str) -> bytes:
        try:
            self.sock.sendall(data)
            return self._read_line()
        except socket.timeout as exc:
            self.close()
            raise WorkerTimeoutError(
                "worker %d timed out after %.1fs on %s" % (self.index, self.timeout, method)
            ) from exc
        except OSError as exc:
            self.close()
            raise WorkerError("worker %d socket error on %s: %s" % (self.index, method, exc)) from exc

    def request(
        self, method: str, params: Optional[Dict[str, Any]] = None, proof: Optional[str] = None
    ) -> Dict[str, Any]:
        payload = {"id": next(self._ids), "method": method}
        if params is not None:
            payload["params"] = params
        if proof is not None:
            payload["proof"] = proof
        data = (json.dumps(payload) + "\n").encode("utf-8")
        with self._lock:
            if self.sock is None:
                raise WorkerError("worker %d is not connected" % self.index)
            try:
                line = self._exchange(data, method)
            except WorkerError as exc:
                if isinstance(exc, WorkerTimeoutError):
                    raise
                # Dead socket (for example an idle-closed connection): reconnect once and resend.
                self.connect(RECONNECT_TIMEOUT_S)
                line = self._exchange(data, method)
        try:
            response = json.loads(line.decode("utf-8"))
        except ValueError as exc:
            raise WorkerError("worker %d sent invalid JSON: %s" % (self.index, exc)) from exc
        if not response.get("ok"):
            raise WorkerError("worker %d %s failed: %s" % (self.index, method, response.get("error")))
        return response.get("result", {})

    def close(self) -> None:
        sock, self.sock = self.sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        self.buffer = b""

    def terminate(self) -> None:
        self.close()
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=SHUTDOWN_GRACE_S)
            except Exception:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=SHUTDOWN_GRACE_S)
                except Exception:
                    pass
