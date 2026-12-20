"""BlendLoop static results explorer generator.

Reads a results directory (summary.json, instances/*.json, referenced image
assets) and emits a self-contained dark-mode static site into out_dir.

Public seam: build(results_dir, out_dir, addon_zip=None) -> Path to index.html.
Pure stdlib; the output has zero external dependencies and works offline.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = SITE_DIR / "templates"
STATIC_ASSETS = ("style.css", "site.js", "wipe.js", "scrub.js", "race.js")
ADDON_ZIP_DEFAULT = SITE_DIR / "addon" / "blendloop-addon.zip"
ADDON_ZIP_NAME = "blendloop-addon.zip"
PLAY_DIR = SITE_DIR / "play"

if str(SITE_DIR) not in sys.path:
    sys.path.insert(0, str(SITE_DIR))

from templates import hero, home, layout, misses, photo, race, scrub, tables  # noqa: E402
import voxel_demo  # noqa: E402


def _load_results(results_dir):
    summary_path = results_dir / "summary.json"
    if not summary_path.is_file():
        raise FileNotFoundError(f"missing summary.json at {summary_path}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    instance_files = sorted((results_dir / "instances").glob("*.json"))
    if not instance_files:
        raise FileNotFoundError(f"no instance JSON files under {results_dir / 'instances'}")
    instances = [json.loads(path.read_text(encoding="utf-8")) for path in instance_files]
    instances.sort(key=lambda record: record["instance_id"])
    return summary, instances


def _collect_image_refs(summary, instances):
    refs = set()
    for instance in instances:
        for path in (instance.get("images") or {}).values():
            if path:
                refs.add(path)
        for rnd in instance.get("rounds", []):
            for key in ("candidate_render", "heatmap"):
                if rnd.get(key):
                    refs.add(rnd[key])
    for miss in summary.get("misses", []):
        for path in (miss.get("images") or {}).values():
            if path:
                refs.add(path)
    for entry in summary.get("photo_to_scene", []) or []:
        for key in ("start_image", "reference_image", "final_render"):
            if entry.get(key):
                refs.add(entry[key])
    return sorted(refs)


def _copy_assets(results_dir, out_dir, refs):
    assets_root = out_dir / "assets"
    if assets_root.exists():
        shutil.rmtree(assets_root)
    assets_root.mkdir(parents=True)
    for rel in refs:
        src = results_dir / rel
        if not src.is_file():
            raise FileNotFoundError(f"referenced asset missing: {src}")
        dest = assets_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    for name in STATIC_ASSETS:
        shutil.copyfile(TEMPLATES_DIR / "assets" / name, assets_root / name)


def _resolve_addon_zip(addon_zip):
    """Return (path, None) for the add-on zip, or (None, None) when absent.

    addon_zip=None auto-detects site/addon/blendloop-addon.zip; False/"" disables
    the download; an explicit path must exist.
    """
    if addon_zip is False or addon_zip == "":
        return None
    if addon_zip is None:
        return ADDON_ZIP_DEFAULT if ADDON_ZIP_DEFAULT.is_file() else None
    path = Path(addon_zip)
    if not path.is_file():
        raise FileNotFoundError(f"add-on zip not found: {path}")
    return path


def _attach_addon_zip(zip_path, out_dir):
    dest = out_dir / ADDON_ZIP_NAME
    if zip_path is None:
        if dest.exists():
            dest.unlink()
        return None
    shutil.copyfile(zip_path, dest)
    return {"name": ADDON_ZIP_NAME, "size_kb": max(1, round(zip_path.stat().st_size / 1024))}


def _copy_play(out_dir):
    """Copy the static site/play/ challenge page into dist/play."""
    if not (PLAY_DIR / "index.html").is_file():
        return
    dest = out_dir / "play"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(PLAY_DIR, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _merge_demo(summary, demo, out_dir):
    """Copy demo assets and prepend its entry to photo_to_scene at build time."""
    assets_root = (out_dir / "assets").resolve()
    for src, rel in demo["assets"]:
        dest = (out_dir / "assets" / rel).resolve()
        if not dest.is_relative_to(assets_root):
            raise ValueError(f"demo asset destination escapes assets dir: {rel!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    existing = list(summary.get("photo_to_scene") or [])
    summary["photo_to_scene"] = [demo["entry"]] + existing


PAGE_SPECS = (
    ("home", "index.html", None, None, ()),
    ("curtain-wipe", "curtain-wipe.html", "Curtain wipe",
     "Compare the start scene, BlendLoop's result, and the hidden goal picture.", ("assets/wipe.js",)),
    ("round-explorer", "round-explorer.html", "Round explorer",
     "See every round: the picture, the heatmap, the JSON edit, and the model call.", ("assets/scrub.js",)),
    ("speed-race", "speed-race.html", "Speed race",
     "Standard vs ultra-fast model on the same 60-second budget.", ("assets/race.js",)),
    ("results", "results.html", "Results & ablations",
     "The full scoreboard, failed hypotheses, and post-freeze checks.", ()),
    ("misses", "misses.html", "Honest misses",
     "The worst failures from the 30-task run, with the cause of each one.", ()),
    ("photo-to-scene", "photo-to-scene.html", "Photo-to-scene",
     "A voxel diorama matched to a reference picture, outside the benchmark.",
     ("assets/wipe.js", "assets/scrub.js")),
)


def _page_bodies(summary, instances, addon_meta):
    return {
        "home": home.render_home(summary, addon_meta),
        "curtain-wipe": hero.render_hero(instances),
        "round-explorer": scrub.render_scrub(instances),
        "speed-race": race.render_race(instances),
        "results": tables.render_tables(summary),
        "misses": misses.render_misses(summary),
        "photo-to-scene": photo.render_photo(summary),
    }


def build(results_dir, out_dir, addon_zip=None, demo_dir=None):
    """Render the site from results_dir into out_dir; return index.html path.

    demo_dir=None auto-detects demo/voxel_diorama/out; False disables; an
    explicit path must contain voxel_diorama.json.
    """
    results_dir = Path(results_dir)
    out_dir = Path(out_dir)
    summary, instances = _load_results(results_dir)
    demo = voxel_demo.load_demo(demo_dir)
    zip_path = _resolve_addon_zip(addon_zip)
    out_dir.mkdir(parents=True, exist_ok=True)
    _copy_assets(results_dir, out_dir, _collect_image_refs(summary, instances))
    _copy_play(out_dir)
    if demo:
        _merge_demo(summary, demo, out_dir)
    addon_meta = _attach_addon_zip(zip_path, out_dir)
    bodies = _page_bodies(summary, instances, addon_meta)
    for key, filename, title, description, scripts in PAGE_SPECS:
        html = layout.render_page(
            summary, bodies[key], addon_meta, current=key, title=title,
            description=description, scripts=scripts,
        )
        (out_dir / filename).write_text(html, encoding="utf-8")
    return out_dir / "index.html"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the BlendLoop static results explorer.")
    parser.add_argument("results_dir", nargs="?", default=str(SITE_DIR / "mock_results"))
    parser.add_argument("out_dir", nargs="?", default=str(SITE_DIR / "dist"))
    parser.add_argument("--addon-zip", default=None, help="path to blendloop-addon.zip to publish")
    parser.add_argument("--no-addon", action="store_true", help="build without an add-on download")
    parser.add_argument("--demo-dir", default=None, help="voxel diorama output dir (default: auto-detect)")
    parser.add_argument("--no-demo", action="store_true", help="skip the voxel diorama showcase")
    args = parser.parse_args(argv)
    addon_zip = False if args.no_addon else args.addon_zip
    demo_dir = False if args.no_demo else args.demo_dir
    index_path = build(args.results_dir, args.out_dir, addon_zip=addon_zip, demo_dir=demo_dir)
    print(f"built {index_path}")


if __name__ == "__main__":
    main()
