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
# Emitted paths end up in BlenderGym's shell-based blender_step: strict allowlist.
# Regexes are \A...\Z anchored (Python's $ also matches before a trailing \n)
# and control characters are rejected explicitly.
SAFE_PATH_RE = re.compile(r"\A[A-Za-z0-9._/-]+\Z")
SCRIPT_BASENAME_RE = re.compile(r"\A[0-9]+_[A-Za-z0-9]+\.py\Z")
START_BASENAME_RE = re.compile(r"\Astart\.py\Z")
GOAL_BASENAME_RE = re.compile(r"\Agoal\.py\Z")
FAMILY_KEY_RE = re.compile(r"\A[a-z]+\Z")
BLENDER_ID_RE = re.compile(r"\A[a-z]+[0-9]+\Z")
BENCH_PATH_KEYS = (
    "instance_dir_path", "blender_file_path", "start_script_path", "goal_script_path"
)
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
            if not FAMILY_KEY_RE.fullmatch(str(key)):
                continue  # unsafe task-family key
            sanitized: Dict[str, Any] = {}
            for blender_id, info in value.items():
                if not isinstance(info, dict):
                    continue
                if not BLENDER_ID_RE.fullmatch(str(blender_id)):
                    continue  # unsafe instance key
                cleaned = _selected_only_info(clone, info)
                if cleaned is not None:
                    sanitized[str(blender_id)] = cleaned
            combined.setdefault(key, {}).update(sanitized)
    atomic_write_json(Path(out_path), combined)
    return combined


def _selected_only_info(clone: Path, info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Validate every emitted path and keep only the selected S1 script.

    evaluation.py renders every proposal; S1's tree has 3-12 proposals per
    instance and lighting renders cost ~45 s/frame at 512 spp, so only the
    selected answer is scored. Zero-proposal / untrusted selections fall back
    to a validated start script (selected name "start") with no proposal paths,
    so the instance stays in the selected-score denominator. Returns None if
    the instance's own bench_data paths are unsafe.
    """
    cleaned = _sanitized_bench_info(clone, info)
    if cleaned is None:
        return None
    script = _selected_script(clone, info)
    if script is not None:
        cleaned["proposal_edits_paths"] = [str(script)]
        raw_selected = info.get("selected_edit_path")
        cleaned["selected_edit_path"] = (
            raw_selected if _is_safe_path_str(raw_selected) else str(script)
        )
    else:
        cleaned["proposal_edits_paths"] = []
        start = _start_script(clone, info)
        cleaned["selected_edit_path"] = str(start) if start is not None else None
    return cleaned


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


def _is_safe_path_str(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    if any(ord(ch) < 0x20 for ch in value):
        return False
    return SAFE_PATH_RE.fullmatch(value) is not None


def _contained_file(
    clone: Path, raw: Any, root_name: str, basename_re: Optional[re.Pattern] = None
) -> Optional[Path]:
    """Resolve raw to a real non-symlink file under <clone>/<root_name>.

    Rejects shell metacharacters (allowlist), traversal, symlinks and
    unexpected basenames.
    """
    if not _is_safe_path_str(raw):
        return None
    root = (clone / root_name).resolve()
    try:
        raw_path = Path(str(raw))
        base = raw_path if raw_path.is_absolute() else clone / raw_path
        candidate = base.resolve()
    except OSError:
        return None
    if not _is_safe_path_str(str(candidate)):
        return None
    if not candidate.is_file() or candidate.is_symlink():
        return None
    if root not in candidate.parents:
        return None
    if basename_re is not None and not basename_re.match(candidate.name):
        return None
    return candidate


def _selected_script(clone: Path, info: Dict[str, Any]) -> Optional[Path]:
    """Selected S1 edit script: must be a generated script under system/."""
    return _contained_file(clone, info.get("selected_edit_path"), "system", SCRIPT_BASENAME_RE)


def _start_script(clone: Path, info: Dict[str, Any]) -> Optional[Path]:
    return _contained_file(clone, info.get("start_script_path"), "bench_data", START_BASENAME_RE)


def _sanitized_bench_info(clone: Path, info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Validate the four bench_data paths evaluation.py will render; None if bad.

    Per-key gates: instance_dir_path must be a directory (may be the bench_data
    root itself); the three files must be real files under bench_data with the
    expected basenames (start.py / goal.py; .blend for the scene).
    """
    cleaned = dict(info)
    root = (clone / "bench_data").resolve()
    for key in BENCH_PATH_KEYS:
        raw = info.get(key)
        if not _is_safe_path_str(raw):
            return None
        try:
            raw_path = Path(str(raw))
            base = raw_path if raw_path.is_absolute() else clone / raw_path
            resolved = base.resolve()
        except OSError:
            return None
        if not _is_safe_path_str(str(resolved)):
            return None
        if resolved.is_symlink():
            return None
        if key == "instance_dir_path":
            if root not in resolved.parents and resolved != root:
                return None
            if not resolved.is_dir():
                return None
        else:
            if root not in resolved.parents:
                return None
            if not resolved.is_file():
                return None
            if key == "start_script_path" and not START_BASENAME_RE.fullmatch(resolved.name):
                return None
            if key == "goal_script_path" and not GOAL_BASENAME_RE.fullmatch(resolved.name):
                return None
        cleaned[key] = str(resolved)
    return cleaned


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
