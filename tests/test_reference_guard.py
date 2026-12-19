"""Tests for blendloop.reference_guard: reference image path validation."""

import os

import pytest

from blendloop import reference_guard


def _png(path, size=8):
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * size)
    return str(path)


def test_accepts_confirmed_image_with_allowed_extension(tmp_path):
    for name in ("ref.png", "ref.JPG", "ref.jpeg", "ref.webp"):
        path = _png(tmp_path / name)
        assert reference_guard.validate_reference_path(path, {os.path.realpath(path)}) == os.path.realpath(path)


@pytest.mark.parametrize("name", ["secret.txt", "id_rsa", "ref.png.txt", "ref.exe", "ref.svg", "ref.gif"])
def test_rejects_non_image_extensions(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"data")
    with pytest.raises(reference_guard.ReferenceError) as excinfo:
        reference_guard.validate_reference_path(str(path), {os.path.realpath(str(path))})
    assert "PNG, JPEG or WebP" in str(excinfo.value)


def test_rejects_oversized_empty_missing_and_directory(tmp_path):
    big = tmp_path / "big.png"
    with open(big, "wb") as handle:
        handle.truncate(reference_guard.MAX_REFERENCE_BYTES + 1)
    with pytest.raises(reference_guard.ReferenceError) as excinfo:
        reference_guard.validate_reference_path(str(big), {os.path.realpath(str(big))})
    assert "limit" in str(excinfo.value)

    empty = tmp_path / "empty.png"
    empty.write_bytes(b"")
    with pytest.raises(reference_guard.ReferenceError):
        reference_guard.validate_reference_path(str(empty), {os.path.realpath(str(empty))})

    missing = tmp_path / "missing.png"
    with pytest.raises(reference_guard.ReferenceError):
        reference_guard.validate_reference_path(str(missing), {os.path.realpath(str(missing))})

    folder = tmp_path / "folder.png"
    folder.mkdir()
    with pytest.raises(reference_guard.ReferenceError):
        reference_guard.validate_reference_path(str(folder), {os.path.realpath(str(folder))})


def test_rejects_unconfirmed_saved_blend_path(tmp_path):
    path = _png(tmp_path / "ref.png")
    with pytest.raises(reference_guard.ReferenceError) as excinfo:
        reference_guard.validate_reference_path(path, set())
    assert "re-select" in str(excinfo.value)
    # a different confirmed path does not cover this one
    other = _png(tmp_path / "other.png")
    with pytest.raises(reference_guard.ReferenceError):
        reference_guard.validate_reference_path(path, {os.path.realpath(other)})


def test_rejects_empty_or_non_string_path():
    for value in ("", None, 123):
        with pytest.raises(reference_guard.ReferenceError):
            reference_guard.validate_reference_path(value, set())


def test_session_store_scopes_confirmations_to_active_document(tmp_path):
    store = reference_guard.SessionReferenceStore()
    path = _png(tmp_path / "ref.png")
    real = os.path.realpath(path)
    store.confirm("/tmp/doc_a.blend", path)
    assert store.is_confirmed("/tmp/doc_a.blend", path) is True
    assert store.is_confirmed("/tmp/doc_b.blend", path) is False
    assert store.confirmed_for("/tmp/doc_a.blend") == {real}
    assert store.confirmed_for("/tmp/doc_b.blend") == set()
    with pytest.raises(reference_guard.ReferenceError):
        reference_guard.validate_reference_path(path, store.confirmed_for("/tmp/doc_b.blend"))
    assert reference_guard.validate_reference_path(path, store.confirmed_for("/tmp/doc_a.blend")) == real


def test_session_store_clear_and_unsaved_document_key():
    store = reference_guard.SessionReferenceStore()
    assert store.confirmed_for("") == set()
    assert store.confirmed_for(None) == set()


def test_session_store_clear_forgets_all_confirmations(tmp_path):
    store = reference_guard.SessionReferenceStore(max_entries=2)
    paths = [_png(tmp_path / ("r%d.png" % i)) for i in range(3)]
    for item in paths:
        store.confirm("/tmp/doc.blend", item)
    # capped at max_entries: oldest dropped
    assert len(store.confirmed_for("/tmp/doc.blend")) == 2
    assert store.is_confirmed("/tmp/doc.blend", paths[0]) is False
    assert store.is_confirmed("/tmp/doc.blend", paths[2]) is True
    store.clear()
    assert store.confirmed_for("/tmp/doc.blend") == set()


def test_session_store_rejects_invalid_path_on_confirm(tmp_path):
    store = reference_guard.SessionReferenceStore()
    bad = tmp_path / "secret.txt"
    bad.write_bytes(b"data")
    with pytest.raises(reference_guard.ReferenceError):
        store.confirm("/tmp/doc.blend", str(bad))
    assert store.confirmed_for("/tmp/doc.blend") == set()
