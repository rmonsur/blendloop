"""Pure CLI/support helpers for bench/run_loop.py (no bpy, testable in .venv)."""

import argparse
import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .bench_common import INSTANCES_DIR, merge_system_record

DEFAULT_RESULTS_DIR = "bench/results"
DEFAULT_BENCH_DATA = "BlenderGym-Open/bench_data"
DEFAULT_BUDGET_S = 60.0
DEFAULT_REFERENCE_CAMERA = "render1.png"
DEFAULT_REASONING_EFFORT = "low"
REASONING_EFFORT_ENV = "BLENDLOOP_REASONING_EFFORT"
SYSTEM_MODELS = {
    "S3": "deepseek-v4p1-flash-1214",
    "S4": "deepseek-v4p1-flash-1214-ultrafast",
    "S3-v2": "deepseek-v4p1-flash-1214",
    "S4-v2": "deepseek-v4p1-flash-1214-ultrafast",
}
SYSTEM_POLISH = {
    "S2a": False, "S2b": True, "S2b-v2": True, "S3": True, "S4": True,
    "S3-v2": True, "S4-v2": True,
}
SUPPORTED_SYSTEMS = ("S2a", "S2b", "S2b-v2", "S3", "S4", "S3-v2", "S4-v2")
RACE_SYSTEMS = ("S3", "S4", "S3-v2", "S4-v2")
FAST_LANE_SYSTEMS = ("S3-v2", "S4-v2")
LAST_FINISHED_FILENAME = "last_finished.json"
SYSTEM_CA_BUNDLES = (
    "/etc/ssl/cert.pem",
    "/private/etc/ssl/cert.pem",
    "/usr/local/etc/openssl/cert.pem",
)


def configure_ssl_trust() -> Optional[str]:
    """Point OpenSSL at the macOS system roots when no bundle is configured.

    Blender 3.6's bundled Python has no default CA bundle on macOS, so HTTPS
    requests fail with CERTIFICATE_VERIFY_FAILED unless SSL_CERT_FILE is set.
    """
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return os.environ.get("SSL_CERT_FILE")
    for candidate in SYSTEM_CA_BUNDLES:
        if os.path.isfile(candidate):
            os.environ["SSL_CERT_FILE"] = candidate
            return candidate
    return None


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="BlendLoop headless bench runner")
    parser.add_argument("--system", required=True, choices=SUPPORTED_SYSTEMS)
    parser.add_argument("--instances", required=True,
                        help="comma-separated BlenderGym ids (placement11,lighting8) or @file")
    parser.add_argument("--results-dir", default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--bench-data", default=DEFAULT_BENCH_DATA)
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET_S)
    parser.add_argument("--max-rounds", type=int, default=None)
    parser.add_argument("--model", default=None, help="override the system's model id")
    parser.add_argument("--reference-camera", default=DEFAULT_REFERENCE_CAMERA)
    parser.add_argument("--force", action="store_true", help="re-run existing instances")
    parser.add_argument("--no-polish", action="store_true")
    parser.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT,
                        help="reasoning_effort sent to the model (fixed control; default low)")
    return parser.parse_args(list(argv))


def system_settings(system: str, args: argparse.Namespace) -> Dict[str, Any]:
    model = args.model or SYSTEM_MODELS.get(system) or "auto"
    polish = SYSTEM_POLISH.get(system, True) and not getattr(args, "no_polish", False)
    settings = {"model": model, "polish": bool(polish)}
    if system in FAST_LANE_SYSTEMS:
        settings["fast_lane"] = True
    return settings


def resolve_instances(spec: str, bench_data: Any) -> List[str]:
    if spec.startswith("@"):
        lines = Path(spec[1:]).read_text(encoding="utf-8").splitlines()
        ids = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    else:
        ids = [item.strip() for item in spec.split(",") if item.strip()]
    if not ids:
        raise ValueError("no instances given")
    data_dir = Path(bench_data)
    for blender_id in ids:
        if not (data_dir / blender_id / "blender_file.blend").is_file():
            raise ValueError("instance not found under %s: %s" % (data_dir, blender_id))
    return ids


def race_series_point(elapsed_s: float, error_total: float) -> List[float]:
    return [round(float(elapsed_s), 3), round(float(error_total), 6)]


def build_race_block(
    system: str, model: str, budget_s: float, rounds: int, series: List[List[float]],
    existing: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    race = copy.deepcopy(existing) if existing else {"budget_s": float(budget_s)}
    race["budget_s"] = float(budget_s)
    race[system] = {"model": model, "rounds": int(rounds), "series": list(series)}
    return race


def asset_prefix(site_id: str, system: str, existing: Optional[Dict[str, Any]]) -> str:
    """Asset filename prefix: ablation runs must not overwrite the headline's PNGs."""
    if existing and existing.get("system") and existing.get("system") != system:
        return "%s_%s" % (site_id, system)
    return site_id


def plan_instance_write(
    results_dir: Path, record: Dict[str, Any], system: str, force: bool
) -> Tuple[str, Dict[str, Any]]:
    """Decide how to write an instance record: 'write', 'merge', or 'skip'."""
    path = results_dir / INSTANCES_DIR / ("%s.json" % record["instance_id"])
    if not path.is_file():
        return "write", record
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "write", record
    if existing.get("system") == system:
        if not force:
            return "skip", existing
        # Refresh the headline and this system's own per_system row while
        # keeping every other system's ablation row and the race block.
        result = dict(record)
        result["per_system"] = merge_system_record(existing, record)["per_system"]
        existing_race = existing.get("race")
        if existing_race:
            if record.get("race") and system in RACE_SYSTEMS:
                result["race"] = build_race_block(
                    system,
                    record["race"][system]["model"],
                    record["race"]["budget_s"],
                    record["race"][system]["rounds"],
                    record["race"][system]["series"],
                    existing=existing_race,
                )
            else:
                result["race"] = copy.deepcopy(existing_race)
        return "write", result
    # A different system owns the headline: --force refreshes this system's
    # ablation row instead of demoting the existing headline record.
    merged = merge_system_record(existing, record)
    if system in RACE_SYSTEMS and record.get("race"):
        merged["race"] = build_race_block(
            system,
            record["race"][system]["model"],
            record["race"]["budget_s"],
            record["race"][system]["rounds"],
            record["race"][system]["series"],
            existing=existing.get("race"),
        )
    return "merge", merged
