"""Pure helpers for the BlendLoop loop controller (no IO, no bpy)."""

import copy
import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from . import dsl
from .loop_types import LoopConfig


@dataclass
class BeamEntry:
    edits: Tuple[Dict[str, Any], ...]
    v: float
    rgb_path: Optional[str]
    heatmap_rgb: Any
    quadrant_errors: Dict[str, Any]
    rationale: str
    heatmap_path: Optional[str] = None


def _coerce_config(config: Any) -> LoopConfig:
    if config is None:
        return LoopConfig()
    if isinstance(config, LoopConfig):
        return config
    if isinstance(config, dict):
        return LoopConfig(**config)
    raise TypeError("config must be a LoopConfig, dict or None")


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _edits_key(edits: Any) -> str:
    return json.dumps([dict(edit) for edit in edits], sort_keys=True, separators=(",", ":"))


def _merge_telemetry(first: Dict[str, Any], second: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(second)
    for key in ("prompt_tokens", "cached_tokens", "completion_tokens"):
        merged[key] = int(first.get(key, 0) or 0) + int(second.get(key, 0) or 0)
    merged["est_usd"] = float(first.get("est_usd", 0.0) or 0.0) + float(second.get("est_usd", 0.0) or 0.0)
    prompt = merged["prompt_tokens"]
    merged["cache_hit_pct"] = (100.0 * merged["cached_tokens"] / prompt) if prompt else 0.0
    merged["invalid_json_count"] = int(first.get("invalid_json_count", 0) or 0) + int(
        second.get("invalid_json_count", 0) or 0
    )
    merged["attempts"] = int(first.get("attempts", 1) or 1) + int(second.get("attempts", 1) or 1)
    merged["text_only_model_alert"] = bool(first.get("text_only_model_alert")) or bool(
        second.get("text_only_model_alert")
    )
    return merged


def _validate_candidates(candidates: Any, scene_index: Any, scope: Any):
    valid: List[Tuple[Tuple[Dict[str, Any], ...], str]] = []
    errors: List[str] = []
    invalid = 0
    if not isinstance(candidates, list):
        return valid, ["schema: candidates must be a list"], 1
    for index, candidate in enumerate(candidates):
        result = dsl.validate(candidate, scene_index, scope)
        if result.ok:
            rationale = candidate.get("rationale", "") if isinstance(candidate, dict) else ""
            valid.append((result.edits, str(rationale)))
        else:
            invalid += 1
            errors.extend("candidates[%d]: %s" % (index, error) for error in result.errors)
    return valid, errors, invalid


def _build_round_record(
    round_idx: int,
    telemetry: Dict[str, Any],
    invalid_count: int,
    render_ms: float,
    polish_ms: float,
    v_before: Optional[float],
    v_after: Optional[float],
    leader: BeamEntry,
    round_best: BeamEntry,
    heatmap_path: Optional[str],
) -> Dict[str, Any]:
    return {
        "round_idx": int(round_idx),
        "requested_model": str(telemetry.get("requested_model", "auto")),
        "served_model": str(telemetry.get("served_model", "")),
        "ttft_ms": float(telemetry.get("ttft_ms", 0.0)),
        "tps": float(telemetry.get("tps", 0.0)),
        "prompt_tokens": int(telemetry.get("prompt_tokens", 0)),
        "cached_tokens": int(telemetry.get("cached_tokens", 0)),
        "cache_hit_pct": float(telemetry.get("cache_hit_pct", 0.0)),
        "completion_tokens": int(telemetry.get("completion_tokens", 0)),
        "est_usd": float(telemetry.get("est_usd", 0.0)),
        "render_ms": float(render_ms),
        "polish_ms": float(polish_ms),
        "V_before_polish": None if v_before is None else float(v_before),
        "V_after_polish": None if v_after is None else float(v_after),
        "invalid_json_count": int(invalid_count),
        "v_score": float(leader.v),
        "dsl": {
            "candidates": [
                {
                    "edits": [copy.deepcopy(dict(edit)) for edit in round_best.edits],
                    "rationale": round_best.rationale,
                }
            ]
        },
        "candidate_render": round_best.rgb_path,
        "heatmap": heatmap_path,
    }


def _update_beam(beam: List[BeamEntry], scored: List[BeamEntry], width: int) -> List[BeamEntry]:
    deduped: Dict[str, BeamEntry] = {}
    for entry in sorted(list(beam) + scored, key=lambda e: e.v):
        deduped.setdefault(_edits_key(entry.edits), entry)
    return sorted(deduped.values(), key=lambda e: e.v)[: max(1, int(width))]


def _state_payload(rounds: List[Dict[str, Any]], beam: List[BeamEntry], cfg: LoopConfig, stop_reason: Optional[str]) -> Dict[str, Any]:
    return {
        "system": cfg.system,
        "stop_reason": stop_reason,
        "rounds": [dict(record) for record in rounds],
        "best_v": float(beam[0].v),
        "best_edits": [copy.deepcopy(dict(edit)) for edit in beam[0].edits],
        "beam_v": [float(entry.v) for entry in beam],
    }


def _write_state(path: str, payload: Dict[str, Any]) -> None:
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
    os.replace(tmp_path, path)
