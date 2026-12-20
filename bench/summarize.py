"""Build results/summary.json (site/README.md v1) from instances/*.json.

Pure Python (stdlib only). Optional official evaluation scores from
``eval_renders/<dir>/<blender_id>/scores.json`` are matched to systems through
the exported proposal names ``<instance_id>_<system>_selected`` (see
bench/export_metadata.py); without them B1 fields are null.

Usage:
    .venv/bin/python bench/summarize.py bench/results [--eval-dir DIR]
"""

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench.bench_common import RESULTS_SCHEMA_VERSION, atomic_write_json  # noqa: E402

SYSTEM_LABELS = {
    "S0": "Start scene (baseline)",
    "S1": "AI Verifier (BlenderGym default)",
    "S2a": "Deterministic VLM-only",
    "S2b": "Deterministic + Stage-2 Micro-Polish",
    "S3": "Standard speed (60 s race)",
    "S4": "Ultra-fast (60 s race)",
}
from bench.summary_sections import (
    CONTEXT_B8,
    HYPOTHESIS_STATEMENTS,
    build_hypotheses,
    build_misses,
    build_post_freeze_comparison,
    build_post_freeze_race,
    build_ttft_curve,
    load_eval_scores,
)

def load_instances(results_dir: Path) -> List[Dict[str, Any]]:
    instances_dir = results_dir / "instances"
    records = []
    if instances_dir.is_dir():
        for path in sorted(instances_dir.glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(record, dict) and record.get("instance_id"):
                records.append(record)
    return records


def _system_rows(record: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Per-instance ablation rows for every system the record mentions."""
    rows: Dict[str, Dict[str, Any]] = {}
    headline = record.get("system")
    if headline:
        b1 = record.get("b1") or {}
        rows[headline] = {
            "improvement_ratio": record.get("improvement_ratio"),
            "success": record.get("success"),
            "est_usd_total": (record.get("final") or {}).get("est_usd_total"),
            "rounds": (record.get("final") or {}).get("rounds_completed"),
            "b6_heldout": record.get("b6_heldout"),
            "rounds_detail": record.get("rounds") or [],
            "b1": b1,
        }
    for system, row in (record.get("per_system") or {}).items():
        entry = dict(row)
        entry.setdefault("b1", {})
        if system == headline and headline in rows:
            merged = dict(entry)
            merged.update({k: v for k, v in rows[headline].items() if v is not None})
            entry = merged
        rows[system] = entry
    return rows


def _median(values: List[float]) -> Optional[float]:
    return float(statistics.median(values)) if values else None


def _round(value: Optional[float], digits: int = 6) -> Optional[float]:
    return None if value is None else round(float(value), digits)


def _metrics_for_system(
    system: str, records: List[Dict[str, Any]], eval_scores: Dict[str, Dict[str, Any]]
) -> Dict[str, Any]:
    ratios: List[float] = []
    successes: List[bool] = []
    photometrics: List[float] = []
    clips: List[float] = []
    heldout_photometrics: List[float] = []
    heldout_ious: List[float] = []
    usd_total = 0.0
    rounds_median_values: List[float] = []
    prompt_tokens = 0
    cached_tokens = 0
    rounds_total = 0
    invalid_rounds = 0
    model_mix: Dict[str, int] = {}
    race_rounds: List[float] = []
    race_errors: List[float] = []
    for record in records:
        rows = _system_rows(record)
        row = rows.get(system)
        if row is None and system == "S0":
            row = {"improvement_ratio": 1.0, "success": False, "est_usd_total": 0.0}
        if row is None and system not in ("S3", "S4"):
            continue
        row = row or {}
        ratio = row.get("improvement_ratio")
        if ratio is not None:
            ratios.append(float(ratio))
        if row.get("success") is not None:
            successes.append(bool(row["success"]))
        usd_total += float(row.get("est_usd_total") or 0.0)
        b1 = eval_scores.get("%s:%s" % (record["instance_id"], system))
        if b1:
            photometrics.append(b1["photometric"])
            clips.append(b1["clip_similarity"])
        b6 = row.get("b6_heldout")
        if isinstance(b6, dict):
            if b6.get("photometric") is not None:
                heldout_photometrics.append(float(b6["photometric"]))
            if b6.get("silhouette_iou") is not None:
                heldout_ious.append(float(b6["silhouette_iou"]))
        if row.get("rounds") is not None:
            rounds_median_values.append(float(row["rounds"]))
        rounds_detail = row.get("rounds_detail") or []
        telemetry = row.get("telemetry") or {}
        if rounds_detail:
            for round_record in rounds_detail:
                rounds_total += 1
                if int(round_record.get("invalid_json_count") or 0) > 0:
                    invalid_rounds += 1
                prompt_tokens += int(round_record.get("prompt_tokens") or 0)
                cached_tokens += int(round_record.get("cached_tokens") or 0)
                served = round_record.get("served_model")
                if served:
                    model_mix[served] = model_mix.get(served, 0) + 1
        elif telemetry:
            rounds_total += int(telemetry.get("rounds_total") or 0)
            invalid_rounds += int(telemetry.get("invalid_rounds") or 0)
            prompt_tokens += int(telemetry.get("prompt_tokens") or 0)
            cached_tokens += int(telemetry.get("cached_tokens") or 0)
            for served, count in (telemetry.get("model_mix") or {}).items():
                model_mix[served] = model_mix.get(served, 0) + int(count)
        race = record.get("race") or {}
        if system in race and isinstance(race[system], dict):
            race_rounds.append(float(race[system].get("rounds") or 0))
            series = race[system].get("series") or []
            if series:
                race_errors.append(float(series[-1][1]))
    metrics: Dict[str, Any] = {}
    if photometrics:
        metrics["B1_photometric"] = _round(statistics.mean(photometrics))
        metrics["B1_clip"] = _round(statistics.mean(clips))
        metrics["B1_chamfer"] = None
    elif system in ("S1", "S2a", "S2b"):
        metrics["B1_photometric"] = None
        metrics["B1_clip"] = None
        metrics["B1_chamfer"] = None
    if ratios:
        metrics["B2_median_improvement_ratio"] = _round(_median(ratios))
    if successes:
        metrics["B3_success_rate"] = _round(sum(1 for s in successes if s) / len(successes))
    if system in ("S3", "S4"):
        metrics["B5_rounds"] = _round(_median(race_rounds), 3)
        metrics["B5_final_param_error"] = _round(_median(race_errors))
    if heldout_photometrics:
        metrics["B6_heldout_photometric"] = _round(statistics.mean(heldout_photometrics))
    if heldout_ious:
        metrics["B6_silhouette_iou"] = _round(statistics.mean(heldout_ious))
    if system in ("S1", "S2a", "S2b", "S3", "S4"):
        solved = sum(1 for s in successes if s)
        metrics["B7_usd_total"] = _round(usd_total)
        metrics["B7_usd_per_solved_scene"] = _round(usd_total / solved) if solved else None
        metrics["B7_cache_hit_pct"] = (
            _round(100.0 * cached_tokens / prompt_tokens, 3) if prompt_tokens else None
        )
        metrics["B7_invalid_json_rate"] = (
            _round(invalid_rounds / rounds_total) if rounds_total else None
        )
        metrics["B7_rounds_median"] = _round(_median(rounds_median_values), 3)
        metrics["B7_model_mix"] = dict(sorted(model_mix.items()))
    return metrics


P0_FAMILIES = ("placement", "lighting")
BREAKDOWN_SYSTEMS = ("S1", "S2a", "S2b")


def _add_final_param_error(
    system: str, records: List[Dict[str, Any]], metrics: Dict[str, Any]
) -> Dict[str, Any]:
    """Median final B2 parameter error for the S2a/S2b rows (same records)."""
    if system not in ("S2a", "S2b"):
        return metrics
    final_errors = []
    for record in records:
        row = _system_rows(record).get(system)
        if row is None:
            continue
        value = row.get("final_param_error")
        if value is None and record.get("system") == system:
            value = ((record.get("param_errors") or {}).get("final") or {}).get("total")
        if value is not None:
            final_errors.append(float(value))
    if final_errors:
        metrics["B2_median_final_param_error"] = _round(_median(final_errors))
    return metrics


def build_summary(
    records: List[Dict[str, Any]],
    eval_scores: Optional[Dict[str, Dict[str, Any]]] = None,
    run_id: str = "blendloop-eval",
) -> Dict[str, Any]:
    eval_scores = eval_scores or {}
    families: Dict[str, int] = {}
    for record in records:
        family = record.get("task_family") or "unknown"
        families[family] = families.get(family, 0) + 1
    # Headline systems tables stay on the pre-registered P0 set (Placement +
    # Lighting, 30 instances); blend-shape (P1) instances are reported in
    # family_breakdown so published P0 numbers do not drift.
    p0_records = [r for r in records if (r.get("task_family") or "") in P0_FAMILIES]
    if not p0_records:
        p0_records = list(records)
    systems: Dict[str, Dict[str, Any]] = {}
    for system, label in SYSTEM_LABELS.items():
        metrics = _metrics_for_system(system, p0_records, eval_scores)
        if not metrics:
            continue
        systems[system] = {
            "label": label,
            "metrics": _add_final_param_error(system, p0_records, metrics),
        }
    cost_per_solved = [
        {"system": system,
         "usd_per_solved_scene": systems[system]["metrics"].get("B7_usd_per_solved_scene")}
        for system in ("S1", "S2a", "S2b") if system in systems
    ]
    family_breakdown: Dict[str, Dict[str, Any]] = {}
    for family in sorted(families):
        family_records = [r for r in records if (r.get("task_family") or "unknown") == family]
        rows: Dict[str, Any] = {}
        for system in BREAKDOWN_SYSTEMS:
            metrics = _metrics_for_system(system, family_records, eval_scores)
            if metrics:
                rows[system] = _add_final_param_error(system, family_records, metrics)
        if rows:
            family_breakdown[family] = rows
    summary = {
        "results_schema_version": RESULTS_SCHEMA_VERSION,
        "run_id": run_id,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_instances": len(records),
        "families": dict(sorted(families.items())),
        "systems": systems,
        "family_breakdown": family_breakdown,
        "hypotheses": build_hypotheses(systems, len(p0_records)),
        "ttft_curve": build_ttft_curve(p0_records),
        "cost_per_solved": cost_per_solved,
        "misses": build_misses(p0_records),
        "context_b8": CONTEXT_B8,
    }
    post_freeze = build_post_freeze_comparison(records)
    if post_freeze:
        summary["post_freeze_placement"] = post_freeze
    post_freeze_race = build_post_freeze_race(records)
    if post_freeze_race:
        summary["post_freeze_race"] = post_freeze_race
    return summary


def summarize(
    results_dir: Any,
    eval_dir: Optional[Any] = None,
    run_id: Optional[str] = None,
    s1_eval_dir: Optional[Any] = None,
) -> Dict[str, Any]:
    root = Path(results_dir)
    records = load_instances(root)
    eval_scores = load_eval_scores(
        Path(eval_dir) if eval_dir else None,
        records,
        Path(s1_eval_dir) if s1_eval_dir else None,
    )
    summary = build_summary(records, eval_scores, run_id or ("blendloop-" + root.name))
    atomic_write_json(root / "summary.json", summary)
    return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build results/summary.json")
    parser.add_argument("results_dir")
    parser.add_argument("--eval-dir", default=None,
                        help="eval_renders/<output_dir_name> from evaluation.py")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--s1-eval-dir", default=None,
                        help="eval_renders/outputs_s1 from the official S1 evaluation")
    args = parser.parse_args(argv)
    summary = summarize(args.results_dir, args.eval_dir, args.run_id, args.s1_eval_dir)
    print("wrote %s/summary.json (n=%d)" % (args.results_dir, summary["n_instances"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
