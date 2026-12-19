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


def make_factory(log_path=None, render_delay=0.0, pids=None, secret_mutator=None, secrets_seen=None, extra_env=None):
    def factory(index, port, secret_file):
        if secrets_seen is not None:
            with open(secret_file, "r", encoding="utf-8") as handle:
                seen = json.load(handle)
            seen["_mode"] = os.stat(secret_file).st_mode & 0o777
            seen["_dir_mode"] = os.stat(os.path.dirname(secret_file)).st_mode & 0o777
            seen["_path"] = secret_file
            secrets_seen.append(seen)
        if secret_mutator is not None:
            secret_mutator(secret_file)
        cmd = [sys.executable, str(FAKE_DAEMON), "--port", str(port), "--secret-file", secret_file]
        if log_path is not None:
            cmd += ["--log", str(log_path)]
        child_env = dict(os.environ)
        child_env["FAKE_RENDER_DELAY"] = str(render_delay)
        if extra_env:
            child_env.update(extra_env)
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


def _spawn_fake(tmp_path, token="secret-token", nonce="nonce-1", extra_env=None):
    port = worker_pool.find_free_port()
    out_dir = tmp_path / "out"
    out_dir.mkdir(exist_ok=True)
    secret_dir = tmp_path / "secrets"
    secret_dir.mkdir(mode=0o700, exist_ok=True)
    secret_file = secret_dir / "worker.secret"
    secret_file.write_text(json.dumps({"token": token, "nonce": nonce, "out_dir": str(out_dir)}))
    os.chmod(secret_file, 0o600)
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    proc = subprocess.Popen(
        [sys.executable, str(FAKE_DAEMON), "--port", str(port), "--secret-file", str(secret_file)],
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


def _read_greeting(reader):
    line = reader.readline()
    assert line, "daemon closed before greeting"
    return json.loads(line)


def _auth(sock, token, nonce, expected_pid):
    reader = sock.makefile("r", encoding="utf-8", newline="\n")
    writer = sock.makefile("w", encoding="utf-8", newline="\n")
    greeting = _read_greeting(reader)
    assert greeting["event"] == "challenge"
    assert "nonce" not in greeting and "pid" not in greeting
    assert worker_guard.tokens_match(
        worker_guard.server_proof(token, greeting["challenge"]), greeting.get("proof")
    ), "server proof of identity failed"
    proof = worker_guard.client_proof(token, greeting["challenge"])
    ping = _rpc(reader, writer, {"id": 0, "method": "ping", "params": {}, "proof": proof})
    assert ping["ok"] is True, ping
    assert ping["result"]["pid"] == expected_pid
    assert ping["result"]["nonce"] == nonce
    return reader, writer


def test_fake_daemon_protocol_schema_and_hmac_auth(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    sock = None
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        reset = _rpc(reader, writer, {"id": 2, "method": "reset"})
        assert reset["ok"] is True
        applied = _rpc(reader, writer, {"id": 3, "method": "apply", "params": {"edits": VALID_EDITS}})
        assert applied["ok"] is True and applied["result"]["applied"] == 1
        rendered = _rpc(
            reader,
            writer,
            {
                "id": 4,
                "method": "render",
                "params": {"out_prefix": str(tmp_path / "out" / "job"), "width": 256, "height": 256},
            },
        )
        assert rendered["ok"] is True
        result = rendered["result"]
        assert set(("rgb_path", "depth_path", "render_ms", "engine", "width", "height")) <= set(result)
        shutdown = _rpc(reader, writer, {"id": 5, "method": "shutdown"})
        assert shutdown["ok"] is True
        proc.wait(timeout=5)
        assert proc.poll() is not None
    finally:
        if sock is not None:
            sock.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def test_daemon_rejects_bad_proof_and_unauthenticated_requests(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader = sock.makefile("r", encoding="utf-8", newline="\n")
        writer = sock.makefile("w", encoding="utf-8", newline="\n")
        greeting = _read_greeting(reader)
        wrong = _rpc(
            reader,
            writer,
            {"id": 1, "method": "ping", "proof": worker_guard.hmac_proof("wrong-token", greeting["challenge"])},
        )
        assert wrong["ok"] is False and "unauthorized" in wrong["error"]
        sock.close()

        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader = sock.makefile("r", encoding="utf-8", newline="\n")
        writer = sock.makefile("w", encoding="utf-8", newline="\n")
        _read_greeting(reader)
        missing = _rpc(reader, writer, {"id": 2, "method": "ping", "params": {}})
        assert missing["ok"] is False and "unauthorized" in missing["error"]
        sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_daemon_deletes_secret_file_on_startup_and_never_uses_env(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    try:
        secret_file = tmp_path / "secrets" / "worker.secret"
        deadline = time.time() + 5.0
        while secret_file.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert not secret_file.exists(), "daemon must delete the secret file immediately"
        # The daemon still works with only the secret it read at startup.
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        assert _rpc(reader, writer, {"id": 9, "method": "ping", "params": {}})["ok"] is True
        sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_daemon_rejects_out_prefix_outside_out_dir_and_bad_shapes(tmp_path):
    proc, port, out_dir = _spawn_fake(tmp_path)
    sock = None
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        cases = [
            {"out_prefix": "/tmp/evil"},
            {"out_prefix": str(out_dir / ".." / "escape")},
            {"out_prefix": str(out_dir / "glob*")},
            {"out_prefix": str(out_dir / ("x" * 600))},
            {"out_prefix": str(out_dir / "ok"), "width": "wide"},
        ]
        for index, params in enumerate(cases):
            response = _rpc(reader, writer, {"id": index, "method": "render", "params": params})
            assert response["ok"] is False, params
        ok = _rpc(
            reader,
            writer,
            {"id": 99, "method": "render", "params": {"out_prefix": str(out_dir / "ok")}},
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
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        writer.write("not json at all\n")
        writer.flush()
        response = json.loads(reader.readline())
        assert response["ok"] is False and "invalid_json" in response["error"]
        bad = _rpc(reader, writer, [1, 2, 3])
        assert bad["ok"] is False and "invalid_request" in bad["error"]
        ping = _rpc(reader, writer, {"id": 7, "method": "ping", "params": {}})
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
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        low = _rpc(
            reader,
            writer,
            {
                "id": 1,
                "method": "render",
                "params": {"out_prefix": str(out_dir / "low"), "width": 1, "height": 99999, "samples": 0},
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
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, _writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        sock.sendall(b"x" * (worker_guard.MAX_REQUEST_BYTES + 1024))
        response = json.loads(reader.readline())
        assert response["ok"] is False and "request_too_large" in response["error"]
        sock.close()
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        assert _rpc(reader, writer, {"id": 1, "method": "ping", "params": {}})["ok"] is True
    finally:
        if sock is not None:
            sock.close()
        proc.terminate()
        proc.wait(timeout=5)


def test_daemon_closes_slowloris_connection_at_absolute_deadline(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path, extra_env={"FAKE_MAX_LIFETIME_S": "0.6"})
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(0.2)
        buffer = b""
        deadline = time.time() + 2.0
        while b"\n" not in buffer and time.time() < deadline:
            try:
                buffer += sock.recv(4096)
            except socket.timeout:
                continue
        assert b"\n" in buffer
        closed_at = None
        started = time.time()
        while time.time() - started < 2.0:
            try:
                sock.sendall(b"x")
            except OSError:
                closed_at = time.time()
                break
            try:
                data = sock.recv(4096)
                if data == b"":
                    closed_at = time.time()
                    break
            except socket.timeout:
                pass
            time.sleep(0.1)
        assert closed_at is not None, "slowloris connection was not closed"
        assert closed_at - started < 1.5
        sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_pool_uses_per_worker_secrets_and_rejects_hijacked_nonce(tmp_path):
    secrets_seen = []
    pool = worker_pool.WorkerPool.spawn(
        2,
        process_factory=make_factory(secrets_seen=secrets_seen),
        work_dir=str(tmp_path / "out"),
    )
    try:
        assert len(secrets_seen) == 2
        tokens = {entry["token"] for entry in secrets_seen}
        nonces = {entry["nonce"] for entry in secrets_seen}
        assert len(tokens) == 2, "each worker must get its own token"
        assert len(nonces) == 2, "each worker must get its own nonce"
        for entry in secrets_seen:
            assert entry["_mode"] == 0o600
            assert entry["_dir_mode"] == 0o700
            assert not os.path.exists(entry["_path"]), "daemon should delete its secret file"
        assert pool.submit(VALID_EDITS).ok is True
    finally:
        pool.shutdown()

    procs = []

    def mutate_nonce(secret_file):
        with open(secret_file, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data["nonce"] = "hijacked-nonce"
        with open(secret_file, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    with pytest.raises(worker_pool.WorkerError):
        worker_pool.WorkerPool.spawn(
            1,
            process_factory=make_factory(pids=procs, secret_mutator=mutate_nonce),
            work_dir=str(tmp_path / "out2"),
            startup_timeout=5.0,
        )
    assert len(procs) == 1
    procs[0].wait(timeout=5)
    assert procs[0].poll() is not None


def test_daemon_keeps_authenticated_idle_connection_past_max_lifetime(tmp_path):
    proc, port, _out_dir = _spawn_fake(
        tmp_path, extra_env={"FAKE_MAX_LIFETIME_S": "0.5", "FAKE_IDLE_TIMEOUT_S": "2.0"}
    )
    sock = None
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader, writer = _auth(sock, "secret-token", "nonce-1", proc.pid)
        time.sleep(0.8)  # past the unauthenticated lifetime cap
        ping = _rpc(reader, writer, {"id": 11, "method": "ping", "params": {}})
        assert ping["ok"] is True, "authenticated idle connection must survive past the pre-auth deadline"
    finally:
        if sock is not None:
            sock.close()
        proc.terminate()
        proc.wait(timeout=5)


def test_pool_reconnects_transparently_after_idle_close(tmp_path):
    log_path = tmp_path / "daemon.log"
    factory = make_factory(log_path=log_path, extra_env={"FAKE_IDLE_TIMEOUT_S": "0.3"})
    pool = worker_pool.WorkerPool.spawn(1, process_factory=factory, work_dir=str(tmp_path / "out"))
    try:
        assert pool.submit(VALID_EDITS).ok is True
        time.sleep(0.7)  # daemon closes the idle connection
        result = pool.submit(VALID_EDITS)
        assert result.ok is True
        starts = [e for e in read_log(log_path) if e.get("started")]
        assert len(starts) == 1, "pool must reconnect, not respawn the worker"
    finally:
        pool.shutdown()


def test_daemon_rejects_reflected_server_proof_as_client_credential(tmp_path):
    proc, port, _out_dir = _spawn_fake(tmp_path)
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        sock.settimeout(5.0)
        reader = sock.makefile("r", encoding="utf-8", newline="\n")
        writer = sock.makefile("w", encoding="utf-8", newline="\n")
        greeting = _read_greeting(reader)
        reflected = _rpc(
            reader, writer, {"id": 1, "method": "ping", "params": {}, "proof": greeting["proof"]}
        )
        assert reflected["ok"] is False and "unauthorized" in reflected["error"]
        sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_respawn_failure_is_reported_and_pool_does_not_deadlock(tmp_path):
    base = make_factory()
    calls = {"n": 0}

    def flaky_factory(index, port, secret_file):
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("cannot spawn replacement")
        return base(index, port, secret_file)

    pool = worker_pool.WorkerPool.spawn(
        1, process_factory=flaky_factory, work_dir=str(tmp_path / "out"), startup_timeout=0.4
    )
    try:
        with pytest.raises(worker_pool.WorkerError) as first:
            pool.submit([{"op": "crash"}])
        assert "respawn failed" in str(first.value)
        with pytest.raises(worker_pool.WorkerError) as second:
            pool.submit(VALID_EDITS)
        assert "no live workers" in str(second.value)
    finally:
        pool.shutdown()
