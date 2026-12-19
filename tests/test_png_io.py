"""Tests for blendloop.png_io: minimal stdlib+numpy PNG read/write."""

import struct
import zlib

import numpy as np
import pytest

from blendloop import png_io


def test_write_then_read_roundtrip_rgb(tmp_path):
    rng = np.random.default_rng(3)
    image = rng.integers(0, 256, size=(12, 10, 3), dtype=np.uint8)
    path = tmp_path / "img.png"
    png_io.write_png_rgb(str(path), image)
    with open(path, "rb") as handle:
        assert handle.read(8) == b"\x89PNG\r\n\x1a\n"
    loaded = png_io.read_png_rgb(str(path))
    assert loaded.shape == (12, 10, 3)
    assert loaded.dtype == np.uint8
    assert np.array_equal(loaded, image)


def test_read_rejects_non_png(tmp_path):
    path = tmp_path / "not.png"
    path.write_bytes(b"hello")
    with pytest.raises(ValueError):
        png_io.read_png_rgb(str(path))


def test_read_handles_filter_type_1_and_2(tmp_path):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    row0 = bytes([10, 20, 30, 30, 30, 30])  # filter 1 (Sub)
    row1 = bytes([5, 5, 5, 5, 5, 5])  # filter 2 (Up)
    raw = bytes([1]) + row0 + bytes([2]) + row1
    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    path = tmp_path / "filters.png"
    path.write_bytes(data)
    loaded = png_io.read_png_rgb(str(path))
    assert loaded.tolist() == [[[10, 20, 30], [40, 50, 60]], [[15, 25, 35], [45, 55, 65]]]
