"""Check the browser scorer (site/play/scorer.js) matches score.py exactly."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CHECK_SCRIPT = REPO / "tests" / "js" / "check_scorer.mjs"
PLAYBACK_SCRIPT = REPO / "tests" / "js" / "check_playback.mjs"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_js_scorer_matches_score_py_on_all_ten_committed_states():
    result = subprocess.run(
        [NODE, str(CHECK_SCRIPT), str(REPO)], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert len(data) == 10
    for key, entry in sorted(data.items()):
        assert entry["computed"] == entry["committed"], key


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_playback_replays_every_recorded_variant_to_its_final_state():
    result = subprocess.run(
        [NODE, str(PLAYBACK_SCRIPT), str(REPO)], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    rows = json.loads(result.stdout)
    assert len(rows) == 5
    for row in rows:
        assert row["finalMatches"], row["id"]
        assert row["firstReadout"].startswith("Recorded BlendLoop run: round 1/")
        assert "not live" in row["labels"][0]
        assert "done" in row["labels"]
        assert f"ratio {row['recordedRatio']}" in row["lastReadout"]
        assert "no model was called" in row["lastReadout"]


STUDY_SCRIPT = REPO / "tests" / "js" / "check_study.mjs"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_time_study_record_compares_attempt_with_recorded_run():
    result = subprocess.run(
        [NODE, str(STUDY_SCRIPT), str(REPO)], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["stored"] == 5
    for row in data["rows"]:
        record = row["record"]
        assert record["schema"] == "blendloop-manual-baseline-v1"
        assert record["elapsed_s"] == 42.1
        assert record["moves"] == 3
        assert record["ratio"] == 1.0
        assert record["success"] is False
        assert record["blendloop_recorded"]["budget_s"] == 60
        loop_ratio = record["blendloop_recorded"]["ratio"]
        expected = "BlendLoop got closer than you" if loop_ratio < 1.0 else (
            "you got closer than BlendLoop" if loop_ratio > 1.0 else "tie")
        assert row["verdict"] == expected
