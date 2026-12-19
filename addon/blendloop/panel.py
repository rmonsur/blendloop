"""BlendLoop 3D Viewport sidebar panel, operators and audit log (spec 5.1)."""

import os
import tempfile

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup

from . import panel_draw, runner, ui_helpers
from .daemon_baseline import capture_baseline, restore_baseline
from .loop_types import K_CANDIDATES
from .preview_strip import PreviewStrip
from .ui_helpers import BUDGET_OPTIONS, DEFAULT_BUDGET_SECONDS

AUDIT_TEXT_NAME = "BlendLoop_log"

_STATE = {
    "run": None,
    "strip": PreviewStrip(),
    "diff_lens": False,
    "showing_before": False,
    "baseline": None,
    "last_applied_edits": None,
    "status": "BlendLoop idle",
    "error": "",
}


def reset_state():
    _STATE["run"] = None
    _STATE["baseline"] = None
    _STATE["last_applied_edits"] = None
    _STATE["showing_before"] = False
    _STATE["diff_lens"] = False
    _STATE["error"] = ""
    _STATE["status"] = "BlendLoop idle"
    _STATE["strip"].clear()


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


def _apply_with_audit(context, edits, event, status):
    state = _STATE["run"]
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
    _STATE["last_applied_edits"] = [dict(edit) for edit in edits]
    _STATE["showing_before"] = False
    _STATE["status"] = status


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
            real = runner.confirm_reference_path(path)
        except Exception as exc:
            self.report({"ERROR"}, "Capture failed: %s" % exc)
            return {"CANCELLED"}
        context.scene.blendloop_settings.reference_image = real
        _STATE["status"] = "Captured reference render"
        return {"FINISHED"}


class BLENDLOOP_OT_confirm_reference(Operator):
    bl_idname = "blendloop.confirm_reference"
    bl_label = "Select Reference Image"
    bl_description = "Pick a reference image file (PNG/JPEG/WebP, max 10 MB); only the picked file is used"
    bl_options = {"REGISTER"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg;*.webp", options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if not self.filepath:
            _STATE["error"] = "Select a reference image through the file browser"
            self.report({"ERROR"}, _STATE["error"])
            return {"CANCELLED"}
        try:
            real = runner.confirm_reference_path(self.filepath)
        except ValueError as exc:
            _STATE["error"] = str(exc)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        context.scene.blendloop_settings.reference_image = real
        _STATE["error"] = ""
        _STATE["status"] = "Reference confirmed: %s" % real
        self.report({"INFO"}, "Reference image confirmed: %s" % real)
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
        _STATE["last_applied_edits"] = None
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
        try:
            _apply_with_audit(
                context,
                result.best_edits,
                "apply_winner",
                "Applied winner (V=%.3f)" % result.best_v,
            )
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class BLENDLOOP_OT_apply_candidate(Operator):
    bl_idname = "blendloop.apply_candidate"
    bl_label = "Apply Candidate"
    bl_options = {"REGISTER", "UNDO"}
    index: IntProperty(default=1, min=1, max=K_CANDIDATES)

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
        try:
            _apply_with_audit(context, edits, "apply_candidate", "Applied candidate %d" % self.index)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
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
        if _STATE["showing_before"]:
            edits = _STATE["last_applied_edits"] or [dict(e) for e in state["result"].best_edits]
            applied = runner.apply_edits_to_scene(edits, state["scope"])
            if not applied.ok:
                self.report({"ERROR"}, "; ".join(applied.errors))
                return {"CANCELLED"}
            _STATE["showing_before"] = False
            _STATE["status"] = "Showing after (applied edits)"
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
        reset_state()
        runner.clear_reference_confirmations()
        return {"FINISHED"}


class BLENDLOOP_PT_main(Panel):
    bl_label = "BlendLoop"
    bl_idname = "BLENDLOOP_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BlendLoop"

    def draw(self, context):
        panel_draw.draw_panel(
            self.layout,
            context.scene.blendloop_settings,
            _STATE,
            _STATE["strip"],
            api_k_candidates=K_CANDIDATES,
        )
