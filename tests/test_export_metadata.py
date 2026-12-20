"""Tests for bench/export_metadata.py and bench/bench_common.py.

Generated proposal scripts are executed against a tiny fake ``bpy`` module so
the tests verify behaviour (the scene actually changes) rather than only
string matching. Expected metadata shape mirrors evaluation.py's reader.
"""

import json
import math
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench import bench_common, export_metadata  # noqa: E402
from bench.bench_common import (  # noqa: E402
    apply_edits_to_state,
    build_instance_record,
    instance_id_for,
    merge_system_record,
    normalized_state_from_snapshot,
    param_error_summary,
    parse_instance_id,
    scope_for_family,
    task_family_from_id,
)
from bench.export_metadata import (  # noqa: E402
    edits_to_bpy_code,
    export,
    export_from_results_dir,
    proposal_script,
)
from bench.param_error import param_errors  # noqa: E402


# ---------------------------------------------------------------------------
# Fake bpy for executing generated proposal scripts
# ---------------------------------------------------------------------------

class FakeVector:
    def __init__(self, values):
        self.values = list(values)

    def __iter__(self):
        return iter(self.values)

    def __repr__(self):
        return "FakeVector(%r)" % (self.values,)


class FakeObject:
    def __init__(self, name, data=None):
        self.name = name
        self.location = FakeVector([0.0, 0.0, 0.0])
        self.rotation_euler = FakeVector([0.0, 0.0, 0.0])
        self.scale = FakeVector([1.0, 1.0, 1.0])
        self.data = data


class FakeLightData:
    def __init__(self):
        self.color = FakeVector([1.0, 1.0, 1.0])
        self.energy = 10.0


class FakeKeyBlock:
    def __init__(self):
        self.value = 0.0


class FakeShapeKeys:
    def __init__(self, key_names):
        self.key_blocks = {name: FakeKeyBlock() for name in key_names}


class FakeObjectData:
    def __init__(self, key_names=()):
        self.shape_keys = FakeShapeKeys(key_names)


class FakeSocket:
    def __init__(self):
        self.default_value = 0.0


class FakeNode:
    def __init__(self, inputs):
        self.name = "Principled BSDF"
        self.inputs = {name: FakeSocket() for name in inputs}


class FakeNodeTree:
    def __init__(self, inputs):
        self.nodes = [FakeNode(inputs)]


class FakeMaterial:
    def __init__(self, inputs):
        self.use_nodes = True
        self.node_tree = FakeNodeTree(inputs)


def make_fake_bpy():
    chair_data = FakeObjectData()
    smile_data = FakeObjectData(["Smile", "Frown"])
    objects = {
        "Chair": FakeObject("Chair", chair_data),
        "Face": FakeObject("Face", smile_data),
        "KeyLight": FakeObject("KeyLight", FakeLightData()),
    }
    materials = {"Glaze": FakeMaterial(["Base Color", "Roughness"])}
    module = types.ModuleType("fake_bpy")
    module.data = types.SimpleNamespace(objects=objects, materials=materials)
    return module


def run_generated(code, fake_bpy):
    namespace = {"bpy": fake_bpy}
    exec(compile(code, "<proposal>", "exec"), namespace)


# ---------------------------------------------------------------------------
# edits_to_bpy_code / proposal_script
# ---------------------------------------------------------------------------

def test_set_transform_edit_sets_location_rotation_scale():
    fake_bpy = make_fake_bpy()
    edits = [{
        "op": "set_transform", "object": "Chair",
        "location": [0.42, -0.38, 0.0],
        "rotation_euler_deg": [0.0, 0.0, 18.0],
        "scale": [1.0, 1.0, 1.0],
    }]
    run_generated(edits_to_bpy_code(edits), fake_bpy)
    chair = fake_bpy.data.objects["Chair"]
    assert list(chair.location) == pytest.approx([0.42, -0.38, 0.0])
    assert list(chair.rotation_euler) == pytest.approx([0.0, 0.0, math.radians(18.0)])
    assert list(chair.scale) == pytest.approx([1.0, 1.0, 1.0])


def test_set_transform_edit_only_sets_fields_present():
    fake_bpy = make_fake_bpy()
    edits = [{"op": "set_transform", "object": "Chair", "location": [1.0, 2.0, 3.0]}]
    run_generated(edits_to_bpy_code(edits), fake_bpy)
    chair = fake_bpy.data.objects["Chair"]
    assert list(chair.location) == pytest.approx([1.0, 2.0, 3.0])
    assert list(chair.rotation_euler) == pytest.approx([0.0, 0.0, 0.0])
    assert list(chair.scale) == pytest.approx([1.0, 1.0, 1.0])


def test_set_light_edit_sets_color_energy_location_rotation():
    fake_bpy = make_fake_bpy()
    edits = [{
        "op": "set_light", "light": "KeyLight",
        "color": [1.0, 0.85, 0.7], "energy": 850.0,
        "location": [2.0, -3.0, 4.0], "rotation_euler_deg": [50.0, 0.0, 30.0],
    }]
    run_generated(edits_to_bpy_code(edits), fake_bpy)
    light = fake_bpy.data.objects["KeyLight"]
    assert list(light.data.color) == pytest.approx([1.0, 0.85, 0.7])
    assert light.data.energy == pytest.approx(850.0)
    assert list(light.location) == pytest.approx([2.0, -3.0, 4.0])
    assert list(light.rotation_euler) == pytest.approx(
        [math.radians(50.0), 0.0, math.radians(30.0)]
    )


def test_set_shape_key_edit_sets_key_block_value():
    fake_bpy = make_fake_bpy()
    edits = [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 0.65}]
    run_generated(edits_to_bpy_code(edits), fake_bpy)
    assert fake_bpy.data.objects["Face"].data.shape_keys.key_blocks["Smile"].value == pytest.approx(0.65)
    assert fake_bpy.data.objects["Face"].data.shape_keys.key_blocks["Frown"].value == 0.0


def test_set_material_input_edit_sets_socket_default_value():
    fake_bpy = make_fake_bpy()
    edits = [{
        "op": "set_material_input", "object": "Vase", "material": "Glaze",
        "node": "Principled BSDF", "input": "Base Color", "value": [0.2, 0.3, 0.8, 1.0],
    }]
    run_generated(edits_to_bpy_code(edits), fake_bpy)
    node = fake_bpy.data.materials["Glaze"].node_tree.nodes[0]
    assert list(node.inputs["Base Color"].default_value) == pytest.approx([0.2, 0.3, 0.8, 1.0])


def test_missing_object_is_skipped_without_raising():
    fake_bpy = make_fake_bpy()
    edits = [{"op": "set_transform", "object": "DoesNotExist", "location": [0.0, 0.0, 0.0]}]
    run_generated(edits_to_bpy_code(edits), fake_bpy)
    assert list(fake_bpy.data.objects["Chair"].location) == pytest.approx([0.0, 0.0, 0.0])


def test_proposal_script_appends_edit_code_to_start_script():
    start = "import bpy\nbpy.data.objects['Chair'].location = (0.0, 0.0, 0.0)\n"
    script = proposal_script(start, [{"op": "set_transform", "object": "Chair", "location": [1.0, 0.0, 0.0]}])
    assert script.startswith(start)
    assert "bpy.data.objects.get('Chair')" in script
    compile(script, "<proposal>", "exec")


def test_proposal_script_with_no_edits_is_the_start_script():
    start = "import bpy\n"
    assert proposal_script(start, []).startswith(start)


# ---------------------------------------------------------------------------
# bench_common: state conversion, edits on state, summaries, scopes
# ---------------------------------------------------------------------------

def test_normalized_state_from_snapshot_flattens_objects_lights_shape_keys():
    snapshot = {
        "objects": [
            {"name": "Chair", "location": [1.0, 2.0, 0.0],
             "rotation_euler_deg": [0.0, 0.0, 30.0], "scale": [1.0, 1.0, 1.0],
             "shape_keys": [{"name": "Smile", "value": 0.25, "min": 0.0, "max": 1.0}]},
        ],
        "lights": [
            {"name": "Key", "color": [1.0, 0.9, 0.8], "energy": 120.0,
             "location": [0.0, -2.0, 3.0], "rotation_euler_deg": [10.0, 0.0, 0.0]},
        ],
    }
    state = normalized_state_from_snapshot(snapshot)
    assert state["objects"]["Chair"]["location"] == pytest.approx([1.0, 2.0, 0.0])
    assert state["objects"]["Chair"]["rotation_euler_deg"] == pytest.approx([0.0, 0.0, 30.0])
    assert state["lights"]["Key"]["energy"] == pytest.approx(120.0)
    assert state["lights"]["Key"]["color"] == pytest.approx([1.0, 0.9, 0.8])
    assert state["shape_keys"] == {"Smile": pytest.approx(0.25)}


def test_apply_edits_to_state_updates_copy_without_mutating_input():
    start = {
        "objects": {"Chair": {"location": [0.0, 0.0, 0.0], "rotation_euler_deg": [0.0, 0.0, 0.0]}},
        "lights": {"Key": {"color": [1.0, 1.0, 1.0], "energy": 10.0, "location": [0.0, 0.0, 1.0]}},
        "shape_keys": {"Smile": 0.0},
    }
    edits = [
        {"op": "set_transform", "object": "Chair", "location": [0.5, 0.0, 0.0], "rotation_euler_deg": [0.0, 0.0, 90.0]},
        {"op": "set_light", "light": "Key", "color": [1.0, 0.0, 0.0], "energy": 20.0},
        {"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 0.5},
    ]
    final = apply_edits_to_state(start, edits)
    assert final["objects"]["Chair"]["location"] == pytest.approx([0.5, 0.0, 0.0])
    assert final["objects"]["Chair"]["rotation_euler_deg"] == pytest.approx([0.0, 0.0, 90.0])
    assert final["lights"]["Key"]["color"] == pytest.approx([1.0, 0.0, 0.0])
    assert final["lights"]["Key"]["energy"] == pytest.approx(20.0)
    assert final["lights"]["Key"]["location"] == pytest.approx([0.0, 0.0, 1.0])
    assert final["shape_keys"]["Smile"] == pytest.approx(0.5)
    # input untouched (immutability)
    assert start["objects"]["Chair"]["location"] == pytest.approx([0.0, 0.0, 0.0])
    assert start["lights"]["Key"]["energy"] == pytest.approx(10.0)
    assert start["shape_keys"]["Smile"] == pytest.approx(0.0)


def test_param_error_summary_placement_lighting_and_blend_shapes():
    goal = {
        "objects": {"Chair": {"location": [0.0, 0.0, 0.0]}},
        "lights": {"Key": {"color": [1.0, 0.0, 0.0], "energy": 100.0, "location": [0.0, 0.0, 1.0]}},
        "shape_keys": {"Smile": 0.5},
    }
    final = {
        "objects": {"Chair": {"location": [3.0, 4.0, 0.0]}},
        "lights": {"Key": {"color": [0.0, 1.0, 0.0], "energy": 110.0, "location": [0.0, 0.0, 3.0]}},
        "shape_keys": {"Smile": 0.2},
    }
    errors = param_errors(goal, final)
    placement = param_error_summary(errors, "placement")
    assert placement["position_error_m"] == pytest.approx(5.0)
    assert placement["rotation_error_deg"] == pytest.approx(0.0)
    assert placement["total"] == pytest.approx(5.0)
    lighting = param_error_summary(errors, "lighting")
    assert lighting["color_rgb_distance"] == pytest.approx(math.sqrt(2.0))
    assert lighting["energy_rel_pct"] == pytest.approx(10.0)
    assert lighting["position_error_m"] == pytest.approx(2.0)
    assert lighting["rotation_error_deg"] == pytest.approx(0.0)
    assert lighting["total"] == pytest.approx(math.sqrt(2.0) + 10.0 + 2.0)
    shapes = param_error_summary(errors, "blend_shapes")
    assert shapes["shape_key_abs_error"] == pytest.approx(0.3)
    assert shapes["total"] == pytest.approx(0.3)


def test_scope_for_family_placement_and_lighting():
    placement_start = (
        "import bpy\n"
        "table = bpy.data.objects['Table']\n"
        "chair1 = bpy.data.objects['Chair.001']\n"
        "table.location = (0.0, 0.0, 0.0)\n"
        "chair1.location = (0.1, 0.2, 0.0)\n"
    )
    scope = scope_for_family("placement", placement_start)
    assert scope["placement"] is True
    assert scope["lighting"] is False
    assert scope["shape_keys"] is False
    assert scope["materials"] is False
    assert scope["allowed_objects"] == ["Table", "Chair.001"]
    assert scope["allowed_lights"] is None

    lighting_start = (
        "import bpy\n"
        "lamp = bpy.data.objects['lamp']\n"
        "lamp.data.energy = 1.5\n"
        "lamp.data.color = (1, 1, 1)\n"
    )
    scope = scope_for_family("lighting", lighting_start)
    assert scope["lighting"] is True
    assert scope["placement"] is False
    assert scope["allowed_lights"] == ["lamp"]
    assert scope["allowed_objects"] is None

    shapes_start = "import bpy\nbpy.data.shape_keys['Key'].key_blocks['Smile'].value = 0.5\n"
    scope = scope_for_family("blend_shapes", shapes_start)
    assert scope["shape_keys"] is True
    assert scope["placement"] is False
    assert scope["lighting"] is False


def test_instance_id_helpers():
    assert instance_id_for("placement", 11) == "placement_0011"
    assert instance_id_for("lighting", 8) == "lighting_0008"
    assert instance_id_for("blendshape", 3) == "blend_shapes_0003"
    assert parse_instance_id("placement_0011") == ("placement", 11)
    assert parse_instance_id("blend_shapes_0003") == ("blend_shapes", 3)
    assert task_family_from_id("blendshape12") == "blend_shapes"
    assert task_family_from_id("lighting6") == "lighting"
    assert task_family_from_id("placement1") == "placement"


def test_build_instance_record_matches_site_schema():
    goal = {"objects": {"Chair": {"location": [0.0, 0.0, 0.0]}}, "lights": {}, "shape_keys": {}}
    start_state = {"objects": {"Chair": {"location": [1.0, 0.0, 0.0]}}, "lights": {}, "shape_keys": {}}
    final_state = {"objects": {"Chair": {"location": [0.25, 0.0, 0.0]}}, "lights": {}, "shape_keys": {}}
    start_errors = param_errors(goal, start_state)
    final_errors = param_errors(goal, final_state)
    record = build_instance_record(
        instance_id="placement_0011",
        task_family="placement",
        edit_description="Move the objects to match the reference image.",
        system="S2b",
        blender_version="3.6.0",
        wall_clock_budget_s=60,
        images={"start": "assets/placement_0011_start.png",
                "goal": "assets/placement_0011_goal.png",
                "final": "assets/placement_0011_final.png"},
        rounds=[{"round_idx": 0}],
        final={"V": 0.2, "est_usd_total": 0.01, "model_mix": {"m": 1}, "rounds_completed": 1},
        start_errors=start_errors,
        final_errors=final_errors,
    )
    assert record["results_schema_version"] == 1
    assert record["instance_id"] == "placement_0011"
    assert record["task_family"] == "placement"
    assert record["system"] == "S2b"
    assert record["blender_version"] == "3.6.0"
    assert record["images"]["final"] == "assets/placement_0011_final.png"
    assert record["rounds"] == [{"round_idx": 0}]
    assert record["final"]["V"] == 0.2
    assert record["param_errors"]["start"]["position_error_m"] == pytest.approx(1.0)
    assert record["param_errors"]["final"]["position_error_m"] == pytest.approx(0.25)
    assert record["improvement_ratio"] == pytest.approx(0.25)
    assert record["success"] is True
    assert record["b1"] is None
    assert record["b6_heldout"] is None
    assert record["per_system"] == {}
    assert record["race"] is None


def test_build_instance_record_invalid_final_is_not_success():
    goal = {"objects": {"Chair": {"location": [0.0, 0.0, 0.0]}}, "lights": {}, "shape_keys": {}}
    start_state = {"objects": {"Chair": {"location": [1.0, 0.0, 0.0]}}, "lights": {}, "shape_keys": {}}
    deleted_final = {"objects": {}, "lights": {}, "shape_keys": {}}
    record = build_instance_record(
        instance_id="placement_0001", task_family="placement", edit_description="d",
        system="S2b", blender_version="3.6.0", wall_clock_budget_s=60,
        images={"start": "a", "goal": "b", "final": "c"}, rounds=[], final={},
        start_errors=param_errors(goal, start_state),
        final_errors=param_errors(goal, deleted_final),
    )
    assert record["success"] is False
    assert record["improvement_ratio"] > 1.0
    assert record["param_errors"]["final"]["missing"] == ["objects:Chair:location"]


def test_merge_system_record_adds_ablation_row_and_keeps_headline():
    headline = {
        "instance_id": "placement_0011", "system": "S2b",
        "improvement_ratio": 0.25, "success": True,
        "final": {"est_usd_total": 0.03},
        "per_system": {"S2b": {"improvement_ratio": 0.25, "success": True, "est_usd_total": 0.03}},
    }
    ablation = {
        "instance_id": "placement_0011", "system": "S2a",
        "improvement_ratio": 0.4, "success": True,
        "final": {"est_usd_total": 0.02},
    }
    merged = merge_system_record(headline, ablation)
    assert merged["system"] == "S2b"
    assert merged["improvement_ratio"] == pytest.approx(0.25)
    assert merged["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.4)
    assert merged["per_system"]["S2a"]["est_usd_total"] == pytest.approx(0.02)
    assert "S2b" in merged["per_system"]


# ---------------------------------------------------------------------------
# export() / export_from_results_dir()
# ---------------------------------------------------------------------------

def make_loop_output(tmp_path: Path, instance_id="placement_0011", blender_id="placement11"):
    instance_dir = tmp_path / "bench_data" / blender_id
    instance_dir.mkdir(parents=True)
    (instance_dir / "start.py").write_text(
        "import bpy\nbpy.data.objects['Chair'].location = (0.0, 0.0, 0.0)\n"
    )
    (instance_dir / "goal.py").write_text("import bpy\n")
    (instance_dir / "blender_file.blend").write_text("")
    return {
        "instance_id": instance_id,
        "blender_instance_id": blender_id,
        "task_family": "placement",
        "system": "S2b",
        "best_edits": [
            {"op": "set_transform", "object": "Chair", "location": [0.42, 0.0, 0.0]}
        ],
        "rounds": [
            {"round_idx": 0,
             "dsl": {"candidates": [{"edits": [
                 {"op": "set_transform", "object": "Chair", "location": [0.2, 0.0, 0.0]}
             ], "rationale": "first"}]}},
        ],
        "source": {
            "instance_dir_path": str(instance_dir),
            "blender_file_path": str(instance_dir / "blender_file.blend"),
            "start_script_path": str(instance_dir / "start.py"),
            "goal_script_path": str(instance_dir / "goal.py"),
        },
    }


def test_export_writes_metadata_and_proposal_scripts(tmp_path):
    output = make_loop_output(tmp_path)
    out_path = tmp_path / "results" / "official_metadata.json"
    metadata = export([output], out_path)

    assert out_path.is_file()
    loaded = json.loads(out_path.read_text())
    assert loaded["generator_type"] == "fireworks-auto"
    assert loaded["verifier_type"] == "fireworks-auto"
    assert loaded["tree_dims"] == [3, 4]
    assert loaded["output_dir_name"].startswith("blendloop_")
    assert set(loaded["placement"]) == {"placement11"}

    info = loaded["placement"]["placement11"]
    assert info["blender_file_path"].endswith("placement11/blender_file.blend")
    assert info["start_script_path"].endswith("placement11/start.py")
    assert info["goal_script_path"].endswith("placement11/goal.py")
    assert info["proposal_renders_paths"] == []
    assert info["selected_render_path"] is None

    proposal_paths = info["proposal_edits_paths"]
    assert len(proposal_paths) == 2
    for path in proposal_paths:
        assert Path(path).is_file()
        text = Path(path).read_text()
        assert text.startswith("import bpy\nbpy.data.objects['Chair'].location")
    names = [Path(p).name.split(".")[0] for p in proposal_paths]
    assert len(set(names)) == len(names)
    assert Path(info["selected_edit_path"]).name.split(".")[0] in names
    selected_text = Path(info["selected_edit_path"]).read_text()
    assert "0.42" in selected_text
    assert metadata == loaded


def test_export_from_results_dir_reads_instances_and_skips_incomplete(tmp_path):
    output = make_loop_output(tmp_path)
    results_dir = tmp_path / "results"
    (results_dir / "instances").mkdir(parents=True)
    (results_dir / "instances" / "placement_0011.json").write_text(json.dumps(output))
    (results_dir / "instances" / "placement_0099.json").write_text(json.dumps({"instance_id": "placement_0099"}))

    out_path = results_dir / "official_metadata.json"
    metadata = export_from_results_dir(results_dir, out_path)

    assert set(metadata["placement"]) == {"placement11"}
    assert out_path.is_file()
    assert (results_dir / "proposals").is_dir()
    assert all(Path(p).is_file() for p in metadata["placement"]["placement11"]["proposal_edits_paths"])


def test_export_includes_ablation_system_selected_proposals(tmp_path):
    output = make_loop_output(tmp_path)
    output["per_system"] = {
        "S2a": {"improvement_ratio": 0.5, "success": True, "est_usd_total": 0.02,
                "best_edits": [{"op": "set_transform", "object": "Chair", "location": [0.1, 0.0, 0.0]}]},
    }
    metadata = export([output], tmp_path / "results" / "official_metadata.json")
    info = metadata["placement"]["placement11"]
    names = [Path(p).name for p in info["proposal_edits_paths"]]
    assert "placement_0011_S2a_selected.py" in names
    assert "placement_0011_S2b_selected.py" in names
    assert Path(info["selected_edit_path"]).name == "placement_0011_S2b_selected.py"
    assert "0.1" in Path([p for p in info["proposal_edits_paths"] if p.endswith("S2a_selected.py")][0]).read_text()


def test_export_keeps_selected_when_best_edits_duplicates_round_winner(tmp_path):
    output = make_loop_output(tmp_path)
    duplicate = [{"op": "set_transform", "object": "Chair", "location": [0.2, 0.0, 0.0]}]
    output["rounds"][0]["dsl"]["candidates"][0]["edits"] = duplicate
    output["best_edits"] = duplicate
    metadata = export([output], tmp_path / "results" / "official_metadata.json")
    assert set(metadata["placement"]) == {"placement11"}
    info = metadata["placement"]["placement11"]
    names = [Path(p).name for p in info["proposal_edits_paths"]]
    assert "placement_0011_S2b_selected.py" in names
    assert "placement_0011_S2b_r0.py" in names
    assert Path(info["selected_edit_path"]).name == "placement_0011_S2b_selected.py"
    assert Path(info["selected_edit_path"]).is_file()


def test_export_selected_only_keeps_one_proposal_per_system(tmp_path):
    output = make_loop_output(tmp_path)
    output["per_system"] = {"S2a": {"best_edits": [{"op": "set_transform", "object": "Chair", "location": [0.1, 0.0, 0.0]}]}}
    from bench.export_metadata import export as _export
    meta = _export([output], tmp_path / "results" / "official_metadata.json", selected_only=True)
    names = [Path(p).name for p in meta["placement"]["placement11"]["proposal_edits_paths"]]
    assert names == ["placement_0011_S2b_selected.py", "placement_0011_S2a_selected.py"]
