"""Fireworks response parsing, pricing and telemetry helpers (pure stdlib).

Split out of fireworks_client.py to keep each module under 300 lines.
"""

import os
from typing import Any, Dict, Optional, Tuple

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
# Reference list price for the "what would these tokens cost elsewhere" estimate.
# Source: Anthropic pricing docs, read 2026-12-20 (Claude Opus 5.5, USD per 1M
# tokens: input $4, output $20, cache hit $0.20). Estimate only; Fireworks
# usage reports cached prompt tokens as cache hits and no cache-write count.
REFERENCE_MODEL = "Claude Opus 5.5"
_PRICE_SOURCE = {
    "source_url": "https://docs.claude.com/en/docs/about-claude/pricing",
    "source_date": "2026-12-20",
}
REFERENCE_PRICES = {
    "input": dict(usd_per_mtok=4.0, **_PRICE_SOURCE),
    "cache_hit": dict(usd_per_mtok=0.20, **_PRICE_SOURCE),
    "output": dict(usd_per_mtok=20.0, **_PRICE_SOURCE),
}
REASONING_EFFORT_ENV = "BLENDLOOP_REASONING_EFFORT"
ALLOWED_REASONING_EFFORTS = frozenset(("low", "medium", "high", "minimal"))


def resolve_reasoning_effort(explicit: Optional[str] = None) -> Optional[str]:
    """Resolve reasoning_effort: explicit arg (validated) else env (unknown ignored)."""
    if explicit is not None:
        value = str(explicit).strip().lower()
        if value and value not in ALLOWED_REASONING_EFFORTS:
            raise ValueError(
                "unknown reasoning_effort %r (allowed: %s)"
                % (explicit, ", ".join(sorted(ALLOWED_REASONING_EFFORTS)))
            )
        return value or None
    value = os.environ.get(REASONING_EFFORT_ENV, "").strip().lower()
    if value in ALLOWED_REASONING_EFFORTS:
        return value
    return None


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


def estimate_reference_cost(
    prompt_tokens: int, cached_tokens: int, completion_tokens: int
) -> float:
    """Estimate the same tokens at the REFERENCE_PRICES list price (USD)."""
    uncached = max(int(prompt_tokens) - int(cached_tokens), 0)
    cost = (
        uncached * REFERENCE_PRICES["input"]["usd_per_mtok"]
        + int(cached_tokens) * REFERENCE_PRICES["cache_hit"]["usd_per_mtok"]
        + int(completion_tokens) * REFERENCE_PRICES["output"]["usd_per_mtok"]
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
        "est_usd_at_reference_price": estimate_reference_cost(
            usage["prompt_tokens"],
            usage["cached_tokens"],
            usage["completion_tokens"],
        ),
        "reasoning_tokens": usage["reasoning_tokens"],
        "pricing_known": pricing_for(served_model)[1],
        "text_only_model_alert": served_model in TEXT_ONLY_MODELS,
    }
