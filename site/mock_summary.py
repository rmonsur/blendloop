"""Run-level summary mock for the BlendLoop explorer (site/README.md schema)."""

SCHEMA_VERSION = 1

MODEL_ULTRAFAST = "deepseek-v4p1-flash-1214-ultrafast"
MODEL_GLM = "glm-5p3-flash"
MODEL_KIMI = "kimi-k3p1-pro"

SUMMARY = {
    "results_schema_version": SCHEMA_VERSION,
    "run_id": "blendloop-mock-20261219",
    "generated_utc": "2026-12-19T21:00:00Z",
    "n_instances": 4,
    "families": {"placement": 2, "lighting": 2},
    "systems": {
        "S0": {
            "label": "Start scene (baseline)",
            "metrics": {"B1_photometric": 0.171, "B1_clip": 0.74},
        },
        "S1": {
            "label": "AI Verifier (BlenderGym default)",
            "metrics": {
                "B1_photometric": 0.092, "B1_clip": 0.88, "B1_chamfer": None,
                "B2_median_improvement_ratio": 0.62, "B3_success_rate": 0.25,
                "B6_heldout_photometric": 0.098, "B6_silhouette_iou": 0.84,
                "B7_usd_total": 0.232, "B7_usd_per_solved_scene": 0.232,
                "B7_cache_hit_pct": 61.2, "B7_invalid_json_rate": 0.06,
                "B7_rounds_median": 5,
                "B7_model_mix": {MODEL_ULTRAFAST: 14, MODEL_GLM: 6},
            },
        },
        "S2a": {
            "label": "Deterministic VLM-only",
            "metrics": {
                "B1_photometric": 0.074, "B1_clip": 0.90, "B1_chamfer": None,
                "B2_median_improvement_ratio": 0.44, "B3_success_rate": 0.5,
                "B6_heldout_photometric": 0.077, "B6_silhouette_iou": 0.88,
                "B7_usd_total": 0.242, "B7_usd_per_solved_scene": 0.121,
                "B7_cache_hit_pct": 82.4, "B7_invalid_json_rate": 0.03,
                "B7_rounds_median": 7,
                "B7_model_mix": {MODEL_ULTRAFAST: 20, MODEL_GLM: 8},
            },
        },
        "S2b": {
            "label": "Deterministic + Stage-2 Micro-Polish",
            "metrics": {
                "B1_photometric": 0.058, "B1_clip": 0.93, "B1_chamfer": None,
                "B2_median_improvement_ratio": 0.31, "B3_success_rate": 0.5,
                "B6_heldout_photometric": 0.061, "B6_silhouette_iou": 0.91,
                "B7_usd_total": 0.248, "B7_usd_per_solved_scene": 0.062,
                "B7_cache_hit_pct": 84.1, "B7_invalid_json_rate": 0.03,
                "B7_rounds_median": 8,
                "B7_model_mix": {MODEL_ULTRAFAST: 22, MODEL_GLM: 8, MODEL_KIMI: 2},
            },
        },
        "S3": {
            "label": "Standard speed (60 s race)",
            "metrics": {"B5_rounds": 4, "B5_final_param_error": 0.41},
        },
        "S4": {
            "label": "Ultra-fast (60 s race)",
            "metrics": {"B5_rounds": 11, "B5_final_param_error": 0.06},
        },
    },
    "hypotheses": {
        "H1": {"statement": "Deterministic verifier beats the AI verifier on median B2 ratio at equal budget", "verdict": "pass", "detail": "S2a 0.44 vs S1 0.62 median improvement ratio."},
        "H2": {"statement": "Ultra-fast beats standard speed on B2 and rounds at equal 60 s budget", "verdict": "pass", "detail": "S4 11 rounds / 0.06 error vs S3 4 rounds / 0.41 error."},
        "H3": {"statement": "Zero-token micro-polish beats VLM-only on median B2 error", "verdict": "pass", "detail": "S2b 0.31 vs S2a 0.44 median ratio, under 3 s extra wall clock."},
        "H4": {"statement": "S2b improves over the start scene on at least 65% of instances", "verdict": "fail", "detail": "Improved 50% (2/4) of instances; both misses are published below."},
    },
    "ttft_curve": [
        {"round_idx": 0, "ttft_ms_mean": 480},
        {"round_idx": 1, "ttft_ms_mean": 300},
        {"round_idx": 2, "ttft_ms_mean": 240},
        {"round_idx": 3, "ttft_ms_mean": 210},
        {"round_idx": 4, "ttft_ms_mean": 195},
        {"round_idx": 5, "ttft_ms_mean": 186},
    ],
    "cost_per_solved": [
        {"system": "S1", "usd_per_solved_scene": 0.232},
        {"system": "S2a", "usd_per_solved_scene": 0.121},
        {"system": "S2b", "usd_per_solved_scene": 0.062},
    ],
    "misses": [
        {
            "instance_id": "lighting_0002",
            "task_family": "lighting",
            "tag": "perspective-ambiguity",
            "root_cause": "The verifier lowered photometric loss by dimming the key light while moving it out of frame, matching the 2D silhouette but failing the hidden 3D light position.",
            "improvement_ratio": 1.38,
            "images": {
                "start": "assets/lighting_0002_start.png",
                "goal": "assets/lighting_0002_goal.png",
                "final": "assets/lighting_0002_final.png",
            },
        },
        {
            "instance_id": "placement_0002",
            "task_family": "placement",
            "tag": "invalid-json",
            "root_cause": "The model returned non-finite coordinates twice in a row; both retries were spent on validation errors and no valid edit was applied before the budget ran out.",
            "improvement_ratio": 1.21,
            "images": {
                "start": "assets/placement_0002_start.png",
                "goal": "assets/placement_0002_goal.png",
                "final": "assets/placement_0002_final.png",
            },
        },
    ],
    "photo_to_scene": [
        {
            "title": "Sunset Reading Nook",
            "reference_image": "assets/photo_sunset_reference.png",
            "final_render": "assets/photo_sunset_final.png",
            "note": "One warm key light plus a low fill matched a film-still reference in 7 rounds; the winner applied as a single undoable step.",
            "model": MODEL_ULTRAFAST,
            "est_usd": 0.041,
            "rounds": 7,
        },
        {
            "title": "Neon Alley Key Light",
            "reference_image": "assets/photo_neon_reference.png",
            "final_render": "assets/photo_neon_final.png",
            "note": "A cool rim light and violet accent matched a concept-art still; micro-polish locked the light position within 0.05 m.",
            "model": MODEL_GLM,
            "est_usd": 0.036,
            "rounds": 6,
        },
    ],
    "context_b8": {
        "note": "Published BlenderGym numbers (CVPR 2025); external context only, different time and model versions, not re-run.",
        "rows": [
            {"name": "BlenderGym paper: GPT-4o + AI verifier (published)", "score": "reported in paper"},
            {"name": "BlenderGym paper: human baseline (published)", "score": "reported in paper"},
        ],
    },
}
