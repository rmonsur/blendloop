"""Fireworks Nexus client: urllib transport, prompt-cache layout, telemetry (spec 5.7).

Pure stdlib (urllib, json, hashlib, time); no bpy import, no external deps.
POST https://api.fireworks.ai/inference/v1/chat/completions with model "auto"
and never any closed-provider headers (x-anthropic-api-key / x-openai-api-key).

Public seam:
    propose(prefix, tail, transport, api_key=None, model="auto", ...) -> (candidates, telemetry)
"""

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from .fireworks_telemetry import (
    ALLOWED_REASONING_EFFORTS,
    KNOWN_PRICING,
    PRICING_STANDARD,
    PRICING_ULTRAFAST,
    REASONING_EFFORT_ENV,
    TEXT_ONLY_MODELS,
    TOKENS_PER_MILLION,
    _attempt_telemetry,
    cache_hit_pct,
    estimate_cost,
    extract_content,
    extract_finish_reason,
    extract_usage,
    pricing_for,
    resolve_reasoning_effort,
)
from .prompt_builder import correction_message

ENDPOINT = "https://api.fireworks.ai/inference/v1/chat/completions"
API_KEY_ENV = "BLENDLOOP_FW_KEY"
MODEL_AUTO = "auto"
DEFAULT_TIMEOUT_S = 180.0
TRANSPORT_RETRY_MAX_ATTEMPTS = 3
TRANSPORT_BACKOFF_S = (2.0, 5.0)
DEFAULT_TEMPERATURE = 0.6
MAX_TOKENS = 4096
ERROR_BODY_LIMIT = 300

# USD per 1M tokens: (input, cached input, output).

FORBIDDEN_HEADERS = frozenset(("x-anthropic-api-key", "x-openai-api-key"))

Transport = Callable[[Dict[str, Any], Dict[str, str]], Dict[str, Any]]

class TransportError(RuntimeError):
    """Network or HTTP failure from the Fireworks endpoint."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status

class RateLimitError(TransportError):
    """HTTP 429 from the API; callers should stop and resume later."""

def resolve_api_key(explicit: Optional[str] = None) -> Optional[str]:
    """Explicit key, else BLENDLOOP_FW_KEY env var. Never logged."""
    if explicit:
        return explicit
    key = os.environ.get(API_KEY_ENV, "").strip()
    return key or None

def build_headers(api_key: Optional[str] = None) -> Dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    key = resolve_api_key(api_key)
    if key:
        headers["Authorization"] = "Bearer %s" % key
    for name in headers:
        if name.lower() in FORBIDDEN_HEADERS:
            raise ValueError("forbidden closed-provider header: %s" % name)
    return headers

def urllib_transport(
    payload: Dict[str, Any], headers: Dict[str, str], timeout: float = DEFAULT_TIMEOUT_S
) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(ENDPOINT, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:ERROR_BODY_LIMIT]
        except Exception:
            pass
        message = "HTTP %s: %s" % (exc.code, body or exc.reason)
        if exc.code == 429:
            raise RateLimitError(message, status=429)
        raise TransportError(message, status=exc.code)
    except (urllib.error.URLError, OSError) as exc:
        raise TransportError("network error: %s" % exc)
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise TransportError("invalid JSON response: %s" % exc)

def _is_transient_transport_error(exc: TransportError) -> bool:
    """Network errors / timeouts (status None) and HTTP 5xx are retryable."""
    status = getattr(exc, "status", None)
    if status is None:
        return True
    return int(status) >= 500


def _call_transport(
    transport: Transport,
    payload: Dict[str, Any],
    headers: Dict[str, str],
    sleep_fn: Optional[Callable[[float], None]] = None,
    max_attempts: int = TRANSPORT_RETRY_MAX_ATTEMPTS,
):
    """Call the transport, retrying transient failures with backoff.

    429 (RateLimitError) and other 4xx errors propagate immediately. Returns
    (response, latency_ms_of_successful_call, transport_attempts).
    """
    attempts = 0
    while True:
        attempts += 1
        started = time.perf_counter()
        try:
            response = transport(payload, headers)
        except RateLimitError:
            raise
        except TransportError as exc:
            if not _is_transient_transport_error(exc) or attempts >= max_attempts:
                raise
            delay = TRANSPORT_BACKOFF_S[min(attempts - 1, len(TRANSPORT_BACKOFF_S) - 1)]
            if sleep_fn is not None:
                sleep_fn(delay)
            continue
        latency_ms = (time.perf_counter() - started) * 1000.0
        return response, latency_ms, attempts


def make_urllib_transport(timeout: float = DEFAULT_TIMEOUT_S) -> Transport:
    def transport(payload: Dict[str, Any], headers: Dict[str, str]) -> Dict[str, Any]:
        return urllib_transport(payload, headers, timeout=timeout)

    return transport





def _strip_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    return stripped

def parse_candidates_from_content(content: Any) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Parse model content into candidate dicts; returns (candidates, error)."""
    if not isinstance(content, str) or not content.strip():
        return [], "invalid_json: empty response content"
    try:
        payload = json.loads(_strip_fences(content))
    except ValueError as exc:
        return [], "invalid_json: %s" % exc
    if not isinstance(payload, dict):
        return [], "schema: response must be a JSON object"
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return [], 'schema: response must contain a non-empty "candidates" list'
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict) or not isinstance(candidate.get("edits"), list):
            return [], "schema: candidates[%d] must be an object with an edits list" % index
    return candidates, None

def propose(
    prefix: Dict[str, Any],
    tail: List[Dict[str, Any]],
    transport: Transport,
    api_key: Optional[str] = None,
    model: str = MODEL_AUTO,
    max_tokens: int = MAX_TOKENS,
    temperature: float = DEFAULT_TEMPERATURE,
    response_format: Optional[Dict[str, Any]] = None,
    retry_on_parse_error: bool = True,
    reasoning_effort: Optional[str] = None,
    sleep_fn: Optional[Callable[[float], None]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Call Nexus once (retry once on unparseable JSON) -> (candidates, telemetry).

    ttft_ms is the non-streaming request wall time until the response arrives;
    tps is completion_tokens / that wall time. A retry's tokens and cost are
    summed into the same telemetry record (attempts = 2).
    """
    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": prefix["system"]},
        {"role": "user", "content": list(prefix["static_user"])},
    ] + list(tail)
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
    }
    if response_format is not None:
        payload["response_format"] = response_format
    resolved_effort = resolve_reasoning_effort(reasoning_effort)
    if resolved_effort is not None:
        payload["reasoning_effort"] = resolved_effort
    headers = build_headers(api_key)
    system_hash = prefix.get("system_hash") or hashlib.sha256(
        str(prefix["system"]).encode("utf-8")
    ).hexdigest()
    totals = {
        "prompt_tokens": 0,
        "cached_tokens": 0,
        "completion_tokens": 0,
        "reasoning_tokens": 0,
        "est_usd": 0.0,
        "est_usd_at_reference_price": 0.0,
    }
    last: Dict[str, Any] = {}
    attempts = 0
    candidates: List[Dict[str, Any]] = []
    invalid_count = 0
    final_parse_error: Optional[str] = None
    max_attempts = 2 if retry_on_parse_error else 1
    transport_attempts_total = 0
    while attempts < max_attempts:
        attempts += 1
        response, latency_ms, transport_attempts = _call_transport(
            transport, payload, headers, sleep_fn=sleep_fn
        )
        transport_attempts_total += transport_attempts
        attempt = _attempt_telemetry(response, model, latency_ms)
        for key in (
            "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens",
            "est_usd", "est_usd_at_reference_price",
        ):
            totals[key] += attempt[key]
        last = attempt
        candidates, parse_error = parse_candidates_from_content(extract_content(response))
        if parse_error is None:
            final_parse_error = None
            break
        if extract_finish_reason(response) == "length":
            # Reasoning models can exhaust max_tokens before emitting JSON.
            parse_error = "invalid_json: response truncated (finish_reason=length): %s" % parse_error
        final_parse_error = parse_error
        if attempts < max_attempts:
            payload = dict(payload)
            payload["messages"] = list(payload["messages"]) + [correction_message(parse_error)]
            continue
        candidates = []
        invalid_count = 1
    telemetry = dict(last)
    telemetry.update(totals)
    telemetry["cache_hit_pct"] = cache_hit_pct(totals["cached_tokens"], totals["prompt_tokens"])
    telemetry["invalid_json_count"] = invalid_count
    telemetry["attempts"] = attempts
    telemetry["parse_error"] = final_parse_error
    telemetry["reasoning_effort"] = resolved_effort
    telemetry["transport_attempts"] = transport_attempts_total
    telemetry["prefix_hash"] = system_hash
    return candidates, telemetry
