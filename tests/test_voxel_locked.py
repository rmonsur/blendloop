"""Guards for the locked voxel diorama pipeline (pure Python, no Blender)."""

import importlib.util
import json
import random
import re
import sys
from pathlib import Path

LOCKED_DIR = Path(__file__).resolve().parents[1] / "demo" / "voxel_diorama" / "locked"
sys.path.insert(0, str(LOCKED_DIR))
sys.path.insert(0, str(LOCKED_DIR.parent))

import make_goals  # noqa: E402
import score  # noqa: E402

LEAK_PATTERN = re.compile(r"goal|lockcheck|LOCK\.json|variant_\d", re.IGNORECASE)


def test_loop_stage_never_references_goals():
    source = (LOCKED_DIR / "run_loop.py").read_text(encoding="utf-8")
    hits = [line for line in source.splitlines() if LEAK_PATTERN.search(line)]
    assert hits == [], "run_loop.py must not reference goals: %r" % hits


def test_generator_is_deterministic():
    first = make_goals.make_variant(random.Random(make_goals.SEED))
    second = make_goals.make_variant(random.Random(make_goals.SEED))
    assert first == second


def test_variants_stay_on_island_without_overlap():
    rng = random.Random(make_goals.SEED)
    for _ in range(make_goals.N_VARIANTS):
        variant = make_goals.make_variant(rng)
        assert len(variant["moved"]) == make_goals.OBJECTS_MOVED_PER_VARIANT
        spots = {name: entry["location"][:2] for name, entry in variant["objects"].items()}
        for name in variant["moved"]:
            x, y = spots[name]
            assert make_goals._inside_island(name, x, y)
            assert make_goals._clear_of_others(name, x, y, spots)


def test_only_visible_rotations_change():
    rng = random.Random(make_goals.SEED)
    for _ in range(make_goals.N_VARIANTS):
        variant = make_goals.make_variant(rng)
        for name, entry in variant["objects"].items():
            if name not in make_goals.YAW_OBJECTS:
                assert entry["rotation_euler_deg"] == [0.0, 0.0, 0.0]


def _state(locations, house_yaw=0.0):
    return {"objects": {
        name: {"location": list(loc), "rotation_euler_deg": [0.0, 0.0, house_yaw if name == "House" else 0.0]}
        for name, loc in locations.items()
    }}


def test_score_perfect_and_unchanged_runs():
    start = {"House": (0, 0, 0), "Tree1": (3, 0, 0)}
    goal = {"moved": ["House"], "objects": {
        "House": {"location": [1, 0, 0], "rotation_euler_deg": [0, 0, 15.0]},
        "Tree1": {"location": [3, 0, 0], "rotation_euler_deg": [0, 0, 0]},
    }}
    unchanged = score.score_variant(goal, _state(start), _state(start), 0.5, 10.0)
    assert unchanged["ratio"] == 1.0 and not unchanged["success"]
    perfect = score.score_variant(goal, _state(start), _state({"House": (1, 0, 0), "Tree1": (3, 0, 0)}, 15.0), 0.5, 10.0)
    assert perfect["ratio"] == 0.0 and perfect["success"] and perfect["house_yaw_matched"]
    assert perfect["objects_within_hit_radius"]["final"] == 2


def test_score_flags_objects_moved_wrongly():
    start = {"House": (0, 0, 0), "Tree1": (3, 0, 0)}
    goal = {"moved": ["House"], "objects": {
        "House": {"location": [1, 0, 0], "rotation_euler_deg": [0, 0, 0]},
        "Tree1": {"location": [3, 0, 0], "rotation_euler_deg": [0, 0, 0]},
    }}
    result = score.score_variant(goal, _state(start), _state({"House": (1, 0, 0), "Tree1": (4, 0, 0)}), 0.5, 10.0)
    assert result["moved_wrongly"] == ["Tree1"]


def test_every_goal_position_is_visible_to_the_camera():
    import framing

    rng = random.Random(make_goals.SEED)
    for _ in range(make_goals.N_VARIANTS):
        variant = make_goals.make_variant(rng)
        house = variant["objects"]["House"]
        house_xy = tuple(house["location"][:2])
        for name in variant["moved"]:
            xy = tuple(variant["objects"][name]["location"][:2])
            assert not framing.hidden_by_house(name, xy, house_xy, house["rotation_euler_deg"][2])


def test_objects_hidden_at_start_are_never_moved():
    assert "LampPost1" not in make_goals.ELIGIBLE
    assert "Rock2" not in make_goals.ELIGIBLE
