"""BlendLoop 3D Viewport sidebar panel, operators and audit log (spec 5.1)."""

import os
import tempfile

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup

from . import runner, ui_helpers
from .daemon_baseline import capture_baseline, restore_baseline
from .preview_strip import PreviewStrip
from .ui_helpers import BUDGET_OPTIONS, DEFAULT_BUDGET_SECONDS

ADDON_ID = __package__ or "blendloop"
AUDIT_TEXT_NAME = "BlendLoop_log"
FILMSTRIP_ICON_SCALE = 6.0
STATUS_TRIM_CHARS = 90

_STATE = {
    "run": None,
    "strip": PreviewStrip(),
    "diff_lens": False,
    "showing_before": False,
    "baseline": None,
    "status": "BlendLoop idle",
    "error": "",
}


def _prefs(context):
    from .prefs import get_preferences

    return get_preferences(context)


def _api_key(context):
    from .prefs import resolve_api_key

    return resolve_api_key(_prefs(context))


def append_audit_line(line):
    text_block = bpy.data.texts.get(AUDIT_TEXT_NAME)
    if text_block is None:
        text_block = bpy.data.texts.new(AUDIT_TEXT_NAME)
    text_block.write(line + "\n")
    return text_block


def _clear_run_state():
    _STATE["run"] = None
    _STATE["baseline"] = None
    _STATE["showing_before"] = False
    _STATE["error"] = ""
    _STATE["strip"].clear()


class BlendLoopSettings(PropertyGroup):
    reference_image: StringProperty(name="Reference Image", subtype="FILE_PATH", default="")
    scope_placement: BoolProperty(name="Placement", default=True)
    scope_lighting: BoolProperty(name="Lighting", default=True)
    scope_shape_keys: BoolProperty(name="Shape Keys", default=True)
    scope_materials: BoolProperty(name="Materials", default=True)
    constraint: StringProperty(
        name="Constraint",
        default="",
        description="Optional 1-line constraint, e.g. 'keep the chair fixed'",
    )
    budget_seconds: EnumProperty(
        name="Budget",
        items=[(str(seconds), "%d s" % seconds, "") for seconds in BUDGET_OPTIONS],
        default=str(DEFAULT_BUDGET_SECONDS),
    )
    micro_polish: BoolProperty(name="Micro-Polish", default=True)
    model: StringProperty(name="Model", default="auto")


class BLENDLOOP_OT_capture_reference(Operator):
    bl_idname = "blendloop.capture_reference"
    bl_label = "Capture Current Render"
    bl_description = "Render the current scene and use it as the reference image"
    bl_options = {"REGISTER"}

    def execute(self, context):
        path = os.path.join(tempfile.mkdtemp(prefix="blendloop_ref_"), "reference.png")
        try:
            runner.capture_current_render(context.scene, path)
        except Exception as exc:
            self.report({"ERROR"}, "Capture failed: %s" % exc)
            return {"CANCELLED"}
        try:
            runner.confirm_reference_path(path)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        context.scene.blendloop_settings.reference_image = path
        _STATE["status"] = "Captured reference render"
        return {"FINISHED"}


class BLENDLOOP_OT_confirm_reference(Operator):
    bl_idname = "blendloop.confirm_reference"
    bl_label = "Confirm Reference"
    bl_description = "Confirm the selected reference image for this session (image files only, max 10 MB)"
    bl_options = {"REGISTER"}

    def execute(self, context):
        path = context.scene.blendloop_settings.reference_image
        try:
            runner.confirm_reference_path(path)
        except ValueError as exc:
            _STATE["error"] = str(exc)
            _STATE["status"] = "Reference not confirmed"
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _STATE["error"] = ""
        _STATE["status"] = "Reference confirmed"
        return {"FINISHED"}


class BLENDLOOP_OT_run(Operator):
    bl_idname = "blendloop.run"
    bl_label = "Run BlendLoop"
    bl_description = "Propose, render, verify and polish edits against the reference"
    bl_options = {"REGISTER"}

    def execute(self, context):
        settings = context.scene.blendloop_settings
        _STATE["error"] = ""
        _STATE["status"] = "Running..."
        try:
            state = runner.run_loop_in_scene(context.scene, settings, api_key=_api_key(context))
        except Exception as exc:
            _STATE["error"] = "%s: %s" % (type(exc).__name__, exc)
            _STATE["status"] = "Run failed"
            self.report({"ERROR"}, _STATE["error"])
            return {"CANCELLED"}
        _STATE["run"] = state
        _STATE["baseline"] = capture_baseline(bpy)
        _STATE["showing_before"] = False
        result = state["result"]
        if result.filmstrip:
            _STATE["strip"].load_round(
                result.filmstrip[-1], diff_lens=_STATE["diff_lens"], work_dir=state["work_dir"]
            )
        _STATE["status"] = "Done: %d rounds, V=%.3f" % (result.rounds_completed, result.best_v)
        return {"FINISHED"}


class BLENDLOOP_OT_apply_winner(Operator):
    bl_idname = "blendloop.apply_winner"
    bl_label = "Apply Winner"
    bl_description = "Apply the verified winner as one undoable step"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        state = _STATE["run"]
        if not state:
            self.report({"ERROR"}, "Run BlendLoop first")
            return {"CANCELLED"}
        result = state["result"]
        bpy.ops.ed.undo_push(message="BlendLoop: apply winner")
        applied = runner.apply_edits_to_scene(result.best_edits, state["scope"])
        if not applied.ok:
            self.report({"ERROR"}, "; ".join(applied.errors))
            return {"CANCELLED"}
        entry = ui_helpers.audit_log_entry(
            result.to_dict(),
            result.best_edits,
            state["scope"],
            str(context.scene.blendloop_settings.constraint),
        )
        append_audit_line(ui_helpers.audit_log_line(entry))
        _STATE["showing_before"] = False
        _STATE["status"] = "Applied winner (V=%.3f)" % result.best_v
        return {"FINISHED"}


class BLENDLOOP_OT_apply_candidate(Operator):
    bl_idname = "blendloop.apply_candidate"
    bl_label = "Apply Candidate"
    bl_options = {"REGISTER", "UNDO"}
    index: IntProperty(default=1, min=1, max=4)

    def execute(self, context):
        state = _STATE["run"]
        if not state or not state["result"].filmstrip:
            self.report({"ERROR"}, "No candidates to apply")
            return {"CANCELLED"}
        candidates = state["result"].filmstrip[-1]
        if self.index > len(candidates):
            self.report({"ERROR"}, "No candidate %d" % self.index)
            return {"CANCELLED"}
        edits = candidates[self.index - 1]["edits"]
        bpy.ops.ed.undo_push(message="BlendLoop: apply candidate %d" % self.index)
        applied = runner.apply_edits_to_scene(edits, state["scope"])
        if not applied.ok:
            self.report({"ERROR"}, "; ".join(applied.errors))
            return {"CANCELLED"}
        entry = ui_helpers.audit_log_entry(
            state["result"].to_dict(),
            edits,
            state["scope"],
            str(context.scene.blendloop_settings.constraint),
        )
        append_audit_line(ui_helpers.audit_log_line(entry))
        _STATE["showing_before"] = False
        _STATE["status"] = "Applied candidate %d" % self.index
        return {"FINISHED"}


class BLENDLOOP_OT_toggle_diff_lens(Operator):
    bl_idname = "blendloop.toggle_diff_lens"
    bl_label = "Diff Lens"
    bl_options = {"REGISTER"}

    def execute(self, context):
        _STATE["diff_lens"] = not _STATE["diff_lens"]
        state = _STATE["run"]
        if state and state["result"].filmstrip:
            _STATE["strip"].load_round(
                state["result"].filmstrip[-1],
                diff_lens=_STATE["diff_lens"],
                work_dir=state["work_dir"],
            )
        return {"FINISHED"}


class BLENDLOOP_OT_before_after(Operator):
    bl_idname = "blendloop.before_after"
    bl_label = "Before / After"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        state = _STATE["run"]
        if not state or _STATE["baseline"] is None:
            self.report({"ERROR"}, "Run BlendLoop first")
            return {"CANCELLED"}
        bpy.ops.ed.undo_push(message="BlendLoop: before/after toggle")
        if _STATE["showing_before"]:
            applied = runner.apply_edits_to_scene(state["result"].best_edits, state["scope"])
            if not applied.ok:
                self.report({"ERROR"}, "; ".join(applied.errors))
                return {"CANCELLED"}
            _STATE["showing_before"] = False
            _STATE["status"] = "Showing after (winner)"
        else:
            restore_baseline(_STATE["baseline"], bpy)
            _STATE["showing_before"] = True
            _STATE["status"] = "Showing before (baseline)"
        return {"FINISHED"}


class BLENDLOOP_OT_discard(Operator):
    bl_idname = "blendloop.discard"
    bl_label = "Discard"
    bl_options = {"REGISTER"}

    def execute(self, context):
        _clear_run_state()
        _STATE["status"] = "BlendLoop idle"
        return {"FINISHED"}


class BLENDLOOP_PT_main(Panel):
    bl_label = "BlendLoop"
    bl_idname = "BLENDLOOP_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BlendLoop"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.blendloop_settings
        col = layout.column(align=True)
        col.prop(settings, "reference_image", text="Reference")
        col.operator("blendloop.capture_reference", text="Capture Current Render", icon="RENDER_STILL")
        col.operator("blendloop.confirm_reference", text="Confirm Reference", icon="CHECKMARK")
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
        col.operator("blendloop.run", text="Run", icon="PLAY")
        if _STATE["error"]:
            col.label(text=_STATE["error"][:STATUS_TRIM_CHARS], icon="ERROR")
        state = _STATE["run"]
        if state is not None:
            result = state["result"]
            if result.rounds:
                col.label(text=ui_helpers.format_telemetry_pill(result.rounds[-1]))
            col.separator()
            strip = _STATE["strip"]
            candidates = strip.candidates()
            grid = col.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
            for index in range(len(candidates)):
                box = grid.box()
                icon_id = strip.icon_id(index)
                if icon_id:
                    box.template_icon(icon_value=icon_id, scale=FILMSTRIP_ICON_SCALE)
                box.label(text=strip.label(index))
            row = col.row(align=True)
            row.operator(
                "blendloop.toggle_diff_lens",
                text="Diff Lens: ON" if _STATE["diff_lens"] else "Diff Lens: OFF",
                icon="IMAGE_ZOOM",
            )
            row.operator("blendloop.before_after", text="Before" if not _STATE["showing_before"] else "After")
            col.operator("blendloop.apply_winner", text="Apply Winner", icon="CHECKMARK")
            if candidates:
                row = col.row(align=True)
                for index in range(1, len(candidates) + 1):
                    op = row.operator("blendloop.apply_candidate", text=str(index))
                    op.index = index
            col.operator("blendloop.discard", text="Discard", icon="TRASH")
        col.separator()
        col.label(text=_STATE["status"][:STATUS_TRIM_CHARS])
