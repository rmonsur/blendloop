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

from .prompt_builder import correction_message

ENDPOINT = "https://api.fireworks.ai/inference/v1/chat/completions"
API_KEY_ENV = "BLENDLOOP_FW_KEY"
MODEL_AUTO = "auto"
DEFAULT_TIMEOUT_S = 120.0
DEFAULT_TEMPERATURE = 0.6
MAX_TOKENS = 4096
ERROR_BODY_LIMIT = 300

# USD per 1M tokens: (input, cached input, output).
PRICING_STANDARD = (0.15, 0.003, 0.60)
PRICING_ULTRAFAST = (0.375, 0.007, 1.50)
TOKENS_PER_MILLION = 1e6
# Models with published list prices; anything else falls back to the standard
# deepseek rates and sets telemetry.pricing_known = False.
KNOWN_PRICING = {
    "deepseek-v4p1-flash-1214": PRICING_STANDARD,
    "deepseek-v4p1-flash-1214-ultrafast": PRICING_ULTRAFAST,
}

TEXT_ONLY_MODELS = frozenset(
    ("glm-5p3", "glm-latest", "glm-fast-latest", "minimax-m3", "minimax-latest")
)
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


def make_urllib_transport(timeout: float = DEFAULT_TIMEOUT_S) -> Transport:
    def transport(payload: Dict[str, Any], headers: Dict[str, str]) -> Dict[str, Any]:
        return urllib_transport(payload, headers, timeout=timeout)

    return transport


def cache_hit_pct(cached_tokens: int, prompt_tokens: int) -> float:
    """Percentage of prompt tokens served from the prompt cache (0 if no prompt)."""
    if not prompt_tokens:
        return 0.0
    return 100.0 * float(cached_tokens) / float(prompt_tokens)


def pricing_for(served_model: str) -> Tuple[Tuple[float, float, float], bool]:
    """Return ((input, cached, output) USD per 1M, known_model_flag)."""
    name = (served_model or "").lower()
    if name in KNOWN_PRICING:
        return KNOWN_PRICING[name], True
    if "ultrafast" in name:
        return PRICING_ULTRAFAST, False
    return PRICING_STANDARD, False


def estimate_cost(
    served_model: str, prompt_tokens: int, cached_tokens: int, completion_tokens: int
) -> float:
    (input_rate, cached_rate, output_rate), _known = pricing_for(served_model)
    uncached = max(int(prompt_tokens) - int(cached_tokens), 0)
    cost = (
        uncached * input_rate
        + int(cached_tokens) * cached_rate
        + int(completion_tokens) * output_rate
    ) / TOKENS_PER_MILLION
    return float(cost)


def extract_content(response: Any) -> str:
    choices = response.get("choices") if isinstance(response, dict) else None
    if not isinstance(choices, list) or not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content", "")
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content if isinstance(content, str) else ""


def extract_finish_reason(response: Any) -> str:
    choices = response.get("choices") if isinstance(response, dict) else None
    if not isinstance(choices, list) or not choices:
        return ""
    reason = choices[0].get("finish_reason") if isinstance(choices[0], dict) else None
    return str(reason or "")


def extract_usage(response: Any) -> Dict[str, int]:
    usage = response.get("usage") if isinstance(response, dict) else None
    if not isinstance(usage, dict):
        usage = {}
    details = usage.get("prompt_tokens_details")
    cached = details.get("cached_tokens", 0) if isinstance(details, dict) else 0
    completion_details = usage.get("completion_tokens_details")
    reasoning = (
        completion_details.get("reasoning_tokens", 0)
        if isinstance(completion_details, dict)
        else 0
    )
    return {
        "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
        "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
        "cached_tokens": int(cached or 0),
        "reasoning_tokens": int(reasoning or 0),
    }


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


def _attempt_telemetry(response: Any, requested_model: str, latency_ms: float) -> Dict[str, Any]:
    served = response.get("model") if isinstance(response, dict) else None
    served_model = str(served or "")
    usage = extract_usage(response)
    elapsed_s = max(latency_ms / 1000.0, 1e-6)
    return {
        "requested_model": requested_model,
        "served_model": served_model,
        "ttft_ms": float(latency_ms),
        "tps": float(usage["completion_tokens"]) / elapsed_s,
        "prompt_tokens": usage["prompt_tokens"],
        "cached_tokens": usage["cached_tokens"],
        "completion_tokens": usage["completion_tokens"],
        "est_usd": estimate_cost(
            served_model,
            usage["prompt_tokens"],
            usage["cached_tokens"],
            usage["completion_tokens"],
        ),
        "reasoning_tokens": usage["reasoning_tokens"],
        "pricing_known": pricing_for(served_model)[1],
        "text_only_model_alert": served_model in TEXT_ONLY_MODELS,
    }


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
    }
    last: Dict[str, Any] = {}
    attempts = 0
    candidates: List[Dict[str, Any]] = []
    invalid_count = 0
    final_parse_error: Optional[str] = None
    max_attempts = 2 if retry_on_parse_error else 1
    while attempts < max_attempts:
        attempts += 1
        started = time.perf_counter()
        response = transport(payload, headers)
        latency_ms = (time.perf_counter() - started) * 1000.0
        attempt = _attempt_telemetry(response, model, latency_ms)
        for key in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "est_usd"):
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
    telemetry["prefix_hash"] = system_hash
    return candidates, telemetry
