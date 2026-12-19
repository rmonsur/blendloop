"""Tests for blendloop.ui_helpers: pure formatting/parsing helpers."""

import json

from blendloop import ui_helpers


def test_parse_constraint_locks_finds_keep_fixed_and_lock_phrases():
    objects = ("Chair", "Table", "Lamp")
    lights = ("KeyLight", "FillLight")
    assert ui_helpers.parse_constraint_locks("Keep the Chair fixed", objects, lights) == (("Chair",), ())
    assert ui_helpers.parse_constraint_locks("keep chair fixed and lock KeyLight", objects, lights) == (
        ("Chair",),
        ("KeyLight",),
    )
    assert ui_helpers.parse_constraint_locks("do not move Table", objects, lights) == (("Table",), ())
    assert ui_helpers.parse_constraint_locks("make it warmer", objects, lights) == ((), ())


def test_build_scope_maps_checkboxes_and_locks():
    scope = ui_helpers.build_scope(
        placement=True,
        lighting=False,
        shape_keys=True,
        materials=False,
        constraint_text="keep Chair fixed",
        object_names=("Chair", "Table"),
        light_names=("KeyLight",),
    )
    assert scope == {
        "placement": True,
        "lighting": False,
        "shape_keys": True,
        "materials": False,
        "allowed_objects": None,
        "allowed_lights": None,
        "locked_objects": ["Chair"],
        "locked_lights": [],
    }


def test_format_telemetry_pill():
    pill = ui_helpers.format_telemetry_pill(
        {
            "served_model": "deepseek-v4p1-flash-1214-ultrafast",
            "tps": 1180.4,
            "cache_hit_pct": 84.1,
            "est_usd": 0.0062,
        }
    )
    assert pill == "deepseek-v4p1-flash-1214-ultrafast · 1180 tok/s · 84% cached · $0.0062"
    assert ui_helpers.format_telemetry_pill(None) == "BlendLoop idle"


def test_format_candidate_label():
    assert ui_helpers.format_candidate_label(0.2712, is_best=True) == "BEST V=0.271"
    assert ui_helpers.format_candidate_label(0.5, diff_lens=True) == "V=0.500 [diff]"


def test_audit_log_entry_and_line_are_json_serializable():
    entry = ui_helpers.audit_log_entry(
        {"best_v": 0.2, "rounds_completed": 3, "model_mix": {"m": 3}, "est_usd_total": 0.01, "rounds": []},
        [{"op": "set_transform", "object": "Chair", "location": [0, 0, 0]}],
        {"placement": True},
        "keep it centered",
    )
    line = ui_helpers.audit_log_line(entry)
    parsed = json.loads(line)
    assert parsed["event"] == "apply_winner"
    assert parsed["edits"][0]["object"] == "Chair"
    assert parsed["constraint"] == "keep it centered"
