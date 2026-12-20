"""Public types and constants for the BlendLoop beam-search loop controller."""

import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

BEAM_WIDTH = 2
K_CANDIDATES = 4
STALL_ROUNDS = 3
# S2b-v2: 0.01% relative (was 0.5%); V deltas on real scenes are often 0.1-0.4%.
STALL_IMPROVEMENT_THRESHOLD = 0.0001
DEFAULT_WALL_CLOCK_BUDGET_S = 60.0
DEFAULT_POLISH_MAX_EVALS = 12
MIN_IMPROVEMENT = 1e-6
STALL_MIN_DENOMINATOR = 1e-9
MAX_VALIDATION_ERRORS = 8
MAX_RETRY_ERROR_CHARS = 1200


@dataclass(frozen=True)
class LoopDeps:
    """Injected seams: proposer, renderer, verifier, prompt prefix, clock."""

    prefix: Dict[str, Any]
    reference: Any
    propose: Callable[[Dict[str, Any], List[Dict[str, Any]]], Tuple[List[Dict[str, Any]], Dict[str, Any]]]
    render: Callable[[List[Dict[str, Any]]], Any]
    verify: Callable[[Any, Any], Any]
    scene_index: Any = None
    scope: Any = None
    render_many: Optional[Callable[[List[List[Dict[str, Any]]]], List[Any]]] = None
    image_uri: Optional[Callable[[str], str]] = None
    save_heatmap: Optional[Callable[[Any, int], str]] = None
    polish_fn: Optional[Callable[..., Any]] = None
    on_round: Optional[Callable[[Dict[str, Any], Tuple[Dict[str, Any], ...]], None]] = None
    should_stop: Optional[Callable[[], bool]] = None
    clock: Callable[[], float] = time.monotonic


@dataclass(frozen=True)
class LoopConfig:
    wall_clock_budget_s: float = DEFAULT_WALL_CLOCK_BUDGET_S
    max_rounds: Optional[int] = None
    beam_width: int = BEAM_WIDTH
    k_candidates: int = K_CANDIDATES
    stall_rounds: int = STALL_ROUNDS
    stall_threshold: float = STALL_IMPROVEMENT_THRESHOLD
    polish_enabled: bool = True
    polish_max_evals: int = DEFAULT_POLISH_MAX_EVALS
    system: str = "S2b"
    state_path: Optional[str] = None


@dataclass(frozen=True)
class LoopResult:
    rounds: Tuple[Dict[str, Any], ...]
    best_edits: Tuple[Dict[str, Any], ...]
    best_v: float
    start_v: float
    stop_reason: str
    rounds_completed: int
    est_usd_total: float
    model_mix: Dict[str, int]
    final: Dict[str, Any]
    start_render: Optional[str]
    final_render: Optional[str]
    system: str
    beam_v: Tuple[float, ...]
    prefix_hash: str
    filmstrip: Tuple[Tuple[Dict[str, Any], ...], ...] = ()

    def to_instance_fields(self) -> Dict[str, Any]:
        """Loop-owned part of the site's per-instance JSON (rounds + final)."""
        return {
            "rounds": [dict(record) for record in self.rounds],
            "final": dict(self.final),
        }

    def to_dict(self) -> Dict[str, Any]:
        payload = self.to_instance_fields()
        payload.update(
            {
                "system": self.system,
                "best_v": self.best_v,
                "start_v": self.start_v,
                "stop_reason": self.stop_reason,
                "best_edits": [dict(edit) for edit in self.best_edits],
                "beam_v": list(self.beam_v),
                "start_render": self.start_render,
                "final_render": self.final_render,
                "prefix_hash": self.prefix_hash,
            }
        )
        return payload
