"""Tests for bench/param_error.py (B2 3D parameter error, B3 improvement ratio).

Expected values are hand-worked from the formulas:
  position error (m)  = Euclidean distance between location vectors
  rotation error (deg)= angle between orientations R_goal^T R_final
  color RGB distance  = Euclidean distance between RGB triples
  energy relative %   = |final - goal| / max(|goal|, eps) * 100
  shape-key error     = |final - goal|
  improvement_ratio   = error(final) / error(start); < 1.0 means success
"""

import math
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench.goal_parser import parse_goal_script  # noqa: E402
from bench.param_error import (  # noqa: E402
    ENERGY_REL_ERROR_CAP_PCT,
    MISSING_PARAMETER_PENALTY,
    ParamErrors,
    improvement_ratio,
    param_errors,
)

REAL_PLACEMENT_GOAL = REPO_ROOT / "BlenderGym-Open" / "bench_data" / "placement1" / "goal.py"


def state(objects=None, lights=None, shape_keys=None):
    return {
        "objects": objects or {},
        "lights": lights or {},
        "shape_keys": shape_keys or {},
    }


def test_identical_states_have_zero_error():
    s = state(
        objects={"Chair.001": {"location": [0.5, -0.25, 0.0], "rotation_euler_deg": [0, 0, 35]}},
        lights={"Key": {"color": [1.0, 0.8, 0.6], "energy": 850.0,
                        "location": [2.0, -3.0, 4.0], "rotation_euler_deg": [50, 0, 30]}},
        shape_keys={"Smile": 0.65},
    )
    errors = param_errors(s, s)
    assert errors.placement_position_m == {"Chair.001": 0.0}
    assert errors.placement_rotation_deg == {"Chair.001": 0.0}
    assert errors.light_color_rgb_distance == {"Key": 0.0}
    assert errors.light_energy_rel_pct == {"Key": 0.0}
    assert errors.light_position_m == {"Key": 0.0}
    assert errors.light_rotation_deg == {"Key": 0.0}
    assert errors.shape_key_abs == {"Smile": 0.0}
    assert errors.total == 0.0
    assert errors.missing == ()
    assert errors.is_valid is True


def test_placement_position_error_is_euclidean_distance():
    goal = state(objects={"A": {"location": [0.0, 0.0, 0.0]}, "B": {"location": [1.0, 1.0, 1.0]}})
    final = state(objects={"A": {"location": [3.0, 4.0, 0.0]}, "B": {"location": [1.0, 1.0, 1.0]}})
    errors = param_errors(goal, final)
    assert errors.placement_position_m["A"] == pytest.approx(5.0)
    assert errors.placement_position_m["B"] == pytest.approx(0.0)


def test_placement_rotation_error_is_angle_between_orientations():
    cases = [
        ([0.0, 0.0, 0.0], [0.0, 0.0, 90.0], 90.0),
        ([0.0, 0.0, 0.0], [0.0, 0.0, 180.0], 180.0),
        ([0.0, 0.0, 30.0], [0.0, 0.0, 60.0], 30.0),
        ([0.0, 0.0, 350.0], [0.0, 0.0, 10.0], 20.0),
    ]
    for goal_rot, final_rot, expected in cases:
        goal = state(objects={"Chair": {"location": [0, 0, 0], "rotation_euler_deg": goal_rot}})
        final = state(objects={"Chair": {"location": [0, 0, 0], "rotation_euler_deg": final_rot}})
        errors = param_errors(goal, final)
        assert errors.placement_rotation_deg["Chair"] == pytest.approx(expected, abs=1e-6)


def test_light_color_rgb_distance():
    goal = state(lights={"L": {"color": [1.0, 0.0, 0.0]}, "M": {"color": [0.5, 0.5, 0.5]}})
    final = state(lights={"L": {"color": [0.0, 1.0, 0.0]}, "M": {"color": [0.5, 0.5, 0.5]}})
    errors = param_errors(goal, final)
    assert errors.light_color_rgb_distance["L"] == pytest.approx(math.sqrt(2.0))
    assert errors.light_color_rgb_distance["M"] == pytest.approx(0.0)


def test_light_energy_relative_error_percent():
    goal = state(lights={"L": {"energy": 100.0}, "M": {"energy": 200.0}, "Z": {"energy": 0.0}})
    final = state(lights={"L": {"energy": 110.0}, "M": {"energy": 150.0}, "Z": {"energy": 0.0}})
    errors = param_errors(goal, final)
    # normalized against the brightest goal light (200 W): 10/200, 50/200, 0
    assert errors.light_energy_rel_pct["L"] == pytest.approx(5.0)
    assert errors.light_energy_rel_pct["M"] == pytest.approx(25.0)
    assert errors.light_energy_rel_pct["Z"] == pytest.approx(0.0)


def test_zero_goal_energy_lights_are_scored_against_brightest_goal_light():
    # lighting_0011 shape: goal has one 400 W light and zero-energy side lights.
    goal = state(lights={"top_area": {"energy": 400.0}, "side_1": {"energy": 0.0}, "side_2": {"energy": 0.0}})
    start = state(lights={"top_area": {"energy": 0.0}, "side_1": {"energy": 0.0}, "side_2": {"energy": 0.0}})
    near = state(lights={"top_area": {"energy": 400.1}, "side_1": {"energy": 34.0}, "side_2": {"energy": 34.0}})
    start_errors = param_errors(goal, start)
    near_errors = param_errors(goal, near)
    assert start_errors.light_energy_rel_pct["top_area"] == pytest.approx(100.0)
    assert near_errors.light_energy_rel_pct["top_area"] == pytest.approx(0.025)
    assert near_errors.light_energy_rel_pct["side_1"] == pytest.approx(8.5)
    assert near_errors.light_energy_rel_pct["side_2"] == pytest.approx(8.5)
    # same denominator for start and final -> the near-miss run reads as a clear win
    assert improvement_ratio(start_errors.total, near_errors.total) == pytest.approx(
        (0.025 + 17.0) / 100.0
    )
    assert improvement_ratio(start_errors.total, near_errors.total) < 1.0


def test_energy_denominator_is_shared_start_vs_final_for_fair_ratio():
    # The denominator comes from the GOAL scene only, so the ratio measures
    # real improvement rather than denominators shifting between states.
    goal = state(lights={"A": {"energy": 300.0}, "B": {"energy": 0.0}})
    start = state(lights={"A": {"energy": 300.0}, "B": {"energy": 30.0}})
    final = state(lights={"A": {"energy": 300.0}, "B": {"energy": 3.0}})
    start_errors = param_errors(goal, start)
    final_errors = param_errors(goal, final)
    assert start_errors.light_energy_rel_pct["B"] == pytest.approx(10.0)
    assert final_errors.light_energy_rel_pct["B"] == pytest.approx(1.0)
    assert improvement_ratio(start_errors.total, final_errors.total) == pytest.approx(0.1)


def test_light_position_and_rotation_errors():
    goal = state(lights={"Key": {"location": [0.0, 0.0, 1.0], "rotation_euler_deg": [0.0, 0.0, 0.0]}})
    final = state(lights={"Key": {"location": [0.0, 0.0, 4.0], "rotation_euler_deg": [0.0, 0.0, 90.0]}})
    errors = param_errors(goal, final)
    assert errors.light_position_m["Key"] == pytest.approx(3.0)
    assert errors.light_rotation_deg["Key"] == pytest.approx(90.0)


def test_shape_key_absolute_error():
    goal = state(shape_keys={"Smile": 0.5, "Frown": 0.0})
    final = state(shape_keys={"Smile": 0.8, "Frown": 0.2})
    errors = param_errors(goal, final)
    assert errors.shape_key_abs["Smile"] == pytest.approx(0.3)
    assert errors.shape_key_abs["Frown"] == pytest.approx(0.2)


def test_missing_goal_parameters_in_final_get_worst_case_penalty():
    goal = state(
        objects={"A": {"location": [0.0, 0.0, 0.0]}, "B": {"location": [1.0, 0.0, 0.0]}},
        lights={"Key": {"energy": 10.0, "color": [1.0, 1.0, 1.0]}},
    )
    final = state(objects={"A": {"location": [1.0, 0.0, 0.0]}})
    errors = param_errors(goal, final)
    assert errors.placement_position_m["A"] == pytest.approx(1.0)
    assert errors.placement_position_m["B"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.light_energy_rel_pct["Key"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.light_color_rgb_distance["Key"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.missing == (
        "objects:B:location",
        "lights:Key:energy",
        "lights:Key:color",
    )
    assert errors.is_valid is False


def test_deleting_a_goal_object_cannot_lower_total_error_or_ratio():
    goal = state(
        objects={
            "A": {"location": [0.0, 0.0, 0.0]},
            "B": {"location": [2.0, 0.0, 0.0]},
        }
    )
    start = state(objects={"A": {"location": [1.0, 0.0, 0.0]}, "B": {"location": [2.0, 0.0, 0.0]}})
    deleted = state(objects={"A": {"location": [1.0, 0.0, 0.0]}})
    start_errors = param_errors(goal, start)
    deleted_errors = param_errors(goal, deleted)
    assert deleted_errors.total > start_errors.total
    assert improvement_ratio(start_errors.total, deleted_errors.total) > 1.0


def test_malformed_final_vectors_and_scalars_get_penalty_not_zero():
    goal = state(
        objects={
            "A": {"location": [0.0, 0.0, 0.0], "rotation_euler_deg": [0.0, 0.0, 90.0]},
            "B": {"location": [0.0, 0.0, 0.0]},
        },
        lights={"L": {"energy": 100.0, "color": [1.0, 1.0, 1.0], "location": [0.0, 0.0, 0.0]}},
        shape_keys={"Smile": 0.5},
    )
    final = {
        "objects": {
            "A": {"location": [float("nan"), 0.0, 0.0], "rotation_euler_deg": [True, 0.0, 0.0]},
            "B": {"location": ["x", 0.0, 0.0]},
        },
        "lights": {"L": {"energy": float("inf"), "color": [1.0, 1.0], "location": None}},
        "shape_keys": {"Smile": True},
    }
    errors = param_errors(goal, final)
    assert errors.placement_position_m["A"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.placement_rotation_deg["A"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.placement_position_m["B"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.light_energy_rel_pct["L"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.light_color_rgb_distance["L"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.light_position_m["L"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.shape_key_abs["Smile"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert errors.is_valid is False
    assert len(errors.missing) == 7


def test_absent_final_rotation_is_penalized_not_zeroed():
    goal = state(objects={"A": {"location": [0.0, 0.0, 0.0], "rotation_euler_deg": [0.0, 0.0, 90.0]}})
    final = state(objects={"A": {"location": [0.0, 0.0, 0.0]}})
    errors = param_errors(goal, final)
    assert errors.placement_rotation_deg["A"] == pytest.approx(MISSING_PARAMETER_PENALTY)
    assert "objects:A:rotation_euler_deg" in errors.missing


def test_missing_shape_key_in_final_is_penalized():
    goal = state(shape_keys={"Smile": 0.5})
    final = state()
    errors = param_errors(goal, final)
    assert errors.shape_key_abs["Smile"] == MISSING_PARAMETER_PENALTY
    assert errors.missing == ("shape_keys:Smile",)


def test_missing_penalty_is_strictly_worst_case_with_near_zero_goal_energy():
    goal = state(lights={"L": {"energy": 1e-12}})
    wrong = state(lights={"L": {"energy": 1.0}})
    missing = state()
    wrong_errors = param_errors(goal, wrong)
    missing_errors = param_errors(goal, missing)
    assert math.isfinite(wrong_errors.light_energy_rel_pct["L"])
    assert wrong_errors.light_energy_rel_pct["L"] == pytest.approx(100.0)  # 1 W vs 1 W floor
    assert wrong_errors.light_energy_rel_pct["L"] < MISSING_PARAMETER_PENALTY
    assert missing_errors.light_energy_rel_pct["L"] == MISSING_PARAMETER_PENALTY
    assert math.isinf(missing_errors.total)
    assert wrong_errors.total < missing_errors.total
    assert improvement_ratio(1.0, missing_errors.total) == float("inf")
    assert improvement_ratio(1.0e4, wrong_errors.total) == pytest.approx(0.01)


def test_energy_relative_error_is_capped_below_missing_penalty():
    goal = state(lights={"L": {"energy": 1e-3}})
    final = state(lights={"L": {"energy": 1e5}})
    errors = param_errors(goal, final)
    assert errors.light_energy_rel_pct["L"] == pytest.approx(ENERGY_REL_ERROR_CAP_PCT)
    assert errors.light_energy_rel_pct["L"] < MISSING_PARAMETER_PENALTY


def test_huge_int_values_are_rejected_without_overflow():
    huge = 10 ** 400
    goal = state(
        objects={"A": {"location": [0.0, 0.0, 0.0]}},
        lights={"L": {"energy": 1.0}},
        shape_keys={"K": 0.5},
    )
    final = {
        "objects": {"A": {"location": [huge, 0.0, 0.0]}},
        "lights": {"L": {"energy": huge}},
        "shape_keys": {"K": huge},
    }
    errors = param_errors(goal, final)
    assert errors.placement_position_m["A"] == MISSING_PARAMETER_PENALTY
    assert errors.light_energy_rel_pct["L"] == MISSING_PARAMETER_PENALTY
    assert errors.shape_key_abs["K"] == MISSING_PARAMETER_PENALTY
    assert errors.is_valid is False


def test_parse_goal_script_ignores_huge_int_literal_without_overflow():
    source = "import bpy\nchair = bpy.data.objects['Chair']\nchair.location = ({}, 0, 0)\n".format(10 ** 400)
    parsed = parse_goal_script(source)
    assert parsed["objects"] == {}


def test_euclidean_distance_handles_large_coordinates_without_overflow():
    goal = state(objects={"A": {"location": [0.0, 0.0, 0.0]}})
    final = state(objects={"A": {"location": [1e200, 1e200, 0.0]}})
    errors = param_errors(goal, final)
    assert math.isfinite(errors.placement_position_m["A"])
    assert errors.placement_position_m["A"] == pytest.approx(math.hypot(1e200, 1e200))


def test_improvement_ratio_with_infinite_errors():
    inf = float("inf")
    assert improvement_ratio(inf, inf) == pytest.approx(1.0)
    assert improvement_ratio(inf, 1.0) == pytest.approx(0.0)
    assert improvement_ratio(1.0, inf) == inf


def test_total_is_sum_of_all_parameter_errors():
    goal = state(
        objects={"A": {"location": [0.0, 0.0, 0.0]}},
        lights={"L": {"energy": 100.0, "color": [1.0, 0.0, 0.0], "location": [0.0, 0.0, 0.0]}},
        shape_keys={"K": 0.0},
    )
    final = state(
        objects={"A": {"location": [0.0, 3.0, 4.0]}},
        lights={"L": {"energy": 110.0, "color": [0.0, 1.0, 0.0], "location": [0.0, 0.0, 2.0]}},
        shape_keys={"K": 0.5},
    )
    errors = param_errors(goal, final)
    expected = 5.0 + 10.0 + math.sqrt(2.0) + 2.0 + 0.5
    assert errors.total == pytest.approx(expected)


def test_improvement_ratio_is_final_over_start():
    assert improvement_ratio(0.4, 0.1) == pytest.approx(0.25)
    assert improvement_ratio(0.2, 0.4) == pytest.approx(2.0)
    assert improvement_ratio(1.0, 0.0) == pytest.approx(0.0)


def test_improvement_ratio_when_start_error_is_zero():
    assert improvement_ratio(0.0, 0.0) == pytest.approx(1.0)
    assert improvement_ratio(0.0, 0.5) == float("inf")


def test_success_is_strictly_below_one():
    start_errors = param_errors(
        state(objects={"A": {"location": [0.0, 0.0, 0.0]}}),
        state(objects={"A": {"location": [0.0, 2.0, 0.0]}}),
    )
    improved = param_errors(
        state(objects={"A": {"location": [0.0, 0.0, 0.0]}}),
        state(objects={"A": {"location": [0.0, 1.0, 0.0]}}),
    )
    unchanged = param_errors(
        state(objects={"A": {"location": [0.0, 0.0, 0.0]}}),
        state(objects={"A": {"location": [0.0, 2.0, 0.0]}}),
    )
    assert improvement_ratio(start_errors.total, improved.total) < 1.0
    assert improvement_ratio(start_errors.total, unchanged.total) == pytest.approx(1.0)


PLACEMENT_GOAL_SOURCE = '''
import bpy
import numpy as np

def move_to(obj, location):
    obj.location = location
    return obj

# These are movable objects.
table = bpy.data.objects['Table']
chair1 = bpy.data.objects['Chair.001']
basketball = bpy.data.objects['basketball']

table.location = (0.0, 0.0, 0.0)
chair1.location = (0.0009641684591770172, -0.2938234508037567, 0.0)
basketball.location = (0.24215930700302124, 0.049375250935554504, 0.7494500279426575)
'''


def test_parse_goal_script_extracts_placement_locations():
    parsed = parse_goal_script(PLACEMENT_GOAL_SOURCE)
    assert parsed["objects"]["Table"]["location"] == pytest.approx([0.0, 0.0, 0.0])
    assert parsed["objects"]["Chair.001"]["location"] == pytest.approx(
        [0.0009641684591770172, -0.2938234508037567, 0.0]
    )
    assert parsed["objects"]["basketball"]["location"] == pytest.approx(
        [0.24215930700302124, 0.049375250935554504, 0.7494500279426575]
    )
    assert "move_to" not in parsed["objects"]


LIGHTING_GOAL_SOURCE = '''
import bpy

# Accessing the light objects
front_area = bpy.data.objects['front_area']
top_point = bpy.data.objects['top_point']

# Drastic energy and color changes
front_area.data.energy = 5.27
top_point.data.energy = 5.4

front_area.data.color = (1, 0.296, 0.908)
top_point.data.color = (1, 0.300, 0.834)

front_area.location = (-0.3151, -0.4322, 0.361)
top_point.location = (0.0071, 0.1756, 0.4689)
'''


def test_parse_goal_script_extracts_light_energy_color_and_location():
    parsed = parse_goal_script(LIGHTING_GOAL_SOURCE)
    assert parsed["lights"]["front_area"]["energy"] == pytest.approx(5.27)
    assert parsed["lights"]["front_area"]["color"] == pytest.approx([1.0, 0.296, 0.908])
    assert parsed["lights"]["front_area"]["location"] == pytest.approx([-0.3151, -0.4322, 0.361])
    assert parsed["lights"]["top_point"]["energy"] == pytest.approx(5.4)
    assert parsed["lights"]["top_point"]["color"] == pytest.approx([1.0, 0.300, 0.834])
    assert parsed["lights"]["top_point"]["location"] == pytest.approx([0.0071, 0.1756, 0.4689])
    assert parsed["objects"] == {}


def test_parse_goal_script_supports_rotation_scale_and_shape_keys():
    source = '''
import bpy
chair = bpy.data.objects['Chair']
chair.location = (0, 0, 0)
chair.rotation_euler = (0, 0, 1.5707963267948966)
chair.scale = (2.0, 2.0, 2.0)
smile = bpy.data.shape_keys['Key'].key_blocks['Smile']
smile.value = 0.65
'''
    parsed = parse_goal_script(source)
    assert parsed["objects"]["Chair"]["rotation_euler_deg"] == pytest.approx([0.0, 0.0, 90.0])
    assert parsed["objects"]["Chair"]["scale"] == pytest.approx([2.0, 2.0, 2.0])
    assert parsed["shape_keys"]["Smile"] == pytest.approx(0.65)


def test_parse_goal_script_ignores_comments_and_unrelated_assignments():
    source = '''
import bpy
# chair.location = (9, 9, 9)
helper = 3
obj = bpy.data.objects['Box']
obj.location = (1.0, 2.0, 3.0)  # inline comment
'''
    parsed = parse_goal_script(source)
    assert parsed["objects"] == {"Box": {"location": [1.0, 2.0, 3.0]}}


def test_parse_goal_script_then_param_errors_against_moved_scene():
    goal = parse_goal_script(PLACEMENT_GOAL_SOURCE)
    final = {
        "objects": {
            "Table": {"location": [0.0, 0.0, 0.0]},
            "Chair.001": {"location": [0.0, 0.0, 0.0]},
            "basketball": {"location": [0.24215930700302124, 0.049375250935554504, 0.7494500279426575]},
        }
    }
    errors = param_errors(goal, final)
    expected_chair = math.hypot(0.0009641684591770172, -0.2938234508037567)
    assert errors.placement_position_m["Chair.001"] == pytest.approx(expected_chair)
    assert errors.placement_position_m["Table"] == pytest.approx(0.0)
    assert errors.placement_position_m["basketball"] == pytest.approx(0.0)


@pytest.mark.skipif(not REAL_PLACEMENT_GOAL.is_file(), reason="bench_data not downloaded")
def test_parse_real_placement1_goal_script():
    parsed = parse_goal_script(REAL_PLACEMENT_GOAL.read_text(encoding="utf-8"))
    assert parsed["objects"]["basketball"]["location"] == pytest.approx(
        [0.24215930700302124, 0.049375250935554504, 0.7494500279426575]
    )
    assert len(parsed["objects"]) == 6


def test_param_errors_result_type_is_immutable_and_named():
    errors = param_errors(state(), state())
    assert isinstance(errors, ParamErrors)
    assert errors.total == 0.0
