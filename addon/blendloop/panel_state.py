"""Shared UI state + audit helpers for the BlendLoop panel (lazy bpy)."""

from . import runner, ui_helpers
from .preview_strip import PreviewStrip

AUDIT_TEXT_NAME = "BlendLoop_log"

STATE = {
    "run": None,
    "strip": PreviewStrip(),
    "diff_lens": False,
    "showing_before": False,
    "baseline": None,
    "last_applied_edits": None,
    "status": "BlendLoop idle",
    "error": "",
    "live_record": None,
}


def reset_state():
    STATE["run"] = None
    STATE["baseline"] = None
    STATE["last_applied_edits"] = None
    STATE["showing_before"] = False
    STATE["diff_lens"] = False
    STATE["error"] = ""
    STATE["status"] = "BlendLoop idle"
    STATE["live_record"] = None
    STATE["strip"].clear()


def append_audit_line(line):
    import bpy

    text_block = bpy.data.texts.get(AUDIT_TEXT_NAME)
    if text_block is None:
        text_block = bpy.data.texts.new(AUDIT_TEXT_NAME)
    text_block.write(line + "\n")
    return text_block


def api_key(context):
    from .prefs import get_preferences, resolve_api_key

    return resolve_api_key(get_preferences(context))


def apply_with_audit(context, edits, event, status):
    state = STATE["run"]
    applied = runner.apply_edits_to_scene(edits, state["scope"])
    if not applied.ok:
        raise ValueError("; ".join(applied.errors))
    entry = ui_helpers.audit_log_entry(
        state["result"].to_dict(),
        edits,
        state["scope"],
        str(context.scene.blendloop_settings.constraint),
        event=event,
    )
    append_audit_line(ui_helpers.audit_log_line(entry))
    STATE["last_applied_edits"] = [dict(edit) for edit in edits]
    STATE["showing_before"] = False
    STATE["status"] = status
