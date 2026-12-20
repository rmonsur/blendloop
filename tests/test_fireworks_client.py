"""TDD seam tests for blendloop.fireworks_client.propose() and prompt_builder."""

import base64
import hashlib
import io
import json
import urllib.error

import pytest

from blendloop import fireworks_client, prompt_builder

VALID_CONTENT = json.dumps(
    {
        "candidates": [
            {
                "edits": [
                    {"op": "set_transform", "object": "Chair", "location": [0.1, 0.0, 0.0]}
                ],
                "rationale": "nudge chair",
            },
            {
                "edits": [{"op": "set_light", "light": "KeyLight", "energy": 800}],
                "rationale": "boost light",
            },
            {
                "edits": [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 0.5}],
                "rationale": "smile",
            },
            {
                "edits": [
                    {
                        "op": "set_material_input",
                        "object": "Vase",
                        "material": "Glaze",
                        "node": "Principled BSDF",
                        "input": "Roughness",
                        "value": 0.3,
                    }
                ],
                "rationale": "gloss",
            },
        ]
    }
)

# Shape copied from the recorded Spike A response (OpenAI-compatible envelope).
RECORDED_ULTRAFAST_RESPONSE = {
    "id": "chatcmpl-spike-a-1",
    "model": "deepseek-v4p1-flash-1214-ultrafast",
    "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": VALID_CONTENT}}
    ],
    "usage": {
        "prompt_tokens": 3012,
        "completion_tokens": 248,
        "total_tokens": 3260,
        "prompt_tokens_details": {"cached_tokens": 2400},
    },
}


def recorded_response(model="deepseek-v4p1-flash-1214-ultrafast", content=VALID_CONTENT, prompt=3012, cached=2400, completion=248):
    payload = json.loads(json.dumps(RECORDED_ULTRAFAST_RESPONSE))
    payload["model"] = model
    payload["choices"][0]["message"]["content"] = content
    payload["usage"]["prompt_tokens"] = prompt
    payload["usage"]["completion_tokens"] = completion
    payload["usage"]["prompt_tokens_details"]["cached_tokens"] = cached
    return payload


class MockTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, payload, headers):
        self.calls.append((json.loads(json.dumps(payload)), dict(headers)))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make_prefix():
    return {
        "system": "SYSTEM PROMPT TEXT",
        "static_user": [
            prompt_builder.text_part("SCENE: {}"),
            prompt_builder.image_part("data:image/jpeg;base64,AAAA"),
        ],
    }


def make_tail():
    return [
        {"role": "user", "content": [prompt_builder.text_part("ROUND 0")]},
        {"role": "user", "content": [prompt_builder.text_part("ROUND 1")]},
    ]


def test_propose_request_shape_and_cache_friendly_prefix_order():
    transport = MockTransport([recorded_response()])
    candidates, telemetry = fireworks_client.propose(
        make_prefix(), make_tail(), transport, api_key="fw-test-key"
    )
    assert len(candidates) == 4
    assert transport.calls, "transport was not called"
    payload, headers = transport.calls[0]
    assert payload["model"] == "auto"
    messages = payload["messages"]
    assert messages[0] == {"role": "system", "content": "SYSTEM PROMPT TEXT"}
    assert messages[1] == {"role": "user", "content": make_prefix()["static_user"]}
    assert messages[2:] == make_tail()
    assert headers["Authorization"] == "Bearer fw-test-key"
    assert headers["Content-Type"] == "application/json"
    lowered = {k.lower() for k in headers}
    assert "x-anthropic-api-key" not in lowered
    assert "x-openai-api-key" not in lowered
    assert telemetry["requested_model"] == "auto"


def test_telemetry_from_recorded_response_ultrafast_pricing():
    transport = MockTransport([recorded_response()])
    _candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert telemetry["served_model"] == "deepseek-v4p1-flash-1214-ultrafast"
    assert telemetry["prompt_tokens"] == 3012
    assert telemetry["cached_tokens"] == 2400
    assert telemetry["completion_tokens"] == 248
    assert telemetry["cache_hit_pct"] == pytest.approx(100.0 * 2400 / 3012)
    # ultrafast: in $0.375 / cached $0.007 / out $1.50 per 1M
    # uncached 612 * 0.375 + 2400 * 0.007 + 248 * 1.50 = 229.5 + 16.8 + 372 = 618.3 -> $0.0006183
    assert telemetry["est_usd"] == pytest.approx(618.3 / 1e6)
    assert telemetry["ttft_ms"] >= 0.0
    assert telemetry["tps"] > 0.0
    assert telemetry["invalid_json_count"] == 0
    assert telemetry["text_only_model_alert"] is False
    assert "fw-test-key" not in json.dumps(telemetry)


def test_reference_price_estimate_uses_documented_opus_list_prices():
    from blendloop import fireworks_telemetry as telemetry_mod

    prices = telemetry_mod.REFERENCE_PRICES
    for key in ("input", "cache_hit", "output"):
        assert prices[key]["source_url"].startswith("https://docs.claude.com/")
        assert prices[key]["source_date"] == "2026-12-20"
    assert prices["input"]["usd_per_mtok"] == pytest.approx(4.0)
    assert prices["output"]["usd_per_mtok"] == pytest.approx(20.0)
    assert prices["cache_hit"]["usd_per_mtok"] == pytest.approx(0.20)
    # uncached 400 * 4 + cached 600 * 0.20 + output 100 * 20 = 3720 -> $0.00372
    assert telemetry_mod.estimate_reference_cost(1000, 600, 100) == pytest.approx(3720 / 1e6)
    transport = MockTransport([recorded_response()])
    _candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    expected = (612 * 4.0 + 2400 * 0.20 + 248 * 20.0) / 1e6
    assert telemetry["est_usd_at_reference_price"] == pytest.approx(expected)


def test_standard_model_pricing():
    response = recorded_response(model="deepseek-v4p1-flash-1214", prompt=1000, cached=0, completion=100)
    transport = MockTransport([response])
    _candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    # standard: in $0.15 / cached $0.003 / out $0.60 per 1M
    expected = (1000 * 0.15 + 0 * 0.003 + 100 * 0.60) / 1e6
    assert telemetry["est_usd"] == pytest.approx(expected)
    assert telemetry["cache_hit_pct"] == pytest.approx(0.0)


def test_text_only_model_alert_flagged():
    text_only = MockTransport([recorded_response(model="glm-5p3")])
    _c, telemetry = fireworks_client.propose(make_prefix(), [], text_only, api_key="k")
    assert telemetry["text_only_model_alert"] is True
    vision = MockTransport([recorded_response(model="glm-5p3-flash")])
    _c, telemetry2 = fireworks_client.propose(make_prefix(), [], vision, api_key="k")
    assert telemetry2["text_only_model_alert"] is False


def test_invalid_json_retries_once_with_error_message():
    transport = MockTransport(
        [
            recorded_response(content="this is not json"),
            recorded_response(content=VALID_CONTENT),
        ]
    )
    candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert len(transport.calls) == 2
    retry_messages = transport.calls[1][0]["messages"]
    assert retry_messages[0] == transport.calls[0][0]["messages"][0]
    assert retry_messages[1] == transport.calls[0][0]["messages"][1]
    assert retry_messages[2:-1] == transport.calls[0][0]["messages"][2:]
    assert retry_messages[-1]["role"] == "user"
    assert "invalid_json" in json.dumps(retry_messages[-1])
    assert len(candidates) == 4
    assert telemetry["invalid_json_count"] == 0
    assert telemetry["attempts"] == 2
    assert telemetry["prompt_tokens"] == 3012 * 2
    assert telemetry["est_usd"] == pytest.approx(2 * 618.3 / 1e6)


def test_invalid_json_twice_skips_and_counts_invalid():
    transport = MockTransport(
        [recorded_response(content="nope"), recorded_response(content="still nope")]
    )
    candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert len(transport.calls) == 2
    assert candidates == []
    assert telemetry["invalid_json_count"] == 1


def test_fenced_json_is_accepted():
    fenced = "```json\n" + VALID_CONTENT + "\n```"
    transport = MockTransport([recorded_response(content=fenced)])
    candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert len(candidates) == 4
    assert telemetry["invalid_json_count"] == 0


def test_rate_limit_error_propagates():
    transport = MockTransport([fireworks_client.RateLimitError("429 too many requests")])
    with pytest.raises(fireworks_client.RateLimitError):
        fireworks_client.propose(make_prefix(), [], transport, api_key="k")


def test_response_format_passed_through_when_requested():
    schema = {"type": "json_object"}
    transport = MockTransport([recorded_response()])
    fireworks_client.propose(make_prefix(), [], transport, api_key="k", response_format=schema)
    assert transport.calls[0][0]["response_format"] == schema


def test_urllib_transport_maps_http_errors(monkeypatch):
    def raise_429(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 429, "Too Many Requests", {}, io.BytesIO(b'{"error":"rate limit"}')
        )

    monkeypatch.setattr(fireworks_client.urllib.request, "urlopen", raise_429)
    with pytest.raises(fireworks_client.RateLimitError):
        fireworks_client.urllib_transport({"model": "auto"}, {"Authorization": "Bearer x"})

    def raise_500(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 500, "Server Error", {}, io.BytesIO(b'{"error":"boom"}')
        )

    monkeypatch.setattr(fireworks_client.urllib.request, "urlopen", raise_500)
    with pytest.raises(fireworks_client.TransportError):
        fireworks_client.urllib_transport({"model": "auto"}, {"Authorization": "Bearer x"})

    def raise_url_error(request, timeout=None):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(fireworks_client.urllib.request, "urlopen", raise_url_error)
    with pytest.raises(fireworks_client.TransportError):
        fireworks_client.urllib_transport({"model": "auto"}, {"Authorization": "Bearer x"})


def test_load_system_prompt_is_versioned_by_hash_and_includes_examples():
    text, digest = prompt_builder.load_system_prompt()
    assert digest == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert len(digest) == 64
    for token in ("set_transform", "set_light", "set_shape_key", "set_material_input"):
        assert token in text
    lowered = text.lower()
    for family in ("placement", "lighting", "shape key", "material"):
        assert family in lowered


def test_build_prefix_puts_scene_and_reference_image_in_static_user():
    scene = {"objects": [{"name": "Chair"}], "lights": [], "camera": None}
    ref_uri = prompt_builder.image_bytes_data_uri(b"\xff\xd8\xff", "image/jpeg")
    assert ref_uri == "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff").decode("ascii")
    prefix = prompt_builder.build_prefix("SYS", scene, ref_uri, task_text="Move the chair left")
    assert prefix["system"] == "SYS"
    parts = prefix["static_user"]
    assert parts[0]["type"] == "text" and "Move the chair left" in parts[0]["text"]
    assert '"Chair"' in parts[1]["text"]
    assert parts[2] == {"type": "image_url", "image_url": {"url": ref_uri}}


def test_make_round_message_carries_render_heatmap_quadrants_and_history():
    message = prompt_builder.make_round_message(
        round_idx=2,
        candidate_render_uri="data:image/png;base64,BBBB",
        heatmap_uri="data:image/png;base64,CCCC",
        quadrant_errors={"Q5": {"l2": 0.12, "luma_delta": -0.2}},
        top_history=[{"round": 0, "V": 0.4}, {"round": 1, "V": 0.31}],
    )
    assert message["role"] == "user"
    content = message["content"]
    text_blob = json.dumps(content)
    assert "ROUND 2" in text_blob
    assert "Q5" in text_blob and "0.12" in text_blob
    assert "0.31" in text_blob
    urls = [part["image_url"]["url"] for part in content if part["type"] == "image_url"]
    assert urls == ["data:image/png;base64,BBBB", "data:image/png;base64,CCCC"]


def test_make_round_message_includes_last_round_outcome_and_repeat_guard():
    message = prompt_builder.make_round_message(
        round_idx=1,
        candidate_render_uri="data:image/png;base64,BBBB",
        heatmap_uri="data:image/png;base64,CCCC",
        quadrant_errors={},
        top_history=[],
        last_round=[{"edits": [], "rationale": "r", "V": 0.9, "status": "rejected"}],
    )
    text = message["content"][0]["text"]
    assert "Last round candidates" in text
    assert '"status":"rejected"' in text
    assert "Do not resubmit" in text


def test_correction_message_contains_error_text():
    message = prompt_builder.correction_message("edits[0]: unknown_object: Ghost")
    assert message["role"] == "user"
    assert "unknown_object: Ghost" in json.dumps(message)


def test_build_prefix_includes_projected_boxes_in_scene_metadata():
    from types import SimpleNamespace

    scene = {"objects": [{"name": "Chair"}], "lights": [], "camera": None}
    boxes = [
        SimpleNamespace(object="Chair", u0=0.1, v0=0.2, u1=0.4, v1=0.6, quadrant="Q5", visible=True),
        SimpleNamespace(object="Hidden", u0=None, v0=None, u1=None, v1=None, quadrant=None, visible=False),
    ]
    prefix = prompt_builder.build_prefix("SYS", scene, "data:image/png;base64,AAAA", boxes=boxes)
    scene_text = prefix["static_user"][-2]["text"]
    assert "projected_boxes" in scene_text
    assert '"Chair"' in scene_text and '"quadrant":"Q5"' in scene_text
    assert "Hidden" not in scene_text
    assert "projected_boxes" not in json.dumps(scene), "caller scene dict must not be mutated"


def test_unknown_served_model_uses_fallback_rates_and_sets_flag():
    response = recorded_response(model="glm-5p3-flash", prompt=1000, cached=0, completion=100)
    transport = MockTransport([response])
    _candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    expected = (1000 * 0.15 + 0 * 0.003 + 100 * 0.60) / 1e6
    assert telemetry["est_usd"] == pytest.approx(expected)
    assert telemetry["pricing_known"] is False

    known = MockTransport([recorded_response(model="deepseek-v4p1-flash-1214-ultrafast")])
    _c, telemetry_known = fireworks_client.propose(make_prefix(), [], known, api_key="k")
    assert telemetry_known["pricing_known"] is True


def test_propose_reports_parse_error_when_retry_disabled():
    transport = MockTransport([recorded_response(content="not json")])
    candidates, telemetry = fireworks_client.propose(
        make_prefix(), [], transport, api_key="k", retry_on_parse_error=False
    )
    assert len(transport.calls) == 1
    assert candidates == []
    assert telemetry["invalid_json_count"] == 1
    assert telemetry["attempts"] == 1
    assert "invalid_json" in telemetry["parse_error"]


def test_parse_error_is_none_on_success():
    transport = MockTransport([recorded_response()])
    _c, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert telemetry["parse_error"] is None


def test_cache_hit_pct_helper():
    assert fireworks_client.cache_hit_pct(600, 1000) == pytest.approx(60.0)
    assert fireworks_client.cache_hit_pct(0, 0) == 0.0
    assert fireworks_client.cache_hit_pct(50, 0) == 0.0


def recorded_reasoning_response(finish_reason="length", content=None, reasoning_tokens=4096, completion=4096):
    payload = recorded_response(content=content, completion=completion)
    payload["choices"][0]["finish_reason"] = finish_reason
    payload["usage"]["completion_tokens_details"] = {"reasoning_tokens": reasoning_tokens}
    return payload


def test_max_tokens_budget_fits_reasoning_model():
    assert fireworks_client.MAX_TOKENS == 4096


def test_length_finish_with_none_content_retries_and_succeeds():
    transport = MockTransport(
        [
            recorded_reasoning_response("length", None, reasoning_tokens=4096, completion=4096),
            recorded_response(content=VALID_CONTENT),
        ]
    )
    candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert len(transport.calls) == 2
    assert transport.calls[0][0]["max_tokens"] == fireworks_client.MAX_TOKENS
    retry_message = json.dumps(transport.calls[1][0]["messages"][-1])
    assert "length" in retry_message or "truncated" in retry_message
    assert len(candidates) == 4
    assert telemetry["invalid_json_count"] == 0
    assert telemetry["attempts"] == 2
    assert telemetry["prompt_tokens"] == 3012 * 2
    assert telemetry["reasoning_tokens"] == 4096


def test_length_finish_twice_counts_invalid_and_reports_parse_error():
    transport = MockTransport(
        [
            recorded_reasoning_response("length", None, reasoning_tokens=4096, completion=4096),
            recorded_reasoning_response("length", None, reasoning_tokens=4096, completion=4096),
        ]
    )
    candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert len(transport.calls) == 2
    assert candidates == []
    assert telemetry["invalid_json_count"] == 1
    assert "length" in telemetry["parse_error"] or "truncated" in telemetry["parse_error"]


def test_length_finish_with_truncated_json_retries():
    truncated = VALID_CONTENT[: len(VALID_CONTENT) // 2]
    transport = MockTransport(
        [
            recorded_reasoning_response("length", truncated, reasoning_tokens=2048, completion=2048),
            recorded_response(content=VALID_CONTENT),
        ]
    )
    candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert len(transport.calls) == 2
    assert len(candidates) == 4
    assert telemetry["invalid_json_count"] == 0


def test_stop_finish_with_valid_json_succeeds_without_retry():
    transport = MockTransport([recorded_reasoning_response("stop", VALID_CONTENT, reasoning_tokens=200, completion=400)])
    candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert len(transport.calls) == 1
    assert len(candidates) == 4
    assert telemetry["invalid_json_count"] == 0
    assert telemetry["attempts"] == 1
    assert telemetry["reasoning_tokens"] == 200


def test_length_finish_without_retry_reports_parse_error():
    transport = MockTransport([recorded_reasoning_response("length", None)])
    candidates, telemetry = fireworks_client.propose(
        make_prefix(), [], transport, api_key="k", retry_on_parse_error=False
    )
    assert len(transport.calls) == 1
    assert candidates == []
    assert telemetry["invalid_json_count"] == 1
    assert telemetry["parse_error"]


def test_reasoning_effort_param_passthrough(monkeypatch):
    monkeypatch.delenv(fireworks_client.REASONING_EFFORT_ENV, raising=False)
    transport = MockTransport([recorded_response()])
    _candidates, telemetry = fireworks_client.propose(
        make_prefix(), [], transport, api_key="k", reasoning_effort="low"
    )
    assert transport.calls[0][0]["reasoning_effort"] == "low"
    assert telemetry["reasoning_effort"] == "low"


def test_reasoning_effort_env_fallback(monkeypatch):
    monkeypatch.setenv(fireworks_client.REASONING_EFFORT_ENV, "minimal")
    transport = MockTransport([recorded_response()])
    _candidates, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert transport.calls[0][0]["reasoning_effort"] == "minimal"
    assert telemetry["reasoning_effort"] == "minimal"


def test_reasoning_effort_omitted_when_absent_or_empty(monkeypatch):
    monkeypatch.delenv(fireworks_client.REASONING_EFFORT_ENV, raising=False)
    transport = MockTransport([recorded_response()])
    _c, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert "reasoning_effort" not in transport.calls[0][0]
    assert telemetry["reasoning_effort"] is None
    monkeypatch.setenv(fireworks_client.REASONING_EFFORT_ENV, "")
    transport2 = MockTransport([recorded_response()])
    _c2, telemetry2 = fireworks_client.propose(make_prefix(), [], transport2, api_key="k")
    assert "reasoning_effort" not in transport2.calls[0][0]
    assert telemetry2["reasoning_effort"] is None


def test_reasoning_effort_rejects_unknown_param_and_ignores_unknown_env(monkeypatch):
    monkeypatch.delenv(fireworks_client.REASONING_EFFORT_ENV, raising=False)
    with pytest.raises(ValueError):
        fireworks_client.propose(
            make_prefix(), [], MockTransport([recorded_response()]), api_key="k", reasoning_effort="turbo"
        )
    monkeypatch.setenv(fireworks_client.REASONING_EFFORT_ENV, "turbo")
    transport = MockTransport([recorded_response()])
    _c, telemetry = fireworks_client.propose(make_prefix(), [], transport, api_key="k")
    assert "reasoning_effort" not in transport.calls[0][0]
    assert telemetry["reasoning_effort"] is None


def test_reasoning_effort_kept_on_retry_payload(monkeypatch):
    monkeypatch.delenv(fireworks_client.REASONING_EFFORT_ENV, raising=False)
    transport = MockTransport(
        [recorded_response(content="nope"), recorded_response(content=VALID_CONTENT)]
    )
    candidates, telemetry = fireworks_client.propose(
        make_prefix(), [], transport, api_key="k", reasoning_effort="low"
    )
    assert len(transport.calls) == 2
    assert all(call[0].get("reasoning_effort") == "low" for call in transport.calls)
    assert len(candidates) == 4
    assert telemetry["reasoning_effort"] == "low"


def test_default_timeout_raised_for_reasoning_budget():
    assert fireworks_client.DEFAULT_TIMEOUT_S == 180.0


def test_transient_timeout_retried_then_success():
    delays = []

    def sleep_fn(delay):
        delays.append(delay)

    transport = MockTransport(
        [
            fireworks_client.TransportError("network error: The read operation timed out"),
            fireworks_client.TransportError("network error: connection reset"),
            recorded_response(),
        ]
    )
    candidates, telemetry = fireworks_client.propose(
        make_prefix(), [], transport, api_key="k", sleep_fn=sleep_fn
    )
    assert len(candidates) == 4
    assert len(transport.calls) == 3
    assert telemetry["transport_attempts"] == 3
    assert delays == [fireworks_client.TRANSPORT_BACKOFF_S[0], fireworks_client.TRANSPORT_BACKOFF_S[1]]


def test_rate_limit_not_retried():
    delays = []

    def sleep_fn(delay):
        delays.append(delay)

    transport = MockTransport([fireworks_client.RateLimitError("HTTP 429: too many requests")])
    with pytest.raises(fireworks_client.RateLimitError):
        fireworks_client.propose(make_prefix(), [], transport, api_key="k", sleep_fn=sleep_fn)
    assert len(transport.calls) == 1
    assert delays == []


def test_http_5xx_retried_then_success():
    delays = []

    def sleep_fn(delay):
        delays.append(delay)

    transport = MockTransport(
        [
            fireworks_client.TransportError("HTTP 503: Service Unavailable", status=503),
            recorded_response(),
        ]
    )
    candidates, telemetry = fireworks_client.propose(
        make_prefix(), [], transport, api_key="k", sleep_fn=sleep_fn
    )
    assert len(candidates) == 4
    assert telemetry["transport_attempts"] == 2
    assert delays == [fireworks_client.TRANSPORT_BACKOFF_S[0]]


def test_http_4xx_not_retried():
    transport = MockTransport([fireworks_client.TransportError("HTTP 400: Bad Request", status=400)])
    with pytest.raises(fireworks_client.TransportError):
        fireworks_client.propose(make_prefix(), [], transport, api_key="k", sleep_fn=lambda d: None)
    assert len(transport.calls) == 1


def test_transient_timeout_three_times_raises():
    delays = []

    def sleep_fn(delay):
        delays.append(delay)

    transport = MockTransport(
        [
            fireworks_client.TransportError("network error: The read operation timed out"),
            fireworks_client.TransportError("network error: The read operation timed out"),
            fireworks_client.TransportError("network error: The read operation timed out"),
        ]
    )
    with pytest.raises(fireworks_client.TransportError):
        fireworks_client.propose(make_prefix(), [], transport, api_key="k", sleep_fn=sleep_fn)
    assert len(transport.calls) == 3
    assert delays == [fireworks_client.TRANSPORT_BACKOFF_S[0], fireworks_client.TRANSPORT_BACKOFF_S[1]]
