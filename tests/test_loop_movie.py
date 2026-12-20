"""Replay tests for demo/loop_movie (pure Python, no Blender)."""

import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MOVIE_DIR = REPO / "demo" / "loop_movie"
VARIANT_04 = REPO / "demo" / "voxel_diorama" / "locked" / "out-post-freeze" / "variant_04"
sys.path.insert(0, str(MOVIE_DIR))

import replay  # noqa: E402


def test_replay_applies_recorded_best_edits_per_round():
    loop, start_state = replay.load_variant(str(VARIANT_04))
    result = replay.build_replay(loop, start_state)
    assert len(result["rounds"]) == len(loop["rounds"]) == 5
    for record, round_data in zip(loop["rounds"], result["rounds"]):
        expected = replay.apply_edits_to_state(start_state, replay.round_edits(record))
        assert round_data["snapshot"] == expected
        assert round_data["v_score"] == pytest.approx(record["v_score"])
        assert round_data["served_model"] == record["served_model"]
        assert round_data["tps"] == pytest.approx(record["tps"])
        assert round_data["heatmap"] == record["heatmap"]
    final = replay.apply_edits_to_state(start_state, loop["best_edits"])
    assert result["final_snapshot"] == final
    assert result["rounds"][-1]["snapshot"] == final
    assert result["rounds"][-1]["cumulative_usd"] == pytest.approx(
        sum(round_record["est_usd"] for round_record in loop["rounds"])
    )


def test_replay_tracks_changed_objects_between_rounds():
    loop, start_state = replay.load_variant(str(VARIANT_04))
    result = replay.build_replay(loop, start_state)
    rounds = result["rounds"]
    assert rounds[0]["edits"] == []
    assert rounds[0]["changed_objects"] == []
    assert rounds[1]["changed_objects"] == ["Rock1", "Tree2"]
    tree2 = rounds[1]["snapshot"]["objects"]["Tree2"]["location"]
    rock1 = rounds[1]["snapshot"]["objects"]["Rock1"]["location"]
    assert tree2 == pytest.approx([3.04, 2.74, 0.14])
    assert rock1 == pytest.approx([3.98, -0.42, 0.0])
    assert rounds[2]["changed_objects"] == []
    assert rounds[1]["previous"] == rounds[0]["snapshot"]


def test_replay_rejects_unknown_objects_and_ops():
    state = {"objects": {"Tree1": {"location": [0, 0, 0], "rotation_euler_deg": [0, 0, 0]}}}
    with pytest.raises(ValueError):
        replay.apply_edits_to_state(
            state, [{"op": "set_transform", "object": "Ghost", "location": [1, 0, 0]}]
        )
    with pytest.raises(ValueError):
        replay.apply_edits_to_state(
            state, [{"op": "set_light", "light": "KeyLight", "energy": 10}]
        )


def test_timeline_fits_twenty_to_thirty_seconds_and_maps_phases():
    duration = replay.total_duration(5)
    assert 20.0 <= duration <= 30.0
    assert replay.total_frames(5) == int(round(duration * replay.FPS))
    phase, idx, progress = replay.frame_phase(0.0, 5)
    assert (phase, idx) == (replay.PHASE_INTRO, None)
    start = replay.INTRO_S + 0.1
    phase, idx, progress = replay.frame_phase(start, 5)
    assert (phase, idx) == (replay.PHASE_GHOST, 0)
    assert 0.0 <= progress <= 1.0
    phase, idx, _ = replay.frame_phase(replay.INTRO_S + replay.GHOST_S + 0.1, 5)
    assert (phase, idx) == (replay.PHASE_SLIDE, 0)
    phase, idx, _ = replay.frame_phase(replay.INTRO_S + replay.GHOST_S + replay.SLIDE_S + 0.1, 5)
    assert (phase, idx) == (replay.PHASE_HOLD, 0)
    phase, idx, progress = replay.frame_phase(duration - 0.1, 5)
    assert (phase, idx) == (replay.PHASE_OUTRO, None)
    assert progress == pytest.approx(1.0)
    angles = [replay.orbit_angle_deg(0.0, duration), replay.orbit_angle_deg(duration, duration)]
    assert angles[1] - angles[0] == pytest.approx(replay.ORBIT_DEG)
