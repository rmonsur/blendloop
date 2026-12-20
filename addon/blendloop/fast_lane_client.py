"""Fast-lane single-candidate proposer for S3-v2 / S4-v2 (Amendment 3).

Pure stdlib. Issues one single-candidate request with structured JSON output
(falling back to the plain parser if the API rejects the schema) and caps
max_tokens at FAST_LANE_MAX_TOKENS (p95 valid completion + 50%, measured
before the run). Existing S2/S3/S4 code paths are untouched.
"""

from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from . import fireworks_client
from .fireworks_telemetry import cache_hit_pct, resolve_reasoning_effort

FAST_LANE_MAX_TOKENS = 8894
SINGLE_CANDIDATE_PROMPT = (
    "SINGLE-CANDIDATE REQUEST: return exactly 1 candidate in the candidates array."
)
SCHEMA_REJECT_STATUSES = (400, 404, 422)
SCHEMA_REJECT_MARKERS = ("response_format", "json_schema", "schema", "unsupported", "not supported")
VECTOR3 = {"type": "array", "items": {"type": "number"}}
EDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "op": {"type": "string", "enum": [
            "set_transform", "set_light", "set_shape_key", "set_material_input",
        ]},
        "object": {"type": "string"},
        "light": {"type": "string"},
        "location": VECTOR3,
        "rotation_euler_deg": VECTOR3,
        "scale": VECTOR3,
        "color": VECTOR3,
        "energy": {"type": "number"},
        "key": {"type": "string"},
        "value": {"oneOf": [{"type": "number"}, VECTOR3]},
        "material": {"type": "string"},
        "node": {"type": "string"},
        "input": {"type": "string"},
    },
    "required": ["op"],
}
CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array", "minItems": 1, "maxItems": 4,
            "items": {
                "type": "object",
                "properties": {
                    "edits": {"type": "array", "items": EDIT_SCHEMA},
                    "rationale": {"type": "string"},
                },
                "required": ["edits", "rationale"],
            },
        },
    },
    "required": ["candidates"],
}
RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "blendloop_candidates", "schema": CANDIDATE_SCHEMA},
}


def _schema_rejected(exc: fireworks_client.TransportError) -> bool:
    if exc.status not in SCHEMA_REJECT_STATUSES:
        return False
    lowered = str(exc).lower()
    return any(marker in lowered for marker in SCHEMA_REJECT_MARKERS)


def _payload(prefix, tail, model, max_tokens, reasoning_effort, response_format, extra_message):
    messages = [
        {"role": "system", "content": prefix["system"]},
        {"role": "user", "content": list(prefix["static_user"])},
    ] + list(tail)
    if extra_message is not None:
        messages.append(extra_message)
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": int(max_tokens),
        "temperature": float(fireworks_client.DEFAULT_TEMPERATURE),
    }
    if response_format is not None:
        payload["response_format"] = response_format
    effort = resolve_reasoning_effort(reasoning_effort)
    if effort is not None:
        payload["reasoning_effort"] = effort
    return payload


def _single_message(text):
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def single_candidate_request(
    prefix: Dict[str, Any],
    tail: List[Dict[str, Any]],
    transport,
    api_key: Optional[str] = None,
    model: str = fireworks_client.MODEL_AUTO,
    max_tokens: int = FAST_LANE_MAX_TOKENS,
    reasoning_effort: Optional[str] = None,
    schema_state: Optional[Dict[str, bool]] = None,
    retry_on_parse_error: bool = True,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """One single-candidate request -> (candidate or None, telemetry)."""
    state = schema_state if schema_state is not None else {"supported": True}
    headers = fireworks_client.build_headers(api_key)
    instruction = _single_message(SINGLE_CANDIDATE_PROMPT)
    totals = {
        "prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0,
        "est_usd": 0.0, "est_usd_at_reference_price": 0.0,
    }
    last: Dict[str, Any] = {}
    attempts = 0
    invalid_count = 0
    structured_used = False
    max_attempts = 2 if retry_on_parse_error else 1
    extra = instruction
    response_format = RESPONSE_FORMAT if state.get("supported", True) else None
    while attempts < max_attempts:
        attempts += 1
        payload = _payload(prefix, tail, model, max_tokens, reasoning_effort, response_format, extra)
        try:
            response, latency_ms, _transport_attempts = fireworks_client._call_transport(
                transport, payload, headers
            )
        except fireworks_client.TransportError as exc:
            if response_format is not None and _schema_rejected(exc):
                state["supported"] = False
                response_format = None
                attempts -= 1
                continue
            raise
        attempt = fireworks_client._attempt_telemetry(response, model, latency_ms)
        for key in totals:
            totals[key] += attempt[key]
        last = attempt
        structured_used = response_format is not None
        candidates, parse_error = fireworks_client.parse_candidates_from_content(
            fireworks_client.extract_content(response)
        )
        if parse_error is None:
            telemetry = _finish_telemetry(last, totals, attempts, invalid_count, structured_used)
            return (candidates[0] if candidates else None), telemetry
        if fireworks_client.extract_finish_reason(response) == "length":
            parse_error = "invalid_json: response truncated (finish_reason=length): %s" % parse_error
        extra = fireworks_client.correction_message(parse_error)
    telemetry = _finish_telemetry(last, totals, attempts, invalid_count + 1, structured_used)
    return None, telemetry


def _finish_telemetry(last, totals, attempts, invalid_count, structured_used):
    latency_ms = float(last.get("ttft_ms") or 0.0)
    telemetry = dict(last)
    telemetry.update(totals)
    telemetry["tps"] = float(totals["completion_tokens"]) / max(latency_ms / 1000.0, 1e-6)
    telemetry["cache_hit_pct"] = cache_hit_pct(totals["cached_tokens"], totals["prompt_tokens"])
    telemetry["invalid_json_count"] = invalid_count
    telemetry["attempts"] = attempts
    telemetry["structured_output"] = bool(structured_used)
    telemetry["parse_error"] = None if invalid_count == 0 else "invalid_json"
    return telemetry


def aggregate_telemetry(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge the K concurrent single-candidate telemetry records into one."""
    totals = {
        "prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0,
        "est_usd": 0.0, "est_usd_at_reference_price": 0.0,
        "invalid_json_count": 0, "attempts": 0,
    }
    models: Counter = Counter()
    max_latency = 0.0
    structured = bool(items)
    requested = ""
    for item in items:
        for key in ("prompt_tokens", "cached_tokens", "completion_tokens", "invalid_json_count", "attempts"):
            totals[key] += int(item.get(key, 0) or 0)
        for key in ("est_usd", "est_usd_at_reference_price"):
            totals[key] += float(item.get(key, 0.0) or 0.0)
        models[str(item.get("served_model") or "")] += 1
        requested = requested or str(item.get("requested_model") or "")
        max_latency = max(max_latency, float(item.get("ttft_ms") or 0.0))
        structured = structured and bool(item.get("structured_output"))
    served_model = models.most_common(1)[0][0] if models else ""
    telemetry = dict(totals)
    telemetry.update({
        "requested_model": requested,
        "served_model": served_model,
        "ttft_ms": max_latency,
        "tps": float(totals["completion_tokens"]) / max(max_latency / 1000.0, 1e-6),
        "cache_hit_pct": cache_hit_pct(totals["cached_tokens"], totals["prompt_tokens"]),
        "structured_output": structured,
        "parse_error": None,
        "attempts": max(1, totals["attempts"]),
    })
    return telemetry
