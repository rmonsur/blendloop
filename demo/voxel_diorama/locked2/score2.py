"""Stage 3 (plain Python): score every locked2 two-view variant against its hidden goal.

    python demo/voxel_diorama/locked/score.py [--out <dir>]

Uses only the scoring rules recorded in goals/LOCK.json. Every variant in the
lock is listed in out/summary.json, including variants not run or failed.
"""

import argparse
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional

import lockcheck2 as lockcheck

HERE = os.path.dirname(os.path.abspath(__file__))
MOVED_WRONGLY_M = 0.1
DEGREES_IN_CIRCLE = 360.0


def _load(path: str) -> Optional[Dict[str, Any]]:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _yaw_error(a: float, b: float) -> float:
    diff = abs(a - b) % DEGREES_IN_CIRCLE
    return min(diff, DEGREES_IN_CIRCLE - diff)


def _position_errors(goal_objects, state) -> Dict[str, float]:
    return {
        name: math.dist(entry["location"], state["objects"][name]["location"])
        for name, entry in goal_objects.items()
    }


def score_variant(goal, start_state, final_state, hit_radius_m, yaw_hit_deg) -> Dict[str, Any]:
    objects = goal["objects"]
    start_err = _position_errors(objects, start_state)
    final_err = _position_errors(objects, final_state)
    start_mean = sum(start_err.values()) / len(start_err)
    final_mean = sum(final_err.values()) / len(final_err)
    house_goal_yaw = objects["House"]["rotation_euler_deg"][2]
    house_final_yaw = final_state["objects"]["House"]["rotation_euler_deg"][2]
    house_yaw_error = _yaw_error(house_goal_yaw, house_final_yaw)
    moved_wrongly = sorted(
        name for name in objects
        if name not in goal["moved"]
        and math.dist(start_state["objects"][name]["location"], final_state["objects"][name]["location"]) > MOVED_WRONGLY_M
    )
    ratio = final_mean / start_mean if start_mean > 0 else None
    return {
        "mean_position_error_m": {"start": round(start_mean, 4), "final": round(final_mean, 4)},
        "ratio": round(ratio, 4) if ratio is not None else None,
        "success": ratio is not None and ratio < 1.0,
        "objects_within_hit_radius": {
            "start": sum(1 for v in start_err.values() if v <= hit_radius_m),
            "final": sum(1 for v in final_err.values() if v <= hit_radius_m),
            "of": len(objects),
        },
        "moved_objects": {
            name: {"start_m": round(start_err[name], 3), "final_m": round(final_err[name], 3)}
            for name in goal["moved"]
        },
        "house_yaw_error_deg": round(house_yaw_error, 2),
        "house_yaw_matched": house_yaw_error <= yaw_hit_deg,
        "moved_wrongly": moved_wrongly,
    }


def score_all(out_dir: str) -> Dict[str, Any]:
    lock = _load(lockcheck.LOCK_PATH)
    rows: List[Dict[str, Any]] = []
    for variant_id in sorted(lock["variants"]):
        row: Dict[str, Any] = {"variant": variant_id}
        variant_dir = os.path.join(out_dir, variant_id)
        try:
            locked = lockcheck.verified_variant(variant_id)
        except lockcheck.LockError as exc:
            rows.append(dict(row, status="unlocked", error=str(exc)))
            continue
        meta = _load(os.path.join(variant_dir, "reference_meta.json"))
        start = _load(os.path.join(variant_dir, "start_state.json"))
        final = _load(os.path.join(variant_dir, "final_state.json"))
        loop = _load(os.path.join(variant_dir, "loop.json"))
        if not (meta and start and final and loop):
            rows.append(dict(row, status="not run"))
            continue
        if meta.get("goal_sha256") != locked["goal_sha256"] or not meta.get("locked"):
            rows.append(dict(row, status="invalid", error="reference was not rendered from the locked goal"))
            continue
        scores = score_variant(locked["goal"], start, final, lock["hit_radius_m"], lock["yaw_hit_deg"])
        result = dict(
            row, status="scored", goal_sha256=locked["goal_sha256"], lock_commit=locked["lock_commit"],
            scores=scores, rounds_completed=loop.get("rounds_completed"),
            stop_reason=loop.get("stop_reason"), model_mix=loop.get("model_mix"),
            est_usd_total=loop.get("est_usd_total"), best_edits=loop.get("best_edits"),
            two_view=loop.get("two_view", True),
        )
        with open(os.path.join(variant_dir, "result.json"), "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, sort_keys=True)
        rows.append(result)
    scored = [r for r in rows if r["status"] == "scored"]
    return {
        "lock_created_utc": lock["created_utc"],
        "seed": lock["seed"],
        "scoring": lock["scoring"],
        "n_locked": len(rows),
        "n_scored": len(scored),
        "n_success": sum(1 for r in scored if r["scores"]["success"]),
        "variants": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=os.path.join(HERE, "out"))
    args = parser.parse_args()
    summary = score_all(os.path.abspath(args.out))
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True)
    for row in summary["variants"]:
        detail = row.get("scores", {}).get("ratio", row.get("error", ""))
        print("%-12s %-9s %s" % (row["variant"], row["status"], detail))
    print("scored %d/%d, success %d" % (summary["n_scored"], summary["n_locked"], summary["n_success"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
