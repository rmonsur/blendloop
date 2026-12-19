"""Safe JSON edit DSL: strict validation and atomic application (spec 5.2).

Public seam:
    validate(candidate_json, scene_index, scope) -> ValidationResult
    apply_edits(edits, ctx) -> ApplyResult

Pure stdlib, Python 3.10+ compatible, no bpy import. Scene facts arrive through
SceneIndex; application goes through an injected ctx mirroring bpy attributes:
    ctx.objects[name]            bpy Object (location, rotation_euler, scale, data)
    ctx.lights[name]             bpy Object for a light (.data.color, .data.energy)
    ctx.materials[name]          bpy Material fallback lookup
"""

from .dsl_apply import apply_edits, index_from_ctx
from .dsl_types import (
    ApplyResult,
    SceneIndex,
    Scope,
    ValidationResult,
)
from .dsl_validate import validate, validate_with_retry

__all__ = [
    "ApplyResult",
    "SceneIndex",
    "Scope",
    "ValidationResult",
    "apply_edits",
    "index_from_ctx",
    "validate",
    "validate_with_retry",
]
