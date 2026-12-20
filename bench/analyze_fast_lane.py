"""Analysis-only: explain the fast-lane invalid-round rate and cost from committed results.

Reads only the committed bench/results/instances/*.json rows (30 pre-registered
P0 instances). Makes no API calls and no new runs. Where the committed rows do
not record a requested breakdown (per-round parse/validation/API error detail),
the report says so instead of guessing.

Usage: .venv/bin/python bench/analyze_fast_lane.py
"""

import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path(__file__).resolve().parents[1]
INSTANCES_DIR = REPO / "bench" / "results" / "instances"
P0_FAMILIES = ("placement", "lighting")
K_CANDIDATES = 4
sys.path.insert(0, str(REPO / "addon"))
from blendloop.fireworks_telemetry import PRICING_STANDARD, PRICING_ULTRAFAST  # noqa: E402

PRICING = {"S2b": PRICING_ULTRAFAST, "S4-v2": PRICING_ULTRAFAST, "S3-v2": PRICING_STANDARD}


def load_records() -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for path in sorted(INSTANCES_DIR.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("task_family") in P0_FAMILIES:
            records.append(record)
    return records


def _median(values: List[float]) -> Optional[float]:
    return round(statistics.median(values), 3) if values else None


def _pct(numerator: float, denominator: float) -> Optional[float]:
    return round(100.0 * numerator / denominator, 2) if denominator else None


def s2b_round_stats(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    rounds: List[Dict[str, Any]] = []
    for record in records:
        if record.get("system") != "S2b":
            continue
        rounds.extend(record.get("rounds") or [])
    invalid_counts = [int(r.get("invalid_json_count") or 0) for r in rounds]
    invalid_rounds = sum(1 for count in invalid_counts if count > 0)
    prompt = sum(int(r.get("prompt_tokens") or 0) for r in rounds)
    cached = sum(int(r.get("cached_tokens") or 0) for r in rounds)
    completion = sum(int(r.get("completion_tokens") or 0) for r in rounds)
    prompt_per_round = [float(r.get("prompt_tokens") or 0) for r in rounds]
    cache_per_round = [float(r.get("cache_hit_pct") or 0) for r in rounds]
    cost = sum(float((record.get("final") or {}).get("est_usd_total") or 0.0) for record in records
               if record.get("system") == "S2b")
    return {
        "rounds_total": len(rounds),
        "invalid_rounds": invalid_rounds,
        "invalid_round_rate_pct": _pct(invalid_rounds, len(rounds)),
        "invalid_count_distribution": dict(sorted(Counter(invalid_counts).items())),
        "invalid_candidate_slots": sum(invalid_counts),
        "invalid_candidate_slot_rate_pct": _pct(sum(invalid_counts), len(rounds) * K_CANDIDATES),
        "prompt_tokens_total": prompt,
        "cached_tokens_total": cached,
        "completion_tokens_total": completion,
        "cache_hit_pooled_pct": _pct(cached, prompt),
        "cache_hit_median_round_pct": _median(cache_per_round),
        "prompt_tokens_median_round": _median(prompt_per_round),
        "prompt_tokens_pooled_per_round": round(prompt / len(rounds), 1) if rounds else None,
        "cost_usd_total": round(cost, 4),
        "round_records_committed": True,
    }


def fast_system_stats(records: List[Dict[str, Any]], system: str) -> Dict[str, Any]:
    rows = []
    for record in records:
        row = (record.get("per_system") or {}).get(system)
        if row is not None:
            rows.append((record, row))
    telemetry = [row.get("telemetry") or {} for _, row in rows]
    rounds = sum(int(t.get("rounds_total") or 0) for t in telemetry)
    invalid_rounds = sum(int(t.get("invalid_rounds") or 0) for t in telemetry)
    prompt = sum(int(t.get("prompt_tokens") or 0) for t in telemetry)
    cached = sum(int(t.get("cached_tokens") or 0) for t in telemetry)
    cost = sum(float(row.get("est_usd_total") or 0.0) for _, row in rows)
    per_instance_prompt = [
        float(t.get("prompt_tokens") or 0) / int(t.get("rounds_total") or 1)
        for t in telemetry if int(t.get("rounds_total") or 0) > 0
    ]
    per_instance_cache = [
        100.0 * float(t.get("cached_tokens") or 0) / int(t.get("prompt_tokens") or 1)
        for t in telemetry if int(t.get("prompt_tokens") or 0) > 0
    ]
    instance_rounds = [int(t.get("rounds_total") or 0) for t in telemetry]
    stop_reasons = Counter(str(row.get("stop_reason")) for _, row in rows)
    family: Dict[str, Any] = {}
    for family_name in P0_FAMILIES:
        fam_rows = [(r, row) for r, row in rows if r.get("task_family") == family_name]
        fam_rounds = sum(int((row.get("telemetry") or {}).get("rounds_total") or 0) for _, row in fam_rows)
        fam_invalid = sum(int((row.get("telemetry") or {}).get("invalid_rounds") or 0) for _, row in fam_rows)
        fam_prompt = sum(int((row.get("telemetry") or {}).get("prompt_tokens") or 0) for _, row in fam_rows)
        fam_cached = sum(int((row.get("telemetry") or {}).get("cached_tokens") or 0) for _, row in fam_rows)
        family[family_name] = {
            "n": len(fam_rows),
            "rounds_total": fam_rounds,
            "invalid_rounds": fam_invalid,
            "invalid_round_rate_pct": _pct(fam_invalid, fam_rounds),
            "prompt_tokens_per_round": round(fam_prompt / fam_rounds, 1) if fam_rounds else None,
            "cache_hit_pooled_pct": _pct(fam_cached, fam_prompt),
        }
    round_rate = (invalid_rounds / rounds) if rounds else 0.0
    return {
        "n_instances": len(rows),
        "rounds_total": rounds,
        "invalid_rounds": invalid_rounds,
        "invalid_round_rate_pct": _pct(invalid_rounds, rounds),
        "median_rounds_per_instance": _median(instance_rounds),
        "prompt_tokens_total": prompt,
        "cached_tokens_total": cached,
        "cache_hit_pooled_pct": _pct(cached, prompt),
        "cache_hit_median_instance_pct": _median(per_instance_cache),
        "prompt_tokens_median_instance_per_round": _median(per_instance_prompt),
        "prompt_tokens_pooled_per_round": round(prompt / rounds, 1) if rounds else None,
        "requests_per_round": K_CANDIDATES,
        "cost_usd_total": round(cost, 4),
        "cost_usd_per_instance_median": _median([float(row.get("est_usd_total") or 0.0) for _, row in rows]),
        "cost_usd_per_round": round(cost / rounds, 4) if rounds else None,
        "stop_reasons": dict(sorted(stop_reasons.items())),
        "family": family,
        "estimated_candidate_invalid_rate_pct_if_independent": (
            round(100.0 * (1.0 - (1.0 - round_rate) ** (1.0 / K_CANDIDATES)), 2) if rounds else None
        ),
        "round_rate_if_per_request_rate_equalled_s2b_slot_rate_pct": None,
        "round_records_committed": False,
        "telemetry_keys_committed": sorted({key for t in telemetry for key in t}),
    }


def report(records: List[Dict[str, Any]]) -> None:
    s2b = s2b_round_stats(records)
    s3v2 = fast_system_stats(records, "S3-v2")
    s4v2 = fast_system_stats(records, "S4-v2")
    print("Fast-lane analysis (committed bench/results/instances only, %d P0 instances)\n" % len(records))
    print("1) Invalid-round rate (round = invalid when any candidate in that round has invalid_json_count > 0)")
    print("   Note: the combined count covers BOTH JSON parse failures and DSL validation failures;")
    print("   API errors abort an instance and are not stored per round.")
    for name, stats in (("S2b", s2b), ("S3-v2", s3v2), ("S4-v2", s4v2)):
        print("   %-6s rounds=%-4d invalid_rounds=%-4d invalid_round_rate=%s%% stop_reasons=%s" % (
            name, stats["rounds_total"], stats["invalid_rounds"],
            stats["invalid_round_rate_pct"], stats.get("stop_reasons", "n/a (headline rows)"),
        ))
    print("   S2b invalid_json_count distribution per round: %s" % s2b["invalid_count_distribution"])
    print("   S2b invalid_json_count sum / (4 slots * rounds) = %s%% (candidate-slot view)" % (
        s2b["invalid_candidate_slot_rate_pct"],))
    s2b_slot = (s2b["invalid_candidate_slot_rate_pct"] or 0.0) / 100.0
    expected_round_rate = round(100.0 * (1.0 - (1.0 - s2b_slot) ** K_CANDIDATES), 2)
    print("   S3-v2 estimated per-request invalid rate if 4 requests are independent: %s%%" % (
        s3v2["estimated_candidate_invalid_rate_pct_if_independent"],))
    print("   S4-v2 estimated per-request invalid rate if 4 requests are independent: %s%%" % (
        s4v2["estimated_candidate_invalid_rate_pct_if_independent"],))
    print("   If S4-v2's per-request invalid rate equalled S2b's candidate-slot rate (%s%%)," % (
        s2b["invalid_candidate_slot_rate_pct"],))
    print("   the 4-request round rate would be %s%% (observed %s%%)." % (
        expected_round_rate, s4v2["invalid_round_rate_pct"]))
    print("   Per family:")
    for name, stats in (("S3-v2", s3v2), ("S4-v2", s4v2)):
        for family_name, fam in stats["family"].items():
            print("     %-6s %-9s n=%-2d rounds=%-3d invalid=%s%%" % (
                name, family_name, fam["n"], fam["rounds_total"], fam["invalid_round_rate_pct"]))

    print("\n2) Requested invalid-round split (a) JSON parse, (b) DSL validation by reason, (c) API errors")
    print("   UNAVAILABLE from committed data:")
    print("   - S3-v2 / S4-v2 committed rows store only per_system[*].telemetry keys: %s" % (
        ", ".join(s4v2["telemetry_keys_committed"]),))
    print("     There are no per-round records, no parse_error flag, no validation error reasons, and")
    print("     no structured_output flag in the committed rows (round records are only saved for the")
    print("     headline S2b run). API errors are not recorded per round; all 30 rows completed.")
    print("   - S2b committed headline rounds store only the combined invalid_json_count per round")
    print("     (no parse-vs-validation or validation-reason breakdown).")
    print("   - Therefore (a), (b) by reason, and (c) cannot be computed from committed files;")
    print("     any split would require re-running or logging the dropped round details.")

    print("\n3) Prompt tokens and cache hit per round (cost explanation)")
    for name, stats in (("S2b", s2b), ("S3-v2", s3v2), ("S4-v2", s4v2)):
        if name == "S2b":
            print("   S2b    rounds=%d prompt_total=%d prompt/round median=%s pooled=%s cache_hit=%s%% cost=$%.4f" % (
                stats["rounds_total"], stats["prompt_tokens_total"],
                stats["prompt_tokens_median_round"], stats["prompt_tokens_pooled_per_round"],
                stats["cache_hit_pooled_pct"], stats["cost_usd_total"],
            ))
        else:
            print("   %-6s rounds=%d prompt_total=%d prompt/round median=%s pooled=%s cache_hit=%s%% cost=$%.4f ($%.4f/round)" % (
                name, stats["rounds_total"], stats["prompt_tokens_total"],
                stats["prompt_tokens_median_instance_per_round"],
                stats["prompt_tokens_pooled_per_round"], stats["cache_hit_pooled_pct"],
                stats["cost_usd_total"], stats["cost_usd_per_round"] or 0.0,
            ))
    print("   S4-v2 / S2b cost ratio: %.2fx; S4-v2 / S3-v2 cost ratio: %.2fx" % (
        s4v2["cost_usd_total"] / s2b["cost_usd_total"] if s2b["cost_usd_total"] else 0.0,
        s4v2["cost_usd_total"] / s3v2["cost_usd_total"] if s3v2["cost_usd_total"] else 0.0,
    ))
    print("   Prompt-token ratio S4-v2 / S2b: %.2fx; rounds ratio: %.2fx" % (
        s4v2["prompt_tokens_total"] / s2b["prompt_tokens_total"] if s2b["prompt_tokens_total"] else 0.0,
        s4v2["rounds_total"] / s2b["rounds_total"] if s2b["rounds_total"] else 0.0,
    ))
    print("   S2b completion tokens total: %d; S4-v2 completion tokens are not recorded in committed telemetry." % (
        s2b["completion_tokens_total"],))
    print("   Prompt-side vs implied output cost (output tokens implied from cost minus prompt cost):")
    for name, stats in (("S2b", s2b), ("S3-v2", s3v2), ("S4-v2", s4v2)):
        input_rate, cached_rate, output_rate = PRICING[name]
        uncached = stats["prompt_tokens_total"] - stats["cached_tokens_total"]
        prompt_cost = (uncached * input_rate + stats["cached_tokens_total"] * cached_rate) / 1e6
        implied_output_cost = stats["cost_usd_total"] - prompt_cost
        implied_completion = implied_output_cost * 1e6 / output_rate
        per_round = implied_completion / stats["rounds_total"] if stats["rounds_total"] else 0.0
        print("     %-6s prompt_cost=$%.3f implied_output_cost=$%.3f implied_completion_tokens=%.0f (%.0f/round)" % (
            name, prompt_cost, implied_output_cost, implied_completion, per_round))


def main() -> int:
    report(load_records())
    return 0


if __name__ == "__main__":
    sys.exit(main())
