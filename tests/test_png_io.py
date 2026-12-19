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


def _chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _png_bytes(width, height, raw, color_type=2, bit_depth=8, interlace=0, extra_chunks=b""):
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + extra_chunks
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )


def _read_bytes(tmp_path, data):
    path = tmp_path / "bad.png"
    path.write_bytes(data)
    return png_io.read_png_rgb(str(path))


def test_rejects_zero_or_oversized_dimensions(tmp_path):
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, _png_bytes(0, 4, b""))
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, _png_bytes(4, 0, b""))
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, _png_bytes(png_io.MAX_DIMENSION + 1, 1, b"\x00" * 3))
    huge = png_io.MAX_PIXELS // 10 + 1
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, _png_bytes(huge, 10, b""))


def test_rejects_truncated_and_overlong_chunks(tmp_path):
    good = _png_bytes(1, 1, b"\x00\x01\x02\x03")
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, good[:20])
    # chunk claims more bytes than the file contains
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    lying = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 999) + b"IHDR" + ihdr
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, lying)


def test_rejects_duplicate_or_missing_ihdr(tmp_path):
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    duplicate = _png_bytes(1, 1, b"\x00\x01\x02\x03", extra_chunks=_chunk(b"IHDR", ihdr))
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, duplicate)
    no_ihdr = b"\x89PNG\r\n\x1a\n" + _chunk(b"IDAT", zlib.compress(b"\x00\x01\x02\x03")) + _chunk(b"IEND", b"")
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, no_ihdr)


def test_rejects_bad_crc(tmp_path):
    good = bytearray(_png_bytes(1, 1, b"\x00\x01\x02\x03"))
    good[-5] ^= 0xFF  # corrupt IEND CRC
    with pytest.raises(ValueError):
        _read_bytes(tmp_path, bytes(good))


def test_rejects_decompression_bomb_and_truncated_idat(tmp_path):
    # declares 1x1 (expected 4 raw bytes) but compresses 4000 bytes
    bomb = _png_bytes(1, 1, b"\x00" * 4000)
    with pytest.raises((ValueError, zlib.error)):
        _read_bytes(tmp_path, bomb)
    # declares 4x4 (expected 4 * 13 = 52 bytes) but only one row of data
    short = _png_bytes(4, 4, b"\x00" + b"\x01\x02\x03" * 4)
    with pytest.raises((ValueError, zlib.error)):
        _read_bytes(tmp_path, short)
