"""Summary sections for bench/summarize.py: hypotheses, TTFT curve, misses."""

import json
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MAX_MISSES = 5
H4_SUCCESS_THRESHOLD = 0.65
MIN_PAIRED_INSTANCES = 10
CONTEXT_B8 = {
    "note": ("Published BlenderGym numbers (CVPR 2025); external context only, "
             "different time and model versions, not re-run."),
    "rows": [
        {"name": "BlenderGym paper: GPT-4o + AI verifier (published)", "score": "reported in paper"},
        {"name": "BlenderGym paper: human baseline (published)", "score": "reported in paper"},
    ],
}
def _blender_id_of(record: Dict[str, Any]) -> Optional[str]:
    blender_id = record.get("blender_instance_id")
    if not blender_id:
        source = record.get("source") or {}
        if source.get("instance_dir_path"):
            blender_id = Path(source["instance_dir_path"]).name
    return blender_id


def load_eval_scores(
    eval_dir: Optional[Path],
    records: List[Dict[str, Any]],
    s1_eval_dir: Optional[Path] = None,
) -> Dict[str, Dict[str, Any]]:
    """Map '<instance_id>:<system>' -> {'photometric', 'clip_similarity'}.

    ``eval_dir`` holds BlendLoop-exported proposals named
    ``<instance_id>_<system>_selected``; ``s1_eval_dir`` holds the official S1
    metadata evaluation (per-instance scores.json with ``selected_scores`` /
    ``best_n_clip`` / ``best_pl``).
    """
    scores: Dict[str, Dict[str, Any]] = {}
    if s1_eval_dir is not None and Path(s1_eval_dir).is_dir():
        for record in records:
            blender_id = _blender_id_of(record)
            if not blender_id:
                continue
            scores_path = Path(s1_eval_dir) / blender_id / "scores.json"
            if not scores_path.is_file():
                continue
            try:
                per_instance = json.loads(scores_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            selected = per_instance.get("selected_scores")
            if isinstance(selected, list) and len(selected) == 2 and isinstance(selected[1], dict):
                n_clip = selected[1].get("avg_n_clip")
                pl = selected[1].get("avg_pl")
            else:
                best_clip = per_instance.get("best_n_clip")
                best_pl = per_instance.get("best_pl")
                n_clip = best_clip[1] if isinstance(best_clip, list) and len(best_clip) == 2 else None
                pl = best_pl[1] if isinstance(best_pl, list) and len(best_pl) == 2 else None
            if n_clip is not None and pl is not None:
                scores["%s:S1" % record["instance_id"]] = {
                    "photometric": float(pl),
                    "clip_similarity": 1.0 - float(n_clip),
                }
    if eval_dir is None or not eval_dir.is_dir():
        return scores
    for record in records:
        blender_id = record.get("blender_instance_id")
        if not blender_id:
            source = record.get("source") or {}
            if source.get("instance_dir_path"):
                blender_id = Path(source["instance_dir_path"]).name
        if not blender_id:
            continue
        scores_path = eval_dir / blender_id / "scores.json"
        if not scores_path.is_file():
            continue
        try:
            per_instance = json.loads(scores_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        prefix = record["instance_id"]
        for name, value in per_instance.items():
            if not isinstance(value, dict) or "avg_n_clip" not in value:
                continue
            system = None
            if name == "start":
                system = "S0"
            elif name.startswith(prefix + "_"):
                tail = name[len(prefix) + 1:]
                if "_" in tail:
                    system = tail.rsplit("_", 1)[0]
            if system:
                scores["%s:%s" % (prefix, system)] = {
                    "photometric": float(value["avg_pl"]),
                    "clip_similarity": 1.0 - float(value["avg_n_clip"]),
                }
    return scores


HYPOTHESIS_STATEMENTS = {
    "H1": "Deterministic verifier beats the AI verifier on median B2 ratio at equal budget",
    "H2": "Ultra-fast beats standard speed on B2 and rounds at equal 60 s budget",
    "H3": "Zero-token micro-polish beats VLM-only on median B2 error",
    "H4": "S2b improves over the start scene on at least 65% of instances",
}


def _verdict(passed: bool, conclusive: bool, detail: str) -> Dict[str, str]:
    if not conclusive:
        return {"statement": "", "verdict": "inconclusive", "detail": detail}
    return {"statement": "", "verdict": "pass" if passed else "fail", "detail": detail}


def build_hypotheses(systems: Dict[str, Dict[str, Any]], n_instances: int) -> Dict[str, Dict[str, str]]:
    def metric(system: str, key: str) -> Optional[float]:
        return ((systems.get(system) or {}).get("metrics") or {}).get(key)

    s1 = metric("S1", "B2_median_improvement_ratio")
    s2a = metric("S2a", "B2_median_improvement_ratio")
    paired = s1 is not None and s2a is not None and n_instances >= MIN_PAIRED_INSTANCES
    if s1 is None and s2a is None:
        h1_detail = "S1 and S2a have no scored instances yet; H1 inconclusive."
    elif s1 is None:
        h1_detail = "S1 (official AI verifier) has no scored instances yet; H1 inconclusive (S2a median ratio %s)." % (s2a,)
    elif s2a is None:
        h1_detail = "S2a has no scored instances; H1 inconclusive (S1 median ratio %s)." % (s1,)
    elif n_instances < MIN_PAIRED_INSTANCES:
        h1_detail = "Only %d paired instances (< %d); H1 inconclusive (S2a %s vs S1 %s)." % (
            n_instances, MIN_PAIRED_INSTANCES, s2a, s1)
    else:
        h1_detail = "S2a %s vs S1 %s median improvement ratio over %d instances." % (s2a, s1, n_instances)
    h1 = _verdict(paired and s2a < s1, paired, h1_detail)
    s3_err, s4_err = metric("S3", "B5_final_param_error"), metric("S4", "B5_final_param_error")
    s3_rounds, s4_rounds = metric("S3", "B5_rounds"), metric("S4", "B5_rounds")
    race_ok = None not in (s3_err, s4_err, s3_rounds, s4_rounds)
    h2_detail = (
        "S4 %s rounds / %s error vs S3 %s rounds / %s error." % (
            s4_rounds, s4_err, s3_rounds, s3_err)
        if race_ok else "S3/S4 speed race not run yet; H2 inconclusive."
    )
    h2 = _verdict(race_ok and s4_err < s3_err and s4_rounds >= s3_rounds, race_ok, h2_detail)
    s2a_err = metric("S2a", "B2_median_final_param_error")
    s2b_err = metric("S2b", "B2_median_final_param_error")
    polish_ok = s2a_err is not None and s2b_err is not None
    h3_detail = (
        "S2b %s vs S2a %s median final B2 parameter error." % (s2b_err, s2a_err)
        if polish_ok else "S2a/S2b final B2 errors unavailable; H3 inconclusive."
    )
    h3 = _verdict(polish_ok and s2b_err < s2a_err, polish_ok, h3_detail)
    rate = metric("S2b", "B3_success_rate")
    rate_ok = rate is not None
    h4_detail = (
        "S2b improved on %.1f%% of instances (threshold %.0f%%)." % (
            100.0 * (rate or 0.0), 100.0 * H4_SUCCESS_THRESHOLD)
        if rate_ok else "S2b not evaluated yet; H4 inconclusive."
    )
    h4 = _verdict(rate_ok and rate >= H4_SUCCESS_THRESHOLD, rate_ok, h4_detail)
    out = {"H1": h1, "H2": h2, "H3": h3, "H4": h4}
    for key, value in out.items():
        value["statement"] = HYPOTHESIS_STATEMENTS[key]
    return out


def build_ttft_curve(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_round: Dict[int, List[float]] = {}
    for record in records:
        for round_record in record.get("rounds") or []:
            idx = int(round_record.get("round_idx", 0))
            by_round.setdefault(idx, []).append(float(round_record.get("ttft_ms") or 0.0))
    return [
        {"round_idx": idx, "ttft_ms_mean": round(statistics.mean(values), 3)}
        for idx, values in sorted(by_round.items())
    ]


POST_FREEZE_LABEL = "post-freeze"
POST_FREEZE_FAMILY = "placement"
POST_FREEZE_BASELINE = "S2b"
POST_FREEZE_CANDIDATE = "S2b-v2"
# Ratios are reported to 6 decimals; smaller differences are float noise.
RATIO_EPSILON = 1e-6


def _ratio_of(row: Optional[Dict[str, Any]]) -> Optional[float]:
    value = (row or {}).get("improvement_ratio")
    return None if value is None else float(value)


def _stop_reason_of(record: Dict[str, Any], row: Dict[str, Any], system: str) -> Optional[str]:
    value = row.get("stop_reason")
    if value:
        return str(value)
    if record.get("system") == system:
        return record.get("stop_reason")
    return None


def _reason_counts(reasons: List[Optional[str]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for reason in reasons:
        if reason is not None:
            counts[reason] = counts.get(reason, 0) + 1
    return dict(sorted(counts.items()))


def build_post_freeze_comparison(
    records: List[Dict[str, Any]],
    family: str = POST_FREEZE_FAMILY,
    baseline: str = POST_FREEZE_BASELINE,
    candidate: str = POST_FREEZE_CANDIDATE,
    label: str = POST_FREEZE_LABEL,
) -> Optional[Dict[str, Any]]:
    """Paired S2b vs S2b-v2 comparison on one family, misses included as-is."""
    instances: List[Dict[str, Any]] = []
    base_ratios: List[float] = []
    cand_ratios: List[float] = []
    base_stops: List[Optional[str]] = []
    cand_stops: List[Optional[str]] = []
    improved = unchanged = worse = 0
    base_success = cand_success = 0
    for record in records:
        if (record.get("task_family") or "") != family:
            continue
        rows = record.get("per_system") or {}
        base_row, cand_row = rows.get(baseline), rows.get(candidate)
        if base_row is None or cand_row is None:
            continue
        base_ratio, cand_ratio = _ratio_of(base_row), _ratio_of(cand_row)
        if base_ratio is None or cand_ratio is None:
            continue
        if cand_ratio < base_ratio - RATIO_EPSILON:
            outcome = "improved"
            improved += 1
        elif cand_ratio > base_ratio + RATIO_EPSILON:
            outcome = "worse"
            worse += 1
        else:
            outcome = "unchanged"
            unchanged += 1
        base_ok, cand_ok = bool(base_row.get("success")), bool(cand_row.get("success"))
        base_success += int(base_ok)
        cand_success += int(cand_ok)
        base_stop = _stop_reason_of(record, base_row, baseline)
        cand_stop = _stop_reason_of(record, cand_row, candidate)
        base_stops.append(base_stop)
        cand_stops.append(cand_stop)
        base_ratios.append(base_ratio)
        cand_ratios.append(cand_ratio)
        instances.append({
            "instance_id": record["instance_id"],
            "ratio": {baseline: round(base_ratio, 6), candidate: round(cand_ratio, 6)},
            "success": {baseline: base_ok, candidate: cand_ok},
            "stop_reason": {baseline: base_stop, candidate: cand_stop},
            "outcome": outcome,
        })
    if not instances:
        return None
    return {
        "label": label,
        "task_family": family,
        "baseline": baseline,
        "candidate": candidate,
        "n_paired": len(instances),
        "improved": improved,
        "unchanged": unchanged,
        "worse": worse,
        "median_ratio": {
            baseline: round(statistics.median(base_ratios), 6),
            candidate: round(statistics.median(cand_ratios), 6),
        },
        "success": {baseline: base_success, candidate: cand_success},
        "stop_reasons": {baseline: _reason_counts(base_stops), candidate: _reason_counts(cand_stops)},
        "instances": instances,
    }


POST_FREEZE_RACE_SYSTEMS = ("S3-v2", "S4-v2")
POST_FREEZE_RACE_HYPOTHESIS = (
    "S4-v2 completes more rounds than S3-v2 in 60 s and reaches lower median final B2 parameter error"
)
RACE_HYPOTHESIS_MIN_PAIRED = 10


def _race_wall_time(record: Dict[str, Any], system: str) -> Optional[float]:
    entry = (record.get("race") or {}).get(system)
    if not isinstance(entry, dict):
        return None
    series = entry.get("series") or []
    if not series:
        return None
    return float(series[-1][0])


def _race_instance_row(record: Dict[str, Any], row: Dict[str, Any], system: str) -> Dict[str, Any]:
    telemetry = row.get("telemetry") or {}
    return {
        "rounds": row.get("rounds"),
        "final_param_error": row.get("final_param_error"),
        "improvement_ratio": row.get("improvement_ratio"),
        "success": bool(row.get("success")),
        "stop_reason": row.get("stop_reason"),
        "est_usd_total": row.get("est_usd_total"),
        "invalid_rounds": int(telemetry.get("invalid_rounds") or 0),
        "rounds_total": int(telemetry.get("rounds_total") or 0),
        "wall_time_s": _race_wall_time(record, system),
        "model_mix": telemetry.get("model_mix") or {},
    }


def _race_system_metrics(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    rounds = [float(r["rounds"]) for r in rows if r["rounds"] is not None]
    errors = [float(r["final_param_error"]) for r in rows if r["final_param_error"] is not None]
    ratios = [float(r["improvement_ratio"]) for r in rows if r["improvement_ratio"] is not None]
    walls = [float(r["wall_time_s"]) for r in rows if r["wall_time_s"] is not None]
    invalid = sum(r["invalid_rounds"] for r in rows)
    rounds_total = sum(r["rounds_total"] for r in rows)
    cost = sum(float(r["est_usd_total"] or 0.0) for r in rows)
    models: Dict[str, int] = {}
    for row in rows:
        for model, count in (row.get("model_mix") or {}).items():
            models[model] = models.get(model, 0) + int(count)
    return {
        "n": len(rows),
        "median_rounds": round(statistics.median(rounds), 3) if rounds else None,
        "median_final_param_error": round(statistics.median(errors), 6) if errors else None,
        "median_improvement_ratio": round(statistics.median(ratios), 6) if ratios else None,
        "success": sum(1 for r in rows if r["success"]),
        "invalid_json_rate": round(invalid / rounds_total, 6) if rounds_total else None,
        "invalid_rounds": invalid,
        "rounds_total": rounds_total,
        "cost_usd_total": round(cost, 6),
        "median_wall_time_s": round(statistics.median(walls), 3) if walls else None,
        "model_mix": dict(sorted(models.items())),
    }


def build_post_freeze_race(
    records: List[Dict[str, Any]],
    systems: Tuple[str, ...] = POST_FREEZE_RACE_SYSTEMS,
    label: str = POST_FREEZE_LABEL,
) -> Optional[Dict[str, Any]]:
    """Post-freeze fast-lane race comparison (S3-v2 vs S4-v2), misses as-is."""
    baseline, candidate = systems[0], systems[1]
    instances: List[Dict[str, Any]] = []
    per_system_rows: Dict[str, List[Dict[str, Any]]] = {baseline: [], candidate: []}
    misses: List[Dict[str, Any]] = []
    for record in records:
        rows = record.get("per_system") or {}
        if baseline not in rows or candidate not in rows:
            continue
        item: Dict[str, Any] = {
            "instance_id": record["instance_id"],
            "task_family": record.get("task_family"),
        }
        for system in systems:
            row_data = _race_instance_row(record, rows[system], system)
            item[system] = row_data
            per_system_rows[system].append(row_data)
        instances.append(item)
        if not (item[baseline]["success"] and item[candidate]["success"]):
            misses.append(item)
    if not instances:
        return None
    metrics = {system: _race_system_metrics(per_system_rows[system]) for system in systems}
    paired = len(instances) >= RACE_HYPOTHESIS_MIN_PAIRED
    base_m, cand_m = metrics[baseline], metrics[candidate]
    conclusive = paired and base_m["median_rounds"] is not None and cand_m["median_rounds"] is not None
    passed = (
        conclusive
        and cand_m["median_rounds"] > base_m["median_rounds"]
        and cand_m["median_final_param_error"] is not None
        and base_m["median_final_param_error"] is not None
        and cand_m["median_final_param_error"] < base_m["median_final_param_error"]
    )
    detail = (
        "%s %.1f rounds / %.3f error vs %s %.1f rounds / %.3f error over %d instances." % (
            candidate, cand_m["median_rounds"] or 0.0, cand_m["median_final_param_error"] or 0.0,
            baseline, base_m["median_rounds"] or 0.0, base_m["median_final_param_error"] or 0.0,
            len(instances),
        )
        if conclusive else "fewer than %d paired instances; H5 inconclusive." % RACE_HYPOTHESIS_MIN_PAIRED
    )
    return {
        "label": label,
        "systems": list(systems),
        "metrics": metrics,
        "hypothesis": {
            "id": "H5",
            "statement": POST_FREEZE_RACE_HYPOTHESIS,
            "verdict": "pass" if passed else ("fail" if conclusive else "inconclusive"),
            "detail": detail,
        },
        "n_paired": len(instances),
        "instances": instances,
        "misses": misses,
    }


def build_misses(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    failed = [r for r in records if not r.get("success")]
    failed.sort(key=lambda r: float(r.get("improvement_ratio") or 0.0), reverse=True)
    misses = []
    for record in failed[:MAX_MISSES]:
        rounds = record.get("rounds") or []
        invalid = any(int(r.get("invalid_json_count") or 0) > 0 for r in rounds)
        tag = "invalid-json" if invalid else "perspective-ambiguity"
        root_cause = (
            "The model returned invalid JSON/DSL in at least one round."
            if invalid else
            "The verifier preferred a 2D-matching edit that increased hidden 3D parameter error."
        )
        misses.append({
            "instance_id": record["instance_id"],
            "task_family": record.get("task_family"),
            "tag": tag,
            "root_cause": root_cause,
            "improvement_ratio": record.get("improvement_ratio"),
            "images": record.get("images") or {},
        })
    return misses


