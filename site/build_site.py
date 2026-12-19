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
STATIC_ASSETS = ("style.css", "tabs.js", "wipe.js", "scrub.js", "race.js")
ADDON_ZIP_DEFAULT = SITE_DIR / "addon" / "blendloop-addon.zip"
ADDON_ZIP_NAME = "blendloop-addon.zip"

if str(SITE_DIR) not in sys.path:
    sys.path.insert(0, str(SITE_DIR))

from templates import hero, layout, misses, photo, race, scrub, tables  # noqa: E402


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
        for key in ("reference_image", "final_render"):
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


def build(results_dir, out_dir, addon_zip=None):
    """Render the explorer from results_dir into out_dir; return index.html path."""
    results_dir = Path(results_dir)
    out_dir = Path(out_dir)
    summary, instances = _load_results(results_dir)
    zip_path = _resolve_addon_zip(addon_zip)
    out_dir.mkdir(parents=True, exist_ok=True)
    _copy_assets(results_dir, out_dir, _collect_image_refs(summary, instances))
    addon_meta = _attach_addon_zip(zip_path, out_dir)
    body = "\n".join(
        [
            hero.render_hero(instances, addon_meta),
            scrub.render_scrub(instances),
            race.render_race(instances),
            tables.render_tables(summary),
            misses.render_misses(summary),
            photo.render_photo(summary),
        ]
    )
    index_path = out_dir / "index.html"
    index_path.write_text(layout.render_page(summary, body, addon_meta), encoding="utf-8")
    return index_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the BlendLoop static results explorer.")
    parser.add_argument("results_dir", nargs="?", default=str(SITE_DIR / "mock_results"))
    parser.add_argument("out_dir", nargs="?", default=str(SITE_DIR / "dist"))
    parser.add_argument("--addon-zip", default=None, help="path to blendloop-addon.zip to publish")
    parser.add_argument("--no-addon", action="store_true", help="build without an add-on download")
    args = parser.parse_args(argv)
    addon_zip = False if args.no_addon else args.addon_zip
    index_path = build(args.results_dir, args.out_dir, addon_zip=addon_zip)
    print(f"built {index_path}")


if __name__ == "__main__":
    main()
