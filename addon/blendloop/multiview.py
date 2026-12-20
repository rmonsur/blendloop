"""Optional second-camera render + verify hooks for the two-view verifier.

Single-view runs (second_camera_name / second_reference_image unset) get the
exact same render and verify behavior as before. When both are set, every
candidate is rendered from the primary camera and the named second camera, and
the verifier scores both views (V = mean of the two view scores).
"""

from . import reference_io, verifier


def prepare_second_view(settings, confirmed):
    """Return (second_camera_name, second_reference_frame) or ("", None)."""
    camera = str(getattr(settings, "second_camera_name", "") or "")
    reference_path = str(getattr(settings, "second_reference_image", "") or "")
    if not (camera and reference_path):
        return "", None
    path = reference_io.reference_guard.validate_reference_path(reference_path, confirmed)
    rgb = reference_io.load_reference_rgb(path, size=reference_io.RENDER_SIZE)
    return camera, verifier.Frame(rgb=rgb)


def build_engine_hooks(pool, scope, render_options, second_camera, second_reference, boxes, outcome_cls):
    """Return (render, render_many, verify) closures wired to the worker pool."""
    second_options = dict(render_options, camera_name=second_camera) if second_camera else None

    def render(edits):
        first = pool.submit(list(edits), scope=scope, render_options=render_options)
        if second_options is None:
            return outcome_cls(first.rgb_path, first.depth_path, first.render_ms)
        second = pool.submit(list(edits), scope=scope, render_options=second_options)
        return outcome_cls(
            first.rgb_path, first.depth_path, first.render_ms,
            second.rgb_path, second.depth_path,
        )

    def render_many(edits_list):
        items = [list(edits) for edits in edits_list]
        firsts = pool.submit_many(items, scope=scope, render_options=render_options)
        if second_options is None:
            return [outcome_cls(item.rgb_path, item.depth_path, item.render_ms) for item in firsts]
        seconds = pool.submit_many(items, scope=scope, render_options=second_options)
        return [
            outcome_cls(
                first.rgb_path, first.depth_path, first.render_ms,
                second.rgb_path, second.depth_path,
            )
            for first, second in zip(firsts, seconds)
        ]

    def verify(outcome, reference):
        primary = reference_io.read_frame(outcome.rgb_path, outcome.depth_path)
        if second_reference is None or not getattr(outcome, "rgb2_path", None):
            return verifier.score(primary, reference, boxes=boxes)
        secondary = reference_io.read_frame(outcome.rgb2_path, outcome.depth2_path)
        return verifier.score_views([primary, secondary], [reference, second_reference], boxes=boxes)

    return render, render_many, verify
