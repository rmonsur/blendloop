"""Checks for the post-freeze live-demo rehearsals and aha images (no API calls)."""

import json
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
LIVE_DIR = REPO / "demo" / "live_check"
AHA_DIR = REPO / "demo" / "aha"


def test_live_check_has_three_runs_per_task():
    for site_id in ("placement_0011", "lighting_0008"):
        for index in range(1, 4):
            path = LIVE_DIR / site_id / ("run_%d.json" % index)
            assert path.is_file(), path
            record = json.loads(path.read_text(encoding="utf-8"))
            assert record["finished"] is True
            assert record["operator_result"] == ["FINISHED"]
            assert record["stop_reason"] in ("budget", "stall", "max_rounds")
            assert record["rounds_completed"] >= 1
            assert record["served_models"]
            assert record["est_usd_total"] > 0
            assert record["improvement_ratio"] < 1.0
            assert record["success"] is True
            assert record["settings"]["fast_lane"] is False
            assert record["settings"]["second_camera"] is None
            assert record["settings"]["budget_seconds"] == 60
            assert record["settings"]["model"] == "auto"
            if site_id == "placement_0011":
                assert record["basket"]["inside_basket_bbox"] is True


def test_live_check_readme_marks_rehearsals_not_results():
    text = (LIVE_DIR / "README.md").read_text(encoding="utf-8")
    assert "post-freeze" in text.lower()
    assert "not benchmark results" in text.lower()


def test_aha_images_exist_at_1920x1080():
    for instance_id in ("placement_0011", "lighting_0008"):
        path = AHA_DIR / ("%s.png" % instance_id)
        assert path.is_file()
        with Image.open(path) as image:
            assert image.size == (1920, 1080)


def test_readme_has_post_hoc_line():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "Post-hoc (not pre-registered):" in text
    assert "placement_0011 improved under all 8 systems run on it" in text
    assert "lighting_0008 under all 7 (S2b-v2 was placement-only)" in text
    assert "0.06 to 0.16 and 0.18 to 0.37" in text
