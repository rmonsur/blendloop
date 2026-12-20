"""Fast-lane beam-search loop for S3-v2 / S4-v2 (Amendment 3). No bpy, no IO.

Same public result shape as loop.run_loop, but each round fires K single-
candidate requests concurrently, validates and renders each candidate as soon
as it returns, and never stops on stall before the wall-clock budget is spent.
The original loop.run_loop is untouched for S2a/S2b/S2b-v2/S3/S4.
"""

import copy
import dataclasses
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import dsl, fast_lane_client, loop, loop_feedback, prompt_builder
from .loop_helpers import (
    BeamEntry,
    _build_round_record,
    _coerce_config,
    _edits_key,
    _get,
    _state_payload,
    _update_beam,
    _write_state,
    failed_filmstrip_entry,
    filmstrip_entry,
    image_uri,
    save_heatmap,
    score_one,
)
from .loop_types import MIN_IMPROVEMENT, LoopConfig, LoopDeps, LoopResult

__all__ = ["run_loop"]


def _render_candidate(deps: LoopDeps, edits, rationale):
    outcome = deps.render(list(edits))
    entry, _out, verdict = score_one(deps, edits, rationale, outcome)
    return entry, outcome, verdict


def _collect_round(
    futures, deps: LoopDeps, cfg: LoopConfig, started: float, clock: Callable[[], float]
):
    """Consume model futures as they finish: validate, then render immediately."""
    scored: List[BeamEntry] = []
    filmstrip_entries: List[Dict[str, Any]] = []
    render_cache: Dict[str, Tuple[Any, Any]] = {}
    render_ms = 0.0
    telemetries: List[Dict[str, Any]] = []
    validation_invalid = 0
    budget_expired = False
    workers = max(1, int(cfg.k_candidates))
    with ThreadPoolExecutor(max_workers=workers) as render_executor:
        pending: List[Tuple[Any, str, Any]] = []
        for future in as_completed(futures):
            candidate, telemetry = future.result()
            telemetries.append(telemetry)
            if candidate is None:
                continue
            result = dsl.validate(candidate, deps.scene_index, deps.scope)
            if not result.ok:
                validation_invalid += 1
                continue
            edits, rationale = result.edits, str(candidate.get("rationale", ""))
            if clock() - started >= cfg.wall_clock_budget_s:
                budget_expired = True
                continue
            pending.append((edits, rationale, render_executor.submit(_render_candidate, deps, edits, rationale)))
        for edits, rationale, render_future in pending:
            try:
                entry, outcome, verdict = render_future.result()
            except Exception as exc:
                filmstrip_entries.append(failed_filmstrip_entry(edits, rationale, exc))
                continue
            render_ms = max(render_ms, float(_get(outcome, "render_ms", 0.0) or 0.0))
            scored.append(entry)
            render_cache[_edits_key(edits)] = (outcome, verdict)
            filmstrip_entries.append(filmstrip_entry(entry))
    telemetry = fast_lane_client.aggregate_telemetry(telemetries)
    telemetry["invalid_json_count"] = int(telemetry.get("invalid_json_count", 0) or 0) + validation_invalid
    return scored, filmstrip_entries, render_cache, render_ms, budget_expired, telemetry


def run_loop(
    deps: LoopDeps,
    config: Any = None,
    single_request: Optional[Callable[[Dict[str, Any], List[Dict[str, Any]]], Tuple[Optional[Dict[str, Any]], Dict[str, Any]]]] = None,
) -> LoopResult:
    """Run the fast-lane loop until the wall-clock budget or max_rounds."""
    if single_request is None:
        raise ValueError("fast_lane.run_loop requires a single_request callable")
    cfg = _coerce_config(config)
    clock = deps.clock
    started = clock()
    initial_outcome = deps.render([])
    initial_verdict = deps.verify(initial_outcome, deps.reference)
    start_v = float(initial_verdict.V)
    leader = BeamEntry(
        edits=(), v=start_v, rgb_path=_get(initial_outcome, "rgb_path"),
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
    stop_reason = "max_rounds"
    round_idx = 0
    workers = max(1, int(cfg.k_candidates))
    with ThreadPoolExecutor(max_workers=workers) as executor:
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
                    round_idx, image_uri(deps, leader.rgb_path), image_uri(deps, leader.heatmap_path),
                    leader.quadrant_errors, history, last_round=last_feedback,
                )
            )
            prev_best_v = leader.v
            futures = [executor.submit(single_request, deps.prefix, list(tail)) for _ in range(workers)]
            scored, filmstrip_entries, render_cache, render_ms, budget_expired, telemetry = (
                _collect_round(futures, deps, cfg, started, clock)
            )
            polish_ms = 0.0
            v_before_polish: Optional[float] = None
            v_after_polish: Optional[float] = None
            round_entries: Tuple[Dict[str, Any], ...] = ()
            if scored:
                beam = _update_beam(beam, scored, cfg.beam_width)
                new_leader = beam[0].v < prev_best_v - MIN_IMPROVEMENT
                if cfg.polish_enabled and new_leader and not budget_expired:
                    polish_ms, v_before_polish, v_after_polish = loop._polish_leader(
                        deps, cfg, beam, render_cache
                    )
                best_key = _edits_key(beam[0].edits)
                for item in filmstrip_entries:
                    item["is_best"] = item["v_score"] is not None and _edits_key(item["edits"]) == best_key
                round_entries = tuple(filmstrip_entries)
            filmstrip_rounds.append(round_entries)
            last_feedback = loop_feedback.build_round_feedback(
                round_entries, prev_best_v, tried_keys, MIN_IMPROVEMENT
            )
            tried_keys = loop_feedback.update_tried_keys(tried_keys, last_feedback, beam[0].edits)
            record = _build_round_record(
                round_idx, telemetry, int(telemetry.get("invalid_json_count", 0) or 0), render_ms,
                polish_ms, v_before_polish, v_after_polish, beam[0], beam[0], leader.heatmap_path,
            )
            record["structured_output"] = bool(telemetry.get("structured_output"))
            rounds.append(record)
            history.append({
                "round": round_idx,
                "V": round(beam[0].v, 6),
                "edits": [copy.deepcopy(dict(edit)) for edit in beam[0].edits],
            })
            history = history[-prompt_builder.MAX_HISTORY_ITEMS :]
            if deps.on_round is not None:
                deps.on_round(rounds[-1], round_entries)
            round_idx += 1
            if cfg.state_path:
                _write_state(cfg.state_path, _state_payload(rounds, beam, cfg, stop_reason=None))
            if budget_expired:
                stop_reason = "budget"
                break
    if cfg.state_path:
        _write_state(cfg.state_path, _state_payload(rounds, beam, cfg, stop_reason=stop_reason))
    return loop._finalize_result(
        rounds, beam, cfg, start_v, start_render, filmstrip_rounds, stop_reason, deps
    )
