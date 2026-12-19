"""Tests for the pure helpers in bench/run_loop.py (no bpy required)."""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench import run_loop  # noqa: E402


def test_parse_args_defaults_and_overrides():
    args = run_loop.parse_args(["--system", "S2b", "--instances", "placement11,lighting8"])
    assert args.system == "S2b"
    assert args.instances == "placement11,lighting8"
    assert args.budget == 60.0
    assert args.force is False
    assert args.no_polish is False
    assert args.results_dir == "bench/results"
    assert args.reference_camera == "render1.png"


def test_parse_args_rejects_unknown_system():
    with pytest.raises(SystemExit):
        run_loop.parse_args(["--system", "S9", "--instances", "placement11"])


def test_system_settings_models_and_polish():
    args = run_loop.parse_args(["--system", "S2a", "--instances", "placement11"])
    assert run_loop.system_settings("S2a", args) == {"model": "auto", "polish": False}
    assert run_loop.system_settings("S2b", args) == {"model": "auto", "polish": True}
    assert run_loop.system_settings("S3", args) == {
        "model": "deepseek-v4p1-flash-1214", "polish": True}
    assert run_loop.system_settings("S4", args) == {
        "model": "deepseek-v4p1-flash-1214-ultrafast", "polish": True}
    override = run_loop.parse_args([
        "--system", "S2b", "--instances", "placement11", "--model", "glm-5p3-flash", "--no-polish"])
    assert run_loop.system_settings("S2b", override) == {"model": "glm-5p3-flash", "polish": False}


def test_resolve_instances_from_comma_list_and_file(tmp_path):
    bench_data = tmp_path / "bench_data"
    for name in ("placement11", "lighting8"):
        (bench_data / name).mkdir(parents=True)
        (bench_data / name / "blender_file.blend").write_text("")
    assert run_loop.resolve_instances("placement11, lighting8", bench_data) == ["placement11", "lighting8"]
    spec = tmp_path / "list.txt"
    spec.write_text("# comment\nplacement11\n\nlighting8\n")
    assert run_loop.resolve_instances("@" + str(spec), bench_data) == ["placement11", "lighting8"]
    with pytest.raises(ValueError):
        run_loop.resolve_instances("placement99", bench_data)


def test_race_series_point_and_block():
    assert run_loop.race_series_point(12.3456, 0.1234567) == [12.346, 0.123457]
    block = run_loop.build_race_block("S3", "model-a", 60, 4, [[0.0, 1.0], [60.0, 0.4]])
    assert block == {"budget_s": 60.0, "S3": {"model": "model-a", "rounds": 4,
                                              "series": [[0.0, 1.0], [60.0, 0.4]]}}
    merged = run_loop.build_race_block(
        "S4", "model-b", 60, 9, [[0.0, 1.0], [60.0, 0.2]], existing=block)
    assert set(merged) == {"budget_s", "S3", "S4"}
    assert merged["S3"]["rounds"] == 4
    assert merged["S4"]["rounds"] == 9


def _record(system="S2b", ratio=0.3, success=True, usd=0.03):
    return {
        "instance_id": "placement_0011",
        "system": system,
        "improvement_ratio": ratio,
        "success": success,
        "final": {"est_usd_total": usd},
        "b1": None,
        "per_system": {},
    }


def test_plan_instance_write_new_merge_skip(tmp_path):
    results_dir = tmp_path / "results"
    path = results_dir / "instances" / "placement_0011.json"
    path.parent.mkdir(parents=True)

    action, payload = run_loop.plan_instance_write(results_dir, _record("S2b"), "S2b", force=False)
    assert action == "write" and payload["system"] == "S2b"

    path.write_text(json.dumps(_record("S2b", ratio=0.3)))
    action, payload = run_loop.plan_instance_write(results_dir, _record("S2b"), "S2b", force=False)
    assert action == "skip"
    action, payload = run_loop.plan_instance_write(results_dir, _record("S2b", ratio=0.1), "S2b", force=True)
    assert action == "write" and payload["improvement_ratio"] == pytest.approx(0.1)

    ablation = _record("S2a", ratio=0.5, usd=0.02)
    action, payload = run_loop.plan_instance_write(results_dir, ablation, "S2a", force=False)
    assert action == "merge"
    assert payload["system"] == "S2b"
    assert payload["improvement_ratio"] == pytest.approx(0.3)
    assert payload["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.5)
    assert payload["per_system"]["S2b"]["improvement_ratio"] == pytest.approx(0.3)


def test_plan_instance_write_merges_race_systems(tmp_path):
    results_dir = tmp_path / "results"
    path = results_dir / "instances" / "placement_0011.json"
    path.parent.mkdir(parents=True)
    s3 = _record("S3")
    s3["race"] = run_loop.build_race_block("S3", "model-a", 60, 4, [[0.0, 1.0], [60.0, 0.4]])
    path.write_text(json.dumps(s3))

    s4 = _record("S4")
    s4["race"] = run_loop.build_race_block("S4", "model-b", 60, 9, [[0.0, 1.0], [60.0, 0.2]])
    action, payload = run_loop.plan_instance_write(results_dir, s4, "S4", force=False)
    assert action == "merge"
    assert payload["system"] == "S3"
    assert payload["race"]["S3"]["rounds"] == 4
    assert payload["race"]["S4"]["rounds"] == 9
    assert payload["race"]["S4"]["model"] == "model-b"
