"""BlendLoop Blender add-on package.

bpy is imported lazily inside register()/unregister() so that the pure engine
modules (dsl, verifier, scene_state, worker_pool) can be imported and tested
outside Blender (Python 3.10 and 3.13).
"""

bl_info = {
    "name": "BlendLoop",
    "author": "BlendLoop",
    "version": (0, 1, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > BlendLoop",
    "description": "Match a Blender scene to a reference image with verified edits",
    "category": "3D View",
}


def register() -> None:
    import bpy  # noqa: F401  (Blender-only path; panel/prefs wired in Phase 2)


def unregister() -> None:
    import bpy  # noqa: F401
