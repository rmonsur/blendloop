"""The user-value audit recomputes outcome counts that match summary.json."""

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bench"))

import value_audit  # noqa: E402


def test_classify_uses_ratio_against_one():
    assert value_audit.classify(0.5) == "improved"
    assert value_audit.classify(1.0) == "unchanged"
    assert value_audit.classify(1.2) == "worse"


def test_audit_counts_cover_all_thirty_tasks_and_match_summary():
    audit = value_audit.build_audit(value_audit.load_instances(value_audit.INSTANCES_DIR))
    summary = json.loads((REPO / "bench" / "results" / "summary.json").read_text())
    for system in ("S2b", "S1"):
        data = audit["systems"][system]
        assert data["n"] == 30
        assert sum(data["outcomes_3d"].values()) == 30
        expected = round(summary["systems"][system]["metrics"]["B3_success_rate"] * 30)
        assert data["outcomes_3d"]["improved"] == expected
    s2b = audit["systems"]["S2b"]
    assert s2b["pixel_v_never_worse"] is True
    assert s2b["pixel_better_but_3d_worse"] <= s2b["outcomes_3d"]["worse"]


def test_committed_value_audit_is_up_to_date(tmp_path):
    out = tmp_path / "audit.json"
    subprocess.run([sys.executable, str(REPO / "bench" / "value_audit.py"), "--out", str(out)],
                   check=True, capture_output=True)
    committed = json.loads((REPO / "bench" / "results" / "value_audit.json").read_text())
    assert json.loads(out.read_text()) == committed
