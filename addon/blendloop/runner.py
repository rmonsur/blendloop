"""Glue between the live Blender scene and the engine modules (bpy allowed).

Used by panel.py's Run operator and by the headless smoke test:
    run_loop_in_scene(scene, settings, api_key=..., ...) -> state dict
    apply_edits_to_scene(edits, scope) -> dsl.ApplyResult
    capture_current_render(scene, path) -> path
"""

import os
import tempfile
import time
import zlib

import numpy as np

from . import (
    dsl,
    fireworks_client,
    loop,
    png_io,
    prompt_builder,
    reference_guard,
    scene_state,
    verifier,
    worker_pool,
)
from .ui_helpers import build_scope

RENDER_SIZE = 256
DEFAULT_EEVEE_SAMPLES = 8
RENDER_DIR_NAME = "renders"
SCENE_COPY_NAME = "scene_copy.blend"
PNG_READ_ERRORS = (OSError, ValueError, zlib.error, IndexError, OverflowError, MemoryError)

# Session-only confirmation (never persisted in the .blend): realpaths the user
# explicitly picked/captured/confirmed this session.
SESSION_CONFIRMED_REFERENCE_PATHS = set()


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


def confirm_reference_path(path):
    """Mark a user-chosen/captured image as the session's confirmed reference."""
    real = reference_guard.validate_reference_path(path, {os.path.realpath(str(path))})
    SESSION_CONFIRMED_REFERENCE_PATHS.add(real)
    return real


def _read_png_safe(path):
    try:
        return png_io.read_png_rgb(path)
    except PNG_READ_ERRORS as exc:
        raise ValueError("cannot read PNG %s: %s" % (path, exc))


def load_reference_rgb(path):
    """Load a reference image -> float RGB in [0, 1] (PNG via png_io, else bpy)."""
    if path.lower().endswith(".png"):
        try:
            return _read_png_safe(path).astype(np.float64) / 255.0
        except ValueError:
            pass
    import bpy

    try:
        image = bpy.data.images.load(path, check_existing=False)
    except RuntimeError as exc:
        raise ValueError("cannot read reference image %s: %s" % (path, exc))
    try:
        width, height = int(image.size[0]), int(image.size[1])
        channels = image.channels
        flat = np.empty(width * height * channels, dtype=np.float32)
        image.pixels.foreach_get(flat)
        rgb = flat.reshape(height, width, channels)[::-1, :, :3].astype(np.float64)
        return np.clip(rgb, 0.0, 1.0)
    finally:
        bpy.data.images.remove(image)


def read_frame(rgb_path, depth_path):
    rgb = _read_png_safe(rgb_path).astype(np.float64) / 255.0
    try:
        depth = np.load(depth_path)
    except (OSError, ValueError) as exc:
        raise ValueError("cannot read depth buffer %s: %s" % (depth_path, exc))
    return verifier.Frame(rgb=rgb, depth=depth)


def save_heatmap_png(heatmap_rgb, path):
    png_io.write_png_rgb(path, heatmap_rgb)
    return path


def capture_current_render(scene, path):
    """Render the current scene to a PNG (used by 'Capture Current Render')."""
    import bpy

    render = scene.render
    saved = (render.filepath, render.image_settings.file_format, render.image_settings.color_mode)
    try:
        render.image_settings.file_format = "PNG"
        render.image_settings.color_mode = "RGB"
        render.filepath = path
        bpy.ops.render.render(write_still=True)
    finally:
        render.filepath, render.image_settings.file_format, render.image_settings.color_mode = saved
    return path


def _render_options(scope):
    use_eevee = bool(scope.get("lighting")) or bool(scope.get("materials"))
    return {
        "width": RENDER_SIZE,
        "height": RENDER_SIZE,
        "mode": "eevee" if use_eevee else "workbench",
        "samples": DEFAULT_EEVEE_SAMPLES,
    }


def _build_proposer(settings, api_key, transport=None):
    model = str(getattr(settings, "model", fireworks_client.MODEL_AUTO) or fireworks_client.MODEL_AUTO)
    active_transport = transport or fireworks_client.make_urllib_transport()

    def propose(prefix_arg, tail_arg):
        return fireworks_client.propose(
            prefix_arg, tail_arg, active_transport, api_key=api_key, model=model
        )

    return propose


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
):
    """Run the full BlendLoop loop against the live scene; returns a state dict."""
    work_dir = work_dir or tempfile.mkdtemp(prefix="blendloop_run_")
    os.makedirs(work_dir, exist_ok=True)
    snapshot = scene_state.extract_scene(scene)
    scene_index = scene_state.scene_index_from_snapshot(snapshot)
    bboxes = [box for box in scene_state.project_bboxes(snapshot, None) if box.visible]
    scope = build_scope(
        placement=bool(getattr(settings, "scope_placement", True)),
        lighting=bool(getattr(settings, "scope_lighting", True)),
        shape_keys=bool(getattr(settings, "scope_shape_keys", True)),
        materials=bool(getattr(settings, "scope_materials", True)),
        constraint_text=str(getattr(settings, "constraint", "") or ""),
        object_names=[obj.name for obj in snapshot.objects],
        light_names=[light.name for light in snapshot.lights],
    )
    confirmed = (
        SESSION_CONFIRMED_REFERENCE_PATHS
        if confirmed_reference_paths is None
        else set(confirmed_reference_paths)
    )
    reference_path = reference_guard.validate_reference_path(
        str(getattr(settings, "reference_image", "") or ""), confirmed
    )
    reference_rgb = load_reference_rgb(reference_path)
    reference_frame = verifier.Frame(rgb=reference_rgb)
    system_text, system_hash = prompt_builder.load_system_prompt()
    constraint = str(getattr(settings, "constraint", "") or "").strip()
    prompt_task = task_text or (constraint if constraint else None)
    prefix = prompt_builder.build_prefix(
        system_text,
        snapshot.to_dict(),
        prompt_builder.image_file_data_uri(reference_path),
        task_text=prompt_task,
    )
    import bpy

    scene_copy = os.path.join(work_dir, SCENE_COPY_NAME)
    bpy.ops.wm.save_as_mainfile(filepath=scene_copy, copy=True)
    render_options = _render_options(scope)
    pool = worker_pool.WorkerPool.spawn(
        scene_path=scene_copy,
        blender_bin=bpy.app.binary_path or "blender",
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
            frame = read_frame(outcome.rgb_path, outcome.depth_path)
            return verifier.score(frame, reference, boxes=bboxes)

        active_proposer = proposer or _build_proposer(settings, api_key, transport=transport)
        deps = loop.LoopDeps(
            prefix=prefix,
            reference=reference_frame,
            propose=active_proposer,
            render=render,
            verify=verify,
            scene_index=scene_index,
            scope=dsl.Scope.from_dict(scope),
            render_many=render_many,
            image_uri=prompt_builder.image_file_data_uri,
            save_heatmap=lambda heatmap, label: save_heatmap_png(
                heatmap, os.path.join(work_dir, "heat_%d.png" % label)
            ),
            clock=time.monotonic,
        )
        budget = (
            float(wall_clock_budget_s)
            if wall_clock_budget_s is not None
            else float(getattr(settings, "budget_seconds", 60) or 60)
        )
        polish = (
            bool(getattr(settings, "micro_polish", True))
            if polish_enabled is None
            else bool(polish_enabled)
        )
        config = loop.LoopConfig(
            wall_clock_budget_s=budget,
            max_rounds=max_rounds,
            polish_enabled=polish,
            system=str(getattr(settings, "system", "S2b") or "S2b"),
        )
        result = loop.run_loop(deps, config)
    finally:
        pool.shutdown()
    return {
        "result": result,
        "snapshot": snapshot,
        "scene_index": scene_index,
        "scope": scope,
        "bboxes": bboxes,
        "reference_rgb": reference_rgb,
        "work_dir": work_dir,
        "system_hash": system_hash,
        "budget_seconds": budget,
        "polish_enabled": polish,
    }
