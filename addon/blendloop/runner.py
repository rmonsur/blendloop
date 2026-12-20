"""Glue between the live Blender scene and the engine modules (lazy bpy).

prepare_run() does the bpy-touching setup on the main thread (scene snapshot,
scope from selection, reference validation/resize, static prompt prefix, temp
.blend copy). execute_run() is thread-safe (no bpy) and runs the worker pool +
loop, streaming rounds via on_round. run_loop_in_scene() combines both.
"""

import os
import tempfile
import time

from . import (
    dsl,
    fireworks_client,
    loop,
    prompt_builder,
    reference_io,
    scene_state,
    ui_helpers,
    verifier,
    worker_pool,
)
from .loop_types import DEFAULT_WALL_CLOCK_BUDGET_S
from .reference_io import (
    RENDER_SIZE,
    capture_current_render,
    clear_reference_confirmations,
    confirm_reference_path,
    load_reference_rgb,
    read_frame,
    reference_image_data_uri,
    save_heatmap_png,
)

DEFAULT_EEVEE_SAMPLES = 8
RENDER_DIR_NAME = "renders"
SCENE_COPY_NAME = "scene_copy.blend"


class _LiveContext:
    """bpy attribute surface for dsl.apply_edits against the live session."""

    def __init__(self):
        import bpy

        self.objects = bpy.data.objects
        self.materials = bpy.data.materials
        self.lights = {obj.name: obj for obj in bpy.data.objects if obj.type == "LIGHT"}


class _Outcome:
    def __init__(self, rgb_path, depth_path, render_ms):
        self.rgb_path = rgb_path
        self.depth_path = depth_path
        self.render_ms = render_ms


def apply_edits_to_scene(edits, scope):
    """Apply validated edits to the live Blender scene (atomic in dsl)."""
    return dsl.apply_edits(list(edits), _LiveContext(), scope)


def _render_options(scope):
    use_eevee = bool(scope.get("lighting")) or bool(scope.get("materials"))
    return {
        "width": RENDER_SIZE,
        "height": RENDER_SIZE,
        "mode": "eevee" if use_eevee else "workbench",
        "samples": DEFAULT_EEVEE_SAMPLES,
    }


def _build_scope_from_selection(settings, snapshot):
    import bpy

    try:
        selected_names = [obj.name for obj in bpy.context.selected_objects]
    except AttributeError:
        selected_names = []
    active = getattr(getattr(bpy.context, "view_layer", None), "objects", None)
    active_name = getattr(getattr(active, "active", None), "name", None)
    return ui_helpers.build_selection_scope(
        selected_names=selected_names,
        active_name=active_name,
        object_names=[obj.name for obj in snapshot.objects],
        light_names=[light.name for light in snapshot.lights],
        placement=bool(getattr(settings, "scope_placement", True)),
        lighting=bool(getattr(settings, "scope_lighting", True)),
        shape_keys=bool(getattr(settings, "scope_shape_keys", True)),
        materials=bool(getattr(settings, "scope_materials", True)),
        constraint_text=str(getattr(settings, "constraint", "") or ""),
    )


def _build_proposer(model, api_key, transport=None, reasoning_effort=None):
    active_transport = transport or fireworks_client.make_urllib_transport()

    def propose(prefix_arg, tail_arg):
        return fireworks_client.propose(
            prefix_arg,
            tail_arg,
            active_transport,
            api_key=api_key,
            model=model,
            retry_on_parse_error=False,
            reasoning_effort=reasoning_effort,
        )

    return propose


def prepare_run(scene, settings, task_text=None, work_dir=None, confirmed_reference_paths=None):
    """Main-thread setup: snapshot, scope, reference, prompt prefix, temp .blend."""
    import bpy

    work_dir = work_dir or tempfile.mkdtemp(prefix="blendloop_run_")
    os.makedirs(work_dir, exist_ok=True)
    snapshot = scene_state.extract_scene(scene)
    scene_index = scene_state.scene_index_from_snapshot(snapshot)
    scope = _build_scope_from_selection(settings, snapshot)
    allowed = scope.get("allowed_objects")
    in_scope_boxes = [
        box
        for box in scene_state.project_bboxes(snapshot, None)
        if box.visible and (allowed is None or box.object in allowed)
    ]
    confirmed = (
        reference_io.confirmed_reference_paths()
        if confirmed_reference_paths is None
        else set(confirmed_reference_paths)
    )
    reference_path = reference_io.reference_guard.validate_reference_path(
        str(getattr(settings, "reference_image", "") or ""), confirmed
    )
    reference_rgb = load_reference_rgb(reference_path, size=RENDER_SIZE)
    system_text, system_hash = prompt_builder.load_system_prompt()
    constraint = str(getattr(settings, "constraint", "") or "").strip()
    prompt_task = task_text or (constraint if constraint else None)
    prefix = prompt_builder.build_prefix(
        system_text,
        snapshot.to_dict(),
        reference_image_data_uri(reference_rgb, work_dir, size=RENDER_SIZE),
        task_text=prompt_task,
        boxes=in_scope_boxes,
    )
    scene_copy = os.path.join(work_dir, SCENE_COPY_NAME)
    bpy.ops.wm.save_as_mainfile(filepath=scene_copy, copy=True)
    budget = float(
        getattr(settings, "budget_seconds", DEFAULT_WALL_CLOCK_BUDGET_S)
        or DEFAULT_WALL_CLOCK_BUDGET_S
    )
    return {
        "work_dir": work_dir,
        "scene_copy": scene_copy,
        "blender_bin": bpy.app.binary_path or "blender",
        "snapshot": snapshot,
        "scene_index": scene_index,
        "scope": scope,
        "bboxes": in_scope_boxes,
        "reference_rgb": reference_rgb,
        "reference_frame": verifier.Frame(rgb=reference_rgb),
        "prefix": prefix,
        "system_hash": system_hash,
        "budget": budget,
        "polish": bool(getattr(settings, "micro_polish", True)),
        "model": str(getattr(settings, "model", fireworks_client.MODEL_AUTO) or fireworks_client.MODEL_AUTO),
        "reasoning_effort": getattr(settings, "reasoning_effort", "") or None,
        "system": str(getattr(settings, "system", "S2b") or "S2b"),
        "render_options": _render_options(scope),
    }


def execute_run(
    prepared,
    api_key=None,
    proposer=None,
    transport=None,
    max_rounds=None,
    wall_clock_budget_s=None,
    polish_enabled=None,
    on_round=None,
    should_stop=None,
    fast_lane=False,
):
    """Thread-safe run (no bpy): spawn workers, run the loop, shut down."""
    work_dir = prepared["work_dir"]
    scope = prepared["scope"]
    boxes = prepared["bboxes"]
    render_options = prepared["render_options"]
    pool = worker_pool.WorkerPool.spawn(
        scene_path=prepared["scene_copy"],
        blender_bin=prepared["blender_bin"],
        work_dir=os.path.join(work_dir, RENDER_DIR_NAME),
    )
    try:
        def render(edits):
            result = pool.submit(list(edits), scope=scope, render_options=render_options)
            return _Outcome(result.rgb_path, result.depth_path, result.render_ms)

        def render_many(edits_list):
            results = pool.submit_many(
                [list(edits) for edits in edits_list], scope=scope, render_options=render_options
            )
            return [_Outcome(item.rgb_path, item.depth_path, item.render_ms) for item in results]

        def verify(outcome, reference):
            return verifier.score(read_frame(outcome.rgb_path, outcome.depth_path), reference, boxes=boxes)

        active_proposer = proposer or _build_proposer(
            prepared["model"], api_key, transport=transport, reasoning_effort=prepared.get("reasoning_effort")
        )
        deps = loop.LoopDeps(
            prefix=prepared["prefix"],
            reference=prepared["reference_frame"],
            propose=active_proposer,
            render=render,
            verify=verify,
            scene_index=prepared["scene_index"],
            scope=dsl.Scope.from_dict(scope),
            render_many=render_many,
            image_uri=prompt_builder.image_file_data_uri,
            save_heatmap=lambda heatmap, label: save_heatmap_png(
                heatmap, os.path.join(work_dir, "heat_%d.png" % label)
            ),
            on_round=on_round,
            should_stop=should_stop,
            clock=time.monotonic,
        )
        budget = (
            float(wall_clock_budget_s) if wall_clock_budget_s is not None else prepared["budget"]
        )
        polish = prepared["polish"] if polish_enabled is None else bool(polish_enabled)
        config = loop.LoopConfig(
            wall_clock_budget_s=budget,
            max_rounds=max_rounds,
            polish_enabled=polish,
            system=prepared["system"],
        )
        if fast_lane:
            from . import fast_lane, fast_lane_client

            active_transport = transport or fireworks_client.make_urllib_transport()
            schema_state = {"supported": True}

            def single_request(prefix_arg, tail_arg):
                return fast_lane_client.single_candidate_request(
                    prefix_arg, tail_arg, active_transport, api_key=api_key,
                    model=prepared["model"], reasoning_effort=prepared.get("reasoning_effort"),
                    schema_state=schema_state,
                )

            result = fast_lane.run_loop(deps, config, single_request=single_request)
        else:
            result = loop.run_loop(deps, config)
    finally:
        pool.shutdown()
    return {
        "result": result,
        "snapshot": prepared["snapshot"],
        "scene_index": prepared["scene_index"],
        "scope": scope,
        "bboxes": boxes,
        "reference_rgb": prepared["reference_rgb"],
        "work_dir": work_dir,
        "system_hash": prepared["system_hash"],
        "budget_seconds": budget,
        "polish_enabled": polish,
    }


def run_loop_in_scene(
    scene,
    settings,
    api_key=None,
    task_text=None,
    proposer=None,
    transport=None,
    work_dir=None,
    max_rounds=None,
    wall_clock_budget_s=None,
    polish_enabled=None,
    confirmed_reference_paths=None,
    on_round=None,
    should_stop=None,
):
    """Synchronous convenience wrapper (used by headless bench/smoke tests)."""
    prepared = prepare_run(
        scene,
        settings,
        task_text=task_text,
        work_dir=work_dir,
        confirmed_reference_paths=confirmed_reference_paths,
    )
    return execute_run(
        prepared,
        api_key=api_key,
        proposer=proposer,
        transport=transport,
        max_rounds=max_rounds,
        wall_clock_budget_s=wall_clock_budget_s,
        polish_enabled=polish_enabled,
        on_round=on_round,
        should_stop=should_stop,
    )
