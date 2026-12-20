"""Guards for the locked2 two-view voxel pipeline (pure Python, no Blender)."""

import random
import re
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
LOCKED2_DIR = REPO / "demo" / "voxel_diorama" / "locked2"
sys.path.insert(0, str(LOCKED2_DIR))
sys.path.insert(0, str(LOCKED2_DIR.parent))
sys.path.insert(0, str(REPO / "addon"))

import framing2  # noqa: E402
import make_goals2  # noqa: E402
import score2  # noqa: E402
from blendloop import verifier  # noqa: E402

LEAK_PATTERN = re.compile(r"goal|lockcheck|LOCK\.json|variant_\d", re.IGNORECASE)


def test_two_view_loop_stage_never_references_goals():
    source = (LOCKED2_DIR / "run_loop2.py").read_text(encoding="utf-8")
    hits = [line for line in source.splitlines() if LEAK_PATTERN.search(line)]
    assert hits == [], "run_loop2.py must not reference goals: %r" % hits


def test_generator_is_deterministic():
    first = make_goals2.make_variant(random.Random(make_goals2.SEED))
    second = make_goals2.make_variant(random.Random(make_goals2.SEED))
    assert first == second


def test_goals_are_visible_from_both_cameras_and_clear():
    rng = random.Random(make_goals2.SEED)
    for _ in range(make_goals2.N_VARIANTS):
        variant = make_goals2.make_variant(rng)
        assert len(variant["moved"]) == make_goals2.OBJECTS_MOVED_PER_VARIANT
        spots = {name: entry["location"][:2] for name, entry in variant["objects"].items()}
        house = variant["objects"]["House"]
        house_xy = tuple(house["location"][:2])
        yaw = house["rotation_euler_deg"][2]
        for name in variant["moved"]:
            x, y = spots[name]
            assert make_goals2._inside_island(name, x, y)
            assert make_goals2._clear_of_others(name, x, y, spots)
            for camera in framing2.CAMERAS.values():
                assert not framing2.hidden_by_house(name, (x, y), house_xy, yaw, camera)


def test_hidden_at_start_from_either_camera_is_never_moved():
    assert "LampPost1" not in make_goals2.ELIGIBLE
    assert "Rock2" not in make_goals2.ELIGIBLE


def test_score2_perfect_and_unchanged():
    start = {"objects": {
        "House": {"location": [0, 0, 0], "rotation_euler_deg": [0, 0, 0]},
        "Tree1": {"location": [3, 0, 0], "rotation_euler_deg": [0, 0, 0]},
    }}
    goal = {"moved": ["House"], "objects": {
        "House": {"location": [1, 0, 0], "rotation_euler_deg": [0, 0, 15.0]},
        "Tree1": {"location": [3, 0, 0], "rotation_euler_deg": [0, 0, 0]},
    }}
    unchanged = score2.score_variant(goal, start, start, 0.5, 10.0)
    assert unchanged["ratio"] == 1.0 and not unchanged["success"]
    final = {"objects": {
        "House": {"location": [1, 0, 0], "rotation_euler_deg": [0, 0, 15.0]},
        "Tree1": {"location": [3, 0, 0], "rotation_euler_deg": [0, 0, 0]},
    }}
    perfect = score2.score_variant(goal, start, final, 0.5, 10.0)
    assert perfect["ratio"] == 0.0 and perfect["success"] and perfect["house_yaw_matched"]


def test_verifier_score_views_is_mean_of_views_with_primary_heatmap():
    rng = np.random.default_rng(7)
    r1 = rng.random((16, 16, 3))
    c1 = rng.random((16, 16, 3))
    r2 = rng.random((16, 16, 3))
    c2 = rng.random((16, 16, 3))
    v1 = verifier.score(c1, r1)
    v2 = verifier.score(c2, r2)
    combined = verifier.score_views([c1, c2], [r1, r2])
    assert combined.V == pytest.approx((v1.V + v2.V) / 2.0)
    assert combined.terms == pytest.approx({k: (v1.terms[k] + v2.terms[k]) / 2.0 for k in v1.terms})
    assert np.array_equal(combined.heatmap_rgb, v1.heatmap_rgb)
    assert combined.quadrant_errors == v1.quadrant_errors
    single = verifier.score_views([c1], [r1])
    assert single.V == pytest.approx(v1.V)
    with pytest.raises(ValueError):
        verifier.score_views([c1], [])
