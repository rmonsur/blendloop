"""Tests for blendloop.worker_guard: pure guards shared by daemon and fake daemon."""

import os

import pytest

from blendloop import worker_guard


def test_tokens_match_requires_exact_nonempty_strings():
    assert worker_guard.tokens_match("abc123", "abc123") is True
    assert worker_guard.tokens_match("abc123", "abc124") is False
    assert worker_guard.tokens_match("abc123", None) is False
    assert worker_guard.tokens_match("", "") is False
    assert worker_guard.tokens_match(None, "abc") is False


def test_clamp_int_bounds_and_rejects_garbage():
    assert worker_guard.clamp_int(256, 16, 2048, "width") == 256
    assert worker_guard.clamp_int(1, 16, 2048, "width") == 16
    assert worker_guard.clamp_int(99999, 16, 2048, "width") == 2048
    assert worker_guard.clamp_int(0, 1, 1024, "samples") == 1
    assert worker_guard.clamp_int(5000, 1, 1024, "samples") == 1024
    assert worker_guard.clamp_int("32", 16, 2048, "width") == 32
    with pytest.raises(ValueError):
        worker_guard.clamp_int("wide", 16, 2048, "width")
    with pytest.raises(ValueError):
        worker_guard.clamp_int(True, 16, 2048, "width")


def test_validate_out_prefix_accepts_paths_inside_root(tmp_path):
    root = tmp_path / "out"
    root.mkdir()
    inside = str(root / "render_0001")
    assert worker_guard.validate_out_prefix(inside, str(root)) == os.path.realpath(inside)
    nested = root / "sub"
    nested.mkdir()
    assert worker_guard.validate_out_prefix(str(nested / "job"), str(root)) == os.path.realpath(
        str(nested / "job")
    )


@pytest.mark.parametrize(
    "bad_prefix",
    [
        "/tmp/outside_render",
        "../escape",
        "{root}/../escape",
        "{root}/sub/../../escape",
        "{root}/glob*",
        "{root}/q?",
        "{root}/[a]",
        "{root}/",
        "{root}",
        "",
        None,
        123,
        "x" * (worker_guard.MAX_PREFIX_LEN + 1),
    ],
)
def test_validate_out_prefix_rejects_traversal_globs_and_bad_types(tmp_path, bad_prefix):
    root = tmp_path / "out"
    root.mkdir()
    if isinstance(bad_prefix, str):
        bad_prefix = bad_prefix.replace("{root}", str(root))
    with pytest.raises(ValueError):
        worker_guard.validate_out_prefix(bad_prefix, str(root))


def test_validate_out_prefix_rejects_missing_parent_dir(tmp_path):
    root = tmp_path / "out"
    root.mkdir()
    with pytest.raises(ValueError):
        worker_guard.validate_out_prefix(str(root / "missing_dir" / "job"), str(root))


def test_validate_out_prefix_rejects_symlink_escape(tmp_path):
    root = tmp_path / "out"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = root / "link"
    link.symlink_to(outside)
    with pytest.raises(ValueError):
        worker_guard.validate_out_prefix(str(link / "job"), str(root))


def test_hmac_proof_binds_token_and_challenge():
    proof_a = worker_guard.hmac_proof("token-a", "challenge-1")
    proof_b = worker_guard.hmac_proof("token-a", "challenge-1")
    assert proof_a == proof_b
    assert len(proof_a) == 64
    assert worker_guard.hmac_proof("token-a", "challenge-2") != proof_a
    assert worker_guard.hmac_proof("token-b", "challenge-1") != proof_a
    assert worker_guard.CONN_MAX_LIFETIME_S > 0


def test_server_and_client_proofs_are_domain_separated():
    server = worker_guard.server_proof("token-a", "challenge-1")
    client = worker_guard.client_proof("token-a", "challenge-1")
    assert server != client
    assert server == worker_guard.hmac_proof("token-a", "server|challenge-1")
    assert client == worker_guard.hmac_proof("token-a", "client|challenge-1")
