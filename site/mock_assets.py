"""Deterministic mock results dataset for the BlendLoop explorer.

Writes site/mock_results/{summary.json, instances/*.json, assets/*.png}
shaped exactly like the Phase 2 bench/results schema (site/README.md).
Run: .venv/bin/python site/mock_assets.py
"""
import json
import shutil
from pathlib import Path

from mock_png import heatmap_png, scene_png
from mock_summary import SUMMARY

OUT_DIR = Path(__file__).resolve().parent / "mock_results"
SCHEMA_VERSION = 1
START_BLOCK_X = 16
FINAL_BLOCK_X = 52
GOAL_BLOCK_X = 58
POLISH_MS = 1512

MODELS = {
    "uf": "deepseek-v4p1-flash-1214-ultrafast",
    "std": "deepseek-v4p1-flash-1214",
    "glm": "glm-5p3-flash",
    "kimi": "kimi-k3p1-pro",
}
TPS_BY_MODEL = {"uf": 1180.4, "std": 612.0, "glm": 845.0, "kimi": 505.0}
PALETTES = {
    "placement": {
        "start": ((22, 28, 44), (40, 50, 74)),
        "final": ((30, 36, 58), (56, 68, 98)),
        "goal": ((34, 42, 66), (66, 80, 112)),
        "accent": (120, 170, 230),
        "glow": 0.25,
    },
    "lighting": {
        "start": ((44, 32, 20), (70, 52, 34)),
        "final": ((56, 40, 24), (92, 68, 42)),
        "goal": ((64, 46, 26), (108, 80, 48)),
        "accent": (240, 190, 110),
        "glow": 0.85,
    },
}

RACE_SERIES = {
    "budget_s": 60,
    "S3": {
        "model": MODELS["std"],
        "rounds": 4,
        "series": [[0.0, 1.24], [16.5, 0.71], [33.0, 0.52], [47.0, 0.44], [60.0, 0.41]],
    },
    "S4": {
        "model": MODELS["uf"],
        "rounds": 11,
        "series": [[0.0, 1.24], [6.2, 0.84], [12.1, 0.61], [18.0, 0.47],
                   [24.0, 0.34], [31.0, 0.21], [38.0, 0.14], [45.0, 0.10],
                   [52.0, 0.08], [58.0, 0.07], [60.0, 0.06]],
    },
}

INSTANCES = [
    {
        "instance_id": "placement_0001",
        "task_family": "placement",
        "edit_description": "Move the chair to the left of the table",
        "models": ["uf", "uf", "glm", "uf"],
        "v_traj": [0.271, 0.198, 0.141, 0.089],
        "invalid": [0, 0, 0, 0],
        "param_start": {"position_error_m": 1.24, "rotation_error_deg": 48.0},
        "param_final": {"position_error_m": 0.041, "rotation_error_deg": 6.2},
        "improvement_ratio": 0.033,
        "success": True,
        "b1": {"photometric": 0.058, "clip_similarity": 0.93, "chamfer": None},
        "b6_heldout": {"photometric": 0.061, "silhouette_iou": 0.91},
        "ablation": {
            "S1": {"b1_photometric": 0.112, "b1_clip": 0.87, "improvement_ratio": 0.41, "success": False, "est_usd_total": 0.058},
            "S2a": {"b1_photometric": 0.071, "b1_clip": 0.91, "improvement_ratio": 0.09, "success": True, "est_usd_total": 0.027},
        },
        "race": RACE_SERIES,
    },
    {
        "instance_id": "placement_0002",
        "task_family": "placement",
        "edit_description": "Place the stool behind the counter",
        "models": ["uf", "uf"],
        "v_traj": [0.302, 0.302],
        "invalid": [2, 1],
        "param_start": {"position_error_m": 1.18, "rotation_error_deg": 41.0},
        "param_final": {"position_error_m": 1.426, "rotation_error_deg": 52.0},
        "improvement_ratio": 1.21,
        "success": False,
        "b1": {"photometric": 0.148, "clip_similarity": 0.79, "chamfer": None},
        "b6_heldout": {"photometric": 0.152, "silhouette_iou": 0.77},
        "ablation": {
            "S1": {"b1_photometric": 0.141, "b1_clip": 0.81, "improvement_ratio": 1.08, "success": False, "est_usd_total": 0.061},
            "S2a": {"b1_photometric": 0.150, "b1_clip": 0.78, "improvement_ratio": 1.22, "success": False, "est_usd_total": 0.016},
        },
    },
    {
        "instance_id": "lighting_0001",
        "task_family": "lighting",
        "edit_description": "Warm the key light and raise its energy to match the sunset reference",
        "models": ["uf", "kimi", "uf"],
        "v_traj": [0.244, 0.176, 0.132],
        "invalid": [0, 0, 0],
        "param_start": {"color_rgb_distance": 0.34, "energy_rel_pct": 62.0, "position_error_m": 1.10, "rotation_error_deg": 35.0},
        "param_final": {"color_rgb_distance": 0.04, "energy_rel_pct": 3.1, "position_error_m": 0.06, "rotation_error_deg": 4.0},
        "improvement_ratio": 0.28,
        "success": True,
        "b1": {"photometric": 0.071, "clip_similarity": 0.90, "chamfer": None},
        "b6_heldout": {"photometric": 0.074, "silhouette_iou": 0.89},
        "ablation": {
            "S1": {"b1_photometric": 0.104, "b1_clip": 0.85, "improvement_ratio": 0.72, "success": True, "est_usd_total": 0.055},
            "S2a": {"b1_photometric": 0.088, "b1_clip": 0.88, "improvement_ratio": 0.48, "success": True, "est_usd_total": 0.022},
        },
    },
    {
        "instance_id": "lighting_0002",
        "task_family": "lighting",
        "edit_description": "Match the rim-light placement and cool fill from the reference still",
        "models": ["uf", "uf", "glm"],
        "v_traj": [0.201, 0.154, 0.142],
        "invalid": [0, 0, 0],
        "param_start": {"color_rgb_distance": 0.28, "energy_rel_pct": 48.0, "position_error_m": 0.95, "rotation_error_deg": 30.0},
        "param_final": {"color_rgb_distance": 0.33, "energy_rel_pct": 58.0, "position_error_m": 1.31, "rotation_error_deg": 44.0},
        "improvement_ratio": 1.38,
        "success": False,
        "b1": {"photometric": 0.121, "clip_similarity": 0.83, "chamfer": None},
        "b6_heldout": {"photometric": 0.129, "silhouette_iou": 0.80},
        "ablation": {
            "S1": {"b1_photometric": 0.118, "b1_clip": 0.84, "improvement_ratio": 0.66, "success": True, "est_usd_total": 0.058},
            "S2a": {"b1_photometric": 0.126, "b1_clip": 0.82, "improvement_ratio": 1.31, "success": False, "est_usd_total": 0.025},
        },
    },
]

def _dsl(family, idx, invalid):
    if invalid:
        return {"candidates": [], "validation_error": "location contains a non-finite value"}
    if family == "placement":
        x = round(-1.25 + 0.42 * (idx + 1), 2)
        return {
            "candidates": [{
                "edits": [{
                    "op": "set_transform", "object": "Chair",
                    "location": [x, -0.40, 0.0],
                    "rotation_euler_deg": [0, 0, 48 - 12 * idx],
                    "scale": [1, 1, 1],
                }],
                "rationale": f"Shift Chair +0.42 m along +X toward the Q4/Q5 residual (round {idx}).",
            }]
        }
    energy = 1400 - 180 * (idx + 1)
    return {
        "candidates": [{
            "edits": [{
                "op": "set_light", "light": "KeyLight",
                "color": [1.0, 0.85, 0.70], "energy": energy,
                "location": [2.0, -3.0, 4.0], "rotation_euler_deg": [50, 0, 30],
            }],
            "rationale": f"Warm KeyLight and lower energy to {energy} W toward the Q2 highlight residual (round {idx}).",
        }]
    }


def _round(instance_id, family, idx, model_key, v_score, invalid):
    prompt_tokens = 3012 + idx * 146
    cached = 0 if idx == 0 else int(prompt_tokens * min(0.95, 0.74 + 0.03 * idx))
    served = MODELS[model_key]
    ttft = 468 - idx * 58 + (140 if model_key == "glm" else 0) + (90 if model_key == "kimi" else 0)
    return {
        "round_idx": idx,
        "requested_model": "auto",
        "served_model": served,
        "ttft_ms": ttft,
        "tps": TPS_BY_MODEL[model_key],
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached,
        "cache_hit_pct": round(100.0 * cached / prompt_tokens, 1),
        "completion_tokens": 248 + (idx % 2) * 14,
        "est_usd": round(0.0041 + 0.0016 * idx, 4),
        "render_ms": 241 + (idx % 3) * 17,
        "polish_ms": 0 if invalid else POLISH_MS,
        "V_before_polish": None if invalid else round(v_score + 0.025 + 0.004 * idx, 3),
        "V_after_polish": None if invalid else v_score,
        "invalid_json_count": invalid,
        "v_score": v_score,
        "dsl": _dsl(family, idx, invalid),
        "candidate_render": f"assets/{instance_id}_r{idx}_candidate.png",
        "heatmap": f"assets/{instance_id}_r{idx}_heatmap.png",
    }


def _write_instance(spec, out_dir):
    iid = spec["instance_id"]
    family = spec["task_family"]
    palette = PALETTES[family]
    assets = out_dir / "assets"
    accent = palette["accent"]
    scene_png(assets / f"{iid}_start.png", palette["start"][0], palette["start"][1], START_BLOCK_X, accent, glow=palette["glow"] * 0.4)
    scene_png(assets / f"{iid}_final.png", palette["final"][0], palette["final"][1], FINAL_BLOCK_X, accent, glow=palette["glow"])
    scene_png(assets / f"{iid}_goal.png", palette["goal"][0], palette["goal"][1], GOAL_BLOCK_X, accent, glow=palette["glow"] * 1.2)
    n_rounds = len(spec["models"])
    rounds = []
    for idx, (model_key, v_score, invalid) in enumerate(zip(spec["models"], spec["v_traj"], spec["invalid"])):
        frac = (idx + 1) / n_rounds
        block_x = int(START_BLOCK_X + (FINAL_BLOCK_X - START_BLOCK_X) * frac)
        scene_png(assets / f"{iid}_r{idx}_candidate.png", palette["final"][0], palette["final"][1], block_x, accent, glow=palette["glow"] * frac)
        heatmap_png(assets / f"{iid}_r{idx}_heatmap.png", strength=1.0 - 0.75 * frac, shift=int(6 * (1 - frac)))
        rounds.append(_round(iid, family, idx, model_key, v_score, invalid))
    model_mix = {}
    for model_key in spec["models"]:
        served = MODELS[model_key]
        model_mix[served] = model_mix.get(served, 0) + 1
    b1 = {k: v for k, v in spec["b1"].items() if k in ("photometric", "clip_similarity", "chamfer")}
    per_system = dict(spec["ablation"])
    per_system["S2b"] = {
        "b1_photometric": b1["photometric"],
        "b1_clip": b1["clip_similarity"],
        "improvement_ratio": spec["improvement_ratio"],
        "success": spec["success"],
        "est_usd_total": round(sum(r["est_usd"] for r in rounds), 4),
    }
    record = {
        "results_schema_version": SCHEMA_VERSION,
        "instance_id": iid,
        "task_family": family,
        "edit_description": spec["edit_description"],
        "system": "S2b",
        "blender_version": "3.6.0",
        "wall_clock_budget_s": 60,
        "images": {
            "start": f"assets/{iid}_start.png",
            "goal": f"assets/{iid}_goal.png",
            "final": f"assets/{iid}_final.png",
        },
        "rounds": rounds,
        "final": {
            "V": spec["v_traj"][-1],
            "est_usd_total": round(sum(r["est_usd"] for r in rounds), 4),
            "model_mix": model_mix,
            "rounds_completed": n_rounds,
        },
        "param_errors": {"start": spec["param_start"], "final": spec["param_final"]},
        "improvement_ratio": spec["improvement_ratio"],
        "success": spec["success"],
        "b1": b1,
        "b6_heldout": spec["b6_heldout"],
        "per_system": per_system,
    }
    if spec.get("race"):
        record["race"] = spec["race"]
    path = out_dir / "instances" / f"{iid}.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


PHOTO_DEMOS = (
    ("photo_sunset", ((52, 34, 18), (96, 62, 34)), (238, 168, 88), 0.95),
    ("photo_neon", ((18, 20, 46), (44, 46, 96)), (150, 120, 250), 0.55),
)


def _write_photo_assets(out_dir):
    assets = out_dir / "assets"
    for name, (top, bottom), accent, glow in PHOTO_DEMOS:
        scene_png(assets / f"{name}_reference.png", top, bottom, 54, accent, glow=glow * 1.15)
        scene_png(assets / f"{name}_final.png", top, bottom, 52, accent, glow=glow)


def main():
    for sub in ("instances", "assets"):
        target = OUT_DIR / sub
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
    records = [_write_instance(spec, OUT_DIR) for spec in INSTANCES]
    _write_photo_assets(OUT_DIR)
    (OUT_DIR / "summary.json").write_text(json.dumps(SUMMARY, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(records)} instances and summary.json to {OUT_DIR}")


if __name__ == "__main__":
    main()
