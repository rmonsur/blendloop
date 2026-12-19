"""TDD seam tests for blendloop.scene_state: extract_scene() and project_bboxes()."""

import json
import math

import pytest

from blendloop import scene_state

from fakes import (
    FakeCameraData,
    FakeInput,
    FakeLightData,
    FakeMaterial,
    FakeMeshData,
    FakeNode,
    FakeNodeTree,
    FakeObject,
    FakeScene,
    FakeShapeKeyBlock,
    FakeShapeKeys,
    box_corners,
    identity_matrix,
    translation_matrix,
)


def _deg(radians):
    return radians * 180.0 / math.pi


def make_scene():
    bsdf = FakeNode(
        "Principled BSDF",
        inputs=[FakeInput("Base Color", (0.8, 0.8, 0.8, 1.0)), FakeInput("Roughness", 0.5)],
    )
    glaze = FakeMaterial("Glaze", FakeNodeTree([bsdf]))
    rig = FakeObject(
        "Rig",
        type="EMPTY",
        bound_box=box_corners(0.2, 0.2, 0.2),
        matrix_world=identity_matrix(),
    )
    chair = FakeObject(
        "Chair",
        data=FakeMeshData(
            materials=[glaze],
            shape_keys=FakeShapeKeys([FakeShapeKeyBlock("Smile", 0.3, -0.5, 1.5)]),
        ),
        location=(1.0, 2.0, 3.0),
        rotation_euler=(0.0, 0.0, math.radians(35.0)),
        scale=(1.0, 2.0, 1.0),
        parent=rig,
        dimensions=(0.5, 0.5, 1.0),
        bound_box=box_corners(1.0, 1.0, 1.0),
        matrix_world=translation_matrix(1.0, 2.0, 3.0),
    )
    key_light = FakeObject(
        "KeyLight",
        type="LIGHT",
        data=FakeLightData(type="AREA", color=(1.0, 0.85, 0.7), energy=850.0, size=1.5),
        location=(2.0, -3.0, 4.0),
        rotation_euler=(math.radians(50.0), 0.0, math.radians(30.0)),
    )
    camera = FakeObject(
        "Camera",
        type="CAMERA",
        data=FakeCameraData(lens=50.0, sensor_width=36.0),
        location=(0.0, -5.0, 0.0),
        rotation_euler=(math.radians(90.0), 0.0, 0.0),
    )
    return FakeScene(objects=[rig, chair, key_light, camera], camera=camera)


def test_snapshot_serialization_includes_all_spec_fields():
    snapshot = scene_state.extract_scene(make_scene())
    data = snapshot.to_dict()

    chair = next(obj for obj in data["objects"] if obj["name"] == "Chair")
    assert chair["location"] == pytest.approx([1.0, 2.0, 3.0])
    assert chair["rotation_euler_deg"] == pytest.approx([0.0, 0.0, 35.0])
    assert chair["scale"] == pytest.approx([1.0, 2.0, 1.0])
    assert chair["dimensions"] == pytest.approx([0.5, 0.5, 1.0])
    assert chair["parent"] == "Rig"
    assert chair["shape_keys"] == [{"name": "Smile", "value": 0.3, "min": -0.5, "max": 1.5}]
    assert chair["materials"]["Glaze"]["Principled BSDF"] == {"Base Color": 4, "Roughness": 1}

    light = next(l for l in data["lights"] if l["name"] == "KeyLight")
    assert light["type"] == "AREA"
    assert light["color"] == pytest.approx([1.0, 0.85, 0.7])
    assert light["energy"] == pytest.approx(850.0)
    assert light["location"] == pytest.approx([2.0, -3.0, 4.0])
    assert light["rotation_euler_deg"] == pytest.approx([50.0, 0.0, 30.0])
    assert light["size"] == pytest.approx(1.5)

    camera = data["camera"]
    assert camera["location"] == pytest.approx([0.0, -5.0, 0.0])
    assert camera["rotation_euler_deg"] == pytest.approx([90.0, 0.0, 0.0])
    assert camera["lens_mm"] == pytest.approx(50.0)
    assert camera["sensor_width"] == pytest.approx(36.0)

    assert json.loads(snapshot.to_json()) == data


def _camera_at_origin_looking_plus_y():
    return FakeObject(
        "Camera",
        type="CAMERA",
        data=FakeCameraData(lens=50.0, sensor_width=36.0),
        location=(0.0, -5.0, 0.0),
        rotation_euler=(math.radians(90.0), 0.0, 0.0),
    )


def test_on_axis_centered_object_projects_to_full_frame_and_q5():
    camera = _camera_at_origin_looking_plus_y()
    backdrop = FakeObject(
        "Backdrop",
        bound_box=box_corners(6.0, 6.0, 6.0),
        matrix_world=identity_matrix(),
    )
    snapshot = scene_state.extract_scene(FakeScene(objects=[backdrop], camera=camera))
    boxes = scene_state.project_bboxes(snapshot, None)
    assert len(boxes) == 1
    box = boxes[0]
    assert box.object == "Backdrop"
    assert box.visible is True
    assert (box.u0, box.v0, box.u1, box.v1) == pytest.approx((0.0, 0.0, 1.0, 1.0))
    assert box.quadrant == "Q5"


def test_off_center_object_lands_in_expected_quadrant_and_behind_camera_is_marked():
    camera = _camera_at_origin_looking_plus_y()
    # Small box centered at (1.0, 0, 0.3): projects to the middle-right cell Q6.
    right_box = FakeObject(
        "RightBox",
        bound_box=box_corners(0.2, 0.2, 0.2),
        matrix_world=translation_matrix(1.0, 0.0, 0.3),
    )
    # Same box behind the camera (camera sits at y = -5 looking +Y).
    behind = FakeObject(
        "Behind",
        bound_box=box_corners(0.2, 0.2, 0.2),
        matrix_world=translation_matrix(0.0, -10.0, 0.0),
    )
    snapshot = scene_state.extract_scene(FakeScene(objects=[right_box, behind], camera=camera))
    boxes = {box.object: box for box in scene_state.project_bboxes(snapshot, snapshot.camera)}
    right = boxes["RightBox"]
    assert right.visible is True
    assert right.quadrant == "Q6"
    # Hand-computed pinhole projection: focal = 50/36, depth = y + 5.
    assert right.u0 == pytest.approx(0.7451, abs=1e-4)
    assert right.u1 == pytest.approx(0.8118, abs=1e-4)
    assert right.v0 == pytest.approx(0.5545, abs=1e-4)
    assert right.v1 == pytest.approx(0.6134, abs=1e-4)
    hidden = boxes["Behind"]
    assert hidden.visible is False
    assert hidden.quadrant is None
    assert hidden.u0 is None


def test_project_bboxes_accepts_callable_projector():
    chair = FakeObject(
        "Chair",
        bound_box=box_corners(0.2, 0.2, 0.2),
        matrix_world=translation_matrix(0.0, 0.0, 0.0),
    )
    snapshot = scene_state.extract_scene(FakeScene(objects=[chair], camera=None))

    def projector(x, y, z):
        return (0.5 + x, 0.5 + y, 1.0)

    boxes = scene_state.project_bboxes(snapshot, projector)
    assert boxes[0].visible is True
    assert boxes[0].quadrant == "Q5"


def test_scene_index_from_snapshot_feeds_dsl_validate():
    from blendloop import dsl

    snapshot = scene_state.extract_scene(make_scene())
    index = scene_state.scene_index_from_snapshot(snapshot)
    assert set(index.objects) == {"Rig", "Chair"}
    assert index.lights == ("KeyLight",)
    assert index.shape_keys["Chair"]["Smile"] == (-0.5, 1.5)
    assert index.materials["Chair"]["Glaze"]["Principled BSDF"]["Base Color"] == 4
    result = dsl.validate(
        {"edits": [{"op": "set_shape_key", "object": "Chair", "key": "Smile", "value": 0.2}]},
        index,
        dsl.Scope(),
    )
    assert result.ok is True, result.errors


def test_snapshot_materials_first_socket_arity_wins_for_duplicate_names():
    class _DupNode:
        def __init__(self, name, inputs):
            self.name = name
            self.inputs = list(inputs)

    node = _DupNode("Mix.001", [FakeInput("Factor", 0.5), FakeInput("Factor", (0.1, 0.2, 0.3))])
    material = FakeMaterial("Mat", FakeNodeTree([node]))
    obj = FakeObject("Obj", data=FakeMeshData(materials=[material]))
    snapshot = scene_state.extract_scene(FakeScene(objects=[obj], camera=None))
    assert snapshot.to_dict()["objects"][0]["materials"]["Mat"]["Mix.001"] == {"Factor": 1}
