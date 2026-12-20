"""Convert BlendLoop results into BlenderGym's official evaluation metadata.

Public seam (docs/CHECKLIST.md):
    export(loop_outputs, out_path, ...) -> metadata dict
    export_from_results_dir(results_dir, out_path=None) -> metadata dict

For every instance we write self-contained bpy proposal scripts (start.py +
the DSL edits translated to bpy assignments) and a metadata JSON matching the
schema that ``evaluation.py`` reads (see bench/SPIKE_B_NOTES.md):

    {"output_dir_name", "generator_type", "verifier_type", "tree_dims",
     <task family>: {<blender_instance_id>: {
         instance_dir_path, blender_file_path, start_script_path,
         goal_script_path, proposal_edits_paths, proposal_renders_paths,
         selected_edit_path, selected_render_path}}}

evaluation.py names proposals by ``basename.split('.')[0]`` and scores each
against the goal render of the same filename; ``selected_edit_path`` must name
one of the proposals.
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .bench_common import FAMILY_TO_TASK, atomic_write_json

DEFAULT_GENERATOR = "fireworks-auto"
DEFAULT_VERIFIER = "fireworks-auto"
DEFAULT_TREE_DIMS = (3, 4)
PROPOSALS_DIRNAME = "proposals"
METADATA_FILENAME = "official_metadata.json"
OUTPUT_DIR_PREFIX = "blendloop_"
RAD_TO_DEG_NOTE = "rotation_euler_deg -> radians via math.radians"
CODE_HEADER = "import math as _bl_math"


def _num(value: Any) -> str:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite numeric value in edit: %r" % (value,))
    return repr(number)


def _vec(values: Iterable[Any]) -> str:
    return "(%s)" % ", ".join(_num(v) for v in values)


def _transform_code(edit: Dict[str, Any]) -> List[str]:
    lines = [
        "_obj = bpy.data.objects.get(%r)" % edit["object"],
        "if _obj is not None:",
    ]
    if "location" in edit:
        lines.append("    _obj.location = %s" % _vec(edit["location"]))
    if "rotation_euler_deg" in edit:
        radians = ", ".join("_bl_math.radians(%s)" % _num(v) for v in edit["rotation_euler_deg"])
        lines.append("    _obj.rotation_euler = (%s)" % radians)
    if "scale" in edit:
        lines.append("    _obj.scale = %s" % _vec(edit["scale"]))
    return lines


def _light_code(edit: Dict[str, Any]) -> List[str]:
    lines = [
        "_obj = bpy.data.objects.get(%r)" % edit["light"],
        "if _obj is not None and _obj.data is not None:",
    ]
    if "color" in edit:
        lines.append("    _obj.data.color = %s" % _vec(edit["color"]))
    if "energy" in edit:
        lines.append("    _obj.data.energy = %s" % _num(edit["energy"]))
    if "location" in edit:
        lines.append("    _obj.location = %s" % _vec(edit["location"]))
    if "rotation_euler_deg" in edit:
        radians = ", ".join("_bl_math.radians(%s)" % _num(v) for v in edit["rotation_euler_deg"])
        lines.append("    _obj.rotation_euler = (%s)" % radians)
    return lines


def _shape_key_code(edit: Dict[str, Any]) -> List[str]:
    return [
        "_obj = bpy.data.objects.get(%r)" % edit["object"],
        "_data = getattr(_obj, 'data', None) if _obj is not None else None",
        "_keys = getattr(_data, 'shape_keys', None)",
        "if _keys is not None and %r in _keys.key_blocks:" % edit["key"],
        "    _keys.key_blocks[%r].value = %s" % (edit["key"], _num(edit["value"])),
    ]


def _material_code(edit: Dict[str, Any]) -> List[str]:
    value = edit["value"]
    if isinstance(value, (list, tuple)):
        rendered = _vec(value) if len(value) > 1 else _num(value[0])
    else:
        rendered = _num(value)
    return [
        "_mat = bpy.data.materials.get(%r)" % edit["material"],
        "if _mat is not None and getattr(_mat, 'use_nodes', False):",
        "    for _node in _mat.node_tree.nodes:",
        "        if _node.name == %r:" % edit["node"],
        "            _socket = _node.inputs.get(%r)" % edit["input"],
        "            if _socket is not None:",
        "                _socket.default_value = %s" % rendered,
    ]


def edits_to_bpy_code(edits: Sequence[Dict[str, Any]]) -> str:
    """Translate validated DSL edits into guarded bpy assignment code."""
    lines: List[str] = [CODE_HEADER]
    for edit in edits:
        op = edit.get("op")
        if op == "set_transform":
            lines.extend(_transform_code(edit))
        elif op == "set_light":
            lines.extend(_light_code(edit))
        elif op == "set_shape_key":
            lines.extend(_shape_key_code(edit))
        elif op == "set_material_input":
            lines.extend(_material_code(edit))
        else:
            raise ValueError("unsupported edit op: %r" % (op,))
    return "\n".join(lines) + "\n"


def proposal_script(start_script_source: str, edits: Sequence[Dict[str, Any]]) -> str:
    """start.py followed by the translated edits (self-contained bpy script)."""
    if not edits:
        return start_script_source if start_script_source.endswith("\n") else start_script_source + "\n"
    base = start_script_source.rstrip("\n") + "\n\n"
    return base + edits_to_bpy_code(edits) + "\n"


def _round_edit_sets(
    record: Dict[str, Any],
) -> List[Tuple[str, str, List[Dict[str, Any]]]]:
    """(system, suffix, edits) for each round's winner, the headline best, and
    each ablation system's saved best edits (per_system[*].best_edits)."""
    headline = str(record.get("system") or "S2b")
    candidates: List[Tuple[str, str, List[Dict[str, Any]]]] = []
    for round_record in record.get("rounds") or []:
        round_idx = int(round_record.get("round_idx", len(candidates)))
        dsl = round_record.get("dsl") or {}
        dsl_candidates = dsl.get("candidates") or []
        if dsl_candidates:
            edits = list(dsl_candidates[0].get("edits") or [])
            candidates.append((headline, "r%d" % round_idx, edits))
    candidates.append((headline, "selected", list(record.get("best_edits") or [])))
    for system, row in (record.get("per_system") or {}).items():
        if system == headline or not isinstance(row, dict):
            continue
        if row.get("best_edits") is not None:
            candidates.append((str(system), "selected", list(row["best_edits"])))
    return candidates


def _blender_instance_id(record: Dict[str, Any]) -> str:
    if record.get("blender_instance_id"):
        return str(record["blender_instance_id"])
    source = record.get("source") or {}
    instance_dir = source.get("instance_dir_path")
    if not instance_dir:
        raise ValueError("record %r has no blender_instance_id or source" % record.get("instance_id"))
    return Path(instance_dir).name


def build_metadata(
    loop_outputs: Sequence[Dict[str, Any]],
    script_dir: Path,
    output_dir_name: str,
    generator_type: str = DEFAULT_GENERATOR,
    verifier_type: str = DEFAULT_VERIFIER,
    tree_dims: Tuple[int, int] = DEFAULT_TREE_DIMS,
    selected_only: bool = False,
) -> Dict[str, Any]:
    """Write proposal scripts and return the evaluation.py metadata dict."""
    script_dir = Path(script_dir).resolve()
    script_dir.mkdir(parents=True, exist_ok=True)
    metadata: Dict[str, Any] = {
        "output_dir_name": output_dir_name,
        "generator_type": generator_type,
        "verifier_type": verifier_type,
        "tree_dims": [int(tree_dims[0]), int(tree_dims[1])],
    }
    for record in loop_outputs:
        source = record.get("source") or {}
        required = ("blender_file_path", "start_script_path", "goal_script_path", "instance_dir_path")
        if any(not source.get(key) for key in required):
            continue
        task_key = FAMILY_TO_TASK.get(record["task_family"], record["task_family"])
        blender_id = _blender_instance_id(record)
        instance_id = str(record.get("instance_id") or blender_id)
        system = str(record.get("system") or "S2b")
        start_source = Path(source["start_script_path"]).read_text(encoding="utf-8")

        proposal_paths: List[str] = []
        selected_path: Optional[str] = None
        seen_keys = set()
        for row_system, suffix, edits in _round_edit_sets(record):
            if selected_only and (
                suffix != "selected" or row_system not in (system, "S2a", "S2b")
            ):
                continue  # B1 needs only the S2a/S2b selected final states
            # Dedup within a (system, suffix) only: the headline "selected"
            # entry must always be written even when its edits equal a round
            # winner, otherwise evaluation.py would never see the instance.
            key = "%s:%s:%s" % (
                row_system, suffix, json.dumps(edits, sort_keys=True, separators=(",", ":"))
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            path = script_dir / ("%s_%s_%s.py" % (instance_id, row_system, suffix))
            path.write_text(proposal_script(start_source, edits), encoding="utf-8")
            resolved = str(path.resolve())
            proposal_paths.append(resolved)
            if row_system == system and suffix == "selected":
                selected_path = resolved
        if selected_path is None:
            continue
        metadata.setdefault(task_key, {})[blender_id] = {
            "instance_dir_path": str(Path(source["instance_dir_path"]).resolve()),
            "blender_file_path": str(Path(source["blender_file_path"]).resolve()),
            "start_script_path": str(Path(source["start_script_path"]).resolve()),
            "goal_script_path": str(Path(source["goal_script_path"]).resolve()),
            "proposal_edits_paths": proposal_paths,
            "proposal_renders_paths": [],
            "selected_edit_path": selected_path,
            "selected_render_path": None,
        }
    return metadata


def export(
    loop_outputs: Sequence[Dict[str, Any]],
    out_path: Any,
    script_dir: Optional[Any] = None,
    output_dir_name: Optional[str] = None,
    generator_type: str = DEFAULT_GENERATOR,
    verifier_type: str = DEFAULT_VERIFIER,
    tree_dims: Tuple[int, int] = DEFAULT_TREE_DIMS,
    selected_only: bool = False,
) -> Dict[str, Any]:
    """Write proposal scripts + metadata JSON; returns the metadata dict."""
    target = Path(out_path)
    script_root = Path(script_dir) if script_dir is not None else target.parent / PROPOSALS_DIRNAME
    name = output_dir_name or (OUTPUT_DIR_PREFIX + target.parent.name)
    metadata = build_metadata(
        loop_outputs, script_root, name, generator_type, verifier_type, tree_dims,
        selected_only=selected_only,
    )
    atomic_write_json(target, metadata)
    return metadata


def export_from_results_dir(
    results_dir: Any, out_path: Optional[Any] = None, selected_only: bool = False
) -> Dict[str, Any]:
    """Read results/instances/*.json and export the official metadata JSON."""
    root = Path(results_dir)
    records: List[Dict[str, Any]] = []
    instances_dir = root / "instances"
    if instances_dir.is_dir():
        for path in sorted(instances_dir.glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(record, dict) and record.get("best_edits") is not None:
                records.append(record)
    target = Path(out_path) if out_path is not None else root / METADATA_FILENAME
    return export(
        records, target, script_dir=root / PROPOSALS_DIRNAME, selected_only=selected_only
    )
