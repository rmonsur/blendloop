"""Verify a locked goal variant before it is used (stdlib only; bpy not needed).

Used by render_reference.py and score.py (never by run_loop.py, which must not
see goals). A variant may be used only if:
  1. its file hash matches goals/LOCK.json, and
  2. LOCK.json and the variant are committed in git with no local changes.
Returns the commit that introduced LOCK.json so every result can cite it.
"""

import hashlib
import json
import os
import subprocess
from typing import Any, Dict

HERE = os.path.dirname(os.path.abspath(__file__))
GOALS_DIR = os.path.join(HERE, "goals")
LOCK_PATH = os.path.join(GOALS_DIR, "LOCK.json")


class LockError(RuntimeError):
    """Raised when a goal variant is not provably locked."""


def _sha256(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _git(*args: str) -> str:
    result = subprocess.run(["git", "-C", HERE, *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise LockError("git %s failed: %s" % (" ".join(args), result.stderr.strip()))
    return result.stdout.strip()


def _require_committed_clean(path: str) -> None:
    if not _git("ls-files", path):
        raise LockError("%s is not committed; commit goals/ before running" % os.path.relpath(path, HERE))
    if _git("status", "--porcelain", "--", path):
        raise LockError("%s has uncommitted changes" % os.path.relpath(path, HERE))


def verified_variant(variant_id: str, allow_uncommitted: bool = False) -> Dict[str, Any]:
    """Return {'goal': ..., 'goal_sha256', 'lock_commit', 'lock_created_utc'} or raise LockError."""
    with open(LOCK_PATH, encoding="utf-8") as handle:
        lock = json.load(handle)
    expected = lock["variants"].get(variant_id)
    if expected is None:
        raise LockError("unknown variant %r" % variant_id)
    path = os.path.join(GOALS_DIR, variant_id + ".json")
    actual = _sha256(path)
    if actual != expected:
        raise LockError("%s hash %s does not match LOCK.json %s" % (variant_id, actual[:12], expected[:12]))
    lock_commit = None
    if not allow_uncommitted:
        _require_committed_clean(LOCK_PATH)
        _require_committed_clean(path)
        lock_commit = _git("log", "--diff-filter=A", "--format=%H", "-1", "--", LOCK_PATH)
    with open(path, encoding="utf-8") as handle:
        goal = json.load(handle)
    return {
        "goal": goal,
        "goal_sha256": actual,
        "lock_commit": lock_commit,
        "lock_created_utc": lock["created_utc"],
        "lock": lock,
    }
