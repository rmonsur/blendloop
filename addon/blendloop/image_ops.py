"""Pure-numpy image preparation for reference images (no bpy, no PIL).

One deterministic convention: center-crop to the largest centered square, then
bilinear-resize to REFERENCE_SIZE x REFERENCE_SIZE (same size as worker renders,
so verifier.score always compares equal shapes and the VLM gets a 256 px image).
"""

import numpy as np

REFERENCE_SIZE = 256
REFERENCE_FIT = "center_crop"


def to_float_rgb(image):
    arr = np.asarray(image)
    if arr.dtype == np.uint8:
        arr = arr.astype(np.float64) / 255.0
    else:
        arr = arr.astype(np.float64)
    if arr.ndim == 3 and arr.shape[2] == 4:
        arr = arr[:, :, :3]
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError("image must have shape (H, W, 3) or (H, W, 4)")
    return np.clip(arr, 0.0, 1.0)


def center_crop_square(image):
    arr = np.asarray(image)
    height, width = arr.shape[:2]
    side = min(height, width)
    top = (height - side) // 2
    left = (width - side) // 2
    return arr[top:top + side, left:left + side]


def resize_bilinear(image, size):
    """Resize an (H, W, C) array to (size, size, C) with pixel-center bilinear sampling."""
    arr = np.asarray(image, dtype=np.float64)
    height, width = arr.shape[:2]
    if height == 0 or width == 0 or size <= 0:
        raise ValueError("cannot resize an empty image")
    if height == size and width == size:
        return arr.copy()
    ys = np.clip((np.arange(size) + 0.5) * (height / size) - 0.5, 0.0, height - 1.0)
    xs = np.clip((np.arange(size) + 0.5) * (width / size) - 0.5, 0.0, width - 1.0)
    y0 = np.floor(ys).astype(int)
    y1 = np.minimum(y0 + 1, height - 1)
    x0 = np.floor(xs).astype(int)
    x1 = np.minimum(x0 + 1, width - 1)
    wy = (ys - y0)[:, None, None]
    wx = (xs - x0)[None, :, None]
    top = arr[y0][:, x0] * (1.0 - wx) + arr[y0][:, x1] * wx
    bottom = arr[y1][:, x0] * (1.0 - wx) + arr[y1][:, x1] * wx
    return top * (1.0 - wy) + bottom * wy


def prepare_reference(image, size=REFERENCE_SIZE):
    """Center-crop to square then resize to size x size; returns float RGB in [0, 1]."""
    return resize_bilinear(center_crop_square(to_float_rgb(image)), size)


def to_uint8(image):
    arr = np.asarray(image, dtype=np.float64)
    return np.clip(np.round(arr * 255.0), 0, 255).astype(np.uint8)
