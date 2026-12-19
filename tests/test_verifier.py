"""TDD seam tests for blendloop.verifier.score(): V(C,R), heatmap, quadrants."""

import numpy as np
import pytest

from blendloop import verifier
from blendloop.verifier import Frame


def solid(h, w, value):
    return np.full((h, w, 3), value, dtype=np.float64)


def test_identical_candidate_and_reference_scores_zero():
    rng = np.random.default_rng(7)
    image = rng.random((24, 24, 3))
    result = verifier.score(image, image.copy())
    assert result.V == pytest.approx(0.0, abs=1e-12)
    assert set(result.quadrant_errors) == {"Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8", "Q9"}
    for cell in result.quadrant_errors.values():
        assert cell["l2"] == pytest.approx(0.0, abs=1e-12)
        assert cell["luma_delta"] == pytest.approx(0.0, abs=1e-12)
    for term in result.terms.values():
        assert term == pytest.approx(0.0, abs=1e-12)
    assert result.heatmap_rgb.shape == (24, 24, 3)
    assert result.heatmap_rgb.dtype == np.uint8


def test_pure_luminance_shift_moves_lum_term_by_hand_computed_amount():
    reference = solid(8, 8, 0.5)
    candidate = solid(8, 8, 0.7)
    result = verifier.score(candidate, reference)
    assert result.terms["pix"] == pytest.approx(verifier.W_PIX * 0.2)
    assert result.terms["lum"] == pytest.approx(verifier.W_LUM * 0.2)
    assert result.terms["edge"] == pytest.approx(0.0)
    assert result.V == pytest.approx(sum(result.terms.values()))


def test_heatmap_encodes_signed_residuals_and_neutral_band():
    # 9x9 -> grid lines at rows/cols 3 and 6; inspect pixels away from them.
    reference = np.zeros((9, 9, 3))
    candidate = np.zeros((9, 9, 3))
    candidate[0:2, 0:2] = 0.5  # C > R -> delta = -0.5 -> blue
    reference[7:9, 7:9] = 0.5  # R > C -> delta = +0.5 -> red
    candidate[4, 5] = 0.04  # |delta| < 0.05 -> neutral grey
    reference[5, 4] = 0.06  # just above neutral band -> red tint
    result = verifier.score(candidate, reference)
    heat = result.heatmap_rgb
    blue = heat[0, 0]
    assert tuple(int(v) for v in blue) == (
        verifier.HEATMAP_BASE_GREY,
        verifier.HEATMAP_BASE_GREY,
        verifier.HEATMAP_BASE_GREY + int(round(verifier.HEATMAP_SPAN * 0.5)),
    )
    red = heat[8, 8]
    assert tuple(int(v) for v in red) == (
        verifier.HEATMAP_BASE_GREY + int(round(verifier.HEATMAP_SPAN * 0.5)),
        verifier.HEATMAP_BASE_GREY,
        verifier.HEATMAP_BASE_GREY,
    )
    neutral = tuple(int(v) for v in heat[4, 5])
    assert neutral == (64, 64, 64)
    tinted = tuple(int(v) for v in heat[5, 4])
    assert tinted[0] > 64 and tinted[1] == 64 and tinted[2] == 64


def test_quadrant_table_matches_hand_computed_cells():
    # 6x6 -> 2x2 cells per quadrant, row-major from top-left.
    reference = np.zeros((6, 6, 3))
    candidate = np.zeros((6, 6, 3))
    candidate[0, 0] = 1.0  # Q1: one pixel fully wrong
    candidate[5, 5] = 0.5  # Q9: one pixel half wrong
    result = verifier.score(candidate, reference)
    q = result.quadrant_errors
    assert set(q) == {"Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8", "Q9"}
    # Q1: MSE = 3 * 1.0 / 12 = 0.25 -> RMSE 0.5; luma_delta = 0 - 1/4 = -0.25
    assert q["Q1"]["l2"] == pytest.approx(0.5)
    assert q["Q1"]["luma_delta"] == pytest.approx(-0.25)
    # Q9: MSE = 3 * 0.25 / 12 = 0.0625 -> RMSE 0.25; luma_delta = 0 - 0.5/4 = -0.125
    assert q["Q9"]["l2"] == pytest.approx(0.25)
    assert q["Q9"]["luma_delta"] == pytest.approx(-0.125)
    for name in ("Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8"):
        assert q[name]["l2"] == pytest.approx(0.0)
        assert q[name]["luma_delta"] == pytest.approx(0.0)


def test_silhouette_iou_translated_box_lowers_iou_predictably():
    depth = np.zeros((64, 64))
    depth[0:32, 0:32] = 5.0
    reference_mask = np.zeros((64, 64), dtype=bool)
    reference_mask[0:32, 16:48] = True  # shifted right by half a box width
    candidate = Frame(rgb=solid(64, 64, 0.0), depth=depth)
    reference = Frame(rgb=solid(64, 64, 0.0), mask=reference_mask)
    result = verifier.score(candidate, reference)
    # intersection 16*32, union 32*32 + 32*32 - 16*32 -> IoU = 1/3
    assert result.terms["sil"] == pytest.approx(verifier.W_SIL * (1.0 - 1.0 / 3.0))

    same = Frame(rgb=solid(64, 64, 0.0), depth=depth)
    assert verifier.score(candidate, same).terms["sil"] == pytest.approx(0.0)


def test_weights_frozen_match_protocol_constants():
    from pathlib import Path
    import re

    protocol = Path(__file__).resolve().parents[1] / "bench" / "PROTOCOL.md"
    if not protocol.exists():
        pytest.skip("bench/PROTOCOL.md not yet frozen by Agent 2")
    text = protocol.read_text()
    found = {
        match.group(1): float(match.group(2))
        for match in re.finditer(
            r"\b(W_(?:PIX|EDGE|LUM|HIST|SIL))\s*(?:[:=]|\|\s*)\s*([0-9]*\.?[0-9]+)", text
        )
    }
    expected = {
        "W_PIX": verifier.W_PIX,
        "W_EDGE": verifier.W_EDGE,
        "W_LUM": verifier.W_LUM,
        "W_HIST": verifier.W_HIST,
        "W_SIL": verifier.W_SIL,
    }
    assert found == expected, "verifier weights drifted from bench/PROTOCOL.md"


def test_silhouette_ignores_far_background_depth_sentinels():
    # Blender 3.6 EXR stores background as 65504; 5.x uses ~1e10. Neither is foreground.
    for background in (65504.0, 1e10, float("inf")):
        depth = np.full((32, 32), background, dtype=np.float64)
        depth[0:16, 0:16] = 5.0
        mask = np.zeros((32, 32), dtype=bool)
        mask[0:16, 0:16] = True
        frame = Frame(rgb=solid(32, 32, 0.0), depth=depth)
        reference = Frame(rgb=solid(32, 32, 0.0), mask=mask)
        result = verifier.score(frame, reference)
        assert result.terms["sil"] == pytest.approx(0.0), background
