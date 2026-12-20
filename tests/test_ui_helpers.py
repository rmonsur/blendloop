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
            "est_usd_at_reference_price": 0.1234,
        }
    )
    assert pill == (
        "deepseek-v4p1-flash-1214-ultrafast · 1180 tok/s · 84% cached · "
        "$0.0062 est. · Claude Opus 5.5 list $0.1234 est."
    )
    assert ui_helpers.format_telemetry_pill(None) == "BlendLoop idle"
    no_reference = ui_helpers.format_telemetry_pill(
        {"served_model": "m", "tps": 1.0, "cache_hit_pct": 0.0, "est_usd": 0.001}
    )
    assert "Claude Opus 5.5 list" not in no_reference


def test_served_model_changed_flags_only_model_switches():
    assert ui_helpers.served_model_changed(
        {"served_model": "glm-5p3-flash"}, {"served_model": "deepseek-v4p1-flash-1214-ultrafast"}
    )
    assert not ui_helpers.served_model_changed(
        {"served_model": "m"}, {"served_model": "m"}
    )
    assert not ui_helpers.served_model_changed({"served_model": "m"}, None)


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


def test_build_selection_scope_maps_selection_to_allowed_targets():
    scope = ui_helpers.build_selection_scope(
        selected_names=["Chair", "KeyLight"],
        active_name="Chair",
        object_names=["Chair", "Table", "Vase"],
        light_names=["KeyLight", "FillLight"],
        placement=True,
        lighting=True,
        shape_keys=True,
        materials=True,
        constraint_text="keep Table fixed",
    )
    assert scope["allowed_objects"] == ["Chair"]
    assert scope["allowed_lights"] == ["KeyLight"]
    assert scope["locked_objects"] == ["Table"]
    assert scope["placement"] is True and scope["lighting"] is True


def test_build_selection_scope_lighting_falls_back_to_all_lights():
    scope = ui_helpers.build_selection_scope(
        selected_names=["Chair"],
        active_name="Chair",
        object_names=["Chair", "Table"],
        light_names=["KeyLight", "FillLight"],
        placement=True,
        lighting=True,
        shape_keys=False,
        materials=False,
    )
    assert scope["allowed_lights"] == ["KeyLight", "FillLight"]
    assert scope["allowed_objects"] == ["Chair"]


def test_build_selection_scope_shape_keys_uses_active_object():
    scope = ui_helpers.build_selection_scope(
        selected_names=["Chair"],
        active_name="Vase",
        object_names=["Chair", "Table", "Vase"],
        light_names=["KeyLight"],
        placement=True,
        lighting=False,
        shape_keys=True,
        materials=False,
    )
    assert set(scope["allowed_objects"]) == {"Chair", "Vase"}
    assert scope["allowed_lights"] == []


def test_build_selection_scope_materials_selected_or_all():
    selected = ui_helpers.build_selection_scope(
        selected_names=["Vase"], active_name=None,
        object_names=["Chair", "Vase"], light_names=[], placement=False, lighting=False, shape_keys=False, materials=True,
    )
    assert selected["allowed_objects"] == ["Vase"]
    everything = ui_helpers.build_selection_scope(
        selected_names=[], active_name=None,
        object_names=["Chair", "Vase"], light_names=[], placement=False, lighting=False, shape_keys=False, materials=True,
    )
    assert everything["allowed_objects"] == ["Chair", "Vase"]
    placement_none = ui_helpers.build_selection_scope(
        selected_names=[], active_name=None,
        object_names=["Chair", "Vase"], light_names=[], placement=True, lighting=False, shape_keys=False, materials=False,
    )
    assert placement_none["allowed_objects"] == []
