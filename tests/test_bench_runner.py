"""Tests for the pure helpers in bench/run_loop.py (no bpy required)."""

import json
import math
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench import run_loop  # noqa: E402


def test_parse_args_defaults_and_overrides():
    args = run_loop.parse_args(["--system", "S2b", "--instances", "placement11,lighting8"])
    assert args.system == "S2b"
    assert args.instances == "placement11,lighting8"
    assert args.budget == 60.0
    assert args.force is False
    assert args.no_polish is False
    assert args.results_dir == "bench/results"
    assert args.reference_camera == "render1.png"
    assert args.reasoning_effort == "low"


def test_parse_args_rejects_unknown_system():
    with pytest.raises(SystemExit):
        run_loop.parse_args(["--system", "S9", "--instances", "placement11"])


def test_system_settings_models_and_polish():
    args = run_loop.parse_args(["--system", "S2a", "--instances", "placement11"])
    assert run_loop.system_settings("S2a", args) == {"model": "auto", "polish": False}
    assert run_loop.system_settings("S2b", args) == {"model": "auto", "polish": True}
    assert run_loop.system_settings("S2b-v2", args) == {"model": "auto", "polish": True}
    assert run_loop.system_settings("S3", args) == {
        "model": "deepseek-v4p1-flash-1214", "polish": True}
    assert run_loop.system_settings("S4", args) == {
        "model": "deepseek-v4p1-flash-1214-ultrafast", "polish": True}
    override = run_loop.parse_args([
        "--system", "S2b", "--instances", "placement11", "--model", "glm-5p3-flash", "--no-polish"])
    assert run_loop.system_settings("S2b", override) == {"model": "glm-5p3-flash", "polish": False}


def test_resolve_instances_from_comma_list_and_file(tmp_path):
    bench_data = tmp_path / "bench_data"
    for name in ("placement11", "lighting8"):
        (bench_data / name).mkdir(parents=True)
        (bench_data / name / "blender_file.blend").write_text("")
    assert run_loop.resolve_instances("placement11, lighting8", bench_data) == ["placement11", "lighting8"]
    spec = tmp_path / "list.txt"
    spec.write_text("# comment\nplacement11\n\nlighting8\n")
    assert run_loop.resolve_instances("@" + str(spec), bench_data) == ["placement11", "lighting8"]
    with pytest.raises(ValueError):
        run_loop.resolve_instances("placement99", bench_data)


def test_race_series_point_and_block():
    assert run_loop.race_series_point(12.3456, 0.1234567) == [12.346, 0.123457]
    block = run_loop.build_race_block("S3", "model-a", 60, 4, [[0.0, 1.0], [60.0, 0.4]])
    assert block == {"budget_s": 60.0, "S3": {"model": "model-a", "rounds": 4,
                                              "series": [[0.0, 1.0], [60.0, 0.4]]}}
    merged = run_loop.build_race_block(
        "S4", "model-b", 60, 9, [[0.0, 1.0], [60.0, 0.2]], existing=block)
    assert set(merged) == {"budget_s", "S3", "S4"}
    assert merged["S3"]["rounds"] == 4
    assert merged["S4"]["rounds"] == 9


def _record(system="S2b", ratio=0.3, success=True, usd=0.03):
    return {
        "instance_id": "placement_0011",
        "system": system,
        "improvement_ratio": ratio,
        "success": success,
        "final": {"est_usd_total": usd},
        "b1": None,
        "per_system": {},
    }


def test_plan_instance_write_new_merge_skip(tmp_path):
    results_dir = tmp_path / "results"
    path = results_dir / "instances" / "placement_0011.json"
    path.parent.mkdir(parents=True)

    action, payload = run_loop.plan_instance_write(results_dir, _record("S2b"), "S2b", force=False)
    assert action == "write" and payload["system"] == "S2b"

    path.write_text(json.dumps(_record("S2b", ratio=0.3)))
    action, payload = run_loop.plan_instance_write(results_dir, _record("S2b"), "S2b", force=False)
    assert action == "skip"
    action, payload = run_loop.plan_instance_write(results_dir, _record("S2b", ratio=0.1), "S2b", force=True)
    assert action == "write" and payload["improvement_ratio"] == pytest.approx(0.1)

    ablation = _record("S2a", ratio=0.5, usd=0.02)
    action, payload = run_loop.plan_instance_write(results_dir, ablation, "S2a", force=False)
    assert action == "merge"
    assert payload["system"] == "S2b"
    assert payload["improvement_ratio"] == pytest.approx(0.3)
    assert payload["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.5)
    assert payload["per_system"]["S2b"]["improvement_ratio"] == pytest.approx(0.3)


def test_plan_instance_write_merges_race_systems(tmp_path):
    results_dir = tmp_path / "results"
    path = results_dir / "instances" / "placement_0011.json"
    path.parent.mkdir(parents=True)
    s3 = _record("S3")
    s3["race"] = run_loop.build_race_block("S3", "model-a", 60, 4, [[0.0, 1.0], [60.0, 0.4]])
    path.write_text(json.dumps(s3))

    s4 = _record("S4")
    s4["race"] = run_loop.build_race_block("S4", "model-b", 60, 9, [[0.0, 1.0], [60.0, 0.2]])
    action, payload = run_loop.plan_instance_write(results_dir, s4, "S4", force=False)
    assert action == "merge"
    assert payload["system"] == "S3"
    assert payload["race"]["S3"]["rounds"] == 4
    assert payload["race"]["S4"]["rounds"] == 9
    assert payload["race"]["S4"]["model"] == "model-b"


# ---------------------------------------------------------------------------
# bench/summarize.py
# ---------------------------------------------------------------------------

from bench.summarize import build_summary, load_instances  # noqa: E402


def _summary_record(**overrides):
    record = {
        "instance_id": "placement_0011",
        "blender_instance_id": "placement11",
        "task_family": "placement",
        "system": "S2b",
        "improvement_ratio": 0.25,
        "success": True,
        "final": {"V": 0.2, "est_usd_total": 0.03, "rounds_completed": 2},
        "rounds": [
            {"round_idx": 0, "ttft_ms": 400, "prompt_tokens": 1000, "cached_tokens": 0,
             "served_model": "m1", "invalid_json_count": 0},
            {"round_idx": 1, "ttft_ms": 200, "prompt_tokens": 1000, "cached_tokens": 800,
             "served_model": "m1", "invalid_json_count": 0},
        ],
        "param_errors": {"start": {"total": 1.0}, "final": {"total": 0.25}},
        "per_system": {},
        "images": {"start": "assets/a.png", "goal": "assets/b.png", "final": "assets/c.png"},
        "b1": None,
        "b6_heldout": None,
        "race": None,
    }
    record.update(overrides)
    return record


def test_build_summary_schema_and_metrics():
    records = [
        _summary_record(),
        _summary_record(
            instance_id="lighting_0008", blender_instance_id="lighting8",
            task_family="lighting", system="S2a", improvement_ratio=1.5, success=False,
            param_errors={"start": {"total": 1.0}, "final": {"total": 1.5}},
            per_system={},
        ),
    ]
    summary = build_summary(records, eval_scores={"placement_0011:S2b": {"photometric": 0.1, "clip_similarity": 0.9}})
    assert summary["results_schema_version"] == 1
    assert summary["n_instances"] == 2
    assert summary["families"] == {"lighting": 1, "placement": 1}
    s2b = summary["systems"]["S2b"]["metrics"]
    assert s2b["B1_photometric"] == pytest.approx(0.1)
    assert s2b["B1_clip"] == pytest.approx(0.9)
    assert s2b["B2_median_improvement_ratio"] == pytest.approx(0.25)
    assert s2b["B3_success_rate"] == pytest.approx(1.0)
    assert s2b["B7_cache_hit_pct"] == pytest.approx(40.0)
    assert s2b["B7_model_mix"] == {"m1": 2}
    s2a = summary["systems"]["S2a"]["metrics"]
    assert s2a["B2_median_improvement_ratio"] == pytest.approx(1.5)
    assert s2a["B3_success_rate"] == pytest.approx(0.0)
    assert summary["ttft_curve"][0] == {"round_idx": 0, "ttft_ms_mean": 400.0}
    assert set(summary["hypotheses"]) == {"H1", "H2", "H3", "H4"}
    assert summary["hypotheses"]["H1"]["verdict"] == "inconclusive"
    assert summary["misses"][0]["instance_id"] == "lighting_0008"
    assert summary["misses"][0]["tag"] == "perspective-ambiguity"
    assert summary["context_b8"]["rows"]


def test_build_summary_hypothesis_verdicts():
    records = [
        _summary_record(
            instance_id="placement_%04d" % i, system="S2b", improvement_ratio=0.2, success=True,
            param_errors={"start": {"total": 1.0}, "final": {"total": 0.2}},
            per_system={"S2a": {"improvement_ratio": 0.5, "success": True, "est_usd_total": 0.02, "final_param_error": 0.5}},
            race={"budget_s": 60.0,
                  "S3": {"model": "a", "rounds": 4, "series": [[0.0, 1.0], [60.0, 0.5]]},
                  "S4": {"model": "b", "rounds": 9, "series": [[0.0, 1.0], [60.0, 0.2]]}},
        )
        for i in range(12)
    ]
    summary = build_summary(records)
    verdicts = {key: value["verdict"] for key, value in summary["hypotheses"].items()}
    assert verdicts["H2"] == "pass"
    assert verdicts["H3"] == "pass"
    assert verdicts["H4"] == "pass"
    assert summary["systems"]["S3"]["metrics"]["B5_rounds"] == pytest.approx(4.0)
    assert summary["systems"]["S4"]["metrics"]["B5_final_param_error"] == pytest.approx(0.2)


def test_build_summary_post_freeze_placement_comparison():
    records = [
        _summary_record(
            instance_id="placement_0011", improvement_ratio=0.5, success=True, stop_reason="stall",
            per_system={
                "S2b": {"improvement_ratio": 0.5, "success": True},
                "S2b-v2": {"improvement_ratio": 0.3, "success": True, "stop_reason": "budget"},
            },
        ),
        _summary_record(
            instance_id="placement_0012", improvement_ratio=0.5, success=True, stop_reason="stall",
            per_system={
                "S2b": {"improvement_ratio": 0.5, "success": True},
                # same edit, float noise below 1e-6 -> unchanged
                "S2b-v2": {"improvement_ratio": 0.500000002, "success": True, "stop_reason": "stall"},
            },
        ),
        _summary_record(
            instance_id="placement_0017", improvement_ratio=1.0, success=False, stop_reason="stall",
            per_system={
                "S2b": {"improvement_ratio": 1.0, "success": False},
                "S2b-v2": {"improvement_ratio": 1.2, "success": False, "stop_reason": "stall"},
            },
        ),
        _summary_record(
            instance_id="lighting_0008", task_family="lighting", improvement_ratio=0.8, success=True,
            stop_reason="budget",
            per_system={"S2b": {"improvement_ratio": 0.8, "success": True}},
        ),
    ]
    summary = build_summary(records)
    block = summary["post_freeze_placement"]
    assert block["label"] == "post-freeze"
    assert block["baseline"] == "S2b" and block["candidate"] == "S2b-v2"
    assert block["task_family"] == "placement"
    assert block["n_paired"] == 3
    assert (block["improved"], block["unchanged"], block["worse"]) == (1, 1, 1)
    assert block["median_ratio"]["S2b"] == pytest.approx(0.5)
    assert block["median_ratio"]["S2b-v2"] == pytest.approx(0.5)
    assert block["success"] == {"S2b": 2, "S2b-v2": 2}
    assert block["stop_reasons"]["S2b"] == {"stall": 3}
    assert block["stop_reasons"]["S2b-v2"] == {"budget": 1, "stall": 2}
    first = block["instances"][0]
    assert first["instance_id"] == "placement_0011"
    assert first["outcome"] == "improved"
    assert first["stop_reason"] == {"S2b": "stall", "S2b-v2": "budget"}
    assert "S2b-v2" not in summary["systems"]


def test_build_summary_omits_post_freeze_block_without_s2b_v2():
    summary = build_summary([_summary_record()])
    assert "post_freeze_placement" not in summary


def test_build_summary_post_freeze_race_comparison():
    def race_row(rounds, error, ratio, success, invalid, total):
        return {
            "rounds": rounds, "final_param_error": error, "improvement_ratio": ratio,
            "success": success, "stop_reason": "budget", "est_usd_total": 0.02,
            "telemetry": {"rounds_total": total, "invalid_rounds": invalid,
                          "model_mix": {"m": rounds}},
        }

    records = []
    for index in range(12):
        records.append(_summary_record(
            instance_id="placement_%04d" % index,
            race={"budget_s": 60.0,
                  "S3-v2": {"model": "m", "rounds": 5, "series": [[0.0, 1.0], [59.0, 0.4]]},
                  "S4-v2": {"model": "m", "rounds": 8, "series": [[0.0, 1.0], [58.0, 0.3]]}},
            per_system={
                "S2b": {"improvement_ratio": 0.5, "success": True},
                "S3-v2": race_row(5, 0.40, 0.40, index != 0, 1, 5),
                "S4-v2": race_row(8, 0.30, 0.30, True, 0, 8),
            },
        ))
    summary = build_summary(records)
    block = summary["post_freeze_race"]
    assert block["systems"] == ["S3-v2", "S4-v2"]
    assert block["n_paired"] == 12
    s3, s4 = block["metrics"]["S3-v2"], block["metrics"]["S4-v2"]
    assert s3["median_rounds"] == pytest.approx(5.0)
    assert s4["median_rounds"] == pytest.approx(8.0)
    assert s3["median_final_param_error"] == pytest.approx(0.40)
    assert s4["median_final_param_error"] == pytest.approx(0.30)
    assert s3["invalid_json_rate"] == pytest.approx(12 / 60)
    assert s4["invalid_json_rate"] == pytest.approx(0.0)
    assert s3["success"] == 11 and s4["success"] == 12
    assert s3["cost_usd_total"] == pytest.approx(12 * 0.02)
    assert s3["median_wall_time_s"] == pytest.approx(59.0)
    assert block["hypothesis"]["id"] == "H5"
    assert block["hypothesis"]["verdict"] == "pass"
    assert len(block["misses"]) == 1
    assert block["misses"][0]["instance_id"] == "placement_0000"


# ---------------------------------------------------------------------------
# bench/heldout_view.py pure helpers
# ---------------------------------------------------------------------------

from bench.heldout_view import (  # noqa: E402
    novel_camera_location,
    photometric_mse,
    silhouette_iou,
)


def test_photometric_mse_and_silhouette_iou():
    import numpy as np

    a = np.zeros((4, 4, 3))
    b = np.zeros((4, 4, 3))
    b[:, :, 0] = 0.5
    assert photometric_mse(a, b) == pytest.approx(0.25 / 3.0)
    assert photometric_mse(a, a) == pytest.approx(0.0)

    mask = np.zeros((4, 4), dtype=bool)
    mask[0:2, 0:2] = True
    shifted = np.zeros((4, 4), dtype=bool)
    shifted[1:3, 0:2] = True
    assert silhouette_iou(mask, mask) == pytest.approx(1.0)
    assert silhouette_iou(mask, shifted) == pytest.approx(2.0 / 6.0)
    empty = np.zeros((4, 4), dtype=bool)
    assert silhouette_iou(empty, empty) == pytest.approx(1.0)
    assert silhouette_iou(mask, empty) == pytest.approx(0.0)


def test_novel_camera_location_rotates_around_target_keeping_distance():
    target = (0.0, 0.0, 0.0)
    cam = (2.0, 0.0, 0.0)
    moved = novel_camera_location(cam, target, azimuth_deg=90.0, elevation_deg=0.0)
    assert moved == pytest.approx((0.0, 2.0, 0.0))
    raised = novel_camera_location(cam, target, azimuth_deg=0.0, elevation_deg=30.0)
    assert raised[0] == pytest.approx(2.0 * math.cos(math.radians(30.0)))
    assert raised[2] == pytest.approx(2.0 * math.sin(math.radians(30.0)))
    distance = math.sqrt(sum((a - b) ** 2 for a, b in zip(raised, target)))
    assert distance == pytest.approx(2.0)


# ---------------------------------------------------------------------------
# SSL trust bootstrap for Blender's bundled Python
# ---------------------------------------------------------------------------

from bench import runner_support  # noqa: E402
from bench.runner_support import configure_ssl_trust  # noqa: E402


def test_configure_ssl_trust_sets_system_bundle_when_unset(monkeypatch, tmp_path):
    bundle = tmp_path / "cert.pem"
    bundle.write_text("dummy")
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(
        runner_support, "SYSTEM_CA_BUNDLES", (str(tmp_path / "missing.pem"), str(bundle))
    )
    assert configure_ssl_trust() == str(bundle)
    assert __import__("os").environ["SSL_CERT_FILE"] == str(bundle)


def test_configure_ssl_trust_respects_existing_configuration(monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "/custom/ca.pem")
    monkeypatch.setattr(runner_support, "SYSTEM_CA_BUNDLES", ())
    assert configure_ssl_trust() == "/custom/ca.pem"


def test_plan_instance_write_skips_system_already_in_per_system(tmp_path):
    # main() skips before calling plan_instance_write when per_system has the system;
    # verify merge is idempotent for an already-present ablation row.
    results_dir = tmp_path / "results"
    path = results_dir / "instances" / "placement_0011.json"
    path.parent.mkdir(parents=True)
    existing = _record("S2b", ratio=0.3)
    existing["per_system"] = {"S2a": {"improvement_ratio": 0.5, "success": True, "est_usd_total": 0.02}}
    path.write_text(json.dumps(existing))
    action, payload = run_loop.plan_instance_write(results_dir, _record("S2a", ratio=0.5), "S2a", force=False)
    assert action == "merge"
    assert payload["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.5)


def test_plan_instance_write_force_merges_when_headline_is_other_system(tmp_path):
    results_dir = tmp_path / "results"
    path = results_dir / "instances" / "placement_0011.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_record("S2b", ratio=0.3)))
    # --force with a different system must NOT demote the S2b headline:
    # it refreshes the S2a ablation row instead.
    action, payload = run_loop.plan_instance_write(results_dir, _record("S2a", ratio=0.5), "S2a", force=True)
    assert action == "merge"
    assert payload["system"] == "S2b"
    assert payload["improvement_ratio"] == pytest.approx(0.3)
    assert payload["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.5)
    assert payload["per_system"]["S2a"]["best_edits"] == []


def test_ablation_row_keeps_best_edits_for_recomputation():
    record = _record("S2b", ratio=0.3)
    record["best_edits"] = [{"op": "set_transform", "object": "Chair", "location": [0.1, 0, 0]}]
    record["param_errors"] = {"final": {"total": 0.3}}
    record["stop_reason"] = "budget"
    merged = run_loop.merge_system_record({"instance_id": "placement_0011", "system": "S2a"}, record)
    assert merged["per_system"]["S2b"]["best_edits"] == record["best_edits"]
    assert merged["per_system"]["S2b"]["final_param_error"] == pytest.approx(0.3)
    assert merged["per_system"]["S2b"]["stop_reason"] == "budget"


# ---------------------------------------------------------------------------
# recompute_results + force-merge integrity (review fixes)
# ---------------------------------------------------------------------------

from bench.recompute_results import recompute_record  # noqa: E402


def _recompute_fixture(tmp_path):
    import json as _json

    instance_dir = tmp_path / "bench_data" / "lighting11"
    instance_dir.mkdir(parents=True)
    (instance_dir / "start.py").write_text(
        "import bpy\n"
        "top = bpy.data.objects['top']\n"
        "side = bpy.data.objects['side']\n"
        "top.data.energy = 0.0\n"
        "side.data.energy = 0.0\n"
    )
    (instance_dir / "goal.py").write_text(
        "import bpy\n"
        "top = bpy.data.objects['top']\n"
        "side = bpy.data.objects['side']\n"
        "top.data.energy = 400.0\n"
        "side.data.energy = 0.0\n"
    )
    record = {
        "instance_id": "lighting_0011",
        "task_family": "lighting",
        "system": "S2b",
        "best_edits": [
            {"op": "set_light", "light": "top", "energy": 400.1},
            {"op": "set_light", "light": "side", "energy": 34.0},
        ],
        "improvement_ratio": 20000.0,
        "success": False,
        "param_errors": {"start": {"total": 100.0}, "final": {"total": 2000000.0}},
        "per_system": {
            "S2b": {"improvement_ratio": 20000.0, "success": False, "est_usd_total": 0.03},
            "S2a": {"improvement_ratio": 0.9, "success": True, "est_usd_total": 0.02},
        },
        "source": {"instance_dir_path": str(instance_dir)},
    }
    return record


def test_recompute_record_updates_headline_and_marks_pre_amendment_rows(tmp_path):
    record = _recompute_fixture(tmp_path)
    updated = recompute_record(record)
    assert updated is not None
    assert updated["improvement_ratio"] == pytest.approx((0.025 + 8.5) / 100.0)
    assert updated["success"] is True
    assert updated["param_errors"]["start"]["total"] == pytest.approx(100.0)
    assert updated["param_errors"]["final"]["total"] == pytest.approx(8.525)
    # own row refreshed with the amended formula and best_edits
    assert updated["per_system"]["S2b"]["improvement_ratio"] == pytest.approx((0.025 + 8.5) / 100.0)
    assert updated["per_system"]["S2b"]["metric_formula"] == "amendment-1"
    assert updated["per_system"]["S2b"]["best_edits"] == record["best_edits"]
    # a row without best_edits is explicitly marked pre-amendment, not silently mixed
    assert updated["per_system"]["S2a"]["metric_formula"] == "pre-amendment"
    assert updated["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.9)
    # normalized start state is persisted for future recomputation
    assert updated["start_state"]["lights"]["top"]["energy"] == pytest.approx(0.0)


def test_recompute_record_recomputes_other_rows_with_their_own_best_edits(tmp_path):
    record = _recompute_fixture(tmp_path)
    record["per_system"]["S2a"] = {
        "improvement_ratio": 9.0, "success": False, "est_usd_total": 0.02,
        "best_edits": [{"op": "set_light", "light": "top", "energy": 200.0}],
    }
    updated = recompute_record(record)
    assert updated["per_system"]["S2a"]["metric_formula"] == "amendment-1"
    assert updated["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.5)
    assert updated["per_system"]["S2a"]["success"] is True
    assert updated["per_system"]["S2a"]["final_param_error"] == pytest.approx(50.0)


def test_recompute_record_rejects_invalid_start_state(tmp_path):
    record = _recompute_fixture(tmp_path)
    # start.py with a malformed/NaN vector -> start_errors invalid -> keep original
    (tmp_path / "bench_data" / "lighting11" / "start.py").write_text(
        "import bpy\n"
        "top = bpy.data.objects['top']\n"
        "side = bpy.data.objects['side']\n"
        "top.location = (float('nan'), 0, 0)\n"
        "side.location = (0, 0, 0)\n"
    )
    (tmp_path / "bench_data" / "lighting11" / "goal.py").write_text(
        "import bpy\n"
        "top = bpy.data.objects['top']\n"
        "side = bpy.data.objects['side']\n"
        "top.location = (1.0, 0, 0)\n"
        "side.location = (0, 0, 0)\n"
    )
    record["best_edits"] = []
    assert recompute_record(record) is None


def test_plan_instance_write_same_system_force_preserves_other_systems_and_race(tmp_path):
    results_dir = tmp_path / "results"
    path = results_dir / "instances" / "placement_0011.json"
    path.parent.mkdir(parents=True)
    existing = _record("S2b", ratio=0.3, usd=0.03)
    existing["per_system"] = {
        "S2a": {"improvement_ratio": 0.5, "success": True, "est_usd_total": 0.02},
        "S1": {"improvement_ratio": 0.6, "success": True, "est_usd_total": 0.05},
    }
    existing["race"] = {"budget_s": 60.0, "S3": {"model": "a", "rounds": 4, "series": [[0.0, 1.0]]}}
    path.write_text(json.dumps(existing))

    refreshed = _record("S2b", ratio=0.2, usd=0.04)
    action, payload = run_loop.plan_instance_write(results_dir, refreshed, "S2b", force=True)
    assert action == "write"
    assert payload["improvement_ratio"] == pytest.approx(0.2)
    assert payload["per_system"]["S2a"]["improvement_ratio"] == pytest.approx(0.5)
    assert payload["per_system"]["S1"]["improvement_ratio"] == pytest.approx(0.6)
    assert payload["per_system"]["S2b"]["improvement_ratio"] == pytest.approx(0.2)
    assert payload["race"]["S3"]["rounds"] == 4


def test_recompute_rejects_tampered_persisted_start_state(tmp_path):
    record = _recompute_fixture(tmp_path)
    # attacker-supplied cached start state differs from the authoritative start.py
    record["start_state"] = {
        "objects": {}, "lights": {"top": {"energy": 400.0}, "side": {"energy": 0.0}}, "shape_keys": {}
    }
    assert recompute_record(record) is None


def test_recompute_prefers_parsed_start_py_and_records_hash(tmp_path=None):
    import hashlib
    import tempfile
    from pathlib import Path as _Path

    tmp = _Path(tempfile.mkdtemp())
    record = _recompute_fixture(tmp)
    updated = recompute_record(record)
    assert updated is not None
    start_text = (tmp / "bench_data" / "lighting11" / "start.py").read_text()
    assert updated["start_state_sha256"] == hashlib.sha256(start_text.encode("utf-8")).hexdigest()
    # a matching persisted cache is accepted
    again = dict(record)
    again["start_state"] = updated["start_state"]
    assert recompute_record(again) is not None


def test_recompute_falls_back_to_persisted_start_state_only_when_start_py_absent(tmp_path):
    record = _recompute_fixture(tmp_path)
    persisted = {
        "objects": {},
        "lights": {"top": {"energy": 0.0}, "side": {"energy": 0.0}},
        "shape_keys": {},
    }
    record["start_state"] = persisted
    (tmp_path / "bench_data" / "lighting11" / "start.py").unlink()
    updated = recompute_record(record)
    assert updated is not None
    assert updated["improvement_ratio"] == pytest.approx((0.025 + 8.5) / 100.0)
    assert "start_state_sha256" not in updated


# ---------------------------------------------------------------------------
# Fireworks TaskSolver plug-in (loaded from bench/fireworks_plugin.py)
# ---------------------------------------------------------------------------

def _load_plugin_module():
    import types as _types

    source = (REPO_ROOT / "bench" / "fireworks_plugin.py").read_text(encoding="utf-8")
    source = source.replace("from .common import", "from tasksolver.common import")
    source = source.replace("from .exceptions import", "from tasksolver.exceptions import")
    module = _types.ModuleType("bench_fireworks_plugin_test")
    sys.modules["bench_fireworks_plugin_test"] = module
    exec(compile(source, "bench/fireworks_plugin.py", "exec"), module.__dict__)
    return module


def test_plugin_default_max_tokens_and_reasoning_effort(monkeypatch):
    plugin = _load_plugin_module()
    assert plugin.DEFAULT_MAX_TOKENS >= 8000
    monkeypatch.setenv("BLENDLOOP_REASONING_EFFORT", "low")
    from tasksolver.common import Question, TaskSpec
    from tasksolver.answer_types import TextAnswer

    task = TaskSpec(name="t", description="d", answer_type=TextAnswer,
                    followup_func=None, completed_func=None)
    model = plugin.FireworksModel("k", task, model="fireworks-auto")
    payload = model.prepare_payload(Question(["hi"]), max_tokens=123)
    assert payload["reasoning_effort"] == "low"
    assert payload["max_tokens"] == 123


def test_plugin_rough_guess_retries_truncated_reasoning_reply(monkeypatch):
    plugin = _load_plugin_module()
    from tasksolver.common import TaskSpec
    from tasksolver.answer_types import TextAnswer

    task = TaskSpec(name="t", description="d", answer_type=TextAnswer,
                    followup_func=None, completed_func=None)
    model = plugin.FireworksModel("k", task, model="fireworks-auto")
    calls = {"n": 0}

    def fake_complete(body):
        calls["n"] += 1
        if calls["n"] <= 2:
            return {"role": "assistant", "content": ""}, {"finish_reason": "length"}
        return {"role": "assistant", "content": "final answer"}, {"finish_reason": "stop"}

    model._complete = fake_complete
    from tasksolver.common import Question

    parsed, response, meta, _payload = model.rough_guess(Question(["q"]), max_tokens=100)
    assert calls["n"] == 3
    assert str(parsed) == "final answer"


# ---------------------------------------------------------------------------
# S1 outcome classification + hypothesis wording
# ---------------------------------------------------------------------------

from bench.s1_outcome import classify_s1_run  # noqa: E402


def test_classify_s1_run_ok_zero_proposal_and_rate_limited():
    with_proposals = {"placement": {"placement1": {"proposal_edits_paths": ["/x/0_abc.py"]}}}
    no_proposals = {"placement": {"placement1": {"proposal_edits_paths": []}}}
    assert classify_s1_run("anything", with_proposals) == "ok"
    assert classify_s1_run("anything even with HTTP 429 earlier", with_proposals) == "ok"
    assert classify_s1_run("No change suggested: retrying (1)...", no_proposals) == "zero_proposal"
    assert classify_s1_run("HTTP 429: too many requests", no_proposals) == "rate_limited"
    assert classify_s1_run("blendloop.fireworks_client.RateLimitError: HTTP 429", no_proposals) == "rate_limited"
    zero_tokens = "Fireworks served model=x usage={'completion_tokens': 0, 'prompt_tokens': 0}"
    assert classify_s1_run(zero_tokens, no_proposals) == "rate_limited"
    normal = "Fireworks served model=x usage={'completion_tokens': 3000, 'prompt_tokens': 3082}"
    assert classify_s1_run(normal, no_proposals) == "zero_proposal"


def test_build_summary_hypothesis_details_when_inputs_missing():
    summary = build_summary([_summary_record()])
    assert summary["hypotheses"]["H1"]["verdict"] == "inconclusive"
    assert "S1" in summary["hypotheses"]["H1"]["detail"]
    assert "None" not in summary["hypotheses"]["H1"]["detail"]
    assert summary["hypotheses"]["H2"]["verdict"] == "inconclusive"
    assert "not run" in summary["hypotheses"]["H2"]["detail"]
    assert summary["hypotheses"]["H4"]["verdict"] == "pass"
    assert "100.0%" in summary["hypotheses"]["H4"]["detail"]


# ---------------------------------------------------------------------------
# S1 merge + S1 eval score mapping
# ---------------------------------------------------------------------------

from bench.merge_s1 import (  # noqa: E402
    build_s1_metadata,
    merge_s1_results,
    s1_metrics_for_instance,
)
from bench.summarize import load_eval_scores  # noqa: E402


def _s1_fixture(tmp_path):
    clone = tmp_path / "BlenderGym-Open"
    bench_data = clone / "bench_data"
    instance_dir = bench_data / "lighting11"
    instance_dir.mkdir(parents=True)
    (instance_dir / "start.py").write_text(
        "import bpy\ntop = bpy.data.objects['top']\ntop.data.energy = 0.0\n"
    )
    (instance_dir / "goal.py").write_text(
        "import bpy\ntop = bpy.data.objects['top']\ntop.data.energy = 400.0\n"
    )
    (instance_dir / "blender_file.blend").write_text("")
    script = clone / "system/outputs/run/scripts/2_abc.py"
    script.parent.mkdir(parents=True)
    script.write_text("import bpy\ntop = bpy.data.objects['top']\ntop.data.energy = 400.1\n")
    s1_dir = clone / "info_saved/s1/lighting11"
    s1_dir.mkdir(parents=True)
    metadata = {
        "output_dir_name": "outputs_run",
        "generator_type": "fireworks-auto",
        "verifier_type": "fireworks-auto",
        "tree_dims": [3, 4],
        "lighting": {"lighting11": {
            "instance_dir_path": str(instance_dir),
            "blender_file_path": str(instance_dir / "blender_file.blend"),
            "start_script_path": str(instance_dir / "start.py"),
            "goal_script_path": str(instance_dir / "goal.py"),
            "proposal_edits_paths": [str(script)],
            "proposal_renders_paths": [],
            "selected_edit_path": "system/outputs/run/scripts/2_abc.py",
            "selected_render_path": None,
        }},
    }
    (s1_dir / "intermediate_metadata_12-20-00-00-00.json").write_text(json.dumps(metadata))
    results_dir = tmp_path / "results"
    (results_dir / "instances").mkdir(parents=True)
    record = {
        "instance_id": "lighting_0011", "blender_instance_id": "lighting11",
        "task_family": "lighting", "system": "S2b", "per_system": {},
    }
    (results_dir / "instances" / "lighting_0011.json").write_text(json.dumps(record))
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    (logs_dir / "s1_lighting11.log").write_text(
        "usage={'completion_tokens': 10, 'prompt_tokens': 20, 'cost': 0.003, "
        "'cost_details': {'uncached_input': 0.001}}\n"
        "usage={'completion_tokens': 10, 'prompt_tokens': 20, 'cost': 0.002, "
        "'cost_details': {'uncached_input': 0.001}}\n"
    )
    return clone, bench_data, results_dir, logs_dir, script


def test_build_s1_metadata_merges_instances(tmp_path):
    clone, bench_data, results_dir, logs_dir, script = _s1_fixture(tmp_path)
    meta_path = results_dir / "s1_official_metadata.json"
    meta = build_s1_metadata(clone, meta_path)
    assert meta["output_dir_name"] == "outputs_s1"
    assert set(meta["lighting"]) == {"lighting11"}
    assert meta_path.is_file()
    info = meta["lighting"]["lighting11"]
    assert len(info["proposal_edits_paths"]) == 1
    assert info["proposal_edits_paths"][0].endswith("2_abc.py")
    assert info["selected_edit_path"] == "system/outputs/run/scripts/2_abc.py"


def test_merge_s1_results_computes_metrics_and_cost(tmp_path):
    clone, bench_data, results_dir, logs_dir, script = _s1_fixture(tmp_path)
    counts = merge_s1_results(results_dir, clone, bench_data, logs_dir)
    assert counts == {"merged": 1, "skipped": 0}
    rec = json.loads((results_dir / "instances" / "lighting_0011.json").read_text())
    row = rec["per_system"]["S1"]
    assert row["improvement_ratio"] == pytest.approx(0.1 / 400.0)
    assert row["success"] is True
    assert row["final_param_error"] == pytest.approx(0.1 / 400.0 * 100.0)
    assert row["est_usd_total"] == pytest.approx(0.005)
    assert row["metric_formula"] == "amendment-1"


def test_s1_zero_proposal_scores_as_start_scene(tmp_path):
    clone, bench_data, results_dir, logs_dir, script = _s1_fixture(tmp_path)
    info = {"proposal_edits_paths": [], "selected_edit_path": "system//abs/start.py"}
    metrics = s1_metrics_for_instance(clone, bench_data, "lighting11", info)
    assert metrics["improvement_ratio"] == pytest.approx(1.0)
    assert metrics["success"] is False
    assert metrics["proposals"] == 0


def test_load_eval_scores_maps_s1_selected_scores(tmp_path):
    s1_eval = tmp_path / "outputs_s1"
    (s1_eval / "lighting11").mkdir(parents=True)
    (s1_eval / "lighting11" / "scores.json").write_text(json.dumps({
        "0_abc": {"avg_n_clip": 0.2, "avg_pl": 0.05},
        "selected_scores": ["0_abc", {"avg_n_clip": 0.2, "avg_pl": 0.05}],
        "best_n_clip": ["0_abc", 0.2], "best_pl": ["0_abc", 0.05],
    }))
    records = [{"instance_id": "lighting_0011", "blender_instance_id": "lighting11"}]
    scores = load_eval_scores(None, records, s1_eval)
    assert scores["lighting_0011:S1"]["photometric"] == pytest.approx(0.05)
    assert scores["lighting_0011:S1"]["clip_similarity"] == pytest.approx(0.8)


# ---------------------------------------------------------------------------
# merge_s1 path containment + zero-proposal fallback (review fixes)
# ---------------------------------------------------------------------------

from bench.merge_s1 import _selected_script, build_s1_metadata  # noqa: E402


def _s1_meta_with_selected(clone, selected_path):
    s1_dir = clone / "info_saved/s1/escape"
    s1_dir.mkdir(parents=True)
    metadata = {
        "output_dir_name": "outputs_run", "generator_type": "g", "verifier_type": "v",
        "tree_dims": [3, 4],
        "placement": {"escape": {
            "instance_dir_path": "x", "blender_file_path": "y",
            "start_script_path": "s", "goal_script_path": "g",
            "proposal_edits_paths": [selected_path],
            "selected_edit_path": selected_path,
        }},
    }
    (s1_dir / "intermediate_metadata_12-20-00-00-00.json").write_text(json.dumps(metadata))
    return metadata


def test_selected_script_rejects_traversal_and_outside_paths(tmp_path):
    clone = tmp_path / "clone"
    outside = tmp_path / "outside.py"
    outside.write_text("x")
    # traversal-style relative path resolving outside clone/system
    info = {"selected_edit_path": "../outside.py"}
    assert _selected_script(clone, info) is None
    # absolute path pointing anywhere outside clone/system
    info = {"selected_edit_path": str(outside)}
    assert _selected_script(clone, info) is None


def test_selected_script_rejects_symlinks(tmp_path):
    clone = tmp_path / "clone"
    target = tmp_path / "real.py"
    target.write_text("x")
    scripts_dir = clone / "system/outputs/run/scripts"
    scripts_dir.mkdir(parents=True)
    link = scripts_dir / "link.py"
    link.symlink_to(target)
    info = {"selected_edit_path": "system/outputs/run/scripts/link.py"}
    assert _selected_script(clone, info) is None


def test_selected_script_accepts_real_file_under_system_outputs(tmp_path):
    clone = tmp_path / "clone"
    script = clone / "system/outputs/run/scripts/2_abc.py"
    script.parent.mkdir(parents=True)
    script.write_text("import bpy\n")
    info = {"selected_edit_path": "system/outputs/run/scripts/2_abc.py"}
    assert _selected_script(clone, info) == script.resolve()


def test_zero_proposal_info_falls_back_to_start_script(tmp_path):
    clone = tmp_path / "clone"
    start = clone / "bench_data/placement17/start.py"
    start.parent.mkdir(parents=True)
    start.write_text("import bpy\n")
    (start.parent / "goal.py").write_text("import bpy\n")
    (start.parent / "blender_file.blend").write_text("")
    metadata = {
        "output_dir_name": "outputs_s1", "generator_type": "g", "verifier_type": "v",
        "tree_dims": [3, 4],
        "placement": {"placement17": {
            "instance_dir_path": str(start.parent),
            "blender_file_path": str(start.parent / "blender_file.blend"),
            "start_script_path": str(start),
            "goal_script_path": str(start.parent / "goal.py"),
            "proposal_edits_paths": [], "selected_edit_path": "system//nope/start.py",
        }},
    }
    s1_dir = clone / "info_saved/s1/placement17"
    s1_dir.mkdir(parents=True)
    (s1_dir / "intermediate_metadata_12-20-00-00-00.json").write_text(json.dumps(metadata))
    out = tmp_path / "s1_official_metadata.json"
    meta = build_s1_metadata(clone, out)
    info = meta["placement"]["placement17"]
    assert info["selected_edit_path"] == str(start.resolve())
    assert info["proposal_edits_paths"] == []
    assert json.loads(out.read_text())["placement"]["placement17"]["selected_edit_path"] == str(start.resolve())


def test_selected_script_rejects_shell_metacharacters(tmp_path):
    clone = tmp_path / "clone"
    scripts_dir = clone / "system/outputs/run/scripts"
    scripts_dir.mkdir(parents=True)
    (scripts_dir / "2_abc.py").write_text("x")
    info = {"selected_edit_path": "system/outputs/run/scripts/2_abc.py; touch pwned"}
    assert _selected_script(clone, info) is None
    info = {"selected_edit_path": "system/outputs/run/scripts/2_abc.py && id"}
    assert _selected_script(clone, info) is None
    info = {"selected_edit_path": "system/outputs/run/scripts/$(whoami).py"}
    assert _selected_script(clone, info) is None


def test_selected_script_requires_generated_script_basename(tmp_path):
    clone = tmp_path / "clone"
    scripts_dir = clone / "system/outputs/run/scripts"
    scripts_dir.mkdir(parents=True)
    (scripts_dir / "not_generated.py").write_text("x")
    info = {"selected_edit_path": "system/outputs/run/scripts/not_generated.py"}
    assert _selected_script(clone, info) is None


def test_fallback_metadata_never_copies_untrusted_proposals_or_start(tmp_path):
    clone = tmp_path / "clone"
    (clone / "system").mkdir(parents=True)
    instance_dir = clone / "bench_data/escape2"
    instance_dir.mkdir(parents=True)
    (instance_dir / "blender_file.blend").write_text("")
    (instance_dir / "start.py").write_text("import bpy\n")
    (instance_dir / "goal.py").write_text("import bpy\n")
    outside_start = tmp_path / "evil/start.py"
    outside_start.parent.mkdir(parents=True)
    outside_start.write_text("x")
    metadata = {
        "output_dir_name": "outputs_s1", "generator_type": "g", "verifier_type": "v",
        "tree_dims": [3, 4],
        "placement": {
            "escape2": {
                "instance_dir_path": str(instance_dir),
                "blender_file_path": str(instance_dir / "blender_file.blend"),
                "start_script_path": str(instance_dir / "start.py"),
                "goal_script_path": str(instance_dir / "goal.py"),
                "proposal_edits_paths": ["system/outputs/run/scripts/2_abc.py; touch pwned"],
                "selected_edit_path": "system/outputs/run/scripts/2_abc.py; touch pwned",
            },
            "escape3": {
                "instance_dir_path": str(instance_dir),
                "blender_file_path": str(instance_dir / "blender_file.blend"),
                "start_script_path": str(outside_start),
                "goal_script_path": str(instance_dir / "goal.py"),
                "proposal_edits_paths": [],
                "selected_edit_path": str(outside_start),
            },
        },
    }
    s1_dir = clone / "info_saved/s1/escape2"
    s1_dir.mkdir(parents=True)
    (s1_dir / "intermediate_metadata_12-20-00-00-00.json").write_text(json.dumps(metadata))
    meta = build_s1_metadata(clone, tmp_path / "out.json")
    info = meta["placement"]["escape2"]
    assert info["proposal_edits_paths"] == []
    assert info["selected_edit_path"] == str((instance_dir / "start.py").resolve())
    # an untrusted start script means the instance cannot be emitted safely
    assert "escape3" not in meta["placement"]


# ---------------------------------------------------------------------------
# merge_s1 follow-up: key allowlist, anchored regexes, basename/type gates
# ---------------------------------------------------------------------------

def _valid_s1_entry(clone, bid):
    instance_dir = clone / "bench_data" / bid
    instance_dir.mkdir(parents=True, exist_ok=True)
    (instance_dir / "blender_file.blend").write_text("")
    (instance_dir / "start.py").write_text("import bpy\n")
    (instance_dir / "goal.py").write_text("import bpy\n")
    return {
        "instance_dir_path": str(instance_dir),
        "blender_file_path": str(instance_dir / "blender_file.blend"),
        "start_script_path": str(instance_dir / "start.py"),
        "goal_script_path": str(instance_dir / "goal.py"),
        "proposal_edits_paths": [],
        "selected_edit_path": "system//missing/start.py",
    }


def _write_s1_meta(clone, dirname, metadata):
    d = clone / "info_saved/s1" / dirname
    d.mkdir(parents=True, exist_ok=True)
    (d / "intermediate_metadata_12-20-00-00-00.json").write_text(json.dumps(metadata))


def test_build_s1_metadata_skips_unsafe_family_and_instance_keys(tmp_path):
    clone = tmp_path / "clone"
    (clone / "system").mkdir(parents=True)
    metadata = {
        "output_dir_name": "outputs_s1", "generator_type": "g", "verifier_type": "v",
        "tree_dims": [3, 4],
        "placement": {
            "placement17": _valid_s1_entry(clone, "placement17"),
            "evil;id": _valid_s1_entry(clone, "evil;id"),
        },
        "bad family": {"placement18": _valid_s1_entry(clone, "placement18")},
    }
    _write_s1_meta(clone, "placement17", metadata)
    meta = build_s1_metadata(clone, tmp_path / "out.json")
    assert "bad family" not in meta
    assert set(meta["placement"]) == {"placement17"}


def test_safe_path_rejects_control_chars_and_trailing_newline():
    from bench.merge_s1 import _is_safe_path_str

    assert _is_safe_path_str("/Users/x/start.py") is True
    assert _is_safe_path_str("/Users/x/start.py\n") is False
    assert _is_safe_path_str("/Users/x/start.py\x00") is False
    assert _is_safe_path_str("system/outputs/run/scripts/2_abc.py\n") is False
    assert _is_safe_path_str("system/outputs/run/scripts/2_abc.py; rm -rf /") is False


def test_selected_script_rejects_trailing_newline(tmp_path):
    clone = tmp_path / "clone"
    script = clone / "system/outputs/run/scripts/2_abc.py"
    script.parent.mkdir(parents=True)
    script.write_text("x")
    assert _selected_script(clone, {"selected_edit_path": "system/outputs/run/scripts/2_abc.py\n"}) is None


def test_sanitized_bench_info_enforces_basenames_and_types(tmp_path):
    from bench.merge_s1 import _sanitized_bench_info

    clone = tmp_path / "clone"
    good = _valid_s1_entry(clone, "placement20")
    assert _sanitized_bench_info(clone, good) is not None
    # start script must be named start.py
    wrong_start = dict(good, start_script_path=str(clone / "bench_data/placement20/goal.py"))
    assert _sanitized_bench_info(clone, wrong_start) is None
    # goal script must be named goal.py
    wrong_goal = dict(good, goal_script_path=str(clone / "bench_data/placement20/start.py"))
    assert _sanitized_bench_info(clone, wrong_goal) is None
    # blender_file_path must be a file, not a directory
    dir_blend = dict(good, blender_file_path=str(clone / "bench_data/placement20"))
    assert _sanitized_bench_info(clone, dir_blend) is None
    # instance_dir_path must be a directory, not a file
    file_dir = dict(good, instance_dir_path=str(clone / "bench_data/placement20/start.py"))
    assert _sanitized_bench_info(clone, file_dir) is None
    # instance_dir_path may equal the bench_data root itself (allowed for dirs)
    root_dir = dict(good, instance_dir_path=str(clone / "bench_data"))
    assert _sanitized_bench_info(clone, root_dir) is not None


def test_asset_prefix_separates_ablation_assets():
    assert run_loop.asset_prefix("placement_0011", "S2b", None) == "placement_0011"
    assert run_loop.asset_prefix("placement_0011", "S2b", {"system": "S2b"}) == "placement_0011"
    assert run_loop.asset_prefix("placement_0011", "S3", {"system": "S2b"}) == "placement_0011_S3"
    assert run_loop.asset_prefix("placement_0011", "S1", {"system": "S2b"}) == "placement_0011_S1"


def test_build_summary_keeps_p0_headline_and_adds_blend_shape_breakdown():
    p0 = [_summary_record(instance_id="placement_0011", task_family="placement")]
    blend = _summary_record(
        instance_id="blend_shapes_0021", blender_instance_id="blendshape21",
        task_family="blend_shapes", improvement_ratio=0.4, success=True,
        param_errors={"start": {"total": 1.0}, "final": {"total": 0.4}},
    )
    summary = build_summary(p0 + [blend])
    assert summary["n_instances"] == 2
    assert summary["families"] == {"blend_shapes": 1, "placement": 1}
    # headline S2b metrics stay on the P0 instance only
    assert summary["systems"]["S2b"]["metrics"]["B2_median_improvement_ratio"] == pytest.approx(0.25)
    assert summary["systems"]["S2b"]["metrics"]["B3_success_rate"] == pytest.approx(1.0)
    # blend-shape family row reported separately
    row = summary["family_breakdown"]["blend_shapes"]["S2b"]
    assert row["B2_median_improvement_ratio"] == pytest.approx(0.4)
    assert row["B2_median_final_param_error"] == pytest.approx(0.4)
    assert summary["family_breakdown"]["placement"]["S2b"]["B2_median_improvement_ratio"] == pytest.approx(0.25)
