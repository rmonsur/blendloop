"""Recompute B2/B3 metrics in results/instances/*.json from saved data.

Used when param_error's formulas change after a run (see the dated amendment
in bench/PROTOCOL.md): re-derives the start state from the instance's
start.py (it fully covers every goal field in the P0 data), the final state
as start + best_edits, and the goal state from goal.py, then updates
param_errors / improvement_ratio / success for the headline record and its
own per_system row. No Blender and no API calls.

Usage: .venv/bin/python -m bench.recompute_results bench/results
"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench.bench_common import (  # noqa: E402
    INSTANCES_DIR,
    apply_edits_to_state,
    atomic_write_json,
    param_error_summary,
)
from bench.goal_parser import parse_goal_script  # noqa: E402
from bench.param_error import improvement_ratio, param_errors  # noqa: E402


AMENDED_FORMULA = "amendment-1"
PRE_AMENDMENT_FORMULA = "pre-amendment"


def _errors_for(goal_state, start_state, edits, task_family):
    final_state = apply_edits_to_state(start_state, edits)
    start_errors = param_errors(goal_state, start_state)
    final_errors = param_errors(goal_state, final_state)
    start_summary = param_error_summary(start_errors, task_family)
    final_summary = param_error_summary(final_errors, task_family)
    return start_errors, final_errors, start_summary, final_summary


def recompute_record(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Return an updated copy of one instance record, or None if not possible."""
    source = record.get("source") or {}
    instance_dir = source.get("instance_dir_path")
    best_edits = record.get("best_edits")
    if not instance_dir or best_edits is None:
        return None
    directory = Path(instance_dir)
    if not (directory / "goal.py").is_file():
        return None
    start_path = directory / "start.py"
    persisted_state = record.get("start_state")
    start_hash = None
    if start_path.is_file():
        # start.py is the authoritative ground truth. A cached start_state is
        # only a convenience copy; if it disagrees the record is refused.
        start_text = start_path.read_text(encoding="utf-8")
        start_state = parse_goal_script(start_text)
        start_hash = hashlib.sha256(start_text.encode("utf-8")).hexdigest()
        if isinstance(persisted_state, dict) and persisted_state != start_state:
            print(
                "recompute: refusing %s: persisted start_state differs from start.py"
                % record.get("instance_id"),
                file=sys.stderr,
            )
            return None
    elif isinstance(persisted_state, dict):
        start_state = persisted_state
    else:
        return None
    goal_state = parse_goal_script((directory / "goal.py").read_text(encoding="utf-8"))
    task_family = record.get("task_family") or "placement"
    start_errors, final_errors, start_summary, final_summary = _errors_for(
        goal_state, start_state, best_edits, task_family
    )
    start_total = start_summary["total"]
    if not start_errors.is_valid or start_errors.missing or not math.isfinite(start_total):
        return None  # never publish a ratio from an invalid start state
    updated = dict(record)
    updated["start_state"] = start_state
    if start_hash is not None:
        updated["start_state_sha256"] = start_hash
    else:
        updated.pop("start_state_sha256", None)
    updated["param_errors"] = {"start": start_summary, "final": final_summary}
    updated["improvement_ratio"] = improvement_ratio(start_total, final_summary["total"])
    updated["success"] = bool(final_errors.is_valid and updated["improvement_ratio"] < 1.0)
    system = record.get("system")
    per_system: Dict[str, Any] = {}
    for name, row in (record.get("per_system") or {}).items():
        row = dict(row)
        if name == system:
            row_edits = list(best_edits)
            row_ratio = updated["improvement_ratio"]
            row_success = updated["success"]
            row_final = final_summary["total"]
        elif row.get("best_edits") is not None:
            row_edits = list(row["best_edits"])
            r_start, r_final, r_start_sum, r_final_sum = _errors_for(
                goal_state, start_state, row_edits, task_family
            )
            if not r_start.is_valid or r_start.missing or not math.isfinite(r_start_sum["total"]):
                row["metric_formula"] = PRE_AMENDMENT_FORMULA
                per_system[name] = row
                continue
            row_ratio = improvement_ratio(r_start_sum["total"], r_final_sum["total"])
            row_success = bool(r_final.is_valid and row_ratio < 1.0)
            row_final = r_final_sum["total"]
        else:
            # No edits saved (pre-amendment merge): never leave old-formula
            # numbers unlabelled next to amended ones.
            row["metric_formula"] = PRE_AMENDMENT_FORMULA
            per_system[name] = row
            continue
        row["improvement_ratio"] = row_ratio
        row["success"] = row_success
        row["final_param_error"] = row_final
        row["best_edits"] = row_edits
        row["metric_formula"] = AMENDED_FORMULA
        per_system[name] = row
    if per_system:
        updated["per_system"] = per_system
    return updated


def recompute_results(results_dir: Any) -> Dict[str, int]:
    """Recompute every instance record in place; returns a counts dict."""
    root = Path(results_dir)
    instances_dir = root / INSTANCES_DIR
    counts = {"updated": 0, "skipped": 0, "failed": 0}
    for path in sorted(instances_dir.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            counts["failed"] += 1
            continue
        updated = recompute_record(record)
        if updated is None:
            counts["skipped"] += 1
            continue
        atomic_write_json(path, updated)
        counts["updated"] += 1
    return counts


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Recompute B2/B3 from saved results")
    parser.add_argument("results_dir")
    args = parser.parse_args(argv)
    counts = recompute_results(args.results_dir)
    print("recomputed: %r" % (counts,))
    return 0


if __name__ == "__main__":
    sys.exit(main())
