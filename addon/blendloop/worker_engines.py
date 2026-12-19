"""Render-engine discovery and depth-file helpers for the Blender daemon.

No top-level bpy import: discover_engines() imports bpy lazily so this module
stays importable in the .venv test environment.
"""

import glob
import os
import re

ENGINE_PROBE_SENTINEL = "__BLENDLOOP_ENGINE_PROBE__"
ENGINE_ID_PATTERN = re.compile(r"'([A-Z0-9_]+)'")
MODE_TOKENS = ("WORKBENCH", "EEVEE")


def discover_engines():
    """Read render engine IDs from bpy (static enum plus dynamic probe)."""
    import bpy

    ids = [
        item.identifier
        for item in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items
    ]
    render = bpy.context.scene.render
    original = render.engine
    try:
        render.engine = ENGINE_PROBE_SENTINEL
    except Exception as exc:
        for match in ENGINE_ID_PATTERN.findall(str(exc)):
            if match not in ids:
                ids.append(match)
    finally:
        try:
            render.engine = original
        except Exception:
            pass
    return tuple(ids)


def pick_engine(mode, engines):
    """Pick an engine ID whose name contains the requested mode token."""
    token = str(mode).upper()
    if token not in MODE_TOKENS:
        raise ValueError("unknown render mode %r (expected one of %r)" % (mode, MODE_TOKENS))
    matches = [engine_id for engine_id in engines if token in engine_id.upper()]
    if not matches:
        raise ValueError("no render engine matching mode %r in %r" % (mode, engines))
    return min(matches, key=len)


def exr_pattern(prefix):
    return os.path.join(os.path.dirname(prefix) or ".", os.path.basename(prefix) + "*.exr")


def find_exr(prefix):
    matches = sorted(glob.glob(exr_pattern(prefix)), key=os.path.getmtime)
    return matches[-1] if matches else None


def clear_exrs(prefix):
    for path in glob.glob(exr_pattern(prefix)):
        try:
            os.remove(path)
        except OSError:
            pass


def has_modern_compositor(scene):
    """Blender 5.x exposes scene.compositing_node_group; 3.6/4.x use scene.node_tree."""
    return hasattr(scene, "compositing_node_group")


def ensure_legacy_node_tree(scene):
    """Return scene.node_tree for legacy Blender (3.6/4.x), enabling use_nodes first.

    In Blender 3.6 scene.node_tree is None until scene.use_nodes = True.
    """
    tree = getattr(scene, "node_tree", None)
    if tree is None:
        scene.use_nodes = True
        tree = getattr(scene, "node_tree", None)
    if tree is None:
        raise RuntimeError("scene.node_tree is unavailable even with use_nodes enabled")
    return tree
