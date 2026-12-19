"""Minimal stdlib+numpy PNG read/write for 8-bit RGB/RGBA non-interlaced images.

Used for heatmap PNGs, candidate render PNGs (no bpy needed) and tests.
"""

import struct
import zlib
from typing import Any

import numpy as np

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
COLOR_TYPE_RGB = 2
COLOR_TYPE_RGBA = 6
BIT_DEPTH_8 = 8
FILTER_NONE = 0
FILTER_SUB = 1
FILTER_UP = 2
FILTER_AVERAGE = 3
FILTER_PAETH = 4
CHUNK_OVERHEAD = 12
IHDR_LENGTH = 13
MAX_DIMENSION = 8192
MAX_PIXELS = 16 * 1024 * 1024


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png_rgb(path: str, rgb: Any) -> None:
    """Write an (H, W, 3) uint8 array (or nested sequence) as an 8-bit RGB PNG."""
    array = np.asarray(rgb, dtype=np.uint8)
    if array.ndim != 3 or array.shape[2] != 3:
        raise ValueError("rgb must have shape (H, W, 3)")
    height, width = int(array.shape[0]), int(array.shape[1])
    raw = np.zeros((height, 1 + width * 3), dtype=np.uint8)
    raw[:, 1:] = array.reshape(height, width * 3)
    ihdr = struct.pack(">IIBBBBB", width, height, BIT_DEPTH_8, COLOR_TYPE_RGB, 0, 0, 0)
    with open(path, "wb") as handle:
        handle.write(PNG_SIGNATURE)
        handle.write(_chunk(b"IHDR", ihdr))
        handle.write(_chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)))
        handle.write(_chunk(b"IEND", b""))


def _unfilter_row(filter_type: int, line: bytearray, prev: bytearray, channels: int) -> None:
    stride = len(line)
    if filter_type == FILTER_NONE:
        return
    if filter_type == FILTER_SUB:
        for i in range(channels, stride):
            line[i] = (line[i] + line[i - channels]) & 0xFF
    elif filter_type == FILTER_UP:
        for i in range(stride):
            line[i] = (line[i] + prev[i]) & 0xFF
    elif filter_type == FILTER_AVERAGE:
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
    elif filter_type == FILTER_PAETH:
        for i in range(stride):
            a = line[i - channels] if i >= channels else 0
            b = prev[i]
            c = prev[i - channels] if i >= channels else 0
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            predictor = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            line[i] = (line[i] + predictor) & 0xFF
    else:
        raise ValueError("unsupported PNG filter type %d" % filter_type)


def read_png_rgb(path: str) -> Any:
    """Read an 8-bit RGB/RGBA non-interlaced PNG -> (H, W, 3) uint8 numpy array.

    Bounds-checked against malformed or hostile files: chunk lengths and CRCs,
    IHDR first/unique, dimensions <= MAX_DIMENSION, pixels <= MAX_PIXELS, and
    bounded zlib decompression that must match the expected raw byte count.
    """
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:8] != PNG_SIGNATURE:
        raise ValueError("not a PNG file")
    pos = 8
    width = height = bit_depth = color_type = interlace = None
    seen_ihdr = False
    seen_idat = False
    idat = bytearray()
    first_chunk = True
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("truncated PNG chunk header")
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        chunk_end = pos + CHUNK_OVERHEAD + length
        if chunk_end > len(data):
            raise ValueError("truncated PNG chunk %r" % (tag,))
        chunk_data = data[pos + 8:pos + 8 + length]
        expected_crc = struct.unpack(">I", data[pos + 8 + length:chunk_end])[0]
        if (zlib.crc32(tag + chunk_data) & 0xFFFFFFFF) != expected_crc:
            raise ValueError("bad CRC in PNG chunk %r" % (tag,))
        pos = chunk_end
        if first_chunk and tag != b"IHDR":
            raise ValueError("first PNG chunk must be IHDR")
        first_chunk = False
        if tag == b"IHDR":
            if seen_ihdr:
                raise ValueError("duplicate IHDR chunk")
            if length != IHDR_LENGTH:
                raise ValueError("invalid IHDR length")
            width, height, bit_depth, color_type, _c, _f, interlace = struct.unpack(
                ">IIBBBBB", chunk_data
            )
            seen_ihdr = True
            if not (0 < width <= MAX_DIMENSION) or not (0 < height <= MAX_DIMENSION):
                raise ValueError("PNG dimensions out of bounds")
            if width * height > MAX_PIXELS:
                raise ValueError("PNG pixel count out of bounds")
        elif tag == b"IDAT":
            if not seen_ihdr:
                raise ValueError("IDAT before IHDR")
            seen_idat = True
            idat += chunk_data
        elif tag == b"IEND":
            break
    if not seen_ihdr:
        raise ValueError("PNG has no IHDR")
    if not seen_idat:
        raise ValueError("PNG has no IDAT")
    if bit_depth != BIT_DEPTH_8 or color_type not in (COLOR_TYPE_RGB, COLOR_TYPE_RGBA) or interlace != 0:
        raise ValueError("unsupported PNG format (need 8-bit RGB/RGBA non-interlaced)")
    channels = 3 if color_type == COLOR_TYPE_RGB else 4
    stride = width * channels
    expected = height * (stride + 1)
    decompressor = zlib.decompressobj()
    try:
        raw = decompressor.decompress(bytes(idat), expected + 1)
        if len(raw) > expected or decompressor.unconsumed_tail:
            raise ValueError("PNG image data exceeds expected size")
        raw += decompressor.flush()
    except zlib.error as exc:
        raise ValueError("invalid PNG image data: %s" % exc)
    if len(raw) != expected:
        raise ValueError("PNG image data size mismatch")
    out = bytearray(height * stride)
    prev = bytearray(stride)
    offset = 0
    for row in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset:offset + stride])
        offset += stride
        _unfilter_row(filter_type, line, prev, channels)
        out[row * stride:(row + 1) * stride] = line
        prev = line
    pixels = np.frombuffer(bytes(out), dtype=np.uint8).reshape(height, width, channels)
    return pixels[:, :, :3].copy()
