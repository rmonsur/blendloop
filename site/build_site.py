"""BlendLoop static results explorer generator.

Reads a results directory (summary.json, instances/*.json, referenced image
assets) and emits a self-contained dark-mode static site into out_dir.

Public seam: build(results_dir, out_dir) -> Path to dist/index.html.
Pure stdlib; the output has zero external dependencies and works offline.
"""
import json
import shutil
import sys
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = SITE_DIR / "templates"
STATIC_ASSETS = ("style.css", "tabs.js", "wipe.js", "scrub.js", "race.js")

if str(SITE_DIR) not in sys.path:
    sys.path.insert(0, str(SITE_DIR))

from templates import hero, layout, misses, race, scrub, tables  # noqa: E402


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


def build(results_dir, out_dir):
    """Render the explorer from results_dir into out_dir; return index.html path."""
    results_dir = Path(results_dir)
    out_dir = Path(out_dir)
    summary, instances = _load_results(results_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _copy_assets(results_dir, out_dir, _collect_image_refs(summary, instances))
    body = "\n".join(
        [
            hero.render_hero(instances),
            scrub.render_scrub(instances),
            race.render_race(instances),
            tables.render_tables(summary),
            misses.render_misses(summary),
        ]
    )
    index_path = out_dir / "index.html"
    index_path.write_text(layout.render_page(summary, body), encoding="utf-8")
    return index_path


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    results_dir = Path(args[0]) if len(args) > 0 else SITE_DIR / "mock_results"
    out_dir = Path(args[1]) if len(args) > 1 else SITE_DIR / "dist"
    index_path = build(results_dir, out_dir)
    print(f"built {index_path}")


if __name__ == "__main__":
    main()
