"""Merge S1 (official BlenderGym AI-verifier) results into bench/results.

Two jobs:
  1. build_s1_metadata(clone_dir, out_path): combine the per-instance
     ``info_saved/s1/<blender_id>/intermediate_metadata_*.json`` files into one
     metadata JSON that ``evaluation.py`` can score (B1 for S1).
  2. merge_s1_results(results_dir, clone_dir, bench_data, logs_dir): for each
     instance, statically parse the selected S1 edit script (start.py + edits)
     to get the final state, compute the amended B2 errors / improvement_ratio
     / success, sum the S1 API cost from the run log, and store it as
     ``per_system["S1"]``. A zero-proposal S1 run (no selected script) is
     scored as the start scene (no edits), i.e. an honest miss.

Pure Python (no bpy, no API calls).
"""

import argparse
import glob
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench.bench_common import (  # noqa: E402
    INSTANCES_DIR,
    atomic_write_json,
    param_error_summary,
)
from bench.goal_parser import parse_goal_script  # noqa: E402
from bench.param_error import improvement_ratio, param_errors  # noqa: E402

S1_METADATA_DIRNAME = "info_saved/s1"
S1_OUTPUT_DIR_NAME = "outputs_s1"
S1_METADATA_FILENAME = "s1_official_metadata.json"
S1_FORMULA_TAG = "amendment-1"
COST_PATTERN = re.compile(r"'cost':\s*([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)")
MODEL_PATTERN = re.compile(r"Fireworks served model=(\S+)")
PROMPT_TOKENS_PATTERN = re.compile(r"'prompt_tokens':\s*(\d+)")
CACHED_TOKENS_PATTERN = re.compile(r"'cached_tokens':\s*(\d+)")
HEADER_KEYS = ("output_dir_name", "generator_type", "verifier_type", "tree_dims")


def find_s1_instance_info(clone_dir: Path, blender_id: str) -> Optional[Dict[str, Any]]:
    files = sorted(glob.glob(str(clone_dir / S1_METADATA_DIRNAME / blender_id / "intermediate_metadata_*.json")))
    if not files:
        return None
    try:
        data = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for task_value in data.values():
        if isinstance(task_value, dict) and blender_id in task_value:
            info = task_value[blender_id]
            if isinstance(info, dict):
                return info
    return None


def build_s1_metadata(clone_dir: Any, out_path: Any) -> Dict[str, Any]:
    """Combine per-instance S1 metadata files into one evaluation metadata JSON."""
    clone = Path(clone_dir)
    combined: Dict[str, Any] = {
        "output_dir_name": S1_OUTPUT_DIR_NAME,
        "generator_type": "fireworks-auto",
        "verifier_type": "fireworks-auto",
        "tree_dims": [3, 4],
    }
    for path in sorted(Path(clone / S1_METADATA_DIRNAME).glob("*/intermediate_metadata_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for key, value in data.items():
            if key in HEADER_KEYS or not isinstance(value, dict):
                continue
            for blender_id, info in value.items():
                if isinstance(info, dict):
                    value[blender_id] = _selected_only_info(clone, info)
            combined.setdefault(key, {}).update(value)
    atomic_write_json(Path(out_path), combined)
    return combined


def _selected_only_info(clone: Path, info: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only the selected S1 script in proposal_edits_paths.

    evaluation.py renders every proposal; S1's tree has 3-12 proposals per
    instance and lighting renders cost ~45 s/frame at 512 spp. The headline S1
    result is the system's selected answer, so we score that single script
    (plus start and goal, which evaluation.py always renders).
    """
    trimmed = dict(info)
    script = _selected_script(clone, info)
    if script is not None:
        trimmed["proposal_edits_paths"] = [str(script)]
    else:
        # Zero proposals or an untrusted/missing selected path: fall back to the
        # start script so evaluation.py still scores this instance (selected
        # name "start") instead of dropping it from the denominator.
        trimmed["selected_edit_path"] = (
            info.get("start_script_path") or info.get("selected_edit_path")
        )
        trimmed["proposal_edits_paths"] = list(info.get("proposal_edits_paths") or [])
    return trimmed


def _sum_log_cost(log_path: Path) -> Optional[float]:
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    costs = [float(match) for match in COST_PATTERN.findall(text)]
    return round(sum(costs), 6) if costs else None


def _s1_log_telemetry(log_path: Optional[Path]) -> Optional[Dict[str, Any]]:
    if log_path is None:
        return None
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    models = MODEL_PATTERN.findall(text)
    if not models:
        return None
    model_mix: Dict[str, int] = {}
    for model in models:
        model_mix[model] = model_mix.get(model, 0) + 1
    return {
        "rounds_total": len(models),
        "prompt_tokens": sum(int(v) for v in PROMPT_TOKENS_PATTERN.findall(text)),
        "cached_tokens": sum(int(v) for v in CACHED_TOKENS_PATTERN.findall(text)),
        "invalid_rounds": 0,
        "model_mix": model_mix,
    }


def _selected_script(clone: Path, info: Dict[str, Any]) -> Optional[Path]:
    """Resolve the selected S1 script, refusing anything outside system/ outputs.

    The selected script is executed by BlenderGym's renderer, so it must be a
    real file (no symlinks) located inside ``<clone>/system`` — traversal
    targets, absolute paths elsewhere, or missing files all yield None.
    """
    selected = info.get("selected_edit_path")
    if not selected:
        return None
    root = (clone / "system").resolve()
    try:
        candidate = (clone / str(selected).lstrip("/")).resolve()
    except OSError:
        return None
    if not candidate.is_file() or candidate.is_symlink():
        return None
    if root not in candidate.parents:
        return None
    return candidate


def s1_metrics_for_instance(
    clone: Path, bench_data: Path, blender_id: str, info: Optional[Dict[str, Any]],
    log_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    instance_dir = bench_data / blender_id
    start_path = instance_dir / "start.py"
    goal_path = instance_dir / "goal.py"
    if info is None or not start_path.is_file() or not goal_path.is_file():
        return None
    start_state = parse_goal_script(start_path.read_text(encoding="utf-8"))
    goal_state = parse_goal_script(goal_path.read_text(encoding="utf-8"))
    script_path = _selected_script(clone, info)
    if script_path is not None:
        try:
            final_state = parse_goal_script(script_path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            final_state = start_state
    else:
        final_state = start_state  # zero proposals -> no edits -> start scene
    task_family = "blend_shapes" if blender_id.startswith("blendshape") else blender_id.rstrip("0123456789")
    start_errors = param_errors(goal_state, start_state)
    final_errors = param_errors(goal_state, final_state)
    start_summary = param_error_summary(start_errors, task_family)
    final_summary = param_error_summary(final_errors, task_family)
    if not start_errors.is_valid or start_errors.missing:
        return None
    ratio = improvement_ratio(start_summary["total"], final_summary["total"])
    return {
        "improvement_ratio": ratio,
        "success": bool(final_errors.is_valid and ratio < 1.0),
        "final_param_error": final_summary["total"],
        "est_usd_total": _sum_log_cost(log_path) if log_path is not None else None,
        "metric_formula": S1_FORMULA_TAG,
        "source": "s1_official",
        "selected_script": str(script_path) if script_path is not None else None,
        "proposals": len(info.get("proposal_edits_paths") or []),
        "telemetry": _s1_log_telemetry(log_path),
    }


def merge_s1_results(
    results_dir: Any, clone_dir: Any, bench_data: Any, logs_dir: Optional[Any] = None
) -> Dict[str, int]:
    root = Path(results_dir)
    clone = Path(clone_dir)
    data_dir = Path(bench_data)
    counts = {"merged": 0, "skipped": 0}
    for path in sorted((root / INSTANCES_DIR).glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            counts["skipped"] += 1
            continue
        blender_id = record.get("blender_instance_id")
        if not blender_id:
            source = record.get("source") or {}
            if source.get("instance_dir_path"):
                blender_id = Path(source["instance_dir_path"]).name
        if not blender_id:
            counts["skipped"] += 1
            continue
        info = find_s1_instance_info(clone, blender_id)
        log_path = Path(logs_dir) / ("s1_%s.log" % blender_id) if logs_dir else None
        metrics = s1_metrics_for_instance(clone, data_dir, blender_id, info, log_path)
        if metrics is None:
            counts["skipped"] += 1
            continue
        per_system = dict(record.get("per_system") or {})
        per_system["S1"] = metrics
        record["per_system"] = per_system
        atomic_write_json(path, record)
        counts["merged"] += 1
    return counts


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build S1 metadata and merge S1 metrics")
    parser.add_argument("--results-dir", default=str(REPO_ROOT / "bench/results"))
    parser.add_argument("--clone-dir", default=str(REPO_ROOT / "BlenderGym-Open"))
    parser.add_argument("--bench-data", default=str(REPO_ROOT / "BlenderGym-Open/bench_data"))
    parser.add_argument("--logs-dir", default=str(REPO_ROOT / "bench/results/logs"))
    args = parser.parse_args(argv)
    meta_path = Path(args.results_dir) / S1_METADATA_FILENAME
    metadata = build_s1_metadata(args.clone_dir, meta_path)
    instances = sum(
        len(v) for k, v in metadata.items() if isinstance(v, dict) and k not in HEADER_KEYS
    )
    counts = merge_s1_results(args.results_dir, args.clone_dir, args.bench_data, args.logs_dir)
    print("s1 metadata instances=%d -> %s; merge=%r" % (instances, meta_path, counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
