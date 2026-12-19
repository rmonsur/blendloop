"""Reference image path validation for the BlendLoop Run flow (no bpy).

A .blend file can carry a saved `reference_image` path (for example
`~/.ssh/id_rsa`). Run must only read an image that the user explicitly chose
or captured in THIS session, with an allowed image extension, a real file and
a bounded size (10 MB). Session confirmation lives in runner.py as a module
global (never saved in the .blend).
"""

import os
from typing import Iterable, Optional

ALLOWED_IMAGE_EXTENSIONS = frozenset((".png", ".jpg", ".jpeg", ".webp"))
MAX_REFERENCE_BYTES = 10 * 1024 * 1024  # 10 MB security limit
BYTES_PER_MB = 1024 * 1024


class ReferenceError(ValueError):
    """Raised when the reference image path is missing, unsafe or unconfirmed."""


def validate_reference_path(
    path: Optional[str],
    confirmed_paths: Iterable[str],
    max_bytes: int = MAX_REFERENCE_BYTES,
) -> str:
    """Validate and return the realpath of a session-confirmed reference image."""
    if not isinstance(path, str) or not path.strip():
        raise ReferenceError(
            "reference image is not set; pick an image or use Capture Current Render"
        )
    real = os.path.realpath(path)
    confirmed = {os.path.realpath(item) for item in confirmed_paths if isinstance(item, str) and item}
    if real not in confirmed:
        raise ReferenceError(
            "reference image path was loaded from a saved .blend and was not confirmed this "
            "session; re-select the image and click Confirm Reference (or use Capture Current Render)"
        )
    extension = os.path.splitext(real)[1].lower()
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ReferenceError("reference image must be PNG, JPEG or WebP (got %r)" % (extension or "no extension"))
    try:
        stat = os.stat(real)
    except OSError as exc:
        raise ReferenceError("reference image not found: %s" % exc)
    if not os.path.isfile(real):
        raise ReferenceError("reference image is not a file")
    if stat.st_size <= 0:
        raise ReferenceError("reference image is empty")
    if stat.st_size > max_bytes:
        raise ReferenceError(
            "reference image exceeds the %d MB limit" % (max_bytes // BYTES_PER_MB)
        )
    return real
