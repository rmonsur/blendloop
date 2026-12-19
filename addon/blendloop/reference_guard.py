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
MAX_CONFIRMED_ENTRIES = 32
UNSAVED_DOCUMENT_KEY = "<unsaved>"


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


class SessionReferenceStore:
    """Session-only, per-document reference confirmations (never saved in .blend).

    A path is confirmed only through an explicit user action (file picker or
    Capture Current Render) and only for the active document, so a saved path
    loaded from another .blend cannot be reused without re-selection.
    """

    def __init__(self, max_entries: int = MAX_CONFIRMED_ENTRIES):
        self.max_entries = int(max_entries)
        self._entries = []

    @staticmethod
    def _document_key(document_key):
        if not document_key:
            return UNSAVED_DOCUMENT_KEY
        return os.path.realpath(str(document_key))

    def confirm(self, document_key, path) -> str:
        real = validate_reference_path(path, {os.path.realpath(str(path))})
        key = self._document_key(document_key)
        if (key, real) not in self._entries:
            self._entries.append((key, real))
            while len(self._entries) > self.max_entries:
                self._entries.pop(0)
        return real

    def is_confirmed(self, document_key, path) -> bool:
        if not isinstance(path, str) or not path:
            return False
        return (self._document_key(document_key), os.path.realpath(path)) in self._entries

    def confirmed_for(self, document_key):
        key = self._document_key(document_key)
        return {real for doc, real in self._entries if doc == key}

    def clear(self) -> None:
        self._entries = []
