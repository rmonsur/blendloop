"""Add-on preferences: Fireworks API key + defaults (key never in .blend or logs)."""

import bpy
from bpy.props import StringProperty

from . import fireworks_client

ADDON_ID = __package__ or "blendloop"


class BlendLoopPreferences(bpy.types.AddonPreferences):
    bl_idname = ADDON_ID

    api_key: StringProperty(
        name="Fireworks API Key",
        description="Stored only in Blender user preferences; never written to .blend or logs",
        subtype="PASSWORD",
        default="",
    )
    model: StringProperty(
        name="Model",
        description="Nexus model id (default 'auto' routes to open-weight models only)",
        default=fireworks_client.MODEL_AUTO,
    )
    def draw(self, context):
        layout = self.layout
        layout.prop(self, "api_key")
        layout.prop(self, "model")


def get_preferences(context=None):
    ctx = context or bpy.context
    prefs = getattr(ctx, "preferences", None)
    addons = getattr(prefs, "addons", None) if prefs is not None else None
    if addons is None:
        return None
    try:
        return addons[ADDON_ID].preferences
    except (KeyError, AttributeError, TypeError):
        return None


def resolve_api_key(prefs=None) -> str:
    """BLENDLOOP_FW_KEY env var takes precedence; else the add-on preference."""
    env_key = fireworks_client.resolve_api_key()
    if env_key:
        return env_key
    if prefs is not None:
        return str(getattr(prefs, "api_key", "") or "").strip()
    return ""
