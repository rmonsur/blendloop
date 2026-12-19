"""TDD seam tests for blendloop.dsl: validate() and apply_edits()."""

import copy
import json
import math

import pytest

from blendloop import dsl

from fakes import (
    FakeContext,
    FakeInput,
    FakeLightData,
    FakeMaterial,
    FakeMeshData,
    FakeNode,
    FakeNodeTree,
    FakeObject,
    FakeShapeKeyBlock,
    FakeShapeKeys,
    box_corners,
    translation_matrix,
)

# Worked example from the master spec (section 5.2), source of truth.
SPEC_CANDIDATE = {
    "edits": [
        {
            "op": "set_transform",
            "object": "Chair",
            "location": [1.2, -0.4, 0.0],
            "rotation_euler_deg": [0, 0, 35],
            "scale": [1, 1, 1],
        },
        {
            "op": "set_light",
            "light": "KeyLight",
            "color": [1.0, 0.85, 0.7],
            "energy": 850,
            "location": [2.0, -3.0, 4.0],
            "rotation_euler_deg": [50, 0, 30],
        },
        {"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 0.65},
        {
            "op": "set_material_input",
            "object": "Vase",
            "material": "Glaze",
            "node": "Principled BSDF",
            "input": "Base Color",
            "value": [0.2, 0.3, 0.8, 1.0],
        },
    ],
    "rationale": "Move Chair +0.35m along +X; warm KeyLight; raise Smile; tint glaze.",
}


def make_scene_index():
    return dsl.SceneIndex(
        objects=("Chair", "Face", "Vase"),
        lights=("KeyLight",),
        shape_keys={"Face": {"Smile": (0.0, 1.0)}},
        materials={
            "Vase": {
                "Glaze": {
                    "Principled BSDF": {"Base Color": 4, "Roughness": 1, "Metallic": 1, "Color Factor": 1},
                }
            }
        },
        bbox_min=(-2.0, -2.0, 0.0),
        bbox_max=(2.0, 2.0, 3.0),
    )


def make_scope(**overrides):
    defaults = dict(placement=True, lighting=True, shape_keys=True, materials=True)
    defaults.update(overrides)
    return dsl.Scope(**defaults)


def test_valid_spec_sheet_example_passes_validate():
    candidate_json = json.dumps(SPEC_CANDIDATE)
    result = dsl.validate(candidate_json, make_scene_index(), make_scope())
    assert result.ok is True
    assert result.errors == ()
    assert len(result.edits) == 4
    assert [e["op"] for e in result.edits] == [
        "set_transform",
        "set_light",
        "set_shape_key",
        "set_material_input",
    ]


@pytest.mark.parametrize(
    "edit,code,needle",
    [
        ({"op": "set_transform", "object": "Ghost", "location": [0, 0, 0]}, "unknown_object", "Ghost"),
        ({"op": "set_light", "light": "GhostLight", "energy": 10}, "unknown_light", "GhostLight"),
        (
            {"op": "set_shape_key", "object": "Face", "key": "Frown", "value": 0.5},
            "unknown_key",
            "Face.Frown",
        ),
        (
            {
                "op": "set_material_input",
                "object": "Vase",
                "material": "Nope",
                "node": "Principled BSDF",
                "input": "Base Color",
                "value": [0, 0, 0, 1],
            },
            "unknown_material",
            "Nope",
        ),
        (
            {
                "op": "set_material_input",
                "object": "Vase",
                "material": "Glaze",
                "node": "Nope",
                "input": "Base Color",
                "value": [0, 0, 0, 1],
            },
            "unknown_node",
            "Nope",
        ),
        (
            {
                "op": "set_material_input",
                "object": "Vase",
                "material": "Glaze",
                "node": "Principled BSDF",
                "input": "Nope",
                "value": [0, 0, 0, 1],
            },
            "unknown_input",
            "Nope",
        ),
    ],
)
def test_unknown_names_rejected_with_named_error(edit, code, needle):
    result = dsl.validate({"edits": [edit]}, make_scene_index(), make_scope())
    assert result.ok is False
    assert any(code in e and needle in e for e in result.errors), result.errors
    assert result.edits == ()


def _transform(**fields):
    edit = {"op": "set_transform", "object": "Chair"}
    edit.update(fields)
    return {"edits": [edit]}


def _light(**fields):
    edit = {"op": "set_light", "light": "KeyLight"}
    edit.update(fields)
    return {"edits": [edit]}


def _shape_key(value):
    return {"edits": [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": value}]}


def _material_value(value):
    return {
        "edits": [
            {
                "op": "set_material_input",
                "object": "Vase",
                "material": "Glaze",
                "node": "Principled BSDF",
                "input": "Base Color",
                "value": value,
            }
        ]
    }


@pytest.mark.parametrize(
    "candidate,code",
    [
        (_transform(location=[float("nan"), 0, 0]), "non_finite"),
        (_transform(rotation_euler_deg=[0, float("inf"), 0]), "non_finite"),
        (_transform(scale=[1, 1, float("-inf")]), "non_finite"),
        (_light(energy=float("nan")), "non_finite"),
        (_light(color=[1.0, float("inf"), 0.5]), "non_finite"),
        (_shape_key(float("nan")), "non_finite"),
        (_material_value([0.2, float("inf"), 0.8, 1.0]), "non_finite"),
        # location bounds: bbox [-2,2]x[-2,2]x[0,3] + 50% margin -> x,y in [-4,4], z in [-1.5,4.5]
        (_transform(location=[4.5, 0, 0]), "out_of_bounds"),
        (_transform(location=[0, 0, -1.6]), "out_of_bounds"),
        (_light(location=[0, -4.1, 1]), "out_of_bounds"),
        (_transform(scale=[0.04, 1, 1]), "out_of_bounds"),
        (_transform(scale=[1, 20.1, 1]), "out_of_bounds"),
        (_light(energy=-1), "out_of_bounds"),
        (_light(energy=100001), "out_of_bounds"),
        (_light(color=[1.2, 0.5, 0.5]), "out_of_bounds"),
        (_light(color=[0.5, -0.1, 0.5]), "out_of_bounds"),
        (_shape_key(-0.01), "out_of_bounds"),
        (_shape_key(1.01), "out_of_bounds"),
        (_material_value([0.2, 0.3, 1.5, 1.0]), "out_of_bounds"),
    ],
)
def test_non_finite_and_out_of_bounds_values_rejected(candidate, code):
    result = dsl.validate(candidate, make_scene_index(), make_scope())
    assert result.ok is False
    assert any(code in e for e in result.errors), result.errors


@pytest.mark.parametrize(
    "candidate",
    [
        _transform(location=[4.0, -4.0, 4.5]),
        _transform(location=[0, 0, -1.5]),
        _transform(scale=[0.05, 20.0, 1.0]),
        _light(energy=0),
        _light(energy=1e5),
        _light(color=[0.0, 1.0, 0.5]),
        _shape_key(0.0),
        _shape_key(1.0),
        _material_value([0.0, 0.0, 0.0, 1.0]),
    ],
)
def test_boundary_values_accepted(candidate):
    result = dsl.validate(candidate, make_scene_index(), make_scope())
    assert result.ok is True, result.errors


@pytest.mark.parametrize(
    "scope_overrides,candidate,code",
    [
        ({"placement": False}, _transform(location=[0, 0, 1]), "scope_disabled: placement"),
        ({"lighting": False}, _light(energy=100), "scope_disabled: lighting"),
        ({"shape_keys": False}, _shape_key(0.5), "scope_disabled: shape_keys"),
        ({"materials": False}, _material_value([0.1, 0.2, 0.3, 1.0]), "scope_disabled: materials"),
        ({"allowed_objects": ("Chair",)}, _shape_key(0.5), "out_of_scope_object: Face"),
        ({"allowed_lights": ()}, _light(energy=100), "out_of_scope_light: KeyLight"),
        ({"locked_objects": ("Chair",)}, _transform(location=[0, 0, 1]), "locked_object: Chair"),
        ({"locked_objects": ("Face",)}, _shape_key(0.5), "locked_object: Face"),
        ({"locked_objects": ("Vase",)}, _material_value([0.1, 0.2, 0.3, 1.0]), "locked_object: Vase"),
        ({"locked_lights": ("KeyLight",)}, _light(energy=100), "locked_light: KeyLight"),
    ],
)
def test_edit_outside_scope_or_locked_rejected(scope_overrides, candidate, code):
    result = dsl.validate(candidate, make_scene_index(), make_scope(**scope_overrides))
    assert result.ok is False
    assert any(code in e for e in result.errors), result.errors


def test_scope_allows_listed_targets():
    scope = make_scope(allowed_objects=("Chair",), locked_objects=("Face",))
    assert dsl.validate(_transform(location=[0, 0, 1]), make_scene_index(), scope).ok is True
    assert dsl.validate(_shape_key(0.5), make_scene_index(), scope).ok is False


def test_validate_accepts_plain_dict_scene_index_and_scope():
    scene_dict = {
        "objects": ["Chair"],
        "lights": ["KeyLight"],
        "shape_keys": {},
        "materials": {},
        "bbox_min": [-1, -1, -1],
        "bbox_max": [1, 1, 1],
    }
    scope_dict = {"placement": True, "lighting": False, "shape_keys": False, "materials": False}
    ok = dsl.validate(_transform(location=[0, 0, 0]), scene_dict, scope_dict)
    assert ok.ok is True
    rejected = dsl.validate(_light(energy=10), scene_dict, scope_dict)
    assert rejected.ok is False
    assert any("scope_disabled: lighting" in e for e in rejected.errors)


@pytest.mark.parametrize(
    "candidate,code",
    [
        ("{not json", "invalid_json"),
        ({"edits": "nope"}, "schema"),
        ({"edits": [{"op": "delete_everything"}]}, "unknown_op"),
        ({"edits": [{"op": "set_transform", "object": "Chair", "location": [0, 0, 0], "evil": 1}]}, "unknown_field"),
        ({"edits": [{"op": "set_transform", "object": "Chair"}]}, "empty_edit"),
        ({"edits": [{"op": "set_transform", "object": "Chair", "location": [0, 1]}]}, "schema"),
        ({"edits": [{"op": "set_light", "light": "KeyLight", "energy": "bright"}]}, "schema"),
        ({"edits": [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": True}]}, "schema"),
    ],
)
def test_schema_violations_rejected(candidate, code):
    result = dsl.validate(candidate, make_scene_index(), make_scope())
    assert result.ok is False
    assert any(code in e for e in result.errors), result.errors


def make_ctx():
    """Fake bpy context mirroring the spec-sheet scene."""
    bsdf = FakeNode(
        "Principled BSDF",
        inputs=[
            FakeInput("Base Color", (0.8, 0.8, 0.8, 1.0)),
            FakeInput("Roughness", 0.5),
            FakeInput("Metallic", 0.0),
            FakeInput("Color Factor", 0.5),
        ],
    )
    glaze = FakeMaterial("Glaze", FakeNodeTree([bsdf]))
    chair = FakeObject(
        "Chair",
        location=(0.0, 0.0, 0.0),
        rotation_euler=(0.0, 0.0, 0.0),
        bound_box=box_corners(1.0, 1.0, 1.0),
        matrix_world=translation_matrix(0.0, 0.0, 0.0),
    )
    face = FakeObject(
        "Face",
        data=FakeMeshData(shape_keys=FakeShapeKeys([FakeShapeKeyBlock("Smile", 0.0, 0.0, 1.0)])),
        bound_box=box_corners(1.0, 1.0, 1.0),
        matrix_world=translation_matrix(0.0, 0.0, 0.0),
    )
    # Vase spans the scene bbox (-2,-2,0)..(2,2,3), matching make_scene_index().
    vase = FakeObject(
        "Vase",
        data=FakeMeshData(materials=[glaze]),
        bound_box=box_corners(4.0, 4.0, 3.0),
        matrix_world=translation_matrix(0.0, 0.0, 1.5),
    )
    key_light = FakeObject(
        "KeyLight",
        type="LIGHT",
        data=FakeLightData(type="AREA", color=(1.0, 1.0, 1.0), energy=1000.0),
        location=(0.0, 0.0, 5.0),
    )
    return FakeContext(
        objects=[chair, face, vase, key_light],
        lights={"KeyLight": key_light},
        materials=[glaze],
    )


def _snapshot_ctx(ctx):
    chair = ctx.objects["Chair"]
    face = ctx.objects["Face"]
    vase = ctx.objects["Vase"]
    light = ctx.lights["KeyLight"]
    bsdf = vase.data.materials["Glaze"].node_tree.nodes["Principled BSDF"]
    return {
        "chair_loc": tuple(chair.location),
        "chair_rot": tuple(chair.rotation_euler),
        "chair_scale": tuple(chair.scale),
        "smile": face.data.shape_keys.key_blocks["Smile"].value,
        "light_color": tuple(light.data.color),
        "light_energy": light.data.energy,
        "light_loc": tuple(light.location),
        "light_rot": tuple(light.rotation_euler),
        "base_color": tuple(bsdf.inputs["Base Color"].default_value),
    }


def test_apply_edits_applies_all_four_op_families():
    ctx = make_ctx()
    result = dsl.apply_edits(SPEC_CANDIDATE["edits"], ctx)
    assert result.ok is True
    assert result.applied == 4
    state = _snapshot_ctx(ctx)
    assert state["chair_loc"] == pytest.approx((1.2, -0.4, 0.0))
    assert state["chair_rot"] == pytest.approx((0.0, 0.0, math.radians(35)))
    assert state["chair_scale"] == pytest.approx((1.0, 1.0, 1.0))
    assert state["light_color"] == pytest.approx((1.0, 0.85, 0.7))
    assert state["light_energy"] == pytest.approx(850.0)
    assert state["light_loc"] == pytest.approx((2.0, -3.0, 4.0))
    assert state["light_rot"] == pytest.approx(tuple(math.radians(a) for a in (50, 0, 30)))
    assert state["smile"] == pytest.approx(0.65)
    assert state["base_color"] == pytest.approx((0.2, 0.3, 0.8, 1.0))


def test_apply_edits_partial_transform_leaves_other_fields_untouched():
    ctx = make_ctx()
    ctx.objects["Chair"].scale = (2.0, 2.0, 2.0)
    ctx.objects["Chair"].rotation_euler = (0.1, 0.2, 0.3)
    result = dsl.apply_edits([{"op": "set_transform", "object": "Chair", "location": [1.0, 2.0, 3.0]}], ctx)
    assert result.ok is True
    chair = ctx.objects["Chair"]
    assert tuple(chair.location) == pytest.approx((1.0, 2.0, 3.0))
    assert tuple(chair.scale) == pytest.approx((2.0, 2.0, 2.0))
    assert tuple(chair.rotation_euler) == pytest.approx((0.1, 0.2, 0.3))


def test_apply_edits_is_all_or_nothing_and_leaves_input_immutable():
    ctx = make_ctx()
    before = _snapshot_ctx(ctx)
    edits = [
        {"op": "set_transform", "object": "Chair", "location": [1.0, 2.0, 3.0]},
        {"op": "set_transform", "object": "Ghost", "location": [1.0, 2.0, 3.0]},
    ]
    frozen = copy.deepcopy(edits)
    result = dsl.apply_edits(edits, ctx)
    assert result.ok is False
    assert result.applied == 0
    assert any("unknown_object" in e and "Ghost" in e for e in result.errors)
    assert _snapshot_ctx(ctx) == before
    assert edits == frozen


def test_apply_edits_does_not_mutate_valid_input_edits():
    ctx = make_ctx()
    edits = copy.deepcopy(SPEC_CANDIDATE["edits"])
    frozen = copy.deepcopy(edits)
    assert dsl.apply_edits(edits, ctx).ok is True
    assert edits == frozen


@pytest.mark.parametrize(
    "edit,code",
    [
        ({"op": "set_transform", "object": "Chair", "location": [float("nan"), 0, 0]}, "non_finite"),
        ({"op": "set_transform", "object": "Chair", "scale": [100, 1, 1]}, "out_of_bounds"),
        ({"op": "set_light", "light": "KeyLight", "energy": -5}, "out_of_bounds"),
        ({"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 2.0}, "out_of_bounds"),
        ({"op": "set_shape_key", "object": "Face", "key": "Nope", "value": 0.5}, "unknown_key"),
        ({"op": "explode"}, "unknown_op"),
    ],
)
def test_apply_edits_mutates_nothing_on_validation_failure(edit, code):
    ctx = make_ctx()
    before = _snapshot_ctx(ctx)
    result = dsl.apply_edits([{"op": "set_transform", "object": "Chair", "location": [1, 1, 1]}, edit], ctx)
    assert result.ok is False
    assert result.applied == 0
    assert any(code in e for e in result.errors), result.errors
    assert _snapshot_ctx(ctx) == before


GOOD_EDITS = [{"op": "set_transform", "object": "Chair", "location": [1.0, 0.0, 0.0]}]
BAD_EDITS = [{"op": "set_transform", "object": "Ghost", "location": [1.0, 0.0, 0.0]}]


def _response(*candidates):
    return json.dumps({"candidates": [{"edits": c, "rationale": "r"} for c in candidates]})


def test_valid_response_does_not_retry():
    calls = []

    def retry_fn(message):
        calls.append(message)
        return _response(GOOD_EDITS)

    candidates, invalid_count = dsl.validate_with_retry(
        _response(GOOD_EDITS), make_scene_index(), make_scope(), retry_fn
    )
    assert calls == []
    assert invalid_count == 0
    assert len(candidates) == 1
    assert candidates[0][0]["op"] == "set_transform"


def test_invalid_json_retries_once_with_error_message():
    calls = []

    def retry_fn(message):
        calls.append(message)
        return _response(GOOD_EDITS)

    candidates, invalid_count = dsl.validate_with_retry(
        "not json at all", make_scene_index(), make_scope(), retry_fn
    )
    assert len(calls) == 1
    assert "invalid_json" in calls[0]
    assert invalid_count == 0
    assert len(candidates) == 1


def test_second_failure_skips_candidate_and_counts_invalid():
    calls = []

    def retry_fn(message):
        calls.append(message)
        return "{still broken"

    candidates, invalid_count = dsl.validate_with_retry(
        "{broken", make_scene_index(), make_scope(), retry_fn
    )
    assert len(calls) == 1
    assert invalid_count == 1
    assert candidates == []


def test_validation_error_is_fed_back_to_retry():
    calls = []

    def retry_fn(message):
        calls.append(message)
        return _response(GOOD_EDITS, BAD_EDITS)

    candidates, invalid_count = dsl.validate_with_retry(
        _response(GOOD_EDITS, BAD_EDITS), make_scene_index(), make_scope(), retry_fn
    )
    assert len(calls) == 1
    assert "unknown_object: Ghost" in calls[0]
    # Retry output still has one invalid candidate: the valid one is kept, one skipped.
    assert invalid_count == 1
    assert len(candidates) == 1


def test_no_retry_fn_returns_valid_candidates_and_invalid_count():
    candidates, invalid_count = dsl.validate_with_retry(
        _response(GOOD_EDITS, BAD_EDITS), make_scene_index(), make_scope()
    )
    assert invalid_count == 1
    assert len(candidates) == 1
    assert candidates[0][0]["object"] == "Chair"


def test_apply_edits_enforces_caller_scope():
    ctx = make_ctx()
    before = _snapshot_ctx(ctx)
    result = dsl.apply_edits(SPEC_CANDIDATE["edits"], ctx, make_scope(placement=False))
    assert result.ok is False
    assert any("scope_disabled: placement" in e for e in result.errors), result.errors
    assert _snapshot_ctx(ctx) == before
    locked = dsl.apply_edits(SPEC_CANDIDATE["edits"], ctx, make_scope(locked_objects=("Chair",)))
    assert locked.ok is False
    assert any("locked_object: Chair" in e for e in locked.errors), locked.errors
    assert _snapshot_ctx(ctx) == before


def test_apply_edits_enforces_scene_bbox_from_ctx():
    ctx = make_ctx()
    before = _snapshot_ctx(ctx)
    # ctx bbox is (-2,-2,0)..(2,2,3); +50% margin -> x,y in [-4,4], z in [-1.5,4.5]
    result = dsl.apply_edits(
        [{"op": "set_transform", "object": "Chair", "location": [50.0, 0.0, 0.0]}], ctx
    )
    assert result.ok is False
    assert any("out_of_bounds" in e for e in result.errors), result.errors
    assert _snapshot_ctx(ctx) == before


def _material_set(input_name, value):
    return {
        "edits": [
            {
                "op": "set_material_input",
                "object": "Vase",
                "material": "Glaze",
                "node": "Principled BSDF",
                "input": input_name,
                "value": value,
            }
        ]
    }


def test_material_input_scalar_socket_accepts_scalar():
    result = dsl.validate(_material_set("Roughness", 0.3), make_scene_index(), make_scope())
    assert result.ok is True, result.errors


@pytest.mark.parametrize(
    "input_name,value,code",
    [
        ("Base Color", 0.5, "schema"),  # scalar for a 4-component vector socket
        ("Base Color", [0.2, 0.3, 0.8], "schema"),  # wrong length (3 vs 4)
        ("Base Color", [0.2, 0.3, 0.8, 1.0, 0.5], "schema"),  # too long
        ("Roughness", [0.3], "schema"),  # vector for a scalar socket
        ("Color Factor", 1.5, "out_of_bounds"),  # scalar color socket still bounded
        ("Color Factor", -0.1, "out_of_bounds"),
    ],
)
def test_material_input_socket_arity_and_type_enforced(input_name, value, code):
    result = dsl.validate(_material_set(input_name, value), make_scene_index(), make_scope())
    assert result.ok is False
    assert any(code in e for e in result.errors), result.errors


def test_material_input_scalar_color_socket_in_range_accepted():
    result = dsl.validate(_material_set("Color Factor", 0.5), make_scene_index(), make_scope())
    assert result.ok is True, result.errors


class _ExplodingInput:
    """Mirrors a node input whose default_value setter fails mid-apply."""

    def __init__(self, name):
        self.name = name

    @property
    def default_value(self):
        return (1.0, 1.0, 1.0, 1.0)

    @default_value.setter
    def default_value(self, value):
        raise RuntimeError("boom")


def test_apply_edits_rolls_back_on_mid_apply_failure():
    ctx = make_ctx()
    vase = ctx.objects["Vase"]
    bsdf = vase.data.materials["Glaze"].node_tree.nodes["Principled BSDF"]
    bsdf.inputs.add(_ExplodingInput("Explode"))
    before_chair = tuple(ctx.objects["Chair"].location)
    edits = [
        {"op": "set_transform", "object": "Chair", "location": [1.0, 2.0, 3.0]},
        {
            "op": "set_material_input",
            "object": "Vase",
            "material": "Glaze",
            "node": "Principled BSDF",
            "input": "Explode",
            "value": [0.1, 0.1, 0.1, 1.0],
        },
    ]
    result = dsl.apply_edits(edits, ctx)
    assert result.ok is False
    assert result.applied == 0
    assert any("apply_failed" in e for e in result.errors), result.errors
    assert any("rollback_failed" in e for e in result.errors), result.errors
    assert tuple(ctx.objects["Chair"].location) == before_chair


def test_apply_edits_rejects_camera_as_transform_target():
    ctx = make_ctx()
    camera = FakeObject(
        "Camera",
        type="CAMERA",
        bound_box=box_corners(0.2, 0.2, 0.2),
        matrix_world=translation_matrix(0.0, 0.0, 0.0),
    )
    ctx.objects.add(camera)
    result = dsl.apply_edits([{"op": "set_transform", "object": "Camera", "location": [0.0, 0.0, 0.0]}], ctx)
    assert result.ok is False
    assert any("unknown_object: Camera" in e for e in result.errors), result.errors


def test_duplicate_material_socket_names_use_first_socket_and_arity():
    ctx = make_ctx()
    vase = ctx.objects["Vase"]
    node = vase.data.materials["Glaze"].node_tree.nodes["Principled BSDF"]
    factor_scalar = FakeInput("Factor", 0.5)
    factor_vector = FakeInput("Factor", (0.1, 0.2, 0.3))
    node.inputs.add(factor_scalar)
    node.inputs.add(factor_vector)
    ok = dsl.validate(_material_set("Factor", 0.75), make_scene_index(), make_scope())
    # make_scene_index has no Factor socket, so validation against it rejects;
    # validate against the ctx-derived index instead (what apply_edits uses)
    assert ok.ok is False
    index = dsl.index_from_ctx(ctx)
    result = dsl.validate(_material_set("Factor", 0.75), index, make_scope())
    assert result.ok is True, result.errors
    rejected = dsl.validate(_material_set("Factor", [0.1, 0.2, 0.3]), index, make_scope())
    assert rejected.ok is False
    assert any("expects a single number" in e for e in rejected.errors), rejected.errors
    applied = dsl.apply_edits(_material_set("Factor", 0.75)["edits"], ctx)
    assert applied.ok is True, applied.errors
    assert factor_scalar.default_value == pytest.approx(0.75)
    assert tuple(factor_vector.default_value) == pytest.approx((0.1, 0.2, 0.3))
