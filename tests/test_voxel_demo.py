"""TDD tests for the voxel diorama demo's pure helpers (no bpy)."""

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo" / "voxel_diorama"))

import demo_metrics
import goal
import scene_spec


def test_specs_are_valid_and_share_names():
    for spec in (scene_spec.START_SPEC, scene_spec.GOAL_SPEC):
        scene_spec.validate_spec(spec)
    start = scene_spec.state_of(scene_spec.START_SPEC)
    goal = scene_spec.state_of(scene_spec.GOAL_SPEC)
    assert set(start["objects"]) == set(goal["objects"])
    assert set(start["lights"]) == set(goal["lights"])
    assert "Camera" not in start["objects"]  # cameras are never transform targets


def test_goal_actually_differs_from_start():
    start = scene_spec.state_of(scene_spec.START_SPEC)
    goal = scene_spec.state_of(scene_spec.GOAL_SPEC)
    moved = [name for name in start["objects"] if start["objects"][name] != goal["objects"][name]]
    lit = [name for name in start["lights"] if start["lights"][name] != goal["lights"][name]]
    assert len(moved) >= 3, moved
    assert len(lit) >= 2, lit


def test_state_of_strips_blocks_and_keeps_editable_fields():
    state = scene_spec.state_of(scene_spec.START_SPEC)
    for entry in state["objects"].values():
        assert set(entry) == {"location", "rotation_euler_deg"}
    for entry in state["lights"].values():
        assert set(entry) == {"location", "rotation_euler_deg", "color", "energy"}


def test_param_errors_hand_worked_example():
    goal = {
        "objects": {
            "A": {"location": (0.0, 0.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 0.0)},
            "B": {"location": (2.0, 0.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 350.0)},
        },
        "lights": {
            "Key": {"location": (0, 0, 5), "rotation_euler_deg": (0, 0, 0), "color": (1.0, 1.0, 1.0), "energy": 400.0},
            "Fill": {"location": (0, 0, 5), "rotation_euler_deg": (0, 0, 0), "color": (1.0, 1.0, 1.0), "energy": 0.0},
        },
    }
    final = {
        "objects": {
            "A": {"location": (1.0, 1.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 90.0)},
            "B": {"location": (2.0, 0.0, 0.0), "rotation_euler_deg": (0.0, 0.0, 10.0)},
        },
        "lights": {
            "Key": {"location": (0, 0, 5), "rotation_euler_deg": (0, 0, 0), "color": (1.0, 0.5, 0.25), "energy": 400.0},
            "Fill": {"location": (0, 0, 5), "rotation_euler_deg": (0, 0, 0), "color": (1.0, 1.0, 1.0), "energy": 40.0},
        },
    }
    errors = demo_metrics.param_errors(goal, final)
    # A moved sqrt(2); B unchanged -> mean position error sqrt(2)/2
    assert errors["position_error_m"] == pytest.approx(math.sqrt(2) / 2)
    # rotations averaged per axis then per object: A -> 30, B -> 6.67 -> mean 18.33
    assert errors["rotation_error_deg"] == pytest.approx((30.0 + 20.0 / 3.0) / 2.0)
    # colour: Key off by sqrt(0.25+0.5625)=0.9014, Fill exact -> mean 0.4507
    assert errors["color_rgb_distance"] == pytest.approx(math.sqrt(0.8125) / 2)
    # energy: Fill is 40 off the goal 0; denominator is the brightest goal light (400) -> 10%
    assert errors["energy_rel_pct"] == pytest.approx(10.0 / 2)


def test_energy_error_uses_brightest_goal_light_not_per_light_goal():
    goal = {
        "objects": {},
        "lights": {
            "Off": {"location": (0, 0, 0), "rotation_euler_deg": (0, 0, 0), "color": (1, 1, 1), "energy": 0.0},
            "Big": {"location": (0, 0, 0), "rotation_euler_deg": (0, 0, 0), "color": (1, 1, 1), "energy": 1000.0},
        },
    }
    final = {
        "objects": {},
        "lights": {
            "Off": {"location": (0, 0, 0), "rotation_euler_deg": (0, 0, 0), "color": (1, 1, 1), "energy": 10.0},
            "Big": {"location": (0, 0, 0), "rotation_euler_deg": (0, 0, 0), "color": (1, 1, 1), "energy": 1000.0},
        },
    }
    errors = demo_metrics.param_errors(goal, final)
    # 10 W off a 0 W goal reads as 1% of the 1000 W reference; averaged with Big's 0% -> 0.5%
    assert errors["energy_rel_pct"] == pytest.approx(0.5)


def test_aggregate_improvement_ratio_and_success():
    goal = scene_spec.state_of(scene_spec.GOAL_SPEC)
    start = scene_spec.state_of(scene_spec.START_SPEC)
    start_errors = demo_metrics.param_errors(goal, start)
    identical = demo_metrics.param_errors(goal, dict(goal))
    assert demo_metrics.aggregate_error(identical) == 0.0
    ratio = demo_metrics.improvement_ratio(start_errors, identical)
    assert ratio == 0.0
    assert demo_metrics.success(start_errors, identical) is True
    # a state worse than start must not be a success
    worse = {
        "objects": {name: {"location": (99.0, 99.0, 99.0), "rotation_euler_deg": (0, 0, 0)} for name in goal["objects"]},
        "lights": goal["lights"],
    }
    worse_errors = demo_metrics.param_errors(goal, worse)
    assert demo_metrics.improvement_ratio(start_errors, worse_errors) > 1.0
    assert demo_metrics.success(start_errors, worse_errors) is False


def test_build_instance_record_matches_demo_schema():
    from types import SimpleNamespace

    rounds = [
        {
            "round_idx": 0,
                "requested_model": "auto",
                "served_model": "deepseek-v4p1-flash-1214-ultrafast",
                "ttft_ms": 410.0,
                "tps": 900.0,
                "prompt_tokens": 9000,
                "cached_tokens": 6000,
                "cache_hit_pct": 66.7,
                "completion_tokens": 300,
                "est_usd": 0.002,
                "render_ms": 250.0,
                "polish_ms": 900.0,
                "V_before_polish": 0.5,
                "V_after_polish": 0.4,
                "invalid_json_count": 0,
                "v_score": 0.4,
                "dsl": {"candidates": [{"edits": [], "rationale": "r"}]},
                "candidate_render": "rounds/r0_candidate.png",
                "heatmap": "rounds/r0_heatmap.png",
            },
        ]
    loop_result = SimpleNamespace(
        rounds=tuple(rounds),
        best_v=0.4,
        start_v=0.9,
        stop_reason="budget",
        rounds_completed=1,
        est_usd_total=0.002,
        model_mix={"deepseek-v4p1-flash-1214-ultrafast": 1},
        prefix_hash="abc",
        to_instance_fields=lambda: {"rounds": list(rounds), "final": {"V": 0.4, "est_usd_total": 0.002, "model_mix": {"deepseek-v4p1-flash-1214-ultrafast": 1}, "rounds_completed": 1}},
    )
    record = demo_metrics.build_instance_record(
        loop_result=loop_result,
        start_errors={"position_error_m": 1.5, "rotation_error_deg": 40.0, "color_rgb_distance": 0.2, "energy_rel_pct": 30.0},
        final_errors={"position_error_m": 0.2, "rotation_error_deg": 8.0, "color_rgb_distance": 0.05, "energy_rel_pct": 5.0},
        images={"start": "start.png", "reference": "reference.png", "final": "final.png"},
        meta={"budget_s": 60, "blender_version": "5.3.1", "wall_clock_s": 61.2},
    )
    assert record["instance_id"] == "voxel_diorama"
    assert record["task_family"] == "demo"
    assert record["system"] == "BlendLoop demo"
    assert record["success"] is True
    assert record["improvement_ratio"] < 1.0
    assert record["param_errors"]["start"]["position_error_m"] == 1.5
    assert record["param_errors"]["final"]["position_error_m"] == 0.2
    assert record["rounds"][0]["served_model"] == "deepseek-v4p1-flash-1214-ultrafast"
    assert record["images"] == {"start": "start.png", "reference": "reference.png", "final": "final.png"}
    assert record["demo"]["budget_s"] == 60

    summary = demo_metrics.build_summary([record])
    assert summary["instance_ids"] == ["voxel_diorama"]
    assert summary["n_instances"] == 1
    assert summary["improvement_ratio"] == record["improvement_ratio"]
    assert summary["success"] is True


def test_state_from_snapshot_dict_converts_lists_to_keyed_state():
    snapshot_dict = {
        "objects": [
            {"name": "House", "location": [1, 2, 3], "rotation_euler_deg": [0, 0, 15], "scale": [1, 1, 1]},
        ],
        "lights": [
            {"name": "KeyLight", "location": [8, -7, 9], "rotation_euler_deg": [50, 0, 30], "color": [1.0, 0.5, 0.25], "energy": 3600.0},
        ],
    }
    state = demo_metrics.state_from_snapshot_dict(snapshot_dict)
    assert state["objects"]["House"]["location"] == (1.0, 2.0, 3.0)
    assert state["objects"]["House"]["rotation_euler_deg"] == (0.0, 0.0, 15.0)
    assert state["lights"]["KeyLight"]["energy"] == 3600.0
    assert state["lights"]["KeyLight"]["color"] == (1.0, 0.5, 0.25)
    goal = scene_spec.state_of(scene_spec.GOAL_SPEC)
    assert demo_metrics.param_errors(goal, goal)["position_error_m"] == 0.0


def test_goal_module_exposes_hidden_goal_state():
    assert goal.GOAL_SPEC is scene_spec.GOAL_SPEC
    assert goal.goal_state() == scene_spec.state_of(scene_spec.GOAL_SPEC)
    assert goal.start_state() == scene_spec.state_of(scene_spec.START_SPEC)
    assert goal.goal_state() != goal.start_state()
