"""Tests for scripts/reproduce.py (default, no-key mode)."""

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "reproduce.py"


def test_reproduce_default_mode_passes_without_key():
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    result = subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=str(REPO), capture_output=True, text=True,
        timeout=300, env={**env, "HOME": str(Path.home())},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "FAIL" not in result.stdout
    assert "[PASS]" in result.stdout
    assert "lock" in result.stdout.lower()
    assert "summary" in result.stdout.lower()
    assert "total" in result.stdout.lower()
