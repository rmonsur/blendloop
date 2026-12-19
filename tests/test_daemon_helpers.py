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
    assert baseline["material_inputs"][("Chair", "Glaze", "Principled BSDF", "Base Color")] == (
        pytest.approx((0.8, 0.8, 0.8, 1.0))
    )
    assert ("Chair", "Glaze", "Principled BSDF", "Shader") not in baseline["material_inputs"]
    assert any("Shader" in entry for entry in baseline["skipped_material_sockets"])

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
