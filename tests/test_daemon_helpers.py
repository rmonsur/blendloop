"""Tests for the Blender daemon's bpy-free helper modules."""

from types import SimpleNamespace

import pytest

from blendloop import daemon_baseline, worker_engines

from fakes import (
    FakeInput,
    FakeLightData,
    FakeMaterial,
    FakeMeshData,
    FakeNode,
    FakeNodeTree,
    FakeObject,
    FakeShapeKeyBlock,
    FakeShapeKeys,
)


def test_pick_engine_matches_mode_token_without_hardcoded_ids():
    engines = ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES")
    assert worker_engines.pick_engine("workbench", engines) == "BLENDER_WORKBENCH"
    assert worker_engines.pick_engine("eevee", engines) == "BLENDER_EEVEE"
    assert worker_engines.pick_engine("EEVEE", ("BLENDER_EEVEE_NEXT",)) == "BLENDER_EEVEE_NEXT"
    with pytest.raises(ValueError):
        worker_engines.pick_engine("cycles", engines)
    with pytest.raises(ValueError):
        worker_engines.pick_engine("bogus", engines)


def _fake_bpy():
    base_color = FakeInput("Base Color", (0.8, 0.8, 0.8, 1.0))
    roughness = FakeInput("Roughness", 0.5)
    shader = FakeInput("Shader", "not-numeric")
    node = FakeNode("Principled BSDF", inputs=[base_color, roughness, shader])
    material = FakeMaterial("Glaze", FakeNodeTree([node]))
    material.use_nodes = True
    chair = FakeObject(
        "Chair",
        data=FakeMeshData(
            materials=[material],
            shape_keys=FakeShapeKeys([FakeShapeKeyBlock("Smile", 0.25, 0.0, 1.0)]),
        ),
        location=(1.0, 2.0, 3.0),
        rotation_euler=(0.1, 0.2, 0.3),
        scale=(1.0, 1.0, 1.0),
    )
    light = FakeObject(
        "KeyLight",
        type="LIGHT",
        data=FakeLightData(color=(1.0, 0.9, 0.8), energy=750.0),
        location=(2.0, -3.0, 4.0),
    )
    return SimpleNamespace(
        data=SimpleNamespace(objects=[chair, light], materials=[material]),
        base_color=base_color,
        roughness=roughness,
        material=material,
        chair=chair,
        light=light,
    )


def test_baseline_capture_and_restore_roundtrip():
    bpy = _fake_bpy()
    baseline = daemon_baseline.capture_baseline(bpy)
    assert baseline["objects"]["Chair"][0] == pytest.approx((1.0, 2.0, 3.0))
    assert baseline["lights"]["KeyLight"] == (pytest.approx((1.0, 0.9, 0.8)), pytest.approx(750.0))
    assert baseline["shape_keys"][("Chair", "Smile")] == pytest.approx(0.25)
    # inputs are keyed by socket index: 0=Base Color, 1=Roughness, 2=Shader
    assert baseline["material_inputs"][("Chair", "Glaze", "Principled BSDF", 0)] == pytest.approx(
        (0.8, 0.8, 0.8, 1.0)
    )
    assert baseline["material_inputs"][("Chair", "Glaze", "Principled BSDF", 1)] == pytest.approx(0.5)
    assert ("Chair", "Glaze", "Principled BSDF", 2) not in baseline["material_inputs"]
    assert any("Principled BSDF.2" in entry for entry in baseline["skipped_material_sockets"])

    bpy.chair.location = (9.0, 9.0, 9.0)
    bpy.chair.data.shape_keys.key_blocks["Smile"].value = 1.0
    bpy.light.data.energy = 10.0
    bpy.base_color.default_value = (0.1, 0.2, 0.3, 1.0)
    bpy.roughness.default_value = 0.99

    daemon_baseline.restore_baseline(baseline, bpy)
    assert tuple(bpy.chair.location) == pytest.approx((1.0, 2.0, 3.0))
    assert bpy.chair.data.shape_keys.key_blocks["Smile"].value == pytest.approx(0.25)
    assert bpy.light.data.energy == pytest.approx(750.0)
    assert tuple(bpy.base_color.default_value) == pytest.approx((0.8, 0.8, 0.8, 1.0))
    assert bpy.roughness.default_value == pytest.approx(0.5)


class _LegacyScene:
    """Fake 3.6 scene: node_tree is None until use_nodes is switched on."""

    def __init__(self):
        object.__setattr__(self, "_tree", object())
        object.__setattr__(self, "node_tree", None)
        object.__setattr__(self, "use_nodes", False)

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        if name == "use_nodes" and value:
            object.__setattr__(self, "node_tree", self._tree)


def test_ensure_legacy_node_tree_enables_use_nodes_when_tree_is_none():
    scene = _LegacyScene()
    assert scene.node_tree is None
    tree = worker_engines.ensure_legacy_node_tree(scene)
    assert scene.use_nodes is True
    assert tree is scene._tree


def test_ensure_legacy_node_tree_reuses_existing_tree():
    tree = object()
    scene = SimpleNamespace(use_nodes=True, node_tree=tree)
    assert worker_engines.ensure_legacy_node_tree(scene) is tree
    assert scene.use_nodes is True


def test_ensure_legacy_node_tree_raises_if_still_missing():
    scene = SimpleNamespace(use_nodes=True, node_tree=None)
    with pytest.raises(RuntimeError):
        worker_engines.ensure_legacy_node_tree(scene)


def test_has_modern_compositor_detects_api():
    assert worker_engines.has_modern_compositor(SimpleNamespace(compositing_node_group=None)) is True
    assert worker_engines.has_modern_compositor(_LegacyScene()) is False


class _DupNode:
    """Node whose inputs list may contain duplicate socket names (Blender Mix/Math)."""

    def __init__(self, name, inputs):
        self.name = name
        self.inputs = list(inputs)


class _FailingInput:
    """Socket that captures fine but refuses restore assignments."""

    def __init__(self, name):
        self.name = name

    @property
    def default_value(self):
        return 0.5

    @default_value.setter
    def default_value(self, value):
        raise TypeError("socket refuses assignment")


def _duplicate_socket_bpy():
    factor_scalar = FakeInput("Factor", 0.5)
    factor_vector = FakeInput("Factor", (0.1, 0.2, 0.3))
    value_a = FakeInput("Value", 1.0)
    value_b = FakeInput("Value", 2.0)
    node = _DupNode("Mix.001", [factor_scalar, factor_vector, value_a, value_b])
    material = FakeMaterial("Mat", FakeNodeTree([node]))
    material.use_nodes = True
    obj = FakeObject("Obj", data=FakeMeshData(materials=[material]))
    return SimpleNamespace(
        data=SimpleNamespace(objects=[obj], materials=[material]),
        sockets=[factor_scalar, factor_vector, value_a, value_b],
    )


def test_baseline_keys_duplicate_socket_names_by_index_and_restores_both():
    bpy = _duplicate_socket_bpy()
    baseline = daemon_baseline.capture_baseline(bpy)
    inputs = baseline["material_inputs"]
    assert inputs[("Obj", "Mat", "Mix.001", 0)] == pytest.approx(0.5)
    assert inputs[("Obj", "Mat", "Mix.001", 1)] == pytest.approx((0.1, 0.2, 0.3))
    assert inputs[("Obj", "Mat", "Mix.001", 2)] == pytest.approx(1.0)
    assert inputs[("Obj", "Mat", "Mix.001", 3)] == pytest.approx(2.0)

    bpy.sockets[0].default_value = 0.9
    bpy.sockets[1].default_value = (0.9, 0.9, 0.9)
    bpy.sockets[3].default_value = 9.0
    failures = daemon_baseline.restore_baseline(baseline, bpy)
    assert failures == []
    assert bpy.sockets[0].default_value == pytest.approx(0.5)
    assert tuple(bpy.sockets[1].default_value) == pytest.approx((0.1, 0.2, 0.3))
    assert bpy.sockets[3].default_value == pytest.approx(2.0)


def test_restore_baseline_records_failed_socket_and_continues():
    factor_scalar = FakeInput("Factor", 0.5)
    failing = _FailingInput("Bad")
    node = _DupNode("Mix.001", [factor_scalar, failing])
    material = FakeMaterial("Mat", FakeNodeTree([node]))
    material.use_nodes = True
    obj = FakeObject("Obj", data=FakeMeshData(materials=[material]))
    bpy = SimpleNamespace(data=SimpleNamespace(objects=[obj], materials=[material]))
    baseline = daemon_baseline.capture_baseline(bpy)
    factor_scalar.default_value = 0.9
    failures = daemon_baseline.restore_baseline(baseline, bpy)
    assert len(failures) == 1
    assert "Bad" in failures[0] or "Mix.001.1" in failures[0]
    assert factor_scalar.default_value == pytest.approx(0.5)
