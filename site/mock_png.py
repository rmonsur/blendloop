"""Deterministic placeholder PNGs for the BlendLoop mock results dataset.

Pure stdlib (struct + zlib): writes small 128x128 RGB PNGs that stand in for
real Blender renders and signed residual heatmaps until the bench run lands.
"""
import struct
import zlib
from pathlib import Path

SIZE = 128
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
GRID_LINES = (42, 43, 85, 86)
HEATMAP_BG = (38, 38, 44)
GRID_COLOR = (70, 70, 80)
RED = (230, 60, 60)
BLUE = (70, 110, 240)
BBOX_COLOR = (205, 205, 220)
BBOX = (36, 34, 92, 94)  # x0, y0, x1, y1
FLOOR_Y = 94
TABLE_RECT = (80, 78, 118, 84)
LAMP_CENTER = (98, 26)
LAMP_RADIUS = 9
LAMP_COLOR = (255, 214, 120)


def _chunk(tag, data):
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def write_png(path, rows):
    """Write RGB rows (list of bytearray, 3 bytes per pixel) as a PNG."""
    height = len(rows)
    width = len(rows[0]) // 3
    raw = b"".join(b"\x00" + bytes(row) for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    blob = (
        PNG_SIGNATURE
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + _chunk(b"IEND", b"")
    )
    Path(path).write_bytes(blob)


def _clamp(value):
    return max(0, min(255, int(value)))


def _blend(px, target, weight):
    weight = max(0.0, min(1.0, weight))
    return (
        _clamp(px[0] + (target[0] - px[0]) * weight),
        _clamp(px[1] + (target[1] - px[1]) * weight),
        _clamp(px[2] + (target[2] - px[2]) * weight),
    )


def scene_png(path, top_rgb, bottom_rgb, block_x, accent, glow=0.3):
    """Stylised 3D-ish scene: gradient sky, floor, chair block, table, lamp."""
    rows = []
    for y in range(SIZE):
        row = bytearray(SIZE * 3)
        t = y / (SIZE - 1)
        base = (
            top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * t,
            top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * t,
            top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * t,
        )
        for x in range(SIZE):
            px = base
            if y > FLOOR_Y:
                px = (px[0] * 0.78, px[1] * 0.78, px[2] * 0.78)
            # chair: seat block + backrest
            if block_x <= x < block_x + 28 and 72 <= y <= FLOOR_Y:
                px = accent if y < 78 else _blend(accent, (20, 20, 26), 0.25)
            if block_x <= x < block_x + 28 and 48 <= y < 72:
                px = _blend(accent, (20, 20, 26), 0.3)
            # table slab + one leg
            if TABLE_RECT[0] <= x <= TABLE_RECT[2] and TABLE_RECT[1] <= y <= TABLE_RECT[3]:
                px = (176, 166, 150)
            if 108 <= x <= 112 and TABLE_RECT[3] < y <= FLOOR_Y:
                px = (128, 120, 108)
            # lamp glow + bulb
            dx, dy = x - LAMP_CENTER[0], y - LAMP_CENTER[1]
            dist_sq = dx * dx + dy * dy
            if dist_sq <= LAMP_RADIUS * LAMP_RADIUS:
                px = LAMP_COLOR
            elif glow > 0 and dist_sq < 46 * 46:
                px = _blend(px, LAMP_COLOR, glow * (1.0 - dist_sq / (46.0 * 46.0)))
            row[x * 3 : x * 3 + 3] = bytes((_clamp(px[0]), _clamp(px[1]), _clamp(px[2])))
        rows.append(row)
    write_png(path, rows)


def heatmap_png(path, strength, shift):
    """Signed residual heatmap: red = R > C, blue = C > R, grey = matched."""
    red_c = (40 + shift, 44)
    blue_c = (88 - shift, 84)
    red_r = 10.0 + strength * 16.0
    blue_r = 10.0 + strength * 14.0
    rows = []
    for y in range(SIZE):
        row = bytearray(SIZE * 3)
        for x in range(SIZE):
            px = HEATMAP_BG
            if x in GRID_LINES or y in GRID_LINES:
                px = GRID_COLOR
            if (x * 7 + y * 13 + x * y) % 29 == 0:
                px = _blend(px, (90, 90, 100), 0.25)
            d2 = (x - red_c[0]) ** 2 + (y - red_c[1]) ** 2
            if d2 < red_r * red_r:
                px = _blend(px, RED, 1.0 - d2 / (red_r * red_r))
            d2 = (x - blue_c[0]) ** 2 + (y - blue_c[1]) ** 2
            if d2 < blue_r * blue_r:
                px = _blend(px, BLUE, 1.0 - d2 / (blue_r * blue_r))
            on_bbox = (
                BBOX[0] <= x <= BBOX[2]
                and BBOX[1] <= y <= BBOX[3]
                and (x in (BBOX[0], BBOX[2]) or y in (BBOX[1], BBOX[3]))
            )
            if on_bbox:
                px = BBOX_COLOR
            row[x * 3 : x * 3 + 3] = bytes((_clamp(px[0]), _clamp(px[1]), _clamp(px[2])))
        rows.append(row)
    write_png(path, rows)
