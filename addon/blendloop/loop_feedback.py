"""Round-outcome feedback for the VLM proposer (S2b-v2 stall fix).

Pure Python; no IO, no bpy. The loop feeds each round's candidate outcomes back
to the model so it can see which edit sets were accepted, rejected, duplicated
or no-ops instead of resubmitting the same edits every round.
"""

from typing import Any, Dict, Iterable, List, Set

from .loop_helpers import _edits_key

STATUS_ACCEPTED = "accepted_new_best"
STATUS_REJECTED = "rejected"
STATUS_DUPLICATE = "duplicate"
STATUS_NO_CHANGE = "no_change"
STATUS_FAILED = "failed"
MAX_RATIONALE_CHARS = 200
MAX_ERROR_CHARS = 200
V_DIGITS = 6


def build_round_feedback(
    entries: Iterable[Dict[str, Any]],
    prev_best_v: float,
    prior_keys: Set[str],
    min_improvement: float,
) -> List[Dict[str, Any]]:
    """Summarise one round's candidates with V and a status for the next round."""
    feedback: List[Dict[str, Any]] = []
    for entry in entries:
        edits = [dict(edit) for edit in entry.get("edits", [])]
        key = _edits_key(edits)
        v_score = entry.get("v_score")
        if v_score is None:
            status = STATUS_FAILED
        elif not edits:
            status = STATUS_NO_CHANGE
        elif key in prior_keys:
            status = STATUS_DUPLICATE
        elif float(v_score) < float(prev_best_v) - float(min_improvement):
            status = STATUS_ACCEPTED
        else:
            status = STATUS_REJECTED
        item: Dict[str, Any] = {
            "edits": edits,
            "rationale": str(entry.get("rationale", ""))[:MAX_RATIONALE_CHARS],
            "V": None if v_score is None else round(float(v_score), V_DIGITS),
            "status": status,
        }
        if entry.get("error"):
            item["error"] = str(entry["error"])[:MAX_ERROR_CHARS]
        feedback.append(item)
    return feedback


def update_tried_keys(
    tried_keys: Set[str],
    feedback: List[Dict[str, Any]],
    leader_edits: Iterable[Dict[str, Any]],
) -> Set[str]:
    """Return a new tried-key set containing this round's candidates and leader."""
    updated = set(tried_keys)
    for item in feedback:
        updated.add(_edits_key(item.get("edits", [])))
    updated.add(_edits_key([dict(edit) for edit in leader_edits]))
    return updated
