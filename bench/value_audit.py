"""User-value audit of the committed benchmark runs (post-hoc, no API key, no Blender).

Answers the question a user asks before adopting BlendLoop: "if I press Run,
what happens to my scene, what does it cost, and how often does it make things
worse?" Every number is recomputed from bench/results/instances/*.json; nothing
is re-run. This analysis was written after the pre-registered freeze, so it is
reported as descriptive, not as a hypothesis test.

Outcome classes use the hidden 3D parameter error (BlenderGym goal scripts the
loop never sees): improved if final < start, unchanged if equal, worse if
final > start. The pixel score V is what the loop optimises and what the user
sees in Before/After.

Usage:
    .venv/bin/python bench/value_audit.py [--out bench/results/value_audit.json]
"""

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO = Path(__file__).resolve().parents[1]
INSTANCES_DIR = REPO / "bench" / "results" / "instances"
DEFAULT_OUT = REPO / "bench" / "results" / "value_audit.json"
SYSTEMS = ("S2b", "S1")
MAIN_FAMILIES = ("lighting", "placement")
RATIO_EPS = 1e-9
ROUND_DIGITS = 4


def classify(ratio: float) -> str:
    if ratio < 1.0 - RATIO_EPS:
        return "improved"
    if ratio > 1.0 + RATIO_EPS:
        return "worse"
    return "unchanged"


def load_instances(instances_dir: Path) -> List[Dict[str, Any]]:
    return [json.loads(path.read_text()) for path in sorted(instances_dir.glob("*.json"))]


def _median(values: List[float]):
    return round(statistics.median(values), ROUND_DIGITS) if values else None


def system_rows(instances: List[Dict[str, Any]], system: str) -> List[Dict[str, Any]]:
    rows = []
    for inst in instances:
        if inst["task_family"] not in MAIN_FAMILIES:
            continue
        entry = (inst.get("per_system") or {}).get(system)
        if not entry or entry.get("improvement_ratio") is None:
            continue
        row = {
            "instance_id": inst["instance_id"],
            "family": inst["task_family"],
            "ratio": float(entry["improvement_ratio"]),
            "usd": float(entry.get("est_usd_total") or 0.0),
            "outcome": classify(float(entry["improvement_ratio"])),
        }
        if system == "S2b":
            row["pixel_v_start"] = float(inst["start_v"])
            row["pixel_v_final"] = float(inst["final"]["V"])
            row["rounds"] = int(inst["final"].get("rounds_completed") or len(inst["rounds"]))
        rows.append(row)
    return rows


def summarize_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts = {name: sum(1 for r in rows if r["outcome"] == name) for name in ("improved", "unchanged", "worse")}
    removed = [1.0 - r["ratio"] for r in rows if r["outcome"] == "improved"]
    usd = [r["usd"] for r in rows]
    out = {
        "n": len(rows),
        "outcomes_3d": counts,
        "median_share_of_3d_error_removed_when_improved": _median(removed),
        "usd_total": round(sum(usd), ROUND_DIGITS),
        "usd_per_run_mean": round(sum(usd) / len(usd), ROUND_DIGITS) if usd else None,
        "usd_per_improved_task": round(sum(usd) / counts["improved"], ROUND_DIGITS) if counts["improved"] else None,
        "by_family": {},
    }
    for family in MAIN_FAMILIES:
        fam = [r for r in rows if r["family"] == family]
        out["by_family"][family] = {
            name: sum(1 for r in fam if r["outcome"] == name) for name in ("improved", "unchanged", "worse")
        }
    if rows and "pixel_v_start" in rows[0]:
        pixel_better = [r for r in rows if r["pixel_v_final"] < r["pixel_v_start"] - RATIO_EPS]
        out["pixel_v_improved"] = len(pixel_better)
        out["pixel_v_never_worse"] = all(r["pixel_v_final"] <= r["pixel_v_start"] + RATIO_EPS for r in rows)
        out["pixel_better_but_3d_worse"] = sum(1 for r in pixel_better if r["outcome"] == "worse")
        out["median_rounds"] = _median([float(r["rounds"]) for r in rows])
    return out


def build_audit(instances: List[Dict[str, Any]]) -> Dict[str, Any]:
    audit = {
        "label": "post-hoc descriptive audit (not pre-registered)",
        "source": "bench/results/instances/*.json",
        "families": list(MAIN_FAMILIES),
        "systems": {},
    }
    for system in SYSTEMS:
        rows = system_rows(instances, system)
        audit["systems"][system] = dict(summarize_rows(rows), instances=rows)
    s2b, s1 = audit["systems"]["S2b"], audit["systems"]["S1"]
    if s2b["usd_per_improved_task"] and s1["usd_per_improved_task"]:
        audit["cost_ratio_s1_over_s2b_per_improved_task"] = round(
            s1["usd_per_improved_task"] / s2b["usd_per_improved_task"], 2
        )
    return audit


def print_report(audit: Dict[str, Any]) -> None:
    for system, data in audit["systems"].items():
        c = data["outcomes_3d"]
        print("%s n=%d  3D improved %d / unchanged %d / worse %d  median error removed when improved %s" % (
            system, data["n"], c["improved"], c["unchanged"], c["worse"],
            data["median_share_of_3d_error_removed_when_improved"]))
        print("    cost total $%.2f  per run $%.4f  per improved task $%.4f" % (
            data["usd_total"], data["usd_per_run_mean"], data["usd_per_improved_task"]))
        if "pixel_v_improved" in data:
            print("    pixel V improved %d/%d, never worse: %s, pixel better but 3D worse: %d, median rounds %s" % (
                data["pixel_v_improved"], data["n"], data["pixel_v_never_worse"],
                data["pixel_better_but_3d_worse"], data["median_rounds"]))
    print("cost ratio S1/S2b per improved task: %s" % audit.get("cost_ratio_s1_over_s2b_per_improved_task"))


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description="BlendLoop user-value audit")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    audit = build_audit(load_instances(INSTANCES_DIR))
    Path(args.out).write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    print_report(audit)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
