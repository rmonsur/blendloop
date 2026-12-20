"""Tests for the fast-lane systems S3-v2 / S4-v2 (Amendment 3, pure Python)."""

import copy
import json
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from blendloop import dsl, fast_lane, fast_lane_client, fireworks_client, loop


def _response(candidate_x, model="deepseek-v4p1-flash-1214-ultrafast", prompt=1000, cached=600, completion=120):
    content = json.dumps({"candidates": [{
        "edits": [{"op": "set_transform", "object": "Chair", "location": [float(candidate_x), 0.0, 0.0]}],
        "rationale": "r",
    }]})
    return {
        "model": model,
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "prompt_tokens_details": {"cached_tokens": cached},
        },
    }


class SchemaAwareTransport:
    def __init__(self, reject_schema=False):
        self.reject_schema = reject_schema
        self.payloads = []

    def __call__(self, payload, headers):
        self.payloads.append(copy.deepcopy(payload))
        if self.reject_schema and payload.get("response_format") is not None:
            raise fireworks_client.TransportError("HTTP 400: response_format json_schema unsupported", status=400)
        return _response(0.5)


def test_single_candidate_request_uses_schema_and_token_cap():
    transport = SchemaAwareTransport()
    state = {"supported": True}
    candidate, telemetry = fast_lane_client.single_candidate_request(
        {"system": "SYS", "static_user": [{"type": "text", "text": "SCENE"}], "system_hash": "h"},
        [], transport, api_key="k", model="deepseek-v4p1-flash-1214-ultrafast",
        reasoning_effort="low", schema_state=state,
    )
    assert candidate["edits"][0]["location"][0] == 0.5
    assert transport.payloads[0]["max_tokens"] == fast_lane_client.FAST_LANE_MAX_TOKENS == 8894
    assert transport.payloads[0]["response_format"]["type"] == "json_schema"
    edit_schema = (
        transport.payloads[0]["response_format"]["json_schema"]["schema"]["properties"]
        ["candidates"]["items"]["properties"]["edits"]["items"]
    )
    for field in ("op", "object", "location", "rotation_euler_deg", "scale", "light", "energy"):
        assert field in edit_schema["properties"], field
    assert telemetry["structured_output"] is True
    assert telemetry["est_usd_at_reference_price"] > telemetry["est_usd"]
    single_text = json.dumps(transport.payloads[0]["messages"][-1])
    assert "SINGLE-CANDIDATE" in single_text


def test_single_candidate_request_falls_back_when_schema_is_rejected():
    transport = SchemaAwareTransport(reject_schema=True)
    state = {"supported": True}
    candidate, telemetry = fast_lane_client.single_candidate_request(
        {"system": "SYS", "static_user": [{"type": "text", "text": "SCENE"}], "system_hash": "h"},
        [], transport, api_key="k", model="deepseek-v4p1-flash-1214-ultrafast",
        schema_state=state,
    )
    assert candidate is not None
    assert state["supported"] is False
    assert telemetry["structured_output"] is False
    assert len(transport.payloads) == 2
    assert transport.payloads[0].get("response_format") is not None
    assert transport.payloads[1].get("response_format") is None


def test_aggregate_telemetry_sums_tokens_costs_and_models():
    items = [
        {"served_model": "m1", "ttft_ms": 200.0, "prompt_tokens": 100, "cached_tokens": 50,
         "completion_tokens": 10, "est_usd": 0.001, "est_usd_at_reference_price": 0.01,
         "invalid_json_count": 0, "attempts": 1, "structured_output": True},
        {"served_model": "m1", "ttft_ms": 400.0, "prompt_tokens": 100, "cached_tokens": 0,
         "completion_tokens": 30, "est_usd": 0.002, "est_usd_at_reference_price": 0.02,
         "invalid_json_count": 1, "attempts": 2, "structured_output": True},
    ]
    merged = fast_lane_client.aggregate_telemetry(items)
    assert merged["prompt_tokens"] == 200
    assert merged["cached_tokens"] == 50
    assert merged["completion_tokens"] == 40
    assert merged["est_usd"] == pytest.approx(0.003)
    assert merged["est_usd_at_reference_price"] == pytest.approx(0.03)
    assert merged["invalid_json_count"] == 1
    assert merged["attempts"] == 3
    assert merged["served_model"] == "m1"
    assert merged["ttft_ms"] == pytest.approx(400.0)
    assert merged["tps"] == pytest.approx(40 / 0.4)
    assert merged["structured_output"] is True


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            return self.t

    def advance(self, seconds):
        with self.lock:
            self.t += seconds


def _scene_index():
    return dsl.SceneIndex(
        objects=("Chair",), lights=(), shape_keys={}, materials={},
        bbox_min=(-5.0, -5.0, -5.0), bbox_max=(5.0, 5.0, 5.0),
    )


def _run_fast_lane(x_value, rounds_budget_seconds=60.0, advance_per_round=10.0):
    barrier = threading.Barrier(4)
    calls = {"n": 0}
    lock = threading.Lock()
    render_calls = []

    def single_request(prefix, tail):
        barrier.wait(timeout=5)
        with lock:
            calls["n"] += 1
            index = calls["n"]
        return (
            {"edits": [{"op": "set_transform", "object": "Chair", "location": [x_value, 0.0, 0.0]}],
             "rationale": "cand"},
            {"served_model": "m1", "ttft_ms": 100.0 + index, "prompt_tokens": 100, "cached_tokens": 50,
             "completion_tokens": 20, "est_usd": 0.001, "est_usd_at_reference_price": 0.01,
             "invalid_json_count": 0, "attempts": 1, "structured_output": True},
        )

    clock = FakeClock()

    def render(edits):
        render_calls.append(copy.deepcopy(list(edits)))
        if not edits:
            v = 1.0
        else:
            loc = edits[0]["location"]
            v = (float(loc[0]) - 1.0) ** 2
        return SimpleNamespace(rgb_path="renders/r.png", depth_path="d.npy", render_ms=50.0, V=v)

    def verify(outcome, reference):
        return SimpleNamespace(
            V=outcome.V, heatmap_rgb=np.zeros((4, 4, 3), dtype=np.uint8),
            quadrant_errors={"Q5": {"l2": 0.0, "luma_delta": 0.0}},
        )

    def on_round(record, entries):
        clock.advance(advance_per_round)

    deps = loop.LoopDeps(
        prefix={"system": "SYS", "static_user": [{"type": "text", "text": "SCENE"}], "system_hash": "h"},
        reference="REF", propose=lambda p, t: ([], {}), render=render, verify=verify,
        scene_index=_scene_index(), scope=dsl.Scope(),
        render_many=lambda batch: (_ for _ in ()).throw(AssertionError("fast lane renders one by one")),
        image_uri=lambda path: "uri:" + str(path), save_heatmap=lambda h, label: "heat_%d.png" % label,
        on_round=on_round, clock=clock,
    )
    config = loop.LoopConfig(wall_clock_budget_s=rounds_budget_seconds, polish_enabled=False)
    result = fast_lane.run_loop(deps, config, single_request=single_request)
    return result, render_calls, clock


def test_fast_lane_fires_four_concurrent_requests_and_renders_each_candidate():
    result, render_calls, _clock = _run_fast_lane(x_value=0.5, rounds_budget_seconds=10.0, advance_per_round=10.0)
    assert result.rounds_completed == 1
    assert len(render_calls) == 1 + 4, "initial render + 4 single-candidate renders"
    record = result.rounds[0]
    assert record["prompt_tokens"] == 400
    assert record["completion_tokens"] == 80
    assert record["est_usd"] == pytest.approx(0.004)
    assert record["est_usd_at_reference_price"] == pytest.approx(0.04)
    assert record["structured_output"] is True
    assert record["served_model"] == "m1"


def test_fast_lane_ignores_stall_and_spends_the_whole_budget():
    result, _render_calls, clock = _run_fast_lane(x_value=3.0, rounds_budget_seconds=60.0, advance_per_round=10.0)
    assert result.stop_reason == "budget"
    assert result.rounds_completed == 6, "6 rounds of 10 s; stall must not stop the race"
    assert clock() == pytest.approx(60.0)
    assert result.best_v == pytest.approx(1.0)


def test_system_settings_fast_lane_flag_only_on_v2_systems():
    from bench import run_loop

    args = run_loop.parse_args(["--system", "S3", "--instances", "placement11"])
    assert run_loop.system_settings("S3", args) == {"model": "deepseek-v4p1-flash-1214", "polish": True}
    assert run_loop.system_settings("S4-v2", args) == {
        "model": "deepseek-v4p1-flash-1214-ultrafast", "polish": True, "fast_lane": True,
    }
    assert run_loop.system_settings("S3-v2", args) == {
        "model": "deepseek-v4p1-flash-1214", "polish": True, "fast_lane": True,
    }
