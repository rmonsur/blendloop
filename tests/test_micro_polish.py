"""TDD seam tests for blendloop.micro_polish.polish()."""

import copy
import inspect

import pytest

from blendloop import micro_polish


def make_leader(location=(0.2, 0.1, 0.0), rotation=(0.0, 0.0, 0.0)):
    return [
        {
            "op": "set_transform",
            "object": "Chair",
            "location": list(location),
            "rotation_euler_deg": list(rotation),
        }
    ]


def test_polish_beats_leader_on_quadratic_basin():
    target = (0.42, -0.05, 0.0)
    leader = make_leader()
    frozen = copy.deepcopy(leader)

    def score_fn(edits):
        loc = edits[0]["location"]
        return sum((loc[i] - target[i]) ** 2 for i in range(3))

    result = micro_polish.polish(leader, score_fn, 12)
    assert result.V_after < result.V_before
    assert result.improved is True
    assert result.evals <= 12
    assert result.polish_ms >= 0.0
    assert leader == frozen, "polish must not mutate the input leader"
    after_loc = result.edits[0]["location"]
    before_err = sum((leader[0]["location"][i] - target[i]) ** 2 for i in range(3))
    after_err = sum((after_loc[i] - target[i]) ** 2 for i in range(3))
    assert after_err < before_err
    assert result.V_after == pytest.approx(after_err)


def test_polish_light_energy_uses_relative_decaying_steps():
    leader = [{"op": "set_light", "light": "KeyLight", "energy": 500.0}]

    def score_fn(edits):
        return abs(edits[0]["energy"] - 620.0) / 620.0

    result = micro_polish.polish(leader, score_fn, 12)
    assert result.V_after < result.V_before
    energy = result.edits[0]["energy"]
    assert 500.0 < energy <= 1e5
    assert abs(energy - 620.0) < abs(500.0 - 620.0)


def test_polish_respects_eval_budget_and_counts_evals():
    calls = []

    def score_fn(edits):
        calls.append(1)
        loc = edits[0]["location"]
        return (loc[0] - 1.0) ** 2

    result = micro_polish.polish(make_leader(), score_fn, 5)
    assert result.evals == len(calls)
    assert result.evals <= 5

    calls.clear()
    result_dict_budget = micro_polish.polish(make_leader(), score_fn, {"max_evals": 3})
    assert result_dict_budget.evals <= 3
    assert len(calls) <= 3


def test_step_sizes_decay_from_start_to_floor():
    assert micro_polish.POS_STEP_START == pytest.approx(0.08)
    assert micro_polish.POS_STEP_END == pytest.approx(0.015)
    assert micro_polish.ROT_STEP_START == pytest.approx(8.0)
    assert micro_polish.ROT_STEP_END == pytest.approx(1.5)
    assert micro_polish.ENERGY_STEP_START == pytest.approx(0.15)
    assert micro_polish.ENERGY_STEP_END == pytest.approx(0.03)
    for kind, start, end in (
        ("pos", 0.08, 0.015),
        ("rot", 8.0, 1.5),
        ("energy", 0.15, 0.03),
    ):
        assert micro_polish.step_fraction(kind, 0) == pytest.approx(start)
        assert micro_polish.step_fraction(kind, 100) == pytest.approx(end)
        previous = micro_polish.step_fraction(kind, 0)
        for iteration in range(1, 8):
            current = micro_polish.step_fraction(kind, iteration)
            assert current <= previous
            previous = current


def test_polish_never_worse_than_leader():
    leader = make_leader(location=(0.0, 0.0, 0.0))

    def score_fn(edits):
        return 0.25  # flat landscape: nothing can improve

    result = micro_polish.polish(leader, score_fn, 12)
    assert result.V_after == pytest.approx(result.V_before)
    assert result.improved is False
    assert result.edits[0]["location"] == [0.0, 0.0, 0.0]


def test_polish_handles_empty_leader():
    calls = []

    def score_fn(edits):
        calls.append(1)
        return 1.0

    result = micro_polish.polish([], score_fn, 12)
    assert result.edits == ()
    assert result.V_before == pytest.approx(1.0)
    assert result.V_after == pytest.approx(1.0)
    assert result.evals == 1
    assert result.improved is False


def test_micro_polish_is_token_free_no_client_import():
    source = inspect.getsource(micro_polish)
    assert "fireworks" not in source.lower()
    assert "urllib" not in source.lower()
    assert not any("fireworks" in name.lower() for name in vars(micro_polish))


def test_step_fraction_rejects_unknown_kind():
    with pytest.raises(ValueError):
        micro_polish.step_fraction("bogus", 0)
