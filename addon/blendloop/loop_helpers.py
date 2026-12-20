"""Pure helpers for the BlendLoop loop controller (no IO, no bpy)."""

import copy
import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from . import dsl, prompt_builder
from .fireworks_client import cache_hit_pct
from .loop_types import MAX_RETRY_ERROR_CHARS, MAX_VALIDATION_ERRORS, LoopConfig, LoopDeps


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
    merged["est_usd_at_reference_price"] = float(
        first.get("est_usd_at_reference_price", 0.0) or 0.0
    ) + float(second.get("est_usd_at_reference_price", 0.0) or 0.0)
    merged["cache_hit_pct"] = cache_hit_pct(merged["cached_tokens"], merged["prompt_tokens"])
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
            for error in result.errors:
                if len(errors) < MAX_VALIDATION_ERRORS:
                    errors.append("candidates[%d]: %s" % (index, error))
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
        "est_usd_at_reference_price": float(
            telemetry.get("est_usd_at_reference_price", 0.0)
        ),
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


def propose_and_validate(deps: LoopDeps, tail: List[Dict[str, Any]], cfg: LoopConfig):
    """One proposal round with exactly one retry total (parse OR validation error)."""
    candidates, telemetry = deps.propose(deps.prefix, list(tail))
    candidates = candidates[: cfg.k_candidates] if isinstance(candidates, list) else candidates
    valid, errors, invalid = _validate_candidates(candidates, deps.scene_index, deps.scope)
    telemetry_invalid = int(telemetry.get("invalid_json_count", 0) or 0)
    parse_error = telemetry.get("parse_error")
    if not errors and not parse_error:
        return valid, telemetry, invalid + telemetry_invalid
    if int(telemetry.get("attempts", 1) or 1) > 1:
        # The client already spent this round's single retry.
        return valid, telemetry, invalid + telemetry_invalid
    error_text = (str(parse_error) if parse_error else "; ".join(errors))[:MAX_RETRY_ERROR_CHARS]
    retry_tail = list(tail) + [prompt_builder.correction_message(error_text)]
    candidates2, telemetry2 = deps.propose(deps.prefix, retry_tail)
    if isinstance(candidates2, list):
        candidates2 = candidates2[: cfg.k_candidates]
    valid2, _errors2, invalid2 = _validate_candidates(candidates2, deps.scene_index, deps.scope)
    telemetry2_invalid = int(telemetry2.get("invalid_json_count", 0) or 0)
    merged = _merge_telemetry(telemetry, telemetry2)
    return valid2, merged, invalid2 + telemetry2_invalid


def image_uri(deps: LoopDeps, path: Optional[str]) -> str:
    if path is None:
        return ""
    if deps.image_uri is not None:
        return deps.image_uri(path)
    return path


def save_heatmap(deps: LoopDeps, heatmap_rgb: Any, label: int) -> str:
    if deps.save_heatmap is not None:
        return deps.save_heatmap(heatmap_rgb, label)
    return ""


def score_one(deps: LoopDeps, edits: Any, rationale: str, outcome: Any):
    """Verify one rendered outcome -> (BeamEntry, outcome, verdict)."""
    verdict = deps.verify(outcome, deps.reference)
    entry = BeamEntry(
        edits=tuple(edits),
        v=float(verdict.V),
        rgb_path=_get(outcome, "rgb_path"),
        heatmap_rgb=_get(verdict, "heatmap_rgb"),
        quadrant_errors=_get(verdict, "quadrant_errors") or {},
        rationale=rationale,
    )
    return entry, outcome, verdict


def filmstrip_entry(entry: BeamEntry, is_best: bool = False) -> Dict[str, Any]:
    return {
        "edits": [copy.deepcopy(dict(edit)) for edit in entry.edits],
        "v_score": float(entry.v),
        "rgb_path": entry.rgb_path,
        "rationale": entry.rationale,
        "is_best": bool(is_best),
        "heatmap_rgb": entry.heatmap_rgb,
    }


def failed_filmstrip_entry(edits: Any, rationale: str, exc: Exception) -> Dict[str, Any]:
    return {
        "edits": [copy.deepcopy(dict(edit)) for edit in edits],
        "v_score": None,
        "rgb_path": None,
        "rationale": rationale,
        "is_best": False,
        "heatmap_rgb": None,
        "error": "%s: %s" % (type(exc).__name__, exc),
    }


def collect_scored_candidates(deps: LoopDeps, valid: Any, started: float, cfg: LoopConfig, clock: Any):
    """Render + verify candidates, isolating per-candidate failures.

    Returns (scored_entries, filmstrip_entries, render_cache, render_ms, budget_expired).
    A failed candidate becomes a filmstrip entry with v_score=None and is never
    added to the beam; the rest of the round continues.
    """
    scored: List[BeamEntry] = []
    filmstrip_entries: List[Dict[str, Any]] = []
    render_cache: Dict[str, Tuple[Any, Any]] = {}
    render_ms = 0.0
    budget_expired = False
    outcomes = None
    if deps.render_many is not None:
        if clock() - started >= cfg.wall_clock_budget_s:
            budget_expired = True
        else:
            try:
                batch = list(deps.render_many([list(item[0]) for item in valid]))
                if len(batch) == len(valid):
                    outcomes = batch
            except Exception:
                outcomes = None
    if outcomes is not None:
        for (edits, rationale), outcome in zip(valid, outcomes):
            try:
                entry, _out, verdict = score_one(deps, edits, rationale, outcome)
            except Exception as exc:
                filmstrip_entries.append(failed_filmstrip_entry(edits, rationale, exc))
                continue
            render_ms = max(render_ms, float(_get(outcome, "render_ms", 0.0) or 0.0))
            scored.append(entry)
            render_cache[_edits_key(edits)] = (outcome, verdict)
            filmstrip_entries.append(filmstrip_entry(entry))
        return scored, filmstrip_entries, render_cache, render_ms, budget_expired
    for edits, rationale in valid:
        if clock() - started >= cfg.wall_clock_budget_s:
            budget_expired = True
            break
        try:
            outcome = deps.render(list(edits))
            entry, _out, verdict = score_one(deps, edits, rationale, outcome)
        except Exception as exc:
            filmstrip_entries.append(failed_filmstrip_entry(edits, rationale, exc))
            continue
        render_ms = max(render_ms, float(_get(outcome, "render_ms", 0.0) or 0.0))
        scored.append(entry)
        render_cache[_edits_key(edits)] = (outcome, verdict)
        filmstrip_entries.append(filmstrip_entry(entry))
    return scored, filmstrip_entries, render_cache, render_ms, budget_expired
