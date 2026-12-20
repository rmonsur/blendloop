"""Build site/play/data/variants.json and copy reference images (stdlib only).

Reads the locked goal variants, the recorded post-freeze runs and the framing
constants. The goal positions are already public in the repo after the lock;
this page calls no model and no API.

Usage: .venv/bin/python site/play/build_data.py [--out-dir site/play]
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEMO_DIR = REPO / "demo" / "voxel_diorama"
LOCKED_DIR = DEMO_DIR / "locked"
RECORDED_OUT = "out-post-freeze"
VARIANT_ID_PATTERN = re.compile(r"^variant_\d+$")


def _inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _load(path: Path) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _rounds(loop: Dict[str, Any]) -> List[Dict[str, Any]]:
    rounds: List[Dict[str, Any]] = []
    cumulative = 0.0
    for record in loop.get("rounds") or []:
        cumulative += float(record.get("est_usd") or 0.0)
        candidates = (record.get("dsl") or {}).get("candidates") or [{}]
        edits = [dict(edit) for edit in (candidates[0].get("edits") or [])]
        rounds.append({
            "round_idx": int(record.get("round_idx", len(rounds))),
            "edits": edits,
            "v_score": float(record.get("v_score") or 0.0),
            "served_model": str(record.get("served_model", "")),
            "tps": float(record.get("tps") or 0.0),
            "est_usd": float(record.get("est_usd") or 0.0),
            "cumulative_usd": cumulative,
            "invalid_json_count": int(record.get("invalid_json_count") or 0),
        })
    return rounds


def build(out_dir: Path = HERE) -> Path:
    sys.path.insert(0, str(DEMO_DIR))
    sys.path.insert(0, str(LOCKED_DIR))
    import framing  # noqa: E402
    import scene_spec  # noqa: E402

    goals_dir = LOCKED_DIR / "goals"
    lock = _load(goals_dir / "LOCK.json")
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    variants: List[Dict[str, Any]] = []
    recorded_root = LOCKED_DIR / RECORDED_OUT
    for variant_id in sorted(lock["variants"]):
        if not VARIANT_ID_PATTERN.fullmatch(str(variant_id)):
            raise ValueError("invalid variant id in LOCK.json: %r" % (variant_id,))
        goal_path = goals_dir / ("%s.json" % variant_id)
        run_dir = recorded_root / variant_id
        if not (_inside(goal_path, goals_dir) and _inside(run_dir, recorded_root)):
            raise ValueError("variant path escapes locked root: %r" % (variant_id,))
        goal = _load(goal_path)
        start_state = _load(run_dir / "start_state.json")
        final_state = _load(run_dir / "final_state.json")
        loop = _load(run_dir / "loop.json")
        result = _load(run_dir / "result.json")
        scores = result.get("scores") or {}
        reference_name = "%s_reference.png" % variant_id
        start_name = "%s_start.png" % variant_id
        reference_target = assets_dir / reference_name
        start_target = assets_dir / start_name
        if not (_inside(reference_target, assets_dir) and _inside(start_target, assets_dir)):
            raise ValueError("asset path escapes assets dir: %r" % (variant_id,))
        shutil.copyfile(run_dir / "reference.png", reference_target)
        shutil.copyfile(run_dir / "start.png", start_target)
        variants.append({
            "id": variant_id,
            "reference_image": "assets/%s" % reference_name,
            "start_image": "assets/%s" % start_name,
            "start_state": start_state,
            "goal": goal,
            "recorded": {
                "label": "recorded BlendLoop run",
                "source": "demo/voxel_diorama/locked/%s/%s" % (RECORDED_OUT, variant_id),
                "system": loop.get("system"),
                "final_state": final_state,
                "rounds": _rounds(loop),
                "best_edits": loop.get("best_edits") or [],
                "ratio": scores.get("ratio"),
                "success": scores.get("success"),
                "house_yaw_error_deg": scores.get("house_yaw_error_deg"),
                "stop_reason": loop.get("stop_reason"),
                "est_usd_total": loop.get("est_usd_total"),
                "rounds_completed": loop.get("rounds_completed"),
            },
        })
    payload = {
        "camera": {
            "location": list(framing.CAMERA_LOCATION),
            "target": list(scene_spec.CAMERA_TARGET),
            "lens_mm": framing.CAMERA_LENS_MM,
            "sensor_width": scene_spec.CAMERA_SENSOR_WIDTH,
        },
        "movable_objects": list(scene_spec.MOVABLE_OBJECTS),
        "variants": variants,
    }
    data_dir = out_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "variants.json"
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", default=str(HERE))
    args = parser.parse_args()
    target = build(Path(args.out_dir).resolve())
    print("PLAY_DATA_OK %s" % target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
