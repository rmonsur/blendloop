"""Black-box tests for the static results explorer generator.

Exercises only the public seam ``build_site.build(results_dir, out_dir)``
against the committed mock dataset in ``site/mock_results``. Never imports
template internals.
"""
import html
import json
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"
MOCK_RESULTS = SITE_DIR / "mock_results"

sys.path.insert(0, str(SITE_DIR))

from build_site import build  # noqa: E402


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("dist")
    index_path = build(MOCK_RESULTS, out_dir)
    return out_dir, index_path


@pytest.fixture(scope="module")
def index_html(built):
    return (built[0] / "index.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def mock_instances():
    inst_dir = MOCK_RESULTS / "instances"
    files = sorted(inst_dir.glob("*.json"))
    assert files, "mock dataset must contain instance JSON files"
    return [json.loads(p.read_text(encoding="utf-8")) for p in files]


@pytest.fixture(scope="module")
def mock_summary():
    return json.loads((MOCK_RESULTS / "summary.json").read_text(encoding="utf-8"))


class RefCollector(HTMLParser):
    """Collects (tag, attr, value) for every src/href attribute."""

    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("src", "href") and value:
                self.refs.append((tag, name, value))


def test_build_returns_index_path_and_creates_dist(built):
    out_dir, index_path = built
    assert index_path == out_dir / "index.html"
    assert index_path.is_file()


def test_static_assets_are_emitted(built):
    out_dir, _ = built
    assets = out_dir / "assets"
    assert (assets / "style.css").is_file()
    for script in ("tabs.js", "wipe.js", "scrub.js", "race.js"):
        assert (assets / script).is_file(), script


def test_all_references_resolve_locally(built):
    out_dir, _ = built
    html_files = sorted(out_dir.rglob("*.html"))
    assert html_files, "build must emit at least one HTML page"
    for html_file in html_files:
        collector = RefCollector()
        collector.feed(html_file.read_text(encoding="utf-8"))
        assert collector.refs, f"no references found in {html_file.name}"
        for tag, attr, ref in collector.refs:
            assert not ref.startswith(("http://", "https://", "//")), (
                f"external reference {ref} in {html_file.name} breaks offline use"
            )
            if ref.startswith(("#", "data:")):
                continue
            target = html_file.parent / ref.split("#")[0]
            assert target.is_file(), f"{ref} ({tag}.{attr}) missing from dist"


def test_build_is_idempotent(built):
    out_dir, _ = built
    index_path = build(MOCK_RESULTS, out_dir)
    assert index_path.is_file()


def test_missing_referenced_asset_fails_loudly(tmp_path):
    broken = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, broken)
    pngs = sorted((broken / "assets").glob("*.png"))
    assert pngs
    pngs[0].unlink()
    with pytest.raises(FileNotFoundError):
        build(broken, tmp_path / "dist")


def test_every_instance_appears_in_page(index_html, mock_instances):
    for instance in mock_instances:
        assert instance["instance_id"] in index_html
        assert instance["edit_description"] in index_html


def test_every_round_appears_with_telemetry_and_dsl(index_html, mock_instances):
    for instance in mock_instances:
        for rnd in instance["rounds"]:
            assert f'R{rnd["round_idx"]}' in index_html
            assert rnd["served_model"] in index_html
            assert str(rnd["cache_hit_pct"]) in index_html
            escaped_dsl = html.escape(json.dumps(rnd["dsl"], indent=2))
            assert escaped_dsl in index_html, f"DSL for {instance['instance_id']} round {rnd['round_idx']} missing"


def test_wipe_slider_ui_present(index_html):
    assert 'class="wipe-range"' in index_html
    assert index_html.count('class="wipe-layer"') >= 3
    assert "Hidden Ground Truth" in index_html
    assert "BlendLoop Final" in index_html


def test_scrub_bar_ui_present(index_html, mock_instances):
    assert 'class="scrub-bar"' in index_html
    assert 'class="round-chip"' in index_html
    assert 'class="round-panel"' in index_html
    assert 'class="telemetry-pills"' in index_html
    assert 'class="dsl-block"' in index_html
    for instance in mock_instances:
        assert f'data-scene="{instance["instance_id"]}"' in index_html


def test_race_ui_present(index_html, mock_instances):
    race_instances = [i for i in mock_instances if "race" in i]
    assert race_instances, "mock dataset must include at least one race instance"
    assert 'class="race-board"' in index_html
    assert 'class="race-curve"' in index_html
    assert 'data-system="S3"' in index_html
    assert 'data-system="S4"' in index_html
    assert 'class="race-play"' in index_html
    for instance in race_instances:
        assert 'data-series="' in index_html


def test_summary_tables_present(index_html, mock_summary):
    assert 'class="metrics-table"' in index_html
    for metric_id in ("B1", "B2", "B3", "B5", "B6", "B7", "B8"):
        assert metric_id in index_html
    for system_id in mock_summary["systems"]:
        assert system_id in index_html


def test_hypothesis_verdicts_present(index_html, mock_summary):
    assert 'class="hypothesis-card"' in index_html
    for hyp_id, hyp in mock_summary["hypotheses"].items():
        assert hyp_id in index_html
        assert hyp["verdict"].upper() in index_html
        assert hyp["statement"] in index_html


def test_ttft_curve_and_cost_present(index_html, mock_summary):
    assert 'class="ttft-curve"' in index_html
    assert 'class="cost-table"' in index_html
    for row in mock_summary["cost_per_solved"]:
        assert row["system"] in index_html


def test_play_page_copied_and_linked(built, index_html):
    out_dir, _ = built
    play = out_dir / "play"
    assert (play / "index.html").is_file()
    assert (play / "app.js").is_file()
    assert (play / "scorer.js").is_file()
    assert (play / "data" / "variants.json").is_file()
    assert (play / "vendor" / "three.module.min.js").is_file()
    assert (play / "assets" / "voxel_island.glb").is_file()
    assert 'href="play/index.html"' in index_html


def test_misses_gallery_present(index_html, mock_summary):
    assert 'class="miss-card"' in index_html
    for miss in mock_summary["misses"]:
        assert miss["instance_id"] in index_html
        assert miss["tag"] in index_html
        assert miss["root_cause"] in index_html


def test_post_freeze_placement_comparison_rendered_when_present(tmp_path):
    copy = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, copy)
    summary_path = copy / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["post_freeze_placement"] = {
        "label": "post-freeze",
        "task_family": "placement",
        "baseline": "S2b",
        "candidate": "S2b-v2",
        "n_paired": 1,
        "improved": 1,
        "unchanged": 0,
        "worse": 0,
        "median_ratio": {"S2b": 0.5, "S2b-v2": 0.3},
        "success": {"S2b": 1, "S2b-v2": 1},
        "stop_reasons": {"S2b": {"stall": 1}, "S2b-v2": {"budget": 1}},
        "instances": [
            {
                "instance_id": "placement_0011",
                "ratio": {"S2b": 0.5, "S2b-v2": 0.3},
                "success": {"S2b": True, "S2b-v2": True},
                "stop_reason": {"S2b": "stall", "S2b-v2": "budget"},
                "outcome": "improved",
            }
        ],
    }
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    index = build(copy, tmp_path / "dist", addon_zip=False, demo_dir=False)
    text = index.read_text(encoding="utf-8")
    assert "post-freeze" in text.lower()
    assert "S2b-v2" in text
    assert "placement_0011" in text
    assert "improved" in text and "stall" in text and "budget" in text


def test_post_freeze_block_absent_on_mock(index_html):
    assert "post-freeze" not in index_html.lower()


def test_post_freeze_race_section_rendered_when_present(tmp_path):
    copy = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, copy)
    summary_path = copy / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    row = {
        "rounds": 8, "final_param_error": 0.3, "improvement_ratio": 0.3, "success": True,
        "invalid_rounds": 0, "rounds_total": 8,
    }
    summary["post_freeze_race"] = {
        "label": "post-freeze", "systems": ["S3-v2", "S4-v2"], "n_paired": 1,
        "metrics": {
            "S3-v2": {"n": 1, "median_rounds": 5.0, "median_final_param_error": 0.4,
                      "median_improvement_ratio": 0.4, "success": 0, "invalid_json_rate": 0.2,
                      "cost_usd_total": 0.02, "median_wall_time_s": 59.0},
            "S4-v2": {"n": 1, "median_rounds": 8.0, "median_final_param_error": 0.3,
                      "median_improvement_ratio": 0.3, "success": 1, "invalid_json_rate": 0.0,
                      "cost_usd_total": 0.03, "median_wall_time_s": 58.0},
        },
        "hypothesis": {"id": "H5", "statement": "S4-v2 beats S3-v2", "verdict": "pass",
                       "detail": "S4-v2 8 rounds / 0.300 error"},
        "instances": [{"instance_id": "placement_0011", "task_family": "placement",
                       "S3-v2": row, "S4-v2": row}],
        "misses": [],
    }
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    index = build(copy, tmp_path / "dist", addon_zip=False, demo_dir=False)
    text = index.read_text(encoding="utf-8")
    assert "post-freeze race: S3-v2 vs S4-v2" in text
    assert "post-freeze-race-table" in text
    assert "H5 PASS" in text
    assert "placement_0011" in text


def test_navigation_tabs_present(index_html):
    for section_id in ("hero", "explorer", "race", "results", "misses"):
        assert f'id="{section_id}"' in index_html
        assert f'data-target="{section_id}"' in index_html


def test_images_have_alt_text(index_html):
    collector = RefCollector()
    collector.feed(index_html)
    img_count = 0
    parser = _AltChecker()
    parser.feed(index_html)
    assert parser.total > 0
    assert parser.missing == 0


class _AltChecker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.total = 0
        self.missing = 0

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.total += 1
            attr_names = {name for name, _ in attrs}
            if "alt" not in attr_names:
                self.missing += 1


def test_addon_download_asset_and_install_section(built, index_html):
    out_dir, _ = built
    assert (out_dir / "blendloop-addon.zip").is_file()
    assert 'href="blendloop-addon.zip"' in index_html
    assert "Install from Disk" in index_html
    assert "30-second install" in index_html.lower()


def test_addon_zip_explicit_path(tmp_path):
    fake_zip = tmp_path / "custom.zip"
    fake_zip.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    out = tmp_path / "dist"
    index = build(MOCK_RESULTS, out, addon_zip=fake_zip)
    assert (out / "blendloop-addon.zip").is_file()
    assert 'href="blendloop-addon.zip"' in index.read_text(encoding="utf-8")


def test_missing_explicit_addon_zip_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=tmp_path / "nope.zip")


def test_addon_absent_shows_graceful_empty_state(tmp_path):
    out = tmp_path / "dist"
    index = build(MOCK_RESULTS, out, addon_zip=False)
    text = index.read_text(encoding="utf-8")
    assert not (out / "blendloop-addon.zip").exists()
    assert 'href="blendloop-addon.zip"' not in text
    assert "Add-on package not built yet" in text


def test_photo_to_scene_gallery_present(index_html, mock_summary):
    entries = mock_summary.get("photo_to_scene")
    assert entries, "mock summary must include photo_to_scene entries"
    assert 'id="photo"' in index_html
    assert 'data-target="photo"' in index_html
    assert 'class="photo-card"' in index_html
    for entry in entries:
        assert entry["title"] in index_html
        assert entry["note"] in index_html
        assert entry["model"] in index_html


def test_photo_to_scene_absent_is_graceful(tmp_path):
    copy = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, copy)
    summary_path = copy / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary.pop("photo_to_scene", None)
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    out = tmp_path / "dist"
    index = build(copy, out, addon_zip=False, demo_dir=False)
    text = index.read_text(encoding="utf-8")
    assert 'id="photo"' in text
    assert 'class="photo-card"' not in text
    assert "No photo-to-scene" in text


def test_pages_workflow_and_deploy_helper_exist():
    workflow = REPO_ROOT / ".github" / "workflows" / "pages.yml"
    assert workflow.is_file()
    content = workflow.read_text(encoding="utf-8")
    assert "site/build_site.py" in content
    assert "actions/deploy-pages" in content
    assert "bench/results" in content
    assert "package_addon.py" in content
    deploy = SITE_DIR / "deploy.sh"
    assert deploy.is_file()
    assert "gh-pages" in deploy.read_text(encoding="utf-8")


VOXEL_DEMO_DIR = REPO_ROOT / "demo" / "voxel_diorama" / "out"
REAL_RESULTS_DIR = REPO_ROOT / "bench" / "results"


def test_voxel_demo_showcase_rendered(index_html):
    if not (VOXEL_DEMO_DIR / "voxel_diorama.json").is_file():
        pytest.skip("voxel diorama output not present")
    assert "Voxel Diorama" in index_html
    assert "improvement ratio 0.73" in index_html
    assert "0.477 -&gt; 0.394" in index_html or "0.477 -> 0.394" in index_html
    assert "96.4%" in index_html
    assert "$0.096" in index_html
    assert 'data-name-final="Reference"' in index_html
    assert 'class="caveat-list"' in index_html
    assert "not part of the 30-instance" in index_html
    for idx in range(5):
        assert f"R{idx}" in index_html
    assert "set_transform" in index_html


def test_voxel_demo_assets_copied(built):
    out_dir, _ = built
    if not (VOXEL_DEMO_DIR / "voxel_diorama.json").is_file():
        pytest.skip("voxel diorama output not present")
    voxel_root = out_dir / "assets" / "assets" / "voxel_diorama"
    for name in ("start.png", "reference.png", "final.png", "rounds/r0_candidate.png", "rounds/r4_heatmap.png"):
        assert (voxel_root / name).is_file(), name


def test_voxel_demo_can_be_disabled(tmp_path):
    out = tmp_path / "dist"
    index = build(MOCK_RESULTS, out, addon_zip=False, demo_dir=False)
    text = index.read_text(encoding="utf-8")
    assert "Voxel Diorama" not in text
    assert 'class="photo-card"' in text


def test_missing_explicit_demo_dir_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=tmp_path / "nope")


def test_real_results_build_renders_cleanly(tmp_path):
    if not (REAL_RESULTS_DIR / "summary.json").is_file():
        pytest.skip("bench/results not present")
    out = tmp_path / "dist"
    index = build(REAL_RESULTS_DIR, out, addon_zip=False, demo_dir=VOXEL_DEMO_DIR if VOXEL_DEMO_DIR.is_dir() else False)
    text = index.read_text(encoding="utf-8")
    assert "lighting_0011" in text
    assert "30 instances" in text
    assert "missing []" not in text
    assert "total 149" not in text
    # telemetry pills are human formatted, not raw float repr
    assert "23.451661631419938" not in text
    assert "3082.033830231607" not in text


def _tamper_demo(demo_dir, key, value):
    path = demo_dir / "voxel_diorama.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    if key in ("start", "reference", "final"):
        record["images"][key] = value
    else:
        record["rounds"][0][key] = value
    path.write_text(json.dumps(record), encoding="utf-8")


def _copy_demo(tmp_path):
    if not (VOXEL_DEMO_DIR / "voxel_diorama.json").is_file():
        pytest.skip("voxel diorama output not present")
    demo = tmp_path / "demo"
    shutil.copytree(VOXEL_DEMO_DIR, demo)
    return demo


def test_voxel_demo_rejects_parent_traversal(tmp_path):
    demo = _copy_demo(tmp_path)
    (tmp_path / "escape.png").write_bytes(b"not a png")
    _tamper_demo(demo, "start", "../escape.png")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_voxel_demo_rejects_absolute_path(tmp_path):
    demo = _copy_demo(tmp_path)
    _tamper_demo(demo, "candidate_render", "/etc/hosts")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_voxel_demo_rejects_symlink_escape(tmp_path):
    demo = _copy_demo(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    try:
        (demo / "evil.png").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    _tamper_demo(demo, "final", "evil.png")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_round_idx_is_escaped_in_html(tmp_path):
    copy = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, copy)
    inst_path = copy / "instances" / "placement_0001.json"
    record = json.loads(inst_path.read_text(encoding="utf-8"))
    hostile = '"><script>alert(1)</script>'
    record["rounds"][0]["round_idx"] = hostile
    inst_path.write_text(json.dumps(record), encoding="utf-8")
    out = tmp_path / "dist"
    index = build(copy, out, addon_zip=False, demo_dir=False)
    text = index.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text


def test_voxel_demo_rejects_nonfinite_json_constant(tmp_path):
    demo = _copy_demo(tmp_path)
    path = demo / "voxel_diorama.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["rounds"][0]["round_idx"] = float("inf")
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_voxel_demo_overflow_round_idx_is_normalized(tmp_path):
    demo = _copy_demo(tmp_path)
    path = demo / "voxel_diorama.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["rounds"][0]["round_idx"] = "PLACEHOLDER_IDX"
    text = json.dumps(record).replace('"PLACEHOLDER_IDX"', "1e400")
    path.write_text(text, encoding="utf-8")
    out = tmp_path / "dist"
    index = build(MOCK_RESULTS, out, addon_zip=False, demo_dir=demo)
    html_text = index.read_text(encoding="utf-8")
    assert "Voxel Diorama" in html_text
    assert ">R0<" in html_text
