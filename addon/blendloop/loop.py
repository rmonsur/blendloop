"""Beam-search loop controller (spec 5.6). No bpy, no network; all IO injected.

Public seam:
    run_loop(deps, config) -> LoopResult

Per round: build the dynamic tail message from the current beam leader
(render + signed residual heatmap + quadrant errors + top-3 history + the
previous round's candidate outcomes), call the injected proposer, validate
candidates through dsl, render + verify them, update the beam (width 2), and
run zero-token micro-polish on a new leader. Stops on wall-clock budget,
max_rounds, or 3 consecutive rounds with < 0.01% improvement (S2b-v2).
"""

import copy
import dataclasses
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from . import loop_feedback, micro_polish, prompt_builder
from .loop_helpers import (
    BeamEntry,
    _build_round_record,
    _coerce_config,
    _edits_key,
    _get,
    _state_payload,
    _update_beam,
    _write_state,
    collect_scored_candidates,
    image_uri,
    propose_and_validate,
    save_heatmap,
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


def _polish_leader(
    deps: LoopDeps,
    cfg: LoopConfig,
    beam: List[BeamEntry],
    render_cache: Dict[str, Tuple[Any, Any]],
) -> Tuple[float, Optional[float], Optional[float]]:
    """Micro-polish the beam leader; render/verify failures never crash the loop."""
    v_before = beam[0].v
    polish_fn = deps.polish_fn or micro_polish.polish

    def score_fn(candidate_edits: List[Dict[str, Any]]) -> float:
        key = _edits_key(candidate_edits)
        cached = render_cache.get(key)
        if cached is None:
            try:
                outcome = deps.render(list(candidate_edits))
                verdict = deps.verify(outcome, deps.reference)
            except Exception:
                return float("inf")
            render_cache[key] = (outcome, verdict)
        return float(render_cache[key][1].V)

    try:
        result = polish_fn(list(beam[0].edits), score_fn, {"max_evals": cfg.polish_max_evals})
    except Exception:
        return 0.0, None, None
    polish_ms = float(_get(result, "polish_ms", 0.0) or 0.0)
    v_after = float(result.V_after)
    if v_after < beam[0].v - MIN_IMPROVEMENT:
        polished_edits = tuple(result.edits)
        key = _edits_key(polished_edits)
        if key not in render_cache:
            try:
                outcome = deps.render(list(polished_edits))
                render_cache[key] = (outcome, deps.verify(outcome, deps.reference))
            except Exception:
                return polish_ms, v_before, v_after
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


def _finalize_result(
    rounds: List[Dict[str, Any]],
    beam: List[BeamEntry],
    cfg: LoopConfig,
    start_v: float,
    start_render: Optional[str],
    filmstrip_rounds: List[Tuple[Dict[str, Any], ...]],
    stop_reason: str,
    deps: LoopDeps,
) -> LoopResult:
    est_usd_total = float(sum(record["est_usd"] for record in rounds))
    est_reference_total = float(
        sum(record.get("est_usd_at_reference_price", 0.0) for record in rounds)
    )
    model_mix = dict(Counter(record["served_model"] for record in rounds if record["served_model"]))
    best = beam[0]
    final = {
        "V": float(best.v),
        "est_usd_total": est_usd_total,
        "est_usd_at_reference_price": est_reference_total,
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
    tried_keys = {_edits_key(())}
    last_feedback: Optional[List[Dict[str, Any]]] = None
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
        if deps.should_stop is not None and deps.should_stop():
            stop_reason = "cancelled"
            break
        leader = beam[0]
        if leader.heatmap_path is None:
            leader = dataclasses.replace(
                leader, heatmap_path=save_heatmap(deps, leader.heatmap_rgb, round_idx)
            )
            beam[0] = leader
        tail.append(
            prompt_builder.make_round_message(
                round_idx,
                image_uri(deps, leader.rgb_path),
                image_uri(deps, leader.heatmap_path),
                leader.quadrant_errors,
                history,
                last_round=last_feedback,
            )
        )
        valid, telemetry, invalid_count = propose_and_validate(deps, tail, cfg)
        prev_best_v = leader.v
        polish_ms = 0.0
        v_before_polish: Optional[float] = None
        v_after_polish: Optional[float] = None
        round_entries: Tuple[Dict[str, Any], ...] = ()
        if valid:
            scored, filmstrip_entries, render_cache, render_ms, budget_expired = (
                collect_scored_candidates(deps, valid, started, cfg, clock)
            )
            if scored:
                beam = _update_beam(beam, scored, cfg.beam_width)
                new_leader = beam[0].v < prev_best_v - MIN_IMPROVEMENT
                if cfg.polish_enabled and new_leader and not budget_expired:
                    polish_ms, v_before_polish, v_after_polish = _polish_leader(
                        deps, cfg, beam, render_cache
                    )
                best_key = _edits_key(beam[0].edits)
                for item in filmstrip_entries:
                    item["is_best"] = item["v_score"] is not None and _edits_key(item["edits"]) == best_key
                round_entries = tuple(filmstrip_entries)
            else:
                render_ms = 0.0
        else:
            render_ms = 0.0
            budget_expired = False
        filmstrip_rounds.append(round_entries)
        last_feedback = loop_feedback.build_round_feedback(
            round_entries, prev_best_v, tried_keys, MIN_IMPROVEMENT
        )
        tried_keys = loop_feedback.update_tried_keys(
            tried_keys, last_feedback, beam[0].edits
        )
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
        if deps.on_round is not None:
            deps.on_round(rounds[-1], round_entries)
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
    return _finalize_result(
        rounds, beam, cfg, start_v, start_render, filmstrip_rounds, stop_reason, deps
    )
