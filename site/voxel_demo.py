"""Load the voxel diorama demo output into a Photo-to-Scene showcase entry.

The demo lives outside bench/results (demo/voxel_diorama/out/). build_site
auto-detects it (or takes --demo-dir) and merges one rich Photo-to-Scene
entry at build time; its images are copied under dist/assets/assets/voxel_diorama/.
"""
import json
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
DEFAULT_DEMO_DIR = SITE_DIR.parent / "demo" / "voxel_diorama" / "out"
ASSET_PREFIX = "assets/voxel_diorama"
DEMO_TITLE = "Voxel Diorama - Sunset Island"
DEMO_CAVEATS = (
    "Single un-cherry-picked run on a self-built voxel diorama, not part of the 30-instance BlenderGym benchmark.",
    "BlendLoop moved toward the reference on placement (position error 0.477 m -> 0.394 m) and light colour, but did not discover the hidden rotations or all object moves within the 60 s budget.",
    "Rounds 1 and 4 hit the 8192-token output cap on the reasoning model and were counted in invalid_json_count (1 each); the loop recovered via its single retry and continued.",
    "Wall clock was 80.5 s including worker spawn plus reference, start and final renders (60 s loop budget, stop_reason budget).",
    "Every turn was served by deepseek-v4p1-flash-1214-ultrafast via model:auto; prompt-cache hit 96.4% on the last round.",
)


def _reject_constant(token):
    raise ValueError(f"non-finite JSON constant not allowed: {token}")


def _load_demo_json(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constant)


def resolve_demo_dir(demo_dir):
    """Return the demo output directory, or None when unavailable/disabled."""
    if demo_dir is False or demo_dir == "":
        return None
    if demo_dir is None:
        if (DEFAULT_DEMO_DIR / "voxel_diorama.json").is_file():
            return DEFAULT_DEMO_DIR
        return None
    path = Path(demo_dir)
    if not path.is_dir():
        raise FileNotFoundError(f"demo dir not found: {path}")
    if not (path / "voxel_diorama.json").is_file():
        raise FileNotFoundError(f"voxel_diorama.json missing in demo dir: {path}")
    return path


def _build_entry(path, record):
    images = record.get("images") or {}
    rounds = record.get("rounds") or []
    final = record.get("final") or {}
    demo_meta = record.get("demo") or {}
    served = [rnd.get("served_model") for rnd in rounds if rnd.get("served_model")]
    assets = []
    base = path.resolve()

    def register(rel):
        """Resolve rel inside the demo dir; reject absolute, parent, and symlink escapes."""
        if not isinstance(rel, str) or not rel.strip():
            raise ValueError(f"invalid demo asset path: {rel!r}")
        src = (base / rel).resolve()
        if not src.is_relative_to(base):
            raise ValueError(f"demo asset path escapes demo dir: {rel!r}")
        if not src.is_file():
            raise FileNotFoundError(f"demo asset missing: {src}")
        safe_rel = src.relative_to(base).as_posix()
        dest = f"{ASSET_PREFIX}/{safe_rel}"
        assets.append((src, dest))
        return dest

    start_image = register(images.get("start", "start.png"))
    reference_image = register(images.get("reference", "reference.png"))
    final_render = register(images.get("final", "final.png"))
    rounds_data = []
    for position, rnd in enumerate(rounds):
        item = dict(rnd)
        try:
            item["round_idx"] = int(item.get("round_idx", position))
        except (TypeError, ValueError, OverflowError):
            item["round_idx"] = position
        if item.get("candidate_render"):
            item["candidate_render"] = register(item["candidate_render"])
        if item.get("heatmap"):
            item["heatmap"] = register(item["heatmap"])
        rounds_data.append(item)
    entry = {
        "kind": "voxel_diorama",
        "title": DEMO_TITLE,
        "edit_description": record.get("edit_description", ""),
        "start_image": start_image,
        "reference_image": reference_image,
        "final_render": final_render,
        "note": (
            "Self-built voxel diorama matched to a hidden sunset goal using only placement and "
            "lighting edits. One un-cherry-picked run, Blender 5.3.1, 60 s loop budget."
        ),
        "model": served[-1] if served else "",
        "est_usd": final.get("est_usd_total"),
        "rounds": final.get("rounds_completed", len(rounds)),
        "improvement_ratio": record.get("improvement_ratio"),
        "success": record.get("success"),
        "param_errors": record.get("param_errors") or {},
        "cache_hit_pct": rounds[-1].get("cache_hit_pct") if rounds else None,
        "wall_clock_s": demo_meta.get("wall_clock_s"),
        "stop_reason": final.get("stop_reason"),
        "caveats": list(DEMO_CAVEATS),
        "rounds_data": rounds_data,
    }
    return entry, assets


def load_demo(demo_dir):
    """Return {"entry": photo_to_scene dict, "assets": [(src, rel), ...]} or None."""
    path = resolve_demo_dir(demo_dir)
    if path is None:
        return None
    record = _load_demo_json(path / "voxel_diorama.json")
    entry, assets = _build_entry(path, record)
    return {"entry": entry, "assets": assets}
