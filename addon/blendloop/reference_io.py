"""Reference image + frame IO for the live Blender flow (lazy bpy import).

Handles session-confirmed reference validation, center-crop/resize to the
worker render size, JPEG data URI encoding for the VLM, PNG/depth frame reads
and heatmap saving. bpy is imported lazily so this module imports in .venv.
"""

import os
import zlib

import numpy as np

from . import image_ops, png_io, reference_guard, verifier

RENDER_SIZE = 256
PNG_READ_ERRORS = (OSError, ValueError, zlib.error, IndexError, OverflowError, MemoryError)

# Session-only confirmations scoped to the active document (never in the .blend).
REFERENCE_CONFIRMATIONS = reference_guard.SessionReferenceStore()


def _document_key(document_key=None):
    if document_key is not None:
        return document_key
    try:
        import bpy

        return bpy.data.filepath
    except Exception:
        return ""


def confirm_reference_path(path, document_key=None):
    """Mark a user-picked/captured image as confirmed for the active document."""
    return REFERENCE_CONFIRMATIONS.confirm(_document_key(document_key), path)


def confirmed_reference_paths(document_key=None):
    return REFERENCE_CONFIRMATIONS.confirmed_for(_document_key(document_key))


def clear_reference_confirmations():
    REFERENCE_CONFIRMATIONS.clear()


def _read_png_safe(path):
    try:
        return png_io.read_png_rgb(path)
    except PNG_READ_ERRORS as exc:
        raise ValueError("cannot read PNG %s: %s" % (path, exc))


def _load_raw_reference(path):
    if path.lower().endswith(".png"):
        try:
            return _read_png_safe(path).astype(np.float64) / 255.0
        except ValueError:
            pass
    import bpy

    try:
        image = bpy.data.images.load(path, check_existing=False)
    except RuntimeError as exc:
        raise ValueError("cannot read reference image %s: %s" % (path, exc))
    try:
        width, height = int(image.size[0]), int(image.size[1])
        channels = image.channels
        flat = np.empty(width * height * channels, dtype=np.float32)
        image.pixels.foreach_get(flat)
        rgb = flat.reshape(height, width, channels)[::-1, :, :3].astype(np.float64)
        return np.clip(rgb, 0.0, 1.0)
    finally:
        bpy.data.images.remove(image)


def load_reference_rgb(path, size=RENDER_SIZE):
    """Load + center-crop/resize the reference to size x size float RGB."""
    return image_ops.prepare_reference(_load_raw_reference(path), size=size)


def reference_image_data_uri(reference_rgb, work_dir, size=RENDER_SIZE):
    """Encode the prepared reference as a small JPEG data URI (PNG fallback)."""
    png_path = os.path.join(work_dir, "reference_%d.png" % size)
    jpg_path = os.path.join(work_dir, "reference_%d.jpg" % size)
    png_io.write_png_rgb(png_path, image_ops.to_uint8(reference_rgb))
    try:
        import bpy

        image = bpy.data.images.load(png_path, check_existing=False)
        try:
            _ = image.pixels[0]  # force the lazy pixel buffer to load before save
            image.filepath_raw = jpg_path
            image.file_format = "JPEG"
            image.save()
        finally:
            bpy.data.images.remove(image)
        with open(jpg_path, "rb") as handle:
            from . import prompt_builder

            return prompt_builder.image_bytes_data_uri(handle.read(), "image/jpeg")
    except (OSError, RuntimeError, AttributeError, TypeError):
        from . import prompt_builder

        with open(png_path, "rb") as handle:
            return prompt_builder.image_bytes_data_uri(handle.read(), "image/png")


def read_frame(rgb_path, depth_path):
    rgb = _read_png_safe(rgb_path).astype(np.float64) / 255.0
    try:
        depth = np.load(depth_path)
    except (OSError, ValueError) as exc:
        raise ValueError("cannot read depth buffer %s: %s" % (depth_path, exc))
    return verifier.Frame(rgb=rgb, depth=depth)


def save_heatmap_png(heatmap_rgb, path):
    png_io.write_png_rgb(path, heatmap_rgb)
    return path


def capture_current_render(scene, path):
    """Render the current scene to a PNG (used by 'Capture Current Render')."""
    import bpy

    render = scene.render
    saved = (render.filepath, render.image_settings.file_format, render.image_settings.color_mode)
    try:
        render.image_settings.file_format = "PNG"
        render.image_settings.color_mode = "RGB"
        render.filepath = path
        bpy.ops.render.render(write_still=True)
    finally:
        render.filepath, render.image_settings.file_format, render.image_settings.color_mode = saved
    return path
