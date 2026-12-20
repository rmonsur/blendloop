"""Sidebar panel drawing for BlendLoop (no bpy import; layout is injected)."""

from . import ui_helpers

FILMSTRIP_ICON_SCALE = 6.0
STATUS_TRIM_CHARS = 90


def draw_panel(layout, settings, state, strip, api_k_candidates=4):
    col = layout.column(align=True)
    col.prop(settings, "reference_image", text="Reference")
    if getattr(settings, "reference_image", ""):
        col.label(text="Path: %s" % str(settings.reference_image)[-60:])
    col.operator("blendloop.capture_reference", text="Capture Current Render", icon="RENDER_STILL")
    col.operator("blendloop.confirm_reference", text="Select Reference Image...", icon="FILEBROWSER")
    col.separator()
    col.label(text="Scope")
    row = col.row(align=True)
    row.prop(settings, "scope_placement", toggle=True)
    row.prop(settings, "scope_lighting", toggle=True)
    row = col.row(align=True)
    row.prop(settings, "scope_shape_keys", toggle=True)
    row.prop(settings, "scope_materials", toggle=True)
    col.prop(settings, "constraint", text="Constraint")
    row = col.row(align=True)
    row.prop(settings, "budget_seconds", text="Budget")
    row.prop(settings, "micro_polish", text="Polish")
    col.prop(settings, "reasoning_effort", text="Reasoning")
    col.operator("blendloop.run", text="Run", icon="PLAY")
    if state["error"]:
        col.label(text=state["error"][:STATUS_TRIM_CHARS], icon="ERROR")
    run_state = state["run"]
    if run_state is not None:
        result = run_state["result"]
        pill_record = state.get("live_record") or (result.rounds[-1] if result.rounds else None)
        if pill_record is not None:
            previous = None
            for index, record in enumerate(result.rounds):
                if record is pill_record:
                    previous = result.rounds[index - 1] if index > 0 else None
                    break
            changed = ui_helpers.served_model_changed(pill_record, previous)
            if changed and hasattr(col, "alert"):
                col.alert = True
            suffix = " · model changed" if changed else ""
            col.label(text=ui_helpers.format_telemetry_pill(pill_record) + suffix)
            if changed and hasattr(col, "alert"):
                col.alert = False
        col.separator()
        candidates = strip.candidates()
        grid = col.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        for index in range(len(candidates)):
            box = grid.box()
            icon_id = strip.icon_id(index)
            if icon_id:
                box.template_icon(icon_value=icon_id, scale=FILMSTRIP_ICON_SCALE)
            box.label(text=strip.label(index))
        strip_errors = strip.errors()
        if strip_errors:
            col.label(text=strip_errors[0][:STATUS_TRIM_CHARS], icon="ERROR")
        row = col.row(align=True)
        row.operator(
            "blendloop.toggle_diff_lens",
            text="Diff Lens: ON" if state["diff_lens"] else "Diff Lens: OFF",
            icon="IMAGE_ZOOM",
        )
        row.operator("blendloop.before_after", text="Before" if not state["showing_before"] else "After")
        col.operator("blendloop.apply_winner", text="Apply Winner", icon="CHECKMARK")
        if candidates:
            row = col.row(align=True)
            for index in range(1, min(len(candidates), api_k_candidates) + 1):
                op = row.operator("blendloop.apply_candidate", text=str(index))
                op.index = index
        col.operator("blendloop.discard", text="Discard", icon="TRASH")
    col.separator()
    col.label(text=state["status"][:STATUS_TRIM_CHARS])
