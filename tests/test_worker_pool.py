"""TDD seam tests for blendloop.worker_pool against a fake daemon over sockets."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from blendloop import worker_guard, worker_pool

FAKE_DAEMON = Path(__file__).with_name("fake_daemon.py")
VALID_EDITS = [{"op": "set_transform", "object": "Chair", "location": [1.0, 2.0, 3.0]}]


def make_factory(log_path=None, render_delay=0.0, pids=None, env_override=None):
    def factory(index, port, env):
        cmd = [sys.executable, str(FAKE_DAEMON), "--port", str(port)]
        if log_path is not None:
            cmd += ["--log", str(log_path)]
        child_env = dict(os.environ)
        child_env.update(env)
        child_env["FAKE_RENDER_DELAY"] = str(render_delay)
        if env_override:
            child_env.update(env_override)
        proc = subprocess.Popen(cmd, env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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


def test_default_worker_count_formula_and_timeout_constant():
    assert worker_pool.JOB_TIMEOUT_S == 15.0
    assert worker_pool.default_worker_count(10) == 4
    assert worker_pool.default_worker_count(6) == 4
    assert worker_pool.default_worker_count(4) == 2
    assert worker_pool.default_worker_count(2) == 1


# --- direct protocol tests against the fake daemon -------------------------


def _spawn_fake(tmp_path, token="secret-token", nonce="nonce-1"):
    port = worker_pool.find_free_port()
    out_dir = tmp_path / "out"
    out_dir.mkdir(exist_ok=True)
    env = dict(os.environ)
    env[worker_guard.TOKEN_ENV] = token
    env[worker_guard.NONCE_ENV] = nonce
    env[worker_guard.OUT_DIR_ENV] = str(out_dir)
    proc = subprocess.Popen(
        [sys.executable, str(FAKE_DAEMON), "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 5.0
    while time.time() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            break
        except OSError:
            time.sleep(0.05)
    return proc, port, out_dir


def _connect(port):
    sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
    sock.settimeout(5.0)
    return sock, sock.makefile("r", encoding="utf-8", newline="\n"), sock.makefile("w", encoding="utf-8", newline="\n")


def _rpc(reader, writer, payload):
    writer.write(json.dumps(payload) + "\n")
    writer.flush()
    line = reader.readline()
    return json.loads(line) if line else None


def test_fake_daemon_protocol_schema_and_auth(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    sock = None
    try:
        sock, reader, writer = _connect(port)
        ping = _rpc(reader, writer, {"id": 1, "method": "ping", "token": "secret-token"})
        assert ping["id"] == 1 and ping["ok"] is True
        assert ping["result"]["pong"] is True
        assert ping["result"]["pid"] == proc.pid
        assert ping["result"]["nonce"] == "nonce-1"
        reset = _rpc(reader, writer, {"id": 2, "method": "reset", "token": "secret-token"})
        assert reset["ok"] is True
        applied = _rpc(reader, writer, {"id": 3, "method": "apply", "params": {"edits": VALID_EDITS}, "token": "secret-token"})
        assert applied["ok"] is True and applied["result"]["applied"] == 1
        rendered = _rpc(
            reader,
            writer,
            {
                "id": 4,
                "method": "render",
                "params": {"out_prefix": str(tmp_path / "out" / "job"), "width": 256, "height": 256},
                "token": "secret-token",
            },
        )
        assert rendered["ok"] is True
        result = rendered["result"]
        assert set(("rgb_path", "depth_path", "render_ms", "engine", "width", "height")) <= set(result)
        shutdown = _rpc(reader, writer, {"id": 5, "method": "shutdown", "token": "secret-token"})
        assert shutdown["ok"] is True
        proc.wait(timeout=5)
        assert proc.poll() is not None
    finally:
        if sock is not None:
            sock.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def test_daemon_rejects_missing_and_wrong_token(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    try:
        sock, reader, writer = _connect(port)
        missing = _rpc(reader, writer, {"id": 1, "method": "ping"})
        assert missing["ok"] is False and "unauthorized" in missing["error"]
        sock.close()

        sock, reader, writer = _connect(port)
        wrong = _rpc(reader, writer, {"id": 2, "method": "ping", "token": "wrong-token"})
        assert wrong["ok"] is False and "unauthorized" in wrong["error"]
        sock.close()

        sock, reader, writer = _connect(port)
        good = _rpc(reader, writer, {"id": 3, "method": "ping", "token": "secret-token"})
        assert good["ok"] is True
        sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_daemon_rejects_out_prefix_outside_out_dir_and_bad_shapes(tmp_path):
    proc, port, out_dir = _spawn_fake(tmp_path)
    sock = None
    try:
        sock, reader, writer = _connect(port)
        cases = [
            {"out_prefix": "/tmp/evil"},
            {"out_prefix": str(out_dir / ".." / "escape")},
            {"out_prefix": str(out_dir / "glob*")},
            {"out_prefix": str(out_dir / ("x" * 600))},
            {"out_prefix": str(out_dir / "ok"), "width": "wide"},
        ]
        for index, params in enumerate(cases):
            response = _rpc(reader, writer, {"id": index, "method": "render", "params": params, "token": "secret-token"})
            assert response["ok"] is False, params
        ok = _rpc(
            reader,
            writer,
            {"id": 99, "method": "render", "params": {"out_prefix": str(out_dir / "ok")}, "token": "secret-token"},
        )
        assert ok["ok"] is True
        assert ok["result"]["width"] == 256 and ok["result"]["height"] == 256
    finally:
        if sock is not None:
            sock.close()
        proc.terminate()
        proc.wait(timeout=5)


def test_daemon_handles_malformed_json_and_bad_requests_without_dying(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    sock = None
    try:
        sock, reader, writer = _connect(port)
        writer.write("not json at all\n")
        writer.flush()
        response = json.loads(reader.readline())
        assert response["ok"] is False and "invalid_json" in response["error"]
        bad = _rpc(reader, writer, [1, 2, 3])
        assert bad["ok"] is False and "invalid_request" in bad["error"]
        ping = _rpc(reader, writer, {"id": 7, "method": "ping", "token": "secret-token"})
        assert ping["ok"] is True
    finally:
        if sock is not None:
            sock.close()
        proc.terminate()
        proc.wait(timeout=5)


def test_daemon_clamps_render_dimensions_and_samples(tmp_path):
    proc, port, out_dir = _spawn_fake(tmp_path)
    sock = None
    try:
        sock, reader, writer = _connect(port)
        low = _rpc(
            reader,
            writer,
            {
                "id": 1,
                "method": "render",
                "params": {"out_prefix": str(out_dir / "low"), "width": 1, "height": 99999, "samples": 0},
                "token": "secret-token",
            },
        )
        assert low["ok"] is True
        assert low["result"]["width"] == worker_guard.MIN_DIMENSION
        assert low["result"]["height"] == worker_guard.MAX_DIMENSION
    finally:
        if sock is not None:
            sock.close()
        proc.terminate()
        proc.wait(timeout=5)


def test_daemon_rejects_oversized_request_and_stays_alive(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    sock = None
    try:
        sock, reader, _writer = _connect(port)
        sock.sendall(b"x" * (worker_guard.MAX_REQUEST_BYTES + 1024))
        response = json.loads(reader.readline())
        assert response["ok"] is False and "request_too_large" in response["error"]
        sock.close()
        sock, reader, writer = _connect(port)
        ping = _rpc(reader, writer, {"id": 1, "method": "ping", "token": "secret-token"})
        assert ping["ok"] is True
    finally:
        if sock is not None:
            sock.close()
        proc.terminate()
        proc.wait(timeout=5)


def test_pool_rejects_worker_with_wrong_nonce_and_terminates_it(tmp_path):
    procs = []
    factory = make_factory(
        pids=procs,
        env_override={worker_guard.NONCE_ENV: "hijacked-nonce"},
    )
    with pytest.raises(worker_pool.WorkerError):
        worker_pool.WorkerPool.spawn(1, process_factory=factory, work_dir=str(tmp_path / "out"), startup_timeout=5.0)
    assert len(procs) == 1
    procs[0].wait(timeout=5)
    assert procs[0].poll() is not None
