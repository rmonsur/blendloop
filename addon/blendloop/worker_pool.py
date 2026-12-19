"""Persistent warm-worker pool manager (spec 5.4). No bpy import.

Spawns N = min(4, cpu_count - 2) headless Blender daemons on localhost TCP
ports speaking newline-delimited JSON-RPC (schema in worker_daemon.py).
Each submit() runs reset -> apply -> render on a warm worker; a 15 s per-job
socket timeout raises WorkerTimeoutError and the dead worker is respawned.

Public seam:
    WorkerPool.spawn(n=None, scene_path=..., process_factory=...) -> WorkerPool
    pool.submit(edits, scope=None, render_options=None) -> RenderResult
    pool.submit_many(edits_list, scope=None, render_options=None) -> list[RenderResult]
    pool.shutdown() -> None
"""

import dataclasses
import itertools
import json
import os
import queue
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .worker_slot import WorkerError, WorkerTimeoutError, WorkerSlot

HOST = "127.0.0.1"
JOB_TIMEOUT_S = 15.0
STARTUP_TIMEOUT_S = 30.0
MAX_WORKERS = 4
RESERVED_CORES = 2
RENDER_SIZE = 256
DEFAULT_RENDER_MODE = "workbench"
SHUTDOWN_REQUEST_TIMEOUT_S = 0.5


@dataclass(frozen=True)
class RenderResult:
    ok: bool
    rgb_path: Optional[str]
    depth_path: Optional[str]
    render_ms: float
    worker_id: int
    engine: Optional[str] = None
    error: Optional[str] = None


def find_free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def default_worker_count(cpu_count: Optional[int] = None) -> int:
    cpus = os.cpu_count() if cpu_count is None else cpu_count
    return max(1, min(MAX_WORKERS, int(cpus or 1) - RESERVED_CORES))


def _scope_to_dict(scope: Any) -> Dict[str, Any]:
    if isinstance(scope, dict):
        return scope
    return dataclasses.asdict(scope)


def _default_process_factory(blender_bin: str, scene_path: str, daemon_path: str):
    def factory(index: int, port: int, secret_file: str) -> Any:
        cmd = [
            blender_bin,
            "-b",
            scene_path,
            "--python",
            daemon_path,
            "--",
            "--port",
            str(port),
            "--secret-file",
            secret_file,
        ]
        out_dir = ""
        try:
            with open(secret_file, "r", encoding="utf-8") as handle:
                out_dir = json.load(handle).get("out_dir", "")
        except (OSError, ValueError):
            pass
        if out_dir:
            log_path = os.path.join(out_dir, "worker_%d.log" % index)
            with open(log_path, "ab") as log_handle:
                return subprocess.Popen(cmd, stdout=log_handle, stderr=subprocess.STDOUT)
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    return factory


class WorkerPool:
    """Pool of persistent warm render workers with auto-respawn."""

    def __init__(
        self,
        n: int,
        process_factory: Callable[[int, int, str], Any],
        timeout: float = JOB_TIMEOUT_S,
        startup_timeout: float = STARTUP_TIMEOUT_S,
        work_dir: Optional[str] = None,
    ):
        if n < 1:
            raise ValueError("pool needs at least one worker")
        self._n = int(n)
        self._factory = process_factory
        self._host = HOST
        self._timeout = float(timeout)
        self._startup_timeout = float(startup_timeout)
        self._owns_work_dir = work_dir is None
        self._work_dir = tempfile.mkdtemp(prefix="blendloop_pool_") if work_dir is None else work_dir
        os.makedirs(self._work_dir, exist_ok=True)
        self._secret_dir = tempfile.mkdtemp(prefix="blendloop_secrets_")
        os.chmod(self._secret_dir, 0o700)
        self._queue = queue.Queue()
        self._all_lock = threading.Lock()
        self._all_slots = []
        self._counter = itertools.count(1)
        self._closed = False
        try:
            for index in range(self._n):
                slot = self._spawn_slot(index)
                with self._all_lock:
                    self._all_slots.append(slot)
                self._queue.put(slot)
        except Exception:
            self.shutdown()
            raise

    @classmethod
    def spawn(
        cls,
        n: Optional[int] = None,
        scene_path: Optional[str] = None,
        blender_bin: str = "blender",
        daemon_path: Optional[str] = None,
        timeout: float = JOB_TIMEOUT_S,
        work_dir: Optional[str] = None,
        process_factory: Optional[Callable[[int, int, str], Any]] = None,
        startup_timeout: float = STARTUP_TIMEOUT_S,
    ) -> "WorkerPool":
        count = default_worker_count() if n is None else int(n)
        if process_factory is None:
            if scene_path is None:
                raise ValueError("scene_path is required when process_factory is None")
            daemon = daemon_path or os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "worker_daemon.py"
            )
            process_factory = _default_process_factory(blender_bin, scene_path, daemon)
        return cls(
            count,
            process_factory,
            timeout=timeout,
            startup_timeout=startup_timeout,
            work_dir=work_dir,
        )

    def _write_secret(self, index: int, token: str, nonce: str) -> str:
        path = os.path.join(self._secret_dir, "worker_%d_%s.secret" % (index, secrets.token_hex(4)))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"token": token, "nonce": nonce, "out_dir": self._work_dir}, handle)
        return path

    def _spawn_slot(self, index: int) -> WorkerSlot:
        port = find_free_port()
        token = secrets.token_hex(16)
        nonce = secrets.token_hex(16)
        secret_path = self._write_secret(index, token, nonce)
        try:
            proc = self._factory(index, port, secret_path)
            slot = WorkerSlot(index, proc, self._host, port, self._timeout, token, nonce)
            try:
                return slot.connect(self._startup_timeout)
            except Exception:
                slot.terminate()
                raise
        finally:
            try:
                os.remove(secret_path)
            except OSError:
                pass

    def _recover(self, slot: WorkerSlot) -> None:
        slot.terminate()
        try:
            replacement = self._spawn_slot(slot.index)
        except Exception as exc:
            with self._all_lock:
                if slot in self._all_slots:
                    self._all_slots.remove(slot)
            raise WorkerError("worker %d respawn failed: %s" % (slot.index, exc)) from exc
        with self._all_lock:
            if slot in self._all_slots:
                self._all_slots[self._all_slots.index(slot)] = replacement
            else:
                self._all_slots.append(replacement)
        self._queue.put(replacement)

    def _next_prefix(self) -> str:
        with self._all_lock:
            number = next(self._counter)
        return os.path.join(self._work_dir, "render_%04d" % number)

    def _run_job(self, slot: WorkerSlot, edits: Any, scope: Any, render_options: Optional[Dict[str, Any]]):
        options = {"width": RENDER_SIZE, "height": RENDER_SIZE, "mode": DEFAULT_RENDER_MODE}
        if render_options:
            options.update(render_options)
        options.setdefault("out_prefix", self._next_prefix())
        slot.request("reset", {})
        apply_params = {"edits": list(edits)}
        if scope is not None:
            apply_params["scope"] = _scope_to_dict(scope)
        slot.request("apply", apply_params)
        result = slot.request("render", options)
        return RenderResult(
            ok=True,
            rgb_path=result.get("rgb_path"),
            depth_path=result.get("depth_path"),
            render_ms=float(result.get("render_ms", 0.0)),
            worker_id=slot.index,
            engine=result.get("engine"),
        )

    def submit(self, edits: Any, scope: Any = None, render_options: Optional[Dict[str, Any]] = None) -> RenderResult:
        """Run reset -> apply -> render on a warm worker; respawn on failure."""
        if self._closed:
            raise WorkerError("pool is shut down")
        try:
            slot = self._queue.get(timeout=self._startup_timeout)
        except queue.Empty:
            raise WorkerError("no live workers available")
        try:
            result = self._run_job(slot, edits, scope, render_options)
        except WorkerError as exc:
            try:
                self._recover(slot)
            except WorkerError as respawn_exc:
                raise WorkerError("%s; %s" % (exc, respawn_exc)) from respawn_exc
            raise
        except Exception:
            self._queue.put(slot)
            raise
        self._queue.put(slot)
        return result

    def submit_many(
        self, edits_list: Any, scope: Any = None, render_options: Optional[Dict[str, Any]] = None
    ) -> List[RenderResult]:
        edits_items = list(edits_list)
        if not edits_items:
            return []
        workers = min(self._n, len(edits_items))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(self.submit, edits, scope, render_options) for edits in edits_items]
            return [future.result() for future in futures]

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        with self._all_lock:
            slots = list(self._all_slots)
            self._all_slots = []
        for slot in slots:
            if slot.sock is not None:
                try:
                    slot.sock.settimeout(SHUTDOWN_REQUEST_TIMEOUT_S)
                    slot.request("shutdown", {})
                except Exception:
                    pass
            slot.terminate()
        shutil.rmtree(self._secret_dir, ignore_errors=True)
        if self._owns_work_dir:
            shutil.rmtree(self._work_dir, ignore_errors=True)
