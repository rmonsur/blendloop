"""Manual-baseline summary follows PROTOCOL.md."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bench" / "manual_baseline"))

import summarize  # noqa: E402


def test_summary_splits_arms_and_reports_time_saved_against_60s():
    records = [
        {"variant": "variant_01", "elapsed_s": 90.0, "ratio": 0.8, "blendloop_recorded": {"ratio": 1.1}},
        {"variant": "variant_02", "elapsed_s": 30.0, "ratio": 0.95, "blendloop_recorded": {"ratio": 0.9}},
        {"variant": "variant_03", "elapsed_s": 150.0, "ratio": 0.5, "blendloop_recorded": {"ratio": 0.6}},
        {"task": "guard_tower", "elapsed_s": 400.0, "matched_blendloop": True, "person": "builder"},
    ]
    out = summarize.summarize(records)
    a = out["A_voxel_browser"]
    assert a["n"] == 3 and a["median_human_s"] == 90.0
    assert a["matched_or_beat_blendloop"] == 2
    assert a["time_saved_s_vs_60s_loop"] == 30.0
    assert out["B_guard_tower_blender"]["time_saved_s_vs_60s_loop"] == 340.0


def test_no_time_saved_when_humans_are_faster_than_the_loop():
    out = summarize.summarize([{"variant": "v", "elapsed_s": 20.0, "ratio": 1.0, "blendloop_recorded": {"ratio": 1.0}}])
    assert out["A_voxel_browser"]["time_saved_s_vs_60s_loop"] == 0.0
