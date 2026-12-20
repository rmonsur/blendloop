"""Black-box tests for the static multi-page BlendLoop site generator.

Exercises only the public seam ``build_site.build(results_dir, out_dir)``
against the committed mock dataset in ``site/mock_results``.
"""
import json
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"
MOCK_RESULTS = SITE_DIR / "mock_results"
REAL_RESULTS_DIR = REPO_ROOT / "bench" / "results"
VOXEL_DEMO_DIR = REPO_ROOT / "demo" / "voxel_diorama" / "out"

sys.path.insert(0, str(SITE_DIR))

from build_site import build  # noqa: E402

PAGE_FILES = (
    "curtain-wipe.html",
    "round-explorer.html",
    "speed-race.html",
    "results.html",
    "misses.html",
    "photo-to-scene.html",
    "play/index.html",
)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("dist")
    index_path = build(MOCK_RESULTS, out_dir)
    return out_dir, index_path


def _page(out_dir, name):
    return (out_dir / name).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def index_html(built):
    return _page(built[0], "index.html")


@pytest.fixture(scope="module")
def pages(built):
    out_dir = built[0]
    return {name: _page(out_dir, name) for name in PAGE_FILES}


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


class NavCollector(HTMLParser):
    """Collects nav links and which one is marked aria-current=page."""

    def __init__(self):
        super().__init__()
        self.in_nav = False
        self.links = []
        self.current = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav":
            self.in_nav = True
        if self.in_nav and tag == "a" and "href" in attrs:
            self.links.append(attrs["href"])
            if attrs.get("aria-current") == "page":
                self.current.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_nav = False


class ImageCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.images.append(dict(attrs))


def test_build_returns_index_path_and_creates_all_pages(built):
    out_dir, index_path = built
    assert index_path == out_dir / "index.html"
    assert index_path.is_file()
    for name in PAGE_FILES:
        assert (out_dir / name).is_file(), name


def test_static_assets_are_emitted(built):
    out_dir, _ = built
    assets = out_dir / "assets"
    assert (assets / "style.css").is_file()
    for script in ("site.js", "wipe.js", "scrub.js", "race.js"):
        assert (assets / script).is_file(), script


def test_all_references_resolve_locally(built):
    out_dir, _ = built
    html_files = sorted(out_dir.rglob("*.html"))
    assert len(html_files) >= 8
    for html_file in html_files:
        collector = RefCollector()
        collector.feed(html_file.read_text(encoding="utf-8"))
        assert collector.refs, f"no references found in {html_file.name}"
        for tag, attr, ref in collector.refs:
            if tag == "a" and ref.startswith(("http://", "https://")):
                continue  # citation links are allowed; assets must stay local
            assert not ref.startswith(("http://", "https://", "//")), (
                f"external reference {ref} in {html_file.name} breaks offline use"
            )
            if ref.startswith(("#", "data:")):
                continue
            target = html_file.parent / ref.split("#")[0]
            assert target.is_file(), f"{ref} ({tag}.{attr}) missing from dist"


def test_build_is_idempotent(built):
    out_dir, index_path = built
    build(MOCK_RESULTS, out_dir)
    assert index_path.is_file()


def test_missing_referenced_asset_fails_loudly(tmp_path):
    broken = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, broken)
    pngs = sorted((broken / "assets").glob("*.png"))
    assert pngs
    pngs[0].unlink()
    with pytest.raises(FileNotFoundError):
        build(broken, tmp_path / "dist")


def test_nav_bar_is_shared_and_highlights_exactly_one_page(pages):
    targets = set(PAGE_FILES)
    for page_name, html in pages.items():
        collector = NavCollector()
        collector.feed(html)
        if page_name == "play/index.html":
            resolved = [link.replace("../", "") if link.startswith("../") else "play/" + link
                        for link in collector.links]
            current = [link.replace("../", "") if link.startswith("../") else "play/" + link
                       for link in collector.current]
        else:
            resolved = collector.links
            current = collector.current
        assert targets <= set(resolved), page_name
        assert "index.html" in resolved, page_name
        assert current == [page_name], (page_name, current)


def test_home_page_has_navigation_and_big_download_button(built, index_html):
    out_dir, _ = built
    collector = NavCollector()
    collector.feed(index_html)
    assert set(PAGE_FILES) <= set(collector.links)
    assert collector.current == []
    assert "How BlendLoop works" in index_html
    assert "Explore the results" in index_html
    assert "btn-download" in index_html
    assert 'href="blendloop-addon.zip"' in index_html


def test_every_results_page_explains_itself_plainly(pages):
    for page_name, html in pages.items():
        if page_name == "play/index.html":
            assert "What you are looking at" in html, page_name
            assert "Why this is impressive" in html, page_name
        else:
            assert "What you are looking at" in html, page_name
            assert "Why this is impressive" in html, page_name


def test_every_instance_appears_in_wipe_and_explorer_pages(pages, mock_instances):
    for instance in mock_instances:
        iid = instance["instance_id"]
        assert f'data-scene="{iid}"' in pages["curtain-wipe.html"]
        assert f'data-scene="{iid}"' in pages["round-explorer.html"]


def test_every_round_appears_with_telemetry_and_dsl(pages, mock_instances):
    html = pages["round-explorer.html"]
    for instance in mock_instances:
        for rnd in instance.get("rounds", []):
            assert rnd["served_model"] in html
            assert rnd["candidate_render"] in html
            assert rnd["heatmap"] in html
    assert 'class="dsl-block"' in html


def test_wipe_slider_ui_present(pages):
    html = pages["curtain-wipe.html"]
    assert 'class="wipe-range"' in html
    assert html.count('class="wipe-layer"') >= 3
    assert "Goal (hidden)" in html
    assert "BlendLoop final" in html


def test_scrub_bar_ui_present(pages, mock_instances):
    html = pages["round-explorer.html"]
    assert 'class="scrub-bar"' in html
    assert 'class="round-chip"' in html
    assert 'class="round-panel"' in html
    assert 'class="telemetry-pills"' in html
    assert 'class="dsl-block"' in html
    for instance in mock_instances:
        assert f'data-scene="{instance["instance_id"]}"' in html


def test_race_ui_present(pages, mock_instances):
    html = pages["speed-race.html"]
    race_instances = [i for i in mock_instances if "race" in i]
    assert 'class="race-board"' in html
    assert 'class="race-curve"' in html
    for instance in race_instances:
        assert f'data-scene="{instance["instance_id"]}"' in html


def test_summary_tables_present(pages, mock_summary):
    html = pages["results.html"]
    assert 'class="metrics-table"' in html
    assert 'class="glossary"' in html
    for metric_id in ("B1", "B2", "B3", "B5", "B6", "B7", "B8"):
        assert metric_id in html
    for system_id in mock_summary["systems"]:
        assert system_id in html


def test_hypothesis_verdicts_present(pages, mock_summary):
    html = pages["results.html"]
    assert 'class="hypothesis-card"' in html
    for hyp_id, hyp in mock_summary["hypotheses"].items():
        assert hyp_id in html
        assert hyp["verdict"].upper() in html


def test_ttft_curve_and_cost_present(pages, mock_summary):
    html = pages["results.html"]
    assert 'class="ttft-curve"' in html
    assert 'class="cost-table"' in html
    for row in mock_summary["cost_per_solved"]:
        assert row["system"] in html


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


def test_misses_gallery_present(pages, mock_summary):
    html = pages["misses.html"]
    assert 'class="miss-card"' in html
    for miss in mock_summary["misses"]:
        assert miss["instance_id"] in html
        assert miss["tag"] in html
        assert miss["root_cause"] in html


def _inject_summary(copy, key, value):
    path = copy / "summary.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    summary[key] = value
    path.write_text(json.dumps(summary), encoding="utf-8")


def test_post_freeze_placement_comparison_rendered_when_present(tmp_path):
    copy = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, copy)
    _inject_summary(copy, "post_freeze_placement", {
        "label": "post-freeze", "task_family": "placement", "baseline": "S2b",
        "candidate": "S2b-v2", "n_paired": 1, "improved": 1, "unchanged": 0, "worse": 0,
        "median_ratio": {"S2b": 0.5, "S2b-v2": 0.3}, "success": {"S2b": 1, "S2b-v2": 1},
        "stop_reasons": {"S2b": {"stall": 1}, "S2b-v2": {"budget": 1}},
        "instances": [{"instance_id": "placement_0011", "ratio": {"S2b": 0.5, "S2b-v2": 0.3},
                       "success": {"S2b": True, "S2b-v2": True},
                       "stop_reason": {"S2b": "stall", "S2b-v2": "budget"}, "outcome": "improved"}],
    })
    out = tmp_path / "dist"
    build(copy, out, addon_zip=False, demo_dir=False)
    html = _page(out, "results.html")
    assert "post-freeze" in html.lower()
    assert "post-freeze-table" in html
    assert "placement_0011" in html


def test_post_freeze_block_absent_on_mock(pages):
    html = pages["results.html"].lower()
    assert "post-freeze-table" not in html
    assert "post-freeze race" not in html


def test_post_freeze_race_section_rendered_when_present(tmp_path):
    copy = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, copy)
    row = {"rounds": 8, "final_param_error": 0.3, "improvement_ratio": 0.3, "success": True,
           "invalid_rounds": 0, "rounds_total": 8}
    _inject_summary(copy, "post_freeze_race", {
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
    })
    out = tmp_path / "dist"
    build(copy, out, addon_zip=False, demo_dir=False)
    html = _page(out, "results.html")
    assert "Post-freeze race: S3-v2 vs S4-v2" in html
    assert "post-freeze-race-table" in html
    assert "H5 PASS" in html
    assert "placement_0011" in html


def test_images_have_alt_text(built):
    out_dir, _ = built
    for html_file in sorted(out_dir.rglob("*.html")):
        collector = ImageCollector()
        collector.feed(html_file.read_text(encoding="utf-8"))
        for attrs in collector.images:
            assert attrs.get("alt"), f"img missing alt in {html_file.name}: {attrs}"


def test_addon_download_asset_and_install_section(built, index_html):
    out_dir, _ = built
    assert (out_dir / "blendloop-addon.zip").is_file()
    assert "Install in 30 seconds" in index_html
    assert "btn-download" in index_html


def test_addon_zip_explicit_path(tmp_path):
    zip_path = tmp_path / "blendloop-addon.zip"
    zip_path.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    out = tmp_path / "dist"
    build(MOCK_RESULTS, out, addon_zip=zip_path)
    assert (out / "blendloop-addon.zip").is_file()


def test_missing_explicit_addon_zip_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=tmp_path / "missing.zip")


def test_addon_absent_shows_graceful_empty_state(tmp_path):
    out = tmp_path / "dist"
    build(MOCK_RESULTS, out, addon_zip=False)
    html = _page(out, "index.html")
    assert "not available in this build" in html
    assert not (out / "blendloop-addon.zip").exists()


def test_photo_to_scene_gallery_present(pages, mock_summary):
    html = pages["photo-to-scene.html"]
    for entry in mock_summary.get("photo_to_scene", []):
        if entry.get("title"):
            assert entry["title"] in html


def test_photo_to_scene_absent_is_graceful(tmp_path):
    out = tmp_path / "dist"
    build(MOCK_RESULTS, out, addon_zip=False, demo_dir=False)
    html = _page(out, "photo-to-scene.html")
    assert "No photo-to-scene demos" in html or "photo-card" in html


def test_pages_workflow_and_deploy_helper_exist():
    assert (REPO_ROOT / ".github" / "workflows" / "pages.yml").is_file()
    assert (SITE_DIR / "deploy.sh").is_file()


def test_voxel_demo_showcase_rendered(pages):
    if not (VOXEL_DEMO_DIR / "voxel_diorama.json").is_file():
        pytest.skip("voxel demo output not present")
    html = pages["photo-to-scene.html"]
    assert "Voxel diorama" in html
    assert "assets/voxel_diorama" in html
    assert "photo-showcase" in html


def test_voxel_demo_assets_copied(built):
    if not (VOXEL_DEMO_DIR / "voxel_diorama.json").is_file():
        pytest.skip("voxel demo output not present")
    out_dir, _ = built
    assert (out_dir / "assets" / "assets" / "voxel_diorama").is_dir()


def test_voxel_demo_can_be_disabled(tmp_path):
    out = tmp_path / "dist"
    build(MOCK_RESULTS, out, addon_zip=False, demo_dir=False)
    assert "Voxel diorama" not in _page(out, "photo-to-scene.html")


def test_missing_explicit_demo_dir_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=tmp_path / "nope")


def test_real_results_build_renders_cleanly(tmp_path):
    if not (REAL_RESULTS_DIR / "summary.json").is_file():
        pytest.skip("bench/results not present")
    out = tmp_path / "dist"
    build(REAL_RESULTS_DIR, out, addon_zip=False,
          demo_dir=VOXEL_DEMO_DIR if VOXEL_DEMO_DIR.is_dir() else False)
    text = _page(out, "results.html")
    assert "lighting_0011" in text
    assert "30 tasks" in text or "30 BlenderGym tasks" in text
    assert "missing []" not in text
    assert "total 149" not in text
    assert "23.451661631419938" not in text
    assert "3082.033830231607" not in text
    assert "Post-freeze race: S3-v2 vs S4-v2" in text


def test_voxel_demo_rejects_parent_traversal(tmp_path):
    demo = tmp_path / "demo"
    shutil.copytree(VOXEL_DEMO_DIR, demo)
    (tmp_path / "escape.png").write_bytes(b"not a png")
    record = json.loads((demo / "voxel_diorama.json").read_text(encoding="utf-8"))
    record["images"]["start"] = "../escape.png"
    (demo / "voxel_diorama.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_voxel_demo_rejects_absolute_path(tmp_path):
    demo = tmp_path / "demo"
    shutil.copytree(VOXEL_DEMO_DIR, demo)
    record = json.loads((demo / "voxel_diorama.json").read_text(encoding="utf-8"))
    record["rounds"][0]["candidate_render"] = "/etc/hosts"
    (demo / "voxel_diorama.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_voxel_demo_rejects_symlink_escape(tmp_path):
    demo = tmp_path / "demo"
    shutil.copytree(VOXEL_DEMO_DIR, demo)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"not a png")
    link = demo / "link.png"
    link.symlink_to(outside)
    record = json.loads((demo / "voxel_diorama.json").read_text(encoding="utf-8"))
    record["images"]["final"] = "link.png"
    (demo / "voxel_diorama.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_round_idx_is_escaped_in_html(tmp_path):
    results = tmp_path / "results"
    shutil.copytree(MOCK_RESULTS, results)
    inst_dir = results / "instances"
    path = sorted(inst_dir.glob("*.json"))[0]
    record = json.loads(path.read_text(encoding="utf-8"))
    record["rounds"][0]["round_idx"] = '<script>alert(1)</script>'
    path.write_text(json.dumps(record), encoding="utf-8")
    out = tmp_path / "dist"
    build(results, out, addon_zip=False, demo_dir=False)
    html = _page(out, "round-explorer.html")
    assert "<script>alert(1)</script>" not in html


def test_voxel_demo_rejects_nonfinite_json_constant(tmp_path):
    demo = tmp_path / "demo"
    shutil.copytree(VOXEL_DEMO_DIR, demo)
    path = demo / "voxel_diorama.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["rounds"][0]["round_idx"] = float("inf")
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError):
        build(MOCK_RESULTS, tmp_path / "dist", addon_zip=False, demo_dir=demo)


def test_voxel_demo_overflow_round_idx_is_normalized(tmp_path):
    demo = tmp_path / "demo"
    shutil.copytree(VOXEL_DEMO_DIR, demo)
    path = demo / "voxel_diorama.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["rounds"][0]["round_idx"] = "PLACEHOLDER_IDX"
    path.write_text(json.dumps(record).replace('"PLACEHOLDER_IDX"', "1e400"), encoding="utf-8")
    out = tmp_path / "dist"
    build(MOCK_RESULTS, out, addon_zip=False, demo_dir=demo)
    html_text = _page(out, "photo-to-scene.html")
    assert "Voxel diorama" in html_text
    assert ">R0<" in html_text


def test_home_buyer_copy_and_sources(index_html):
    assert "About 3 cents a run" in index_html
    assert "13 of 30 against 14 of 30 at a fifth of the cost" in index_html
    assert "fSpy" in index_html
    assert "https://higgsfield.ai/plugins/blender" in index_html
    assert "https://github.com/ahujasid/blender-mcp" in index_html
    assert "bench/generation_test" in index_html
    assert "9 of 30" in index_html


def test_readme_buyer_copy_and_sources():
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "About 3 cents a run" in text
    assert "13 of 30 against 14 of 30 at a fifth of the cost" in text
    assert "fSpy" in text
    assert "https://higgsfield.ai/plugins/blender" in text
    assert "https://github.com/ahujasid/blender-mcp" in text
    assert "bench/generation_test" in text
    assert "—" not in text
