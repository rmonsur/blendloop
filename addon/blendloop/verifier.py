"""Deterministic pixel + signed residual heatmap verifier (spec 5.5).

Pure numpy, no AI models, no bpy import. Public seam:

    score(candidate, reference, boxes=None) -> VerifierResult

candidate/reference are Frame(rgb, depth=None, mask=None) or raw (H, W, 3) RGB
arrays (float in [0, 1] or uint8). Lower V is better.

    V(C, R) = W_PIX  * photometric_L2(C, R)        (RMSE over RGB)
            + W_EDGE * L1(SobelEdges(C), SobelEdges(R))
            + W_LUM  * |mean_luma(C) - mean_luma(R)|
            + W_HIST * EMD(color_histograms(C), color_histograms(R))
            + W_SIL  * (1.0 - Silhouette_IoU(Depth(C), EdgeMask(R)))

Weights below are placeholders; Agent 2 freezes them in bench/PROTOCOL.md as
lines like `W_PIX = 1.0` (test_weights_frozen_match_protocol guards drift).
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from .scene_types import GRID_DIVISIONS, QUADRANT_NAMES

# Verifier weights (placeholders until frozen in bench/PROTOCOL.md).
W_PIX = 1.0
W_EDGE = 0.5
W_LUM = 1.0
W_HIST = 0.5
W_SIL = 1.0

# ITU-R BT.601 luma weights.
LUMA_R = 0.299
LUMA_G = 0.587
LUMA_B = 0.114

HIST_BINS = 32
SOBEL_NORM = 4.0
NEUTRAL_THRESHOLD = 0.05
DEPTH_FOREGROUND_MIN = 0.0
# Foreground depth must be closer than this; backgrounds are 65504 (Blender 3.6
# half-float EXR) or ~1e10 / inf (Blender 5.x), all above this cutoff.
DEPTH_FOREGROUND_MAX = 1e4
EDGE_MASK_THRESHOLD = 0.1
HEATMAP_BASE_GREY = 64
HEATMAP_SPAN = 191
GRID_COLOR = (96, 96, 96)
WIREFRAME_COLOR = (224, 224, 224)


@dataclass(frozen=True)
class Frame:
    """One rendered view: RGB always; depth and/or silhouette mask optional."""

    rgb: np.ndarray
    depth: Optional[np.ndarray] = None
    mask: Optional[np.ndarray] = None


@dataclass(frozen=True)
class VerifierResult:
    V: float
    heatmap_rgb: np.ndarray
    quadrant_errors: Dict[str, Dict[str, float]]
    terms: Dict[str, float]


def _coerce_frame(value: Any) -> Frame:
    if isinstance(value, Frame):
        return value
    return Frame(rgb=value)


def _to_rgb(frame: Frame) -> np.ndarray:
    rgb = np.asarray(frame.rgb)
    if rgb.dtype == np.uint8:
        rgb = rgb.astype(np.float64) / 255.0
    else:
        rgb = rgb.astype(np.float64)
    if rgb.ndim == 3 and rgb.shape[2] == 4:
        rgb = rgb[:, :, :3]
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("rgb must have shape (H, W, 3) or (H, W, 4)")
    return np.clip(rgb, 0.0, 1.0)


def _luma(rgb: np.ndarray) -> np.ndarray:
    return LUMA_R * rgb[:, :, 0] + LUMA_G * rgb[:, :, 1] + LUMA_B * rgb[:, :, 2]


def _photometric_l2(c: np.ndarray, r: np.ndarray) -> float:
    return float(np.sqrt(np.mean((c - r) ** 2)))


def _sobel_magnitude(luma: np.ndarray) -> np.ndarray:
    padded = np.pad(luma, 1, mode="edge")
    gx = (
        padded[:-2, 2:] + 2.0 * padded[1:-1, 2:] + padded[2:, 2:]
        - padded[:-2, :-2] - 2.0 * padded[1:-1, :-2] - padded[2:, :-2]
    )
    gy = (
        padded[2:, :-2] + 2.0 * padded[2:, 1:-1] + padded[2:, 2:]
        - padded[:-2, :-2] - 2.0 * padded[:-2, 1:-1] - padded[:-2, 2:]
    )
    return np.sqrt(gx * gx + gy * gy) / SOBEL_NORM


def _edge_l1(c: np.ndarray, r: np.ndarray) -> float:
    edges_c = _sobel_magnitude(_luma(c))
    edges_r = _sobel_magnitude(_luma(r))
    return float(np.mean(np.abs(edges_c - edges_r)))


def _luma_delta(c: np.ndarray, r: np.ndarray) -> float:
    return float(abs(np.mean(_luma(c)) - np.mean(_luma(r))))


def _histogram_emd(c: np.ndarray, r: np.ndarray) -> float:
    """Per-channel 1-D Wasserstein distance between colour histograms."""
    total = 0.0
    for channel in range(3):
        hist_c, _ = np.histogram(c[:, :, channel], bins=HIST_BINS, range=(0.0, 1.0))
        hist_r, _ = np.histogram(r[:, :, channel], bins=HIST_BINS, range=(0.0, 1.0))
        prob_c = hist_c.astype(np.float64) / max(float(hist_c.sum()), 1.0)
        prob_r = hist_r.astype(np.float64) / max(float(hist_r.sum()), 1.0)
        cdf_diff = np.abs(np.cumsum(prob_c) - np.cumsum(prob_r))
        total += float(cdf_diff.sum()) / (HIST_BINS - 1)
    return total / 3.0


def _depth_mask(depth: Any, shape: Tuple[int, int]) -> Optional[np.ndarray]:
    if depth is None:
        return None
    arr = np.asarray(depth, dtype=np.float64)
    if arr.shape != shape:
        raise ValueError("depth shape %r does not match rgb shape %r" % (arr.shape, shape))
    return np.isfinite(arr) & (arr > DEPTH_FOREGROUND_MIN) & (arr < DEPTH_FOREGROUND_MAX)


def _explicit_mask(mask: Any, shape: Tuple[int, int]) -> Optional[np.ndarray]:
    if mask is None:
        return None
    arr = np.asarray(mask)
    if arr.shape != shape:
        raise ValueError("mask shape %r does not match rgb shape %r" % (arr.shape, shape))
    return arr > 0.5


def _candidate_mask(frame: Frame, rgb: np.ndarray) -> Optional[np.ndarray]:
    shape = rgb.shape[:2]
    explicit = _explicit_mask(frame.mask, shape)
    if explicit is not None:
        return explicit
    return _depth_mask(frame.depth, shape)


def _reference_mask(frame: Frame, rgb: np.ndarray) -> np.ndarray:
    shape = rgb.shape[:2]
    explicit = _explicit_mask(frame.mask, shape)
    if explicit is not None:
        return explicit
    depth = _depth_mask(frame.depth, shape)
    if depth is not None:
        return depth
    return _sobel_magnitude(_luma(rgb)) > EDGE_MASK_THRESHOLD


def _silhouette_term(candidate: Frame, reference: Frame, c: np.ndarray, r: np.ndarray) -> float:
    mask_c = _candidate_mask(candidate, c)
    if mask_c is None:
        return 0.0
    mask_r = _reference_mask(reference, r)
    union = int(np.logical_or(mask_c, mask_r).sum())
    if union == 0:
        return 0.0
    intersection = int(np.logical_and(mask_c, mask_r).sum())
    return 1.0 - float(intersection) / float(union)


def _split_indices(size: int) -> Sequence[int]:
    parts = np.array_split(np.arange(size), GRID_DIVISIONS)
    return [0] + [int(part[-1]) + 1 for part in parts]


def _quadrant_errors(c: np.ndarray, r: np.ndarray) -> Dict[str, Dict[str, float]]:
    height, width = c.shape[:2]
    row_edges = _split_indices(height)
    col_edges = _split_indices(width)
    luma_c = _luma(c)
    luma_r = _luma(r)
    errors = {}
    index = 0
    for row in range(GRID_DIVISIONS):
        for col in range(GRID_DIVISIONS):
            r0, r1 = row_edges[row], row_edges[row + 1]
            c0, c1 = col_edges[col], col_edges[col + 1]
            cell_c = c[r0:r1, c0:c1]
            cell_r = r[r0:r1, c0:c1]
            l2 = float(np.sqrt(np.mean((cell_c - cell_r) ** 2))) if cell_c.size else 0.0
            luma_delta = float(np.mean(luma_r[r0:r1, c0:c1]) - np.mean(luma_c[r0:r1, c0:c1]))
            errors[QUADRANT_NAMES[index]] = {"l2": l2, "luma_delta": luma_delta}
            index += 1
    return errors


def _draw_rect(heat: np.ndarray, u0: float, v0: float, u1: float, v1: float) -> None:
    height, width = heat.shape[:2]
    col0 = int(round(min(max(u0, 0.0), 1.0) * (width - 1)))
    col1 = int(round(min(max(u1, 0.0), 1.0) * (width - 1)))
    row0 = int(round((1.0 - min(max(v1, 0.0), 1.0)) * (height - 1)))
    row1 = int(round((1.0 - min(max(v0, 0.0), 1.0)) * (height - 1)))
    heat[row0, col0:col1 + 1] = WIREFRAME_COLOR
    heat[row1, col0:col1 + 1] = WIREFRAME_COLOR
    heat[row0:row1 + 1, col0] = WIREFRAME_COLOR
    heat[row0:row1 + 1, col1] = WIREFRAME_COLOR


def _box_field(box: Any, name: str) -> float:
    if isinstance(box, dict):
        return float(box[name])
    return float(getattr(box, name))


def _heatmap(r: np.ndarray, c: np.ndarray, boxes: Optional[Sequence[Any]] = None) -> np.ndarray:
    """Signed residual map: red = R > C, blue = C > R, grey when |d| < 0.05."""
    delta = np.mean(r - c, axis=2)
    positive = np.clip(delta, 0.0, 1.0)
    negative = np.clip(-delta, 0.0, 1.0)
    heat = np.empty(delta.shape + (3,), dtype=np.uint8)
    heat[...] = HEATMAP_BASE_GREY
    heat[:, :, 0] = HEATMAP_BASE_GREY + np.round(positive * HEATMAP_SPAN).astype(np.int32)
    heat[:, :, 2] = HEATMAP_BASE_GREY + np.round(negative * HEATMAP_SPAN).astype(np.int32)
    heat[np.abs(delta) < NEUTRAL_THRESHOLD] = HEATMAP_BASE_GREY
    height, width = delta.shape
    for index in _split_indices(height)[1:-1]:
        heat[index, :] = GRID_COLOR
    for index in _split_indices(width)[1:-1]:
        heat[:, index] = GRID_COLOR
    for box in boxes or ():
        _draw_rect(
            heat,
            _box_field(box, "u0"),
            _box_field(box, "v0"),
            _box_field(box, "u1"),
            _box_field(box, "v1"),
        )
    return heat


def score(candidate: Any, reference: Any, boxes: Optional[Sequence[Any]] = None) -> VerifierResult:
    """Compute V(C, R), signed heatmap and per-quadrant error table."""
    frame_c = _coerce_frame(candidate)
    frame_r = _coerce_frame(reference)
    c = _to_rgb(frame_c)
    r = _to_rgb(frame_r)
    if c.shape != r.shape:
        raise ValueError("candidate %r and reference %r shapes differ" % (c.shape, r.shape))
    terms = {
        "pix": W_PIX * _photometric_l2(c, r),
        "edge": W_EDGE * _edge_l1(c, r),
        "lum": W_LUM * _luma_delta(c, r),
        "hist": W_HIST * _histogram_emd(c, r),
        "sil": W_SIL * _silhouette_term(frame_c, frame_r, c, r),
    }
    return VerifierResult(
        V=float(sum(terms.values())),
        heatmap_rgb=_heatmap(r, c, boxes),
        quadrant_errors=_quadrant_errors(c, r),
        terms=terms,
    )


def score_views(
    candidates: Sequence[Any], references: Sequence[Any], boxes: Optional[Sequence[Any]] = None
) -> VerifierResult:
    """Score the same candidate from several fixed views; V is the mean over views.

    Heatmap and quadrant errors come from the primary (first) view; each term in
    ``terms`` is the mean of that term across views.
    """
    if not candidates or len(candidates) != len(references):
        raise ValueError("score_views needs matching non-empty candidate/reference lists")
    results = [score(candidate, reference, boxes=boxes) for candidate, reference in zip(candidates, references)]
    if len(results) == 1:
        return results[0]
    terms = {
        key: float(sum(result.terms[key] for result in results)) / len(results)
        for key in results[0].terms
    }
    primary = results[0]
    return VerifierResult(
        V=float(sum(result.V for result in results)) / len(results),
        heatmap_rgb=primary.heatmap_rgb,
        quadrant_errors=primary.quadrant_errors,
        terms=terms,
    )
