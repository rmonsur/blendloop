"""Summarize bench/manual_baseline/results.jsonl as PROTOCOL.md specifies.

    .venv/bin/python bench/manual_baseline/summarize.py
"""

import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results.jsonl"
LOOP_BUDGET_S = 60.0


def load(path=RESULTS):
    lines = [line for line in path.read_text().splitlines() if line.strip()] if path.exists() else []
    return [json.loads(line) for line in lines]


def matched(record):
    if "matched_blendloop" in record:
        return bool(record["matched_blendloop"])
    you, loop = record.get("ratio"), record.get("blendloop_recorded", {}).get("ratio")
    return you is not None and loop is not None and you <= loop


def arm(record):
    return "B_guard_tower_blender" if record.get("task") == "guard_tower" else "A_voxel_browser"


def summarize(records):
    out = {}
    for name in sorted({arm(r) for r in records}):
        rows = [r for r in records if arm(r) == name]
        times = [float(r["elapsed_s"]) for r in rows]
        median = statistics.median(times)
        out[name] = {
            "n": len(rows),
            "people": sorted({r.get("person", "builder") for r in rows}),
            "median_human_s": round(median, 1),
            "matched_or_beat_blendloop": sum(1 for r in rows if matched(r)),
            "time_saved_s_vs_60s_loop": round(max(0.0, median - LOOP_BUDGET_S), 1),
        }
    return out


def main():
    summary = summarize(load())
    print(json.dumps(summary, indent=2, sort_keys=True) if summary else "no manual attempts recorded yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
