"""TDD seam tests for blendloop.worker_pool against a fake daemon over sockets."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from blendloop import worker_pool

FAKE_DAEMON = Path(__file__).with_name("fake_daemon.py")
VALID_EDITS = [{"op": "set_transform", "object": "Chair", "location": [1.0, 2.0, 3.0]}]


def make_factory(log_path=None, render_delay=0.0, pids=None):
    def factory(index, port):
        cmd = [sys.executable, str(FAKE_DAEMON), "--port", str(port)]
        if log_path is not None:
            cmd += ["--log", str(log_path)]
        env = dict(os.environ)
        env["FAKE_RENDER_DELAY"] = str(render_delay)
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if pids is not None:
            pids.append(proc)
        return proc

    return factory


def read_log(log_path):
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text().splitlines() if line.strip()]


def test_pool_submit_applies_renders_and_resets(tmp_path):
    log_path = tmp_path / "daemon.log"
    pool = worker_pool.WorkerPool.spawn(
        1, process_factory=make_factory(log_path), work_dir=str(tmp_path / "out")
    )
    try:
        result = pool.submit(VALID_EDITS)
        assert result.ok is True
        assert result.rgb_path.endswith("_rgb.png") and os.path.exists(result.rgb_path)
        assert result.depth_path.endswith("_depth.npy") and os.path.exists(result.depth_path)
        assert result.render_ms >= 0.0
        second = pool.submit([{"op": "set_transform", "object": "Chair", "location": [0.0, 0.0, 0.0]}])
        assert second.ok is True
        assert second.rgb_path != result.rgb_path
        entries = read_log(log_path)
        methods = [e["method"] for e in entries if "method" in e and e["method"] != "ping"]
        assert methods == ["reset", "apply", "render", "reset", "apply", "render"]
        applies = [e for e in entries if e.get("method") == "apply"]
        assert applies[0]["params"]["edits"] == VALID_EDITS
    finally:
        pool.shutdown()


def test_pool_renders_four_candidates_in_parallel(tmp_path):
    pool = worker_pool.WorkerPool.spawn(
        4, process_factory=make_factory(render_delay=0.4), work_dir=str(tmp_path / "out")
    )
    try:
        start = time.perf_counter()
        pool.submit(VALID_EDITS)
        single = time.perf_counter() - start
        start = time.perf_counter()
        results = pool.submit_many([VALID_EDITS] * 4)
        parallel = time.perf_counter() - start
        assert len(results) == 4
        assert all(r.ok for r in results)
        assert len({r.rgb_path for r in results}) == 4
        assert single >= 0.35
        assert parallel < 2.0 * single
    finally:
        pool.shutdown()


def test_job_timeout_raises_and_worker_respawns(tmp_path):
    log_path = tmp_path / "daemon.log"
    pool = worker_pool.WorkerPool.spawn(
        1, process_factory=make_factory(log_path), work_dir=str(tmp_path / "out"), timeout=0.5
    )
    try:
        with pytest.raises(worker_pool.WorkerTimeoutError):
            pool.submit([{"op": "sleep", "seconds": 5}])
        result = pool.submit(VALID_EDITS)
        assert result.ok is True
        starts = [e for e in read_log(log_path) if e.get("started")]
        assert len(starts) == 2
    finally:
        pool.shutdown()


def test_crashed_worker_respawns_and_pool_survives(tmp_path):
    log_path = tmp_path / "daemon.log"
    pool = worker_pool.WorkerPool.spawn(
        1, process_factory=make_factory(log_path), work_dir=str(tmp_path / "out")
    )
    try:
        with pytest.raises(worker_pool.WorkerError):
            pool.submit([{"op": "crash"}])
        result = pool.submit(VALID_EDITS)
        assert result.ok is True
        starts = [e for e in read_log(log_path) if e.get("started")]
        assert len(starts) == 2
    finally:
        pool.shutdown()


def test_shutdown_sends_sigterm_and_terminates_all_children(tmp_path):
    procs = []
    pool = worker_pool.WorkerPool.spawn(
        2, process_factory=make_factory(pids=procs), work_dir=str(tmp_path / "out")
    )
    assert len(procs) == 2
    assert all(p.poll() is None for p in procs)
    pool.shutdown()
    for proc in procs:
        proc.wait(timeout=5)
        assert proc.poll() is not None
    pool.shutdown()  # idempotent


def test_fake_daemon_protocol_schema(tmp_path):
    port = worker_pool.find_free_port()
    proc = subprocess.Popen(
        [sys.executable, str(FAKE_DAEMON), "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    sock = None
    try:
        deadline = time.time() + 5.0
        while time.time() < deadline:
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=1.0)
                break
            except OSError:
                time.sleep(0.05)
        assert sock is not None
        sock.settimeout(5.0)
        reader = sock.makefile("r", encoding="utf-8", newline="\n")
        writer = sock.makefile("w", encoding="utf-8", newline="\n")

        def call(request_id, method, params=None):
            payload = {"id": request_id, "method": method}
            if params is not None:
                payload["params"] = params
            writer.write(json.dumps(payload) + "\n")
            writer.flush()
            return json.loads(reader.readline())

        ping = call(1, "ping")
        assert ping["id"] == 1 and ping["ok"] is True and ping["result"]["pong"] is True
        reset = call(2, "reset")
        assert reset["ok"] is True
        applied = call(3, "apply", {"edits": VALID_EDITS})
        assert applied["ok"] is True and applied["result"]["applied"] == 1
        rendered = call(4, "render", {"out_prefix": str(tmp_path / "job"), "width": 256, "height": 256})
        assert rendered["ok"] is True
        result = rendered["result"]
        assert set(("rgb_path", "depth_path", "render_ms", "engine")) <= set(result)
        shutdown = call(5, "shutdown")
        assert shutdown["ok"] is True
        proc.wait(timeout=5)
        assert proc.poll() is not None
    finally:
        if sock is not None:
            sock.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def test_default_worker_count_formula_and_timeout_constant():
    assert worker_pool.JOB_TIMEOUT_S == 15.0
    assert worker_pool.default_worker_count(10) == 4
    assert worker_pool.default_worker_count(6) == 4
    assert worker_pool.default_worker_count(4) == 2
    assert worker_pool.default_worker_count(2) == 1
