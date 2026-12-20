"""TDD seam tests for blendloop.loop.run_loop(deps, config)."""

import copy
import dataclasses
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from blendloop import dsl, loop, micro_polish

ROUND_TELEMETRY_KEYS = {
    "round_idx",
    "requested_model",
    "served_model",
    "ttft_ms",
    "tps",
    "prompt_tokens",
    "cached_tokens",
    "cache_hit_pct",
    "completion_tokens",
    "est_usd",
    "est_usd_at_reference_price",
    "render_ms",
    "polish_ms",
    "V_before_polish",
    "V_after_polish",
    "invalid_json_count",
    "v_score",
    "dsl",
    "candidate_render",
    "heatmap",
}
TARGET = 1.0


def score_location(edits):
    if not edits:
        return 1.0
    loc = edits[0]["location"]
    return sum((float(loc[i]) - (TARGET if i == 0 else 0.0)) ** 2 for i in range(3))


def scene_index():
    return dsl.SceneIndex(
        objects=("Chair",),
        lights=("KeyLight",),
        shape_keys={},
        materials={},
        bbox_min=(-2.0, -2.0, -2.0),
        bbox_max=(2.0, 2.0, 2.0),
    )


def cand(x, rationale="r"):
    return {
        "edits": [{"op": "set_transform", "object": "Chair", "location": [float(x), 0.0, 0.0]}],
        "rationale": rationale,
    }


def make_telemetry(**overrides):
    data = {
        "requested_model": "auto",
        "served_model": "deepseek-v4p1-flash-1214-ultrafast",
        "ttft_ms": 450.0,
        "tps": 800.0,
        "prompt_tokens": 1000,
        "cached_tokens": 600,
        "cache_hit_pct": 60.0,
        "completion_tokens": 100,
        "est_usd": 0.001,
        "est_usd_at_reference_price": 0.002,
        "invalid_json_count": 0,
        "text_only_model_alert": False,
        "attempts": 1,
        "prefix_hash": "abc",
    }
    data.update(overrides)
    return data


def x_for_v(v):
    return TARGET - math.sqrt(max(v, 0.0))


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Harness:
    def __init__(self, responses, round_advance_s=0.0, polish_fn=None):
        self.responses = list(responses)
        self.round_advance_s = round_advance_s
        self.clock = FakeClock()
        self.propose_calls = []
        self.render_calls = []
        self.heatmap_calls = []
        self._render_counter = 0
        self.prefix = {
            "system": "SYS",
            "static_user": [{"type": "text", "text": "SCENE"}],
            "system_hash": "abc",
        }
        self.deps = loop.LoopDeps(
            prefix=self.prefix,
            reference="REF",
            propose=self.propose,
            render=self.render,
            verify=self.verify,
            scene_index=scene_index(),
            scope=dsl.Scope(),
            image_uri=lambda path: "uri:" + str(path),
            save_heatmap=self.save_heatmap,
            polish_fn=polish_fn,
            clock=self.clock,
        )

    def propose(self, prefix, tail):
        self.propose_calls.append((prefix, copy.deepcopy(tail)))
        self.clock.t += self.round_advance_s
        item = self.responses.pop(0)
        if callable(item):
            return item(prefix, tail)
        return item["candidates"], item["telemetry"]

    def render(self, edits):
        self.render_calls.append(copy.deepcopy(list(edits)))
        self._render_counter += 1
        v = score_location(list(edits))
        return SimpleNamespace(
            rgb_path="renders/r%03d.png" % self._render_counter,
            depth_path="renders/d%03d.npy" % self._render_counter,
            render_ms=120.0,
            V=v,
        )

    def verify(self, outcome, reference):
        assert reference == "REF"
        return SimpleNamespace(
            V=outcome.V,
            heatmap_rgb=np.zeros((4, 4, 3), dtype=np.uint8),
            quadrant_errors={"Q5": {"l2": round(outcome.V, 4), "luma_delta": 0.0}},
        )

    def save_heatmap(self, heatmap_rgb, round_idx):
        self.heatmap_calls.append((round_idx, np.asarray(heatmap_rgb).shape))
        return "assets/heat_%d.png" % round_idx


def test_budget_stop_and_round_telemetry_fields():
    responses = [
        {"candidates": [cand(0.5), cand(0.7), cand(0.3), cand(0.8)], "telemetry": make_telemetry()}
        for _ in range(4)
    ]
    harness = Harness(responses, round_advance_s=25.0)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=60.0, polish_enabled=False),
    )
    assert result.stop_reason == "budget"
    assert result.rounds_completed == 3
    assert len(result.rounds) == 3
    assert [r["round_idx"] for r in result.rounds] == [0, 1, 2]
    for record in result.rounds:
        assert set(record.keys()) == ROUND_TELEMETRY_KEYS
        assert record["requested_model"] == "auto"
        assert record["served_model"] == "deepseek-v4p1-flash-1214-ultrafast"
        assert record["prompt_tokens"] == 1000
        assert record["cached_tokens"] == 600
        assert record["cache_hit_pct"] == pytest.approx(60.0)
        assert record["completion_tokens"] == 100
        assert record["est_usd"] == pytest.approx(0.001)
        assert record["est_usd_at_reference_price"] == pytest.approx(0.002)
        assert record["polish_ms"] == 0.0
        assert record["V_before_polish"] is None
        assert record["V_after_polish"] is None
        assert record["invalid_json_count"] == 0
        assert record["candidate_render"].startswith("renders/")
        assert record["heatmap"].startswith("assets/heat_")
        assert "candidates" in record["dsl"] and "edits" in record["dsl"]["candidates"][0]
    assert result.rounds[0]["v_score"] == pytest.approx(0.04)
    assert result.rounds[0]["render_ms"] == pytest.approx(120.0)
    assert result.rounds[1]["render_ms"] == pytest.approx(120.0)
    # the budget is re-checked before each candidate render: round 2's proposal
    # lands after the 60 s budget, so it records telemetry without rendering
    assert result.rounds[2]["v_score"] == pytest.approx(result.rounds[1]["v_score"])
    assert result.rounds[2]["render_ms"] == 0.0
    assert result.final["V"] == pytest.approx(result.best_v)
    assert result.final["rounds_completed"] == 3
    assert result.final["est_usd_total"] == pytest.approx(0.003)
    assert result.final["est_usd_at_reference_price"] == pytest.approx(0.006)
    assert result.final["model_mix"] == {"deepseek-v4p1-flash-1214-ultrafast": 3}
    assert result.est_usd_total == pytest.approx(0.003)
    # prefix is byte-identical across rounds and the tail grows by one message per round
    assert [len(call[1]) for call in harness.propose_calls] == [1, 2, 3]
    assert all(call[0] is harness.prefix for call in harness.propose_calls)
    round_zero_message = json.dumps(harness.propose_calls[0][1][0])
    assert "uri:renders/" in round_zero_message
    assert "assets/heat_0.png" in round_zero_message
    assert "Q5" in round_zero_message
    # initial render is edits=[]; round 0 renders 4 candidates
    assert harness.render_calls[0] == []
    assert len(harness.render_calls) == 1 + 2 * 4
    # site-shaped serialization round-trips through JSON
    fields = result.to_instance_fields()
    assert set(fields) == {"rounds", "final"}
    assert json.loads(json.dumps(fields))["final"]["rounds_completed"] == 3


def test_beam_keeps_top_two_and_leader_is_best_edits():
    responses = [
        {"candidates": [cand(0.5), cand(0.7), cand(0.2), cand(0.6)], "telemetry": make_telemetry()},
        {"candidates": [cand(0.0), cand(0.1), cand(0.2), cand(0.15)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=2, polish_enabled=False),
    )
    assert result.best_v == pytest.approx(0.09)
    assert result.best_edits[0]["location"][0] == pytest.approx(0.7)
    assert result.beam_v == pytest.approx((0.09, 0.16))


def test_stall_stop_after_three_rounds_without_improvement():
    worse = [cand(3.0), cand(3.1), cand(3.2), cand(3.3)]
    responses = [
        {"candidates": [cand(0.5)], "telemetry": make_telemetry()},
        *[{"candidates": [item], "telemetry": make_telemetry()} for item in worse],
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, polish_enabled=False),
    )
    assert result.stop_reason == "stall"
    assert result.rounds_completed == 4


def test_small_improvements_below_half_percent_are_not_a_stall():
    values = [0.9, 0.8991, 0.8982009, 0.897302, 0.8964]
    responses = [
        {"candidates": [cand(x_for_v(v))], "telemetry": make_telemetry()} for v in values
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=5, polish_enabled=False),
    )
    assert result.stop_reason == "max_rounds"
    assert result.rounds_completed == 5


def test_small_and_large_improvements_reset_stall_counter():
    values = [0.9, 0.8991, 0.5, 0.4995, 0.4995, 0.4995, 0.4995]
    responses = [
        {"candidates": [cand(x_for_v(v))], "telemetry": make_telemetry()} for v in values
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, polish_enabled=False),
    )
    assert result.stop_reason == "stall"
    assert result.rounds_completed == 7


def test_next_round_reports_accepted_and_rejected_candidates():
    responses = [
        {"candidates": [cand(0.5, "accepted move")], "telemetry": make_telemetry()},
        {"candidates": [cand(3.0, "wrong way")], "telemetry": make_telemetry()},
        {"candidates": [cand(0.2, "next move")], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=3, polish_enabled=False),
    )
    round_one_text = harness.propose_calls[1][1][-1]["content"][0]["text"]
    assert "Last round candidates" in round_one_text
    assert "accepted_new_best" in round_one_text
    assert "accepted move" in round_one_text
    assert "Do not resubmit" in round_one_text
    round_two_text = harness.propose_calls[2][1][-1]["content"][0]["text"]
    assert "rejected" in round_two_text
    assert "wrong way" in round_two_text
    assert '"V":4.0' in round_two_text


def test_duplicate_and_empty_candidates_are_flagged_in_feedback():
    empty = {"edits": [], "rationale": "do nothing"}
    responses = [
        {"candidates": [cand(0.5, "accepted move")], "telemetry": make_telemetry()},
        {"candidates": [cand(0.5, "repeat"), empty], "telemetry": make_telemetry()},
        {"candidates": [cand(0.2, "next move")], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=3, polish_enabled=False),
    )
    round_two_text = harness.propose_calls[2][1][-1]["content"][0]["text"]
    assert "duplicate" in round_two_text
    assert "no_change" in round_two_text
    assert "repeat" in round_two_text and "do nothing" in round_two_text


def test_resubmitting_the_current_leader_is_marked_duplicate():
    responses = [
        {"candidates": [cand(0.5, "first")], "telemetry": make_telemetry()},
        {"candidates": [cand(0.5, "again")], "telemetry": make_telemetry()},
        {"candidates": [cand(0.2, "next")], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=3, polish_enabled=False),
    )
    round_two_text = harness.propose_calls[2][1][-1]["content"][0]["text"]
    assert "duplicate" in round_two_text
    assert '"V":0.25' in round_two_text


def test_micro_polish_runs_on_new_leader_and_logs_before_after():
    polish_calls = []

    def recording_polish(leader, score_fn, budget):
        polish_calls.append((copy.deepcopy(list(leader)), budget))
        return micro_polish.polish(leader, score_fn, budget)

    responses = [
        {"candidates": [cand(0.8), cand(0.7), cand(0.6), cand(0.5)], "telemetry": make_telemetry()},
        {"candidates": [cand(0.1), cand(0.2), cand(0.15), cand(0.05)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses, polish_fn=recording_polish)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=2, polish_enabled=True, polish_max_evals=12),
    )
    assert len(polish_calls) == 1, "polish only runs on a new leader"
    assert polish_calls[0][1] == {"max_evals": 12}
    first = result.rounds[0]
    assert first["V_before_polish"] == pytest.approx(0.04)
    assert first["V_after_polish"] < first["V_before_polish"]
    assert first["polish_ms"] >= 0.0
    assert first["v_score"] == pytest.approx(first["V_after_polish"])
    assert first["dsl"]["candidates"][0]["edits"][0]["location"][0] == pytest.approx(
        result.best_edits[0]["location"][0]
    )
    assert result.rounds[1]["V_before_polish"] is None
    assert result.rounds[1]["V_after_polish"] is None


def test_invalid_candidate_retries_once_with_validation_error():
    invalid = {"edits": [{"op": "set_transform", "object": "Ghost", "location": [0, 0, 0]}], "rationale": "bad"}
    first = [cand(0.5), cand(0.7), invalid, cand(0.6)]
    responses = [
        {"candidates": first, "telemetry": make_telemetry()},
        {"candidates": first, "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    assert len(harness.propose_calls) == 2
    retry_message = json.dumps(harness.propose_calls[1][1][-1])
    assert "unknown_object: Ghost" in retry_message
    record = result.rounds[0]
    assert record["invalid_json_count"] == 1
    assert record["prompt_tokens"] == 2000
    assert record["est_usd"] == pytest.approx(0.002)
    assert record["v_score"] == pytest.approx(0.09)


def test_retry_that_fixes_all_candidates_leaves_zero_invalid():
    invalid = {"edits": [{"op": "set_transform", "object": "Ghost", "location": [0, 0, 0]}], "rationale": "bad"}
    responses = [
        {"candidates": [cand(0.5), invalid], "telemetry": make_telemetry()},
        {"candidates": [cand(0.5), cand(0.7)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    assert len(harness.propose_calls) == 2
    assert result.rounds[0]["invalid_json_count"] == 0
    assert result.rounds[0]["v_score"] == pytest.approx(0.09)


def test_all_invalid_candidates_are_counted_and_loop_survives():
    invalid = {"edits": [{"op": "set_transform", "object": "Ghost", "location": [0, 0, 0]}], "rationale": "bad"}
    responses = [
        {"candidates": [invalid, invalid], "telemetry": make_telemetry()},
        {"candidates": [invalid, invalid], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    record = result.rounds[0]
    assert record["invalid_json_count"] == 2
    assert record["v_score"] == pytest.approx(1.0)
    assert record["dsl"]["candidates"][0]["edits"] == []
    assert len(harness.render_calls) == 1, "only the initial render happens"


def test_state_file_written_per_round_for_resume(tmp_path):
    state_path = tmp_path / "state.json"
    responses = [
        {"candidates": [cand(0.5), cand(0.7)], "telemetry": make_telemetry()},
        {"candidates": [cand(0.8), cand(0.9)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(
            wall_clock_budget_s=600.0, max_rounds=2, polish_enabled=False, state_path=str(state_path)
        ),
    )
    state = json.loads(state_path.read_text())
    assert state["stop_reason"] == "max_rounds"
    assert len(state["rounds"]) == 2
    assert state["best_v"] == pytest.approx(result.best_v)
    assert state["best_edits"] == [dict(e) for e in result.best_edits]


def test_filmstrip_records_round_candidates_with_best_flag():
    responses = [
        {"candidates": [cand(0.5), cand(0.7), cand(0.2), cand(0.6)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    assert len(result.filmstrip) == 1
    round_candidates = result.filmstrip[0]
    assert len(round_candidates) == 4
    assert [c["v_score"] for c in round_candidates] == pytest.approx([0.25, 0.09, 0.64, 0.16])
    best = [c for c in round_candidates if c["is_best"]]
    assert len(best) == 1
    assert best[0]["v_score"] == pytest.approx(0.09)
    assert best[0]["rgb_path"].startswith("renders/")
    assert best[0]["heatmap_rgb"] is not None
    assert best[0]["edits"][0]["location"][0] == pytest.approx(0.7)


def test_candidates_truncated_to_k_before_validation_and_rendering():
    many = [cand(0.1 + i * 0.01) for i in range(50)]
    responses = [{"candidates": many, "telemetry": make_telemetry()}]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    assert len(harness.render_calls) == 1 + 4, "only the initial render + K=4 candidates"
    assert len(result.filmstrip[0]) == 4
    assert result.best_v == pytest.approx((1.0 - 0.13) ** 2)
    assert result.rounds[0]["invalid_json_count"] == 0


def test_zero_budget_stops_before_any_round():
    harness = Harness([{"candidates": [cand(0.5)], "telemetry": make_telemetry()}])
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=0.0, polish_enabled=False),
    )
    assert result.stop_reason == "budget"
    assert result.rounds_completed == 0
    assert harness.propose_calls == []
    assert len(harness.render_calls) == 1  # initial render only


def test_budget_expired_after_propose_skips_candidate_renders():
    harness = Harness(
        [{"candidates": [cand(0.5), cand(0.7), cand(0.3), cand(0.8)], "telemetry": make_telemetry()}],
        round_advance_s=25.0,
    )
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=10.0, polish_enabled=False),
    )
    assert result.stop_reason == "budget"
    assert result.rounds_completed == 1
    assert len(harness.render_calls) == 1, "no candidate renders after the budget expired"
    assert result.rounds[0]["v_score"] == pytest.approx(1.0)
    assert result.rounds[0]["render_ms"] == 0.0


def test_retry_prompt_error_text_is_bounded():
    noisy = {
        "edits": [
            {
                "op": "set_transform",
                "object": "Ghost",
                "location": [99.0, 0.0, 0.0],
                "evil_extra": 1,
                "another_extra": 2,
            }
        ],
        "rationale": "bad",
    }
    responses = [
        {"candidates": [noisy, noisy, noisy, noisy], "telemetry": make_telemetry()},
        {"candidates": [noisy, noisy, noisy, noisy], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    retry_message = harness.propose_calls[1][1][-1]
    text = retry_message["content"][0]["text"]
    assert "unknown_object: Ghost" in text
    assert len(text) <= loop.MAX_RETRY_ERROR_CHARS + 400
    assert result.rounds[0]["invalid_json_count"] == 4


def test_render_failure_marks_candidate_failed_and_loop_continues():
    responses = [{"candidates": [cand(0.9), cand(0.8), cand(0.7), cand(0.6)], "telemetry": make_telemetry()}]
    harness = Harness(responses)
    original_render = harness.deps.render

    def flaky_render(edits):
        if edits and edits[0]["location"][0] == 0.6:
            raise RuntimeError("worker exploded")
        return original_render(edits)

    deps = dataclasses.replace(harness.deps, render=flaky_render)
    result = loop.run_loop(deps, loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False))
    assert result.rounds_completed == 1
    assert result.best_v == pytest.approx(0.01)
    entries = result.filmstrip[0]
    assert len(entries) == 4
    failed = [entry for entry in entries if entry["v_score"] is None]
    assert len(failed) == 1
    assert failed[0]["rgb_path"] is None
    assert failed[0]["edits"][0]["location"][0] == pytest.approx(0.6)


def test_render_many_failure_falls_back_to_per_candidate_rendering():
    responses = [{"candidates": [cand(0.7), cand(0.5)], "telemetry": make_telemetry()}]
    harness = Harness(responses)

    def failing_many(edits_list):
        raise RuntimeError("pool batch failed")

    deps = dataclasses.replace(harness.deps, render_many=failing_many)
    result = loop.run_loop(deps, loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False))
    assert result.rounds_completed == 1
    assert result.best_v == pytest.approx(0.09)
    assert all(entry["v_score"] is not None for entry in result.filmstrip[0])


def test_unparseable_json_invalid_count_propagates_to_round():
    responses = [{"candidates": [], "telemetry": make_telemetry(invalid_json_count=1, attempts=2)}]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    assert result.rounds[0]["invalid_json_count"] == 1
    assert len(harness.propose_calls) == 1


def test_parse_error_from_proposer_retries_once_with_exact_message():
    responses = [
        {
            "candidates": [],
            "telemetry": make_telemetry(parse_error="invalid_json: Expecting value", invalid_json_count=1, attempts=1),
        },
        {"candidates": [cand(0.7)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    assert len(harness.propose_calls) == 2
    assert "invalid_json: Expecting value" in json.dumps(harness.propose_calls[1][1][-1])
    assert result.rounds[0]["invalid_json_count"] == 0
    assert result.rounds[0]["prompt_tokens"] == 2000
    assert result.rounds[0]["v_score"] == pytest.approx(0.09)


def test_no_second_retry_when_client_already_retried():
    invalid = {"edits": [{"op": "set_transform", "object": "Ghost", "location": [0, 0, 0]}], "rationale": "bad"}
    responses = [{"candidates": [invalid], "telemetry": make_telemetry(attempts=2, invalid_json_count=1)}]
    harness = Harness(responses)
    result = loop.run_loop(
        harness.deps,
        loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=1, polish_enabled=False),
    )
    assert len(harness.propose_calls) == 1
    assert result.rounds[0]["invalid_json_count"] == 2


def test_on_round_callback_streams_each_round():
    seen = []
    responses = [
        {"candidates": [cand(0.7), cand(0.5)], "telemetry": make_telemetry()},
        {"candidates": [cand(0.9), cand(0.8)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    deps = dataclasses.replace(
        harness.deps,
        on_round=lambda record, entries: seen.append((record["round_idx"], record["v_score"], len(entries))),
    )
    result = loop.run_loop(deps, loop.LoopConfig(wall_clock_budget_s=600.0, max_rounds=2, polish_enabled=False))
    assert len(seen) == 2
    assert seen[0][0] == 0 and seen[0][1] == pytest.approx(0.09) and seen[0][2] == 2
    assert seen[1][0] == 1 and seen[1][1] == pytest.approx(0.01) and seen[1][2] == 2
    assert result.rounds_completed == 2


def test_should_stop_cancels_loop_between_rounds():
    responses = [
        {"candidates": [cand(0.7)], "telemetry": make_telemetry()},
        {"candidates": [cand(0.9)], "telemetry": make_telemetry()},
    ]
    harness = Harness(responses)
    flag = {"stop": False}

    def on_round(record, entries):
        flag["stop"] = True

    deps = dataclasses.replace(harness.deps, on_round=on_round, should_stop=lambda: flag["stop"])
    result = loop.run_loop(deps, loop.LoopConfig(wall_clock_budget_s=600.0, polish_enabled=False))
    assert result.stop_reason == "cancelled"
    assert result.rounds_completed == 1
