"""Stage-2 zero-token micro-polish (spec 5.6). Pure Python; no bpy, no network.

Coordinates + Nelder-Mead refinement over an injected score_fn(edits) -> V.
Decaying step sizes: position 0.08 -> 0.015 m, rotation 8 -> 1.5 deg,
light energy 15% -> 3% (relative). Default budget is 12 score_fn evaluations.

Public seam:
    polish(leader, score_fn, budget=12) -> PolishResult(edits, V_before, V_after,
                                                         polish_ms, evals, improved)
"""

import copy
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Sequence, Tuple

from .dsl_types import OP_SET_LIGHT, OP_SET_TRANSFORM
from .nelder_mead import nelder_mead

DEFAULT_MAX_EVALS = 12
POS_STEP_START = 0.08
POS_STEP_END = 0.015
ROT_STEP_START = 8.0
ROT_STEP_END = 1.5
ENERGY_STEP_START = 0.15
ENERGY_STEP_END = 0.03
STEP_DECAY = 0.75
MIN_IMPROVEMENT = 1e-6
MAX_POS_DRIFT_M = 0.5
MAX_ROT_DRIFT_DEG = 45.0
MAX_ENERGY_W = 1e5
ENERGY_FALLBACK_SCALE_W = 100.0
NM_MAX_DIMS = 3
MIN_DELTA = 1e-12
KIND_POS = "pos"
KIND_ROT = "rot"
KIND_ENERGY = "energy"
KIND_STEPS = {
    KIND_POS: (POS_STEP_START, POS_STEP_END),
    KIND_ROT: (ROT_STEP_START, ROT_STEP_END),
    KIND_ENERGY: (ENERGY_STEP_START, ENERGY_STEP_END),
}


@dataclass(frozen=True)
class PolishResult:
    edits: Tuple[Dict[str, Any], ...]
    V_before: float
    V_after: float
    polish_ms: float
    evals: int
    improved: bool


@dataclass(frozen=True)
class _Param:
    edit_index: int
    field: str
    component: int
    kind: str
    low: float
    high: float


def step_fraction(kind: str, iteration: int) -> float:
    """Decaying step for a parameter kind at sweep/iteration index."""
    if kind not in KIND_STEPS:
        raise ValueError("unknown parameter kind: %r" % (kind,))
    start, floor = KIND_STEPS[kind]
    decay = STEP_DECAY ** max(0, int(iteration))
    return max(floor, start * decay)


def _resolve_max_evals(budget: Any) -> int:
    if budget is None:
        return DEFAULT_MAX_EVALS
    if isinstance(budget, dict):
        return max(0, int(budget.get("max_evals", DEFAULT_MAX_EVALS)))
    if isinstance(budget, (int, float)) and not isinstance(budget, bool):
        return max(0, int(budget))
    raise TypeError("budget must be an int, dict or None")


def _extract_params(edits: Sequence[Dict[str, Any]]) -> List[_Param]:
    params: List[_Param] = []
    for index, edit in enumerate(edits):
        if not isinstance(edit, dict):
            continue
        op = edit.get("op")
        if op == OP_SET_TRANSFORM:
            _add_vector_params(params, edit, index, "location", KIND_POS, MAX_POS_DRIFT_M)
            _add_vector_params(params, edit, index, "rotation_euler_deg", KIND_ROT, MAX_ROT_DRIFT_DEG)
        elif op == OP_SET_LIGHT:
            energy = edit.get("energy")
            if isinstance(energy, (int, float)) and not isinstance(energy, bool):
                params.append(_Param(index, "energy", 0, KIND_ENERGY, 0.0, MAX_ENERGY_W))
            _add_vector_params(params, edit, index, "location", KIND_POS, MAX_POS_DRIFT_M)
            _add_vector_params(params, edit, index, "rotation_euler_deg", KIND_ROT, MAX_ROT_DRIFT_DEG)
    return params


def _add_vector_params(
    params: List[_Param], edit: Dict[str, Any], index: int, field: str, kind: str, drift: float
) -> None:
    vector = edit.get(field)
    if not isinstance(vector, (list, tuple)):
        return
    for component in range(min(3, len(vector))):
        value = float(vector[component])
        params.append(_Param(index, field, component, kind, value - drift, value + drift))


def _get_param(edits: Sequence[Dict[str, Any]], param: _Param) -> float:
    edit = edits[param.edit_index]
    if param.kind == KIND_ENERGY:
        return float(edit["energy"])
    return float(edit[param.field][param.component])


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _apply_params(
    edits: Sequence[Dict[str, Any]], params: Sequence[_Param], values: Sequence[float]
) -> List[Dict[str, Any]]:
    new_edits = copy.deepcopy(list(edits))
    for param, value in zip(params, values):
        clamped = _clamp(float(value), param.low, param.high)
        edit = new_edits[param.edit_index]
        if param.kind == KIND_ENERGY:
            edit["energy"] = clamped
        else:
            vector = list(edit[param.field])
            vector[param.component] = clamped
            edit[param.field] = vector
    return new_edits


def _candidate_value(param: _Param, current: float, sign: float, fraction: float) -> float:
    if param.kind == KIND_ENERGY:
        if current > 0.0:
            return current * (1.0 + sign * fraction)
        return sign * fraction * ENERGY_FALLBACK_SCALE_W
    return current + sign * fraction


def _coordinate_descent(
    edits: List[Dict[str, Any]],
    params: Sequence[_Param],
    score_fn: Callable[[List[Dict[str, Any]]], float],
    best_v: float,
    evals: int,
    coord_limit: int,
) -> Tuple[List[Dict[str, Any]], float, int, List[float], int]:
    gains = [0.0] * len(params)
    iteration = 0
    while evals < coord_limit and params:
        improved_any = False
        decay = STEP_DECAY ** iteration
        for p_index, param in enumerate(params):
            if evals >= coord_limit:
                break
            current = _get_param(edits, param)
            for sign in (1.0, -1.0):
                if evals >= coord_limit:
                    break
                fraction = step_fraction(param.kind, iteration)
                value = _clamp(
                    _candidate_value(param, current, sign, fraction), param.low, param.high
                )
                if abs(value - current) < MIN_DELTA:
                    continue
                candidate = _apply_params(edits, [param], [value])
                score = float(score_fn(candidate))
                evals += 1
                if score < best_v - MIN_IMPROVEMENT:
                    gains[p_index] = max(gains[p_index], best_v - score)
                    best_v = score
                    edits = candidate
                    current = value
                    improved_any = True
                    break
        iteration += 1
        if not improved_any and step_fraction(KIND_POS, iteration) <= POS_STEP_END:
            break
    return edits, best_v, evals, gains, iteration


def polish(
    leader: Sequence[Dict[str, Any]],
    score_fn: Callable[[List[Dict[str, Any]]], float],
    budget: Any = DEFAULT_MAX_EVALS,
) -> PolishResult:
    """Refine a leader edit set with zero API tokens; never returns a worse V."""
    started = time.perf_counter()
    max_evals = _resolve_max_evals(budget)
    best_edits = copy.deepcopy(list(leader))
    params = _extract_params(best_edits)
    evals = 0
    best_v = float(score_fn(copy.deepcopy(best_edits)))
    evals += 1
    v_before = best_v
    if not params or evals >= max_evals:
        return PolishResult(
            edits=tuple(best_edits),
            V_before=v_before,
            V_after=best_v,
            polish_ms=(time.perf_counter() - started) * 1000.0,
            evals=evals,
            improved=False,
        )
    nm_dims = min(len(params), NM_MAX_DIMS)
    reserve = min(max_evals - evals, nm_dims + 2)
    coord_limit = max_evals - reserve
    if coord_limit <= evals:
        coord_limit = max_evals
        reserve = 0
    best_edits, best_v, evals, gains, iteration = _coordinate_descent(
        best_edits, params, score_fn, best_v, evals, coord_limit
    )
    remaining = max_evals - evals
    if reserve > 0 and remaining >= 2:
        order = sorted(range(len(params)), key=lambda i: (-gains[i], i))[:nm_dims]
        selected = [params[i] for i in order]
        x0 = [_get_param(best_edits, param) for param in selected]
        steps = [step_fraction(param.kind, iteration) for param in selected]
        base_edits = best_edits

        def evaluate(point: Sequence[float]) -> float:
            candidate = _apply_params(base_edits, selected, point)
            return float(score_fn(candidate))

        x_best, v_best, used = nelder_mead(x0, best_v, evaluate, steps, remaining)
        evals += used
        if v_best < best_v - MIN_IMPROVEMENT:
            best_v = v_best
            best_edits = _apply_params(base_edits, selected, x_best)
    improved = best_v < v_before - MIN_IMPROVEMENT
    return PolishResult(
        edits=tuple(best_edits),
        V_before=v_before,
        V_after=best_v,
        polish_ms=(time.perf_counter() - started) * 1000.0,
        evals=evals,
        improved=improved,
    )
