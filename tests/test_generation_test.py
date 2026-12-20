"""Checks for the pre-registered generation test result (no model calls)."""

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TEST_DIR = REPO / "bench" / "generation_test"
RESULT = TEST_DIR / "result.json"
SIDE_BY_SIDE = REPO / "demo" / "generation_test" / "side_by_side.png"


def test_result_has_all_eight_images_and_medians():
    if not RESULT.is_file():
        return
    data = json.loads(RESULT.read_text(encoding="utf-8"))
    assert data["n_per_side"] == 4
    assert len(data["images"]) == 8
    assert sum(1 for item in data["images"] if item["side"] == "before") == 4
    assert sum(1 for item in data["images"] if item["side"] == "after") == 4
    for side in ("before", "after"):
        values = sorted(item["V"] for item in data["images"] if item["side"] == side)
        expected = (values[1] + values[2]) / 2.0
        assert data["medians"][side]["V"] == round(expected, 6)
    assert data["winner_by_median_V"] in ("before", "after", "tie")
    assert data["median_images"]["before"]["file"].endswith("before_1.png")
    assert data["median_images"]["after"]["file"].endswith("after_2.png")


def test_generated_images_and_side_by_side_exist():
    if not RESULT.is_file():
        return
    for side in ("before", "after"):
        for index in range(1, 5):
            assert (TEST_DIR / "out" / ("%s_%d.png" % (side, index))).is_file()
    assert SIDE_BY_SIDE.is_file()
    from PIL import Image

    with Image.open(SIDE_BY_SIDE) as image:
        assert image.size == (1920, 1080)


def test_no_placeholders_in_generation_test_docs():
    text = (TEST_DIR / "PROTOCOL.md").read_text(encoding="utf-8")
    assert "[T_" not in text
