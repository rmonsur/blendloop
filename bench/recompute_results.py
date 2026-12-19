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
import json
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


def recompute_record(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Return an updated copy of one instance record, or None if not possible."""
    source = record.get("source") or {}
    instance_dir = source.get("instance_dir_path")
    best_edits = record.get("best_edits")
    if not instance_dir or best_edits is None:
        return None
    directory = Path(instance_dir)
    if not (directory / "start.py").is_file() or not (directory / "goal.py").is_file():
        return None
    start_state = parse_goal_script((directory / "start.py").read_text(encoding="utf-8"))
    goal_state = parse_goal_script((directory / "goal.py").read_text(encoding="utf-8"))
    final_state = apply_edits_to_state(start_state, best_edits)
    task_family = record.get("task_family") or "placement"
    start_errors = param_errors(goal_state, start_state)
    final_errors = param_errors(goal_state, final_state)
    updated = dict(record)
    updated["param_errors"] = {
        "start": param_error_summary(start_errors, task_family),
        "final": param_error_summary(final_errors, task_family),
    }
    updated["improvement_ratio"] = improvement_ratio(
        updated["param_errors"]["start"]["total"], updated["param_errors"]["final"]["total"]
    )
    updated["success"] = bool(final_errors.is_valid and updated["improvement_ratio"] < 1.0)
    system = record.get("system")
    per_system = dict(record.get("per_system") or {})
    if system in per_system:
        row = dict(per_system[system])
        row["improvement_ratio"] = updated["improvement_ratio"]
        row["success"] = updated["success"]
        row["final_param_error"] = updated["param_errors"]["final"]["total"]
        row["best_edits"] = list(best_edits)
        per_system[system] = row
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
