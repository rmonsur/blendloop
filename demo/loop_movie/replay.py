"""Replay a logged BlendLoop loop.json into per-round scene states (no bpy).

Used by demo/loop_movie/make_movie.py and composite.py, and unit-tested in
tests/test_loop_movie.py. Only data recorded in loop.json and start_state.json
is used; no model calls are made. loop.json stores each round's best (leader)
candidate edits, so the movie ghosts that candidate's target pose; rejected
candidates are not logged in loop.json and are not shown.
"""

import copy
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.join(os.path.dirname(HERE), "voxel_diorama")
if DEMO_DIR not in sys.path:
    sys.path.insert(0, DEMO_DIR)

from scene_spec import MOVABLE_OBJECTS  # noqa: E402

FPS = 24
INTRO_S = 2.5
GHOST_S = 0.75
SLIDE_S = 1.25
HOLD_S = 1.0
OUTRO_FADE_S = 2.5
OUTRO_HOLD_S = 1.5
ROUND_S = GHOST_S + SLIDE_S + HOLD_S
ORBIT_DEG = 20.0
PHASE_INTRO = "intro"
PHASE_GHOST = "ghost"
PHASE_SLIDE = "slide"
PHASE_HOLD = "hold"
PHASE_OUTRO = "outro"


def load_variant(variant_dir: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    with open(os.path.join(variant_dir, "loop.json"), encoding="utf-8") as handle:
        loop = json.load(handle)
    with open(os.path.join(variant_dir, "start_state.json"), encoding="utf-8") as handle:
        start_state = json.load(handle)
    return loop, start_state


def round_edits(round_record: Dict[str, Any]) -> List[Dict[str, Any]]:
    candidates = (round_record.get("dsl") or {}).get("candidates") or []
    if not candidates:
        return []
    return [dict(edit) for edit in (candidates[0].get("edits") or [])]


def apply_edits_to_state(state: Dict[str, Any], edits: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return a new state with the edits applied (set_transform only)."""
    updated = copy.deepcopy(state)
    objects = updated.get("objects") or {}
    for edit in edits:
        if not isinstance(edit, dict) or edit.get("op") != "set_transform":
            raise ValueError("replay only supports set_transform edits: %r" % (edit,))
        name = edit.get("object")
        if name not in objects:
            raise ValueError("unknown object in replay edit: %r" % (name,))
        entry = objects[name]
        for field in ("location", "rotation_euler_deg", "scale"):
            if field in edit:
                entry[field] = [float(value) for value in edit[field]]
    return updated


def _pose(entry: Dict[str, Any]) -> Tuple[Tuple[float, ...], ...]:
    location = tuple(float(v) for v in entry.get("location", (0.0, 0.0, 0.0)))
    rotation = tuple(float(v) for v in entry.get("rotation_euler_deg", (0.0, 0.0, 0.0)))
    scale = tuple(float(v) for v in entry.get("scale", (1.0, 1.0, 1.0)))
    return location, rotation, scale


def changed_objects(previous: Dict[str, Any], current: Dict[str, Any]) -> List[str]:
    prev_objects = previous.get("objects") or {}
    curr_objects = current.get("objects") or {}
    names = [name for name in MOVABLE_OBJECTS if name in prev_objects and name in curr_objects]
    return sorted(name for name in names if _pose(prev_objects[name]) != _pose(curr_objects[name]))


def build_replay(loop: Dict[str, Any], start_state: Dict[str, Any]) -> Dict[str, Any]:
    rounds: List[Dict[str, Any]] = []
    previous = copy.deepcopy(start_state)
    cumulative = 0.0
    start_v = float(loop.get("start_v") or 0.0)
    for index, record in enumerate(loop.get("rounds") or []):
        edits = round_edits(record)
        snapshot = apply_edits_to_state(start_state, edits)
        cumulative += float(record.get("est_usd") or 0.0)
        rounds.append({
            "round_idx": int(record.get("round_idx", index)),
            "edits": edits,
            "v_score": float(record.get("v_score") or 0.0),
            "start_v": start_v,
            "served_model": str(record.get("served_model", "")),
            "tps": float(record.get("tps") or 0.0),
            "est_usd": float(record.get("est_usd") or 0.0),
            "cumulative_usd": cumulative,
            "invalid_json_count": int(record.get("invalid_json_count") or 0),
            "heatmap": record.get("heatmap"),
            "candidate_render": record.get("candidate_render"),
            "previous": previous,
            "snapshot": snapshot,
            "changed_objects": changed_objects(previous, snapshot),
        })
        previous = snapshot
    return {
        "rounds": rounds,
        "start_snapshot": copy.deepcopy(start_state),
        "final_snapshot": previous,
        "best_edits": loop.get("best_edits") or [],
        "stop_reason": loop.get("stop_reason"),
        "start_v": start_v,
        "best_v": loop.get("best_v"),
        "est_usd_total": loop.get("est_usd_total"),
        "budget_s": loop.get("budget_s"),
        "system": loop.get("system"),
    }


def total_duration(round_count: int) -> float:
    return INTRO_S + round_count * ROUND_S + OUTRO_FADE_S + OUTRO_HOLD_S


def total_frames(round_count: int) -> int:
    return int(round(total_duration(round_count) * FPS))


def frame_phase(time_s: float, round_count: int) -> Tuple[str, Optional[int], float]:
    """Map time in seconds -> (phase, round index or None, progress in phase)."""
    if time_s < INTRO_S:
        return PHASE_INTRO, None, min(max(time_s / INTRO_S, 0.0), 1.0)
    round_end = INTRO_S + round_count * ROUND_S
    if time_s < round_end:
        local = time_s - INTRO_S
        index = int(local // ROUND_S)
        within = local - index * ROUND_S
        if within < GHOST_S:
            return PHASE_GHOST, index, within / GHOST_S
        within -= GHOST_S
        if within < SLIDE_S:
            return PHASE_SLIDE, index, within / SLIDE_S
        return PHASE_HOLD, index, 1.0
    outro = time_s - round_end
    return PHASE_OUTRO, None, min(max(outro / OUTRO_FADE_S, 0.0), 1.0)


def orbit_angle_deg(time_s: float, duration_s: float) -> float:
    if duration_s <= 0.0:
        return 0.0
    return -ORBIT_DEG / 2.0 + ORBIT_DEG * (time_s / duration_s)
