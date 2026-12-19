"""BlendLoop Blender add-on package.

bpy is imported lazily inside register()/unregister() so the pure engine
modules (dsl, verifier, scene_state, worker_pool, loop, fireworks_client,
micro_polish) can be imported and tested outside Blender (Python 3.10/3.13).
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


def _classes():
    from . import panel, prefs

    return [
        prefs.BlendLoopPreferences,
        panel.BlendLoopSettings,
        panel.BLENDLOOP_OT_capture_reference,
        panel.BLENDLOOP_OT_confirm_reference,
        panel.BLENDLOOP_OT_run,
        panel.BLENDLOOP_OT_apply_winner,
        panel.BLENDLOOP_OT_apply_candidate,
        panel.BLENDLOOP_OT_toggle_diff_lens,
        panel.BLENDLOOP_OT_before_after,
        panel.BLENDLOOP_OT_discard,
        panel.BLENDLOOP_PT_main,
    ]


def _on_load_post(*args):
    from . import runner

    runner.clear_reference_confirmations()


def register():
    import bpy
    from bpy.props import PointerProperty
    from . import panel, runner

    runner.clear_reference_confirmations()
    if _on_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post)
    for cls in _classes():
        bpy.utils.register_class(cls)
    bpy.types.Scene.blendloop_settings = PointerProperty(type=panel.BlendLoopSettings)


def unregister():
    import bpy
    from . import panel, runner

    if _on_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post)
    panel.reset_state()
    runner.clear_reference_confirmations()
    if hasattr(bpy.types.Scene, "blendloop_settings"):
        del bpy.types.Scene.blendloop_settings
    for cls in reversed(_classes()):
        bpy.utils.unregister_class(cls)
