"""Static + record checks for the qualitative showcase (no Blender, no API)."""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SHOWCASE = REPO / "demo" / "showcase"
_SPEC = importlib.util.spec_from_file_location("showcase_scene_spec", SHOWCASE / "scene_spec.py")
scene_spec = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(scene_spec)


def test_showcase_spec_is_valid_and_has_editable_objects_and_lights():
    assert scene_spec.validate_spec(scene_spec.START_SPEC)
    assert len(scene_spec.MOVABLE_OBJECTS) == 6
    assert len(scene_spec.EDITABLE_LIGHTS) == 3
    assert "Backdrop" not in scene_spec.MOVABLE_OBJECTS
    assert "Flag" not in scene_spec.MOVABLE_OBJECTS
    assert scene_spec.START_SPEC["objects"]["Flag"]["parent"] == "Roof"
    for name in scene_spec.MOVABLE_OBJECTS:
        entry = scene_spec.START_SPEC["objects"][name]
        assert entry["blocks"], name
    colors = {block[6] for entry in scene_spec.START_SPEC["objects"].values() for block in entry["blocks"]}
    assert scene_spec.ROOF in colors and scene_spec.FLAG in colors and scene_spec.STONE in colors


def test_showcase_reference_image_present():
    path = SHOWCASE / "reference.png"
    assert path.is_file()
    from PIL import Image

    with Image.open(path) as image:
        assert image.mode == "RGB"
        assert image.size == (2720, 1530)


def test_showcase_record_consistent_when_present():
    path = SHOWCASE / "showcase.json"
    if not path.is_file():
        pytest.skip("showcase run not executed yet")
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["notes"]["qualitative"] is True
    assert record["notes"]["no_hidden_goal"] is True
    assert record["start_v"] > 0
    assert record["improvement_ratio"] == pytest.approx(record["best_v"] / record["start_v"])
    for key in ("reference", "start", "final"):
        assert (SHOWCASE / record["images"][key]).is_file(), key
    assert (SHOWCASE / "run_log.txt").is_file()
    assert (SHOWCASE / "start_state.json").is_file()
    assert (SHOWCASE / "final_state.json").is_file()


def test_showcase_run2_record_consistent_when_present():
    path = SHOWCASE / "run2" / "showcase.json"
    if not path.is_file():
        pytest.skip("showcase run2 not executed yet")
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["notes"]["qualitative"] is True
    assert record["notes"]["no_hidden_goal"] is True
    assert record["notes"]["success_claim"] is False
    assert "success" not in record
    assert record["improvement_ratio"] == pytest.approx(record["best_v"] / record["start_v"])
    assert (SHOWCASE / "run2" / "side_by_side.png").is_file()
