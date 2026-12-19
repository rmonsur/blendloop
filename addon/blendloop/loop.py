"""Beam-search loop controller (spec 5.6). No bpy, no network; all IO injected.

Public seam:
    run_loop(deps, config) -> LoopResult

Per round: build the dynamic tail message from the current beam leader
(render + signed residual heatmap + quadrant errors + top-3 history), call the
injected proposer, validate candidates through dsl, render + verify them, update
the beam (width 2), and run zero-token micro-polish on a new leader. Stops on
wall-clock budget, max_rounds, or 3 consecutive rounds with < 0.5% improvement.
"""

import copy
import json
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from . import micro_polish, prompt_builder
from .loop_helpers import (
    BeamEntry,
    _build_round_record,
    _coerce_config,
    image_uri,
    propose_and_validate,
    render_candidates,
    save_heatmap,
    _edits_key,
    _get,
    _merge_telemetry,
    _state_payload,
    _update_beam,
    _validate_candidates,
    _write_state,
)
from .loop_types import (
    MAX_RETRY_ERROR_CHARS,
    MIN_IMPROVEMENT,
    STALL_MIN_DENOMINATOR,
    LoopConfig,
    LoopDeps,
    LoopResult,
)

__all__ = ["LoopConfig", "LoopDeps", "LoopResult", "MAX_RETRY_ERROR_CHARS", "run_loop"]


def _scored_entry(edits: Any, rationale: str, outcome: Any, verdict: Any) -> BeamEntry:
    return BeamEntry(
        edits=tuple(edits),
        v=float(verdict.V),
        rgb_path=_get(outcome, "rgb_path"),
        heatmap_rgb=_get(verdict, "heatmap_rgb"),
        quadrant_errors=_get(verdict, "quadrant_errors") or {},
        rationale=rationale,
    )


def _polish_leader(
    deps: LoopDeps,
    cfg: LoopConfig,
    beam: List[BeamEntry],
    render_cache: Dict[str, Tuple[Any, Any]],
) -> Tuple[float, Optional[float], Optional[float]]:
    v_before = beam[0].v
    polish_fn = deps.polish_fn or micro_polish.polish

    def score_fn(candidate_edits: List[Dict[str, Any]]) -> float:
        key = _edits_key(candidate_edits)
        cached = render_cache.get(key)
        if cached is None:
            outcome = deps.render(list(candidate_edits))
            verdict = deps.verify(outcome, deps.reference)
            render_cache[key] = (outcome, verdict)
        return float(render_cache[key][1].V)

    result = polish_fn(list(beam[0].edits), score_fn, {"max_evals": cfg.polish_max_evals})
    polish_ms = float(_get(result, "polish_ms", 0.0) or 0.0)
    v_after = float(result.V_after)
    if v_after < beam[0].v - MIN_IMPROVEMENT:
        polished_edits = tuple(result.edits)
        key = _edits_key(polished_edits)
        if key not in render_cache:
            outcome = deps.render(list(polished_edits))
            render_cache[key] = (outcome, deps.verify(outcome, deps.reference))
        outcome, verdict = render_cache[key]
        entry = BeamEntry(
            edits=polished_edits,
            v=float(verdict.V),
            rgb_path=_get(outcome, "rgb_path"),
            heatmap_rgb=_get(verdict, "heatmap_rgb"),
            quadrant_errors=_get(verdict, "quadrant_errors") or {},
            rationale=beam[0].rationale + " (polished)",
        )
        if entry.v < beam[0].v:
            beam[0] = entry
            beam.sort(key=lambda e: e.v)
    return polish_ms, v_before, v_after


def run_loop(deps: LoopDeps, config: Any = None) -> LoopResult:
    """Run the beam-search loop until budget, max_rounds or stall."""
    cfg = _coerce_config(config)
    clock = deps.clock
    started = clock()
    initial_outcome = deps.render([])
    initial_verdict = deps.verify(initial_outcome, deps.reference)
    start_v = float(initial_verdict.V)
    leader = BeamEntry(
        edits=(),
        v=start_v,
        rgb_path=_get(initial_outcome, "rgb_path"),
        heatmap_rgb=_get(initial_verdict, "heatmap_rgb"),
        quadrant_errors=_get(initial_verdict, "quadrant_errors") or {},
        rationale="initial scene",
    )
    start_render = leader.rgb_path
    beam = [leader]
    rounds: List[Dict[str, Any]] = []
    filmstrip_rounds: List[Tuple[Dict[str, Any], ...]] = []
    tail: List[Dict[str, Any]] = []
    history: List[Dict[str, Any]] = []
    stall_count = 0
    stop_reason = "max_rounds"
    round_idx = 0
    while True:
        if cfg.max_rounds is not None and round_idx >= cfg.max_rounds:
            stop_reason = "max_rounds"
            break
        if clock() - started >= cfg.wall_clock_budget_s:
            stop_reason = "budget"
            break
        leader = beam[0]
        if leader.heatmap_path is None:
            leader.heatmap_path = save_heatmap(deps, leader.heatmap_rgb, round_idx)
        tail.append(
            prompt_builder.make_round_message(
                round_idx,
                image_uri(deps, leader.rgb_path),
                image_uri(deps, leader.heatmap_path),
                leader.quadrant_errors,
                history,
            )
        )
        valid, telemetry, invalid_count = propose_and_validate(deps, tail, cfg)
        prev_best_v = leader.v
        render_ms = 0.0
        polish_ms = 0.0
        v_before_polish: Optional[float] = None
        v_after_polish: Optional[float] = None
        budget_expired = False
        if valid:
            render_cache: Dict[str, Tuple[Any, Any]] = {}
            scored: List[BeamEntry] = []
            if deps.render_many is not None:
                if clock() - started >= cfg.wall_clock_budget_s:
                    budget_expired = True
                else:
                    outcomes = list(deps.render_many([list(item[0]) for item in valid]))
                    for (edits, rationale), outcome in zip(valid, outcomes):
                        verdict = deps.verify(outcome, deps.reference)
                        render_ms = max(render_ms, float(_get(outcome, "render_ms", 0.0) or 0.0))
                        scored.append(_scored_entry(edits, rationale, outcome, verdict))
                        render_cache[_edits_key(edits)] = (outcome, verdict)
            else:
                for edits, rationale in valid:
                    if clock() - started >= cfg.wall_clock_budget_s:
                        budget_expired = True
                        break
                    outcome = deps.render(list(edits))
                    verdict = deps.verify(outcome, deps.reference)
                    render_ms = max(render_ms, float(_get(outcome, "render_ms", 0.0) or 0.0))
                    scored.append(_scored_entry(edits, rationale, outcome, verdict))
                    render_cache[_edits_key(edits)] = (outcome, verdict)
            if scored:
                beam = _update_beam(beam, scored, cfg.beam_width)
                new_leader = beam[0].v < prev_best_v - MIN_IMPROVEMENT
                if cfg.polish_enabled and new_leader and not budget_expired:
                    polish_ms, v_before_polish, v_after_polish = _polish_leader(
                        deps, cfg, beam, render_cache
                    )
                best_key = _edits_key(beam[0].edits)
                filmstrip_rounds.append(
                    tuple(
                        {
                            "edits": [copy.deepcopy(dict(edit)) for edit in entry.edits],
                            "v_score": float(entry.v),
                            "rgb_path": entry.rgb_path,
                            "rationale": entry.rationale,
                            "is_best": _edits_key(entry.edits) == best_key,
                            "heatmap_rgb": entry.heatmap_rgb,
                        }
                        for entry in scored
                    )
                )
            else:
                filmstrip_rounds.append(())
        else:
            filmstrip_rounds.append(())
        round_best = beam[0]
        rounds.append(
            _build_round_record(
                round_idx,
                telemetry,
                invalid_count,
                render_ms,
                polish_ms,
                v_before_polish,
                v_after_polish,
                beam[0],
                round_best,
                leader.heatmap_path,
            )
        )
        history.append(
            {
                "round": round_idx,
                "V": round(beam[0].v, 6),
                "edits": [copy.deepcopy(dict(edit)) for edit in round_best.edits],
            }
        )
        history = history[-prompt_builder.MAX_HISTORY_ITEMS :]
        improvement = (prev_best_v - beam[0].v) / max(abs(prev_best_v), STALL_MIN_DENOMINATOR)
        stall_count = stall_count + 1 if improvement < cfg.stall_threshold else 0
        round_idx += 1
        if cfg.state_path:
            _write_state(cfg.state_path, _state_payload(rounds, beam, cfg, stop_reason=None))
        if budget_expired:
            stop_reason = "budget"
            break
        if stall_count >= cfg.stall_rounds:
            stop_reason = "stall"
            break
    if cfg.state_path:
        _write_state(cfg.state_path, _state_payload(rounds, beam, cfg, stop_reason=stop_reason))
    est_usd_total = float(sum(record["est_usd"] for record in rounds))
    model_mix = dict(Counter(record["served_model"] for record in rounds if record["served_model"]))
    best = beam[0]
    final = {
        "V": float(best.v),
        "est_usd_total": est_usd_total,
        "model_mix": model_mix,
        "rounds_completed": len(rounds),
    }
    return LoopResult(
        rounds=tuple(rounds),
        best_edits=tuple(copy.deepcopy(dict(edit)) for edit in best.edits),
        best_v=float(best.v),
        start_v=start_v,
        stop_reason=stop_reason,
        rounds_completed=len(rounds),
        est_usd_total=est_usd_total,
        model_mix=model_mix,
        final=final,
        start_render=start_render,
        final_render=best.rgb_path,
        system=cfg.system,
        beam_v=tuple(float(entry.v) for entry in beam),
        prefix_hash=str(deps.prefix.get("system_hash", "")),
        filmstrip=tuple(filmstrip_rounds),
    )
