"""Reproduce BlendLoop's committed results in one command.

Default mode (no API key, under a minute):
  1. verify demo/voxel_diorama/locked/goals/LOCK.json hashes;
  2. re-run locked/score.py on locked/out and locked/out-post-freeze in a temp
     copy and diff every result.json / summary.json against the committed files;
  3. re-run bench/summarize.py on a temp copy of bench/results/instances and
     diff the headline numbers against bench/results/summary.json.

Live mode (needs BLENDLOOP_FW_KEY in the environment; never printed):
  --live variant_04  renders the locked reference, runs the loop and scores one
  variant into a temp directory.

Usage:
    .venv/bin/python scripts/reproduce.py [--live variant_04] [--keep-temp]
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[1]
LOCKED_DIR = REPO / "demo" / "voxel_diorama" / "locked"
OUT_DIRS = ("out", "out-post-freeze")
RESULTS_DIR = REPO / "bench" / "results"
EVAL_DIRS = (
    REPO / "BlenderGym-Open" / "eval_renders" / "blendloop_results",
    REPO / "BlenderGym-Open" / "eval_renders" / "outputs_s1",
)
B1_KEYS = ("B1_photometric", "B1_clip", "B1_chamfer")
LOCKED_FILES = (
    "reference_meta.json", "start_state.json", "final_state.json", "loop.json", "result.json",
)
IGNORED_SUMMARY_KEYS = ("generated_utc",)
VARIANT_ID_PATTERN = re.compile(r"^variant_\d+$")


def _inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _trusted_variant_ids() -> List[str]:
    lock = _load(LOCKED_DIR / "goals" / "LOCK.json")
    return sorted(vid for vid in lock.get("variants", {}) if VARIANT_ID_PATTERN.fullmatch(str(vid)))


def _python() -> str:
    venv = REPO / ".venv" / "bin" / "python"
    return str(venv) if venv.is_file() else sys.executable


def _load(path: Path) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _run(command: List[str], cwd: Path = REPO) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=str(cwd), capture_output=True, text=True)


def _report(rows: List[Tuple[bool, str, str, float]]) -> int:
    failures = 0
    for ok, name, detail, seconds in rows:
        if not ok:
            failures += 1
        status = "PASS" if ok else "FAIL"
        suffix = "  (%s, %.2fs)" % (detail, seconds) if detail else "  (%.2fs)" % seconds
        print("[%s] %s%s" % (status, name, suffix))
    total = sum(row[3] for row in rows)
    print("total: %s %d/%d checks in %.2fs" % (
        "PASS" if failures == 0 else "FAIL", len(rows) - failures, len(rows), total
    ))
    return 0 if failures == 0 else 1


def check_lock() -> Tuple[bool, str, str, float]:
    started = time.perf_counter()
    result = _run([_python(), str(LOCKED_DIR / "make_goals.py"), "--check"])
    output = (result.stdout + result.stderr).strip()
    ok = result.returncode == 0 and "OK: all goal files match LOCK.json" in output
    detail = output.splitlines()[-1] if output else "no output"
    return ok, "Voxel goal hashes match LOCK.json", detail, time.perf_counter() - started


def _copy_variant_files(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name in LOCKED_FILES:
        path = source / name
        if path.is_file():
            shutil.copyfile(path, target / name)


def check_rescore(out_name: str) -> Tuple[bool, str, str, float]:
    started = time.perf_counter()
    source_root = LOCKED_DIR / out_name
    committed_summary = source_root / "summary.json"
    if not committed_summary.is_file():
        return False, "Re-score %s matches committed result.json" % out_name, "summary.json missing", 0.0
    committed = _load(committed_summary)
    trusted = set(_trusted_variant_ids())
    variant_ids = sorted(
        str(row.get("variant")) for row in committed.get("variants", [])
        if VARIANT_ID_PATTERN.fullmatch(str(row.get("variant"))) and row.get("variant") in trusted
    )
    with tempfile.TemporaryDirectory(prefix="blendloop_rescore_") as temp:
        temp_root = Path(temp)
        for variant_id in variant_ids:
            variant_source = source_root / variant_id
            target = temp_root / variant_id
            if variant_source.is_dir() and _inside(variant_source, source_root) and _inside(target, temp_root):
                _copy_variant_files(variant_source, target)
        result = _run([_python(), str(LOCKED_DIR / "score.py"), "--out", str(temp_root)])
        if result.returncode != 0:
            return (False, "Re-score %s matches committed result.json" % out_name,
                    (result.stderr or result.stdout).strip()[-160:], time.perf_counter() - started)
        mismatches: List[str] = []
        checked = 0
        for variant_id in variant_ids:
            generated = temp_root / variant_id / "result.json"
            expected = source_root / variant_id / "result.json"
            if not (_inside(generated, temp_root) and _inside(expected, source_root)):
                mismatches.append("%s: path outside results root" % variant_id)
                continue
            if not generated.is_file() or not expected.is_file():
                mismatches.append("%s: missing result.json" % variant_id)
                continue
            checked += 1
            if _load(generated) != _load(expected):
                mismatches.append(variant_id)
        generated_summary = temp_root / "summary.json"
        if generated_summary.is_file() and _load(generated_summary) != committed:
            mismatches.append("summary.json")
        ok = checked == len(variant_ids) and not mismatches
        detail = "%d/%d variants match" % (checked, len(variant_ids))
        if mismatches:
            detail += "; mismatch: " + ", ".join(mismatches)
        return ok, "Re-score %s matches committed result.json" % out_name, detail, time.perf_counter() - started


def _strip_b1(summary: Dict[str, Any]) -> Dict[str, Any]:
    stripped = json.loads(json.dumps(summary))
    for system in (stripped.get("systems") or {}).values():
        for key in B1_KEYS:
            (system.get("metrics") or {}).pop(key, None)
    for family in (stripped.get("family_breakdown") or {}).values():
        for system in family.values():
            for key in B1_KEYS:
                system.pop(key, None)
    return stripped


def check_summary() -> Tuple[bool, str, str, float]:
    started = time.perf_counter()
    committed_path = RESULTS_DIR / "summary.json"
    if not committed_path.is_file():
        return False, "bench/results/summary.json matches a fresh summarize run", "summary.json missing", 0.0
    committed = _load(committed_path)
    with tempfile.TemporaryDirectory(prefix="blendloop_summary_") as temp:
        temp_root = Path(temp)
        shutil.copytree(RESULTS_DIR / "instances", temp_root / "instances")
        command = [_python(), str(REPO / "bench" / "summarize.py"), str(temp_root)]
        if committed.get("run_id"):
            command += ["--run-id", str(committed["run_id"])]
        has_eval = EVAL_DIRS[0].is_dir() and EVAL_DIRS[1].is_dir()
        if has_eval:
            command += ["--eval-dir", str(EVAL_DIRS[0]), "--s1-eval-dir", str(EVAL_DIRS[1])]
        result = _run(command)
        if result.returncode != 0:
            return (False, "bench/results/summary.json matches a fresh summarize run",
                    (result.stderr or result.stdout).strip()[-160:], time.perf_counter() - started)
        generated = _load(temp_root / "summary.json")
    for key in IGNORED_SUMMARY_KEYS:
        generated.pop(key, None)
        committed = {k: v for k, v in committed.items() if k != key}
    if not has_eval:
        generated = _strip_b1(generated)
        committed = _strip_b1(committed)
    mismatched = sorted(key for key in set(generated) | set(committed)
                        if generated.get(key) != committed.get(key))
    ok = not mismatched
    detail = "n=%s, %d systems%s" % (
        generated.get("n_instances"),
        len(generated.get("systems") or {}),
        "" if has_eval else " (eval renders absent: B1 skipped)",
    )
    if mismatched:
        detail += "; differs: " + ", ".join(mismatched)
    return ok, "bench/results/summary.json matches a fresh summarize run", detail, time.perf_counter() - started


def _find_blender() -> Optional[str]:
    candidates = [os.environ.get("BLENDLOOP_BLENDER"), shutil.which("blender"),
                  str(REPO / "infinigen" / "blender" / "blender")]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def run_live(variant: str, keep_temp: bool) -> int:
    if not os.environ.get("BLENDLOOP_FW_KEY", "").strip():
        print("[FAIL] --live needs BLENDLOOP_FW_KEY in the environment (not printed)")
        return 2
    lock = _load(LOCKED_DIR / "goals" / "LOCK.json")
    if variant not in lock.get("variants", {}):
        print("[FAIL] unknown variant %r; locked variants: %s" % (
            variant, ", ".join(sorted(lock.get("variants", {})))))
        return 2
    blender = _find_blender()
    if not blender:
        print("[FAIL] no Blender binary found (set BLENDLOOP_BLENDER)")
        return 2
    temp_root = Path(tempfile.mkdtemp(prefix="blendloop_live_"))
    started = time.perf_counter()
    try:
        steps = [
            ("render reference", [blender, "-b", "--python",
                                  str(LOCKED_DIR / "render_reference.py"), "--",
                                  "--variant", variant, "--out", str(temp_root)]),
            ("run loop", [blender, "-b", "--python", str(LOCKED_DIR / "run_loop.py"), "--",
                          "--variant-dir", str(temp_root / variant)]),
            ("score", [_python(), str(LOCKED_DIR / "score.py"), "--out", str(temp_root)]),
        ]
        for name, command in steps:
            step_started = time.perf_counter()
            result = _run(command)
            ok = result.returncode == 0
            print("[%s] live %s %s (%.1fs)" % (
                "PASS" if ok else "FAIL", variant, name, time.perf_counter() - step_started))
            if not ok:
                tail = (result.stderr or result.stdout).strip().splitlines()[-5:]
                print("\n".join(tail))
                return 1
        result_path = temp_root / variant / "result.json"
        if result_path.is_file():
            scored = _load(result_path).get("scores") or {}
            print("live result: ratio=%s success=%s house_yaw_error_deg=%s" % (
                scored.get("ratio"), scored.get("success"), scored.get("house_yaw_error_deg")))
        print("total: %.1fs" % (time.perf_counter() - started))
        return 0
    finally:
        if keep_temp:
            print("kept temp dir: %s" % temp_root)
        else:
            shutil.rmtree(temp_root, ignore_errors=True)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", default=None, metavar="VARIANT",
                        help="run one locked variant live (needs BLENDLOOP_FW_KEY)")
    parser.add_argument("--keep-temp", action="store_true")
    args = parser.parse_args(argv)
    if args.live:
        return run_live(args.live, args.keep_temp)
    rows = [check_lock()]
    rows += [check_rescore(name) for name in OUT_DIRS]
    rows.append(check_summary())
    return _report(rows)


if __name__ == "__main__":
    sys.exit(main())
