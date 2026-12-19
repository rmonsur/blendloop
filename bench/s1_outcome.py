"""Classify an S1 (official BlenderGym AI-verifier) per-instance run outcome.

The official harness swallows per-instance model failures and still exits 0,
so the pipeline inspects the run directory + log to tell a normal
zero-proposal miss (recorded, pipeline continues) from a real
rate-limit/pause (pipeline stops cleanly).

Public seam:
    classify_s1_run(log_text, metadata) -> "ok" | "zero_proposal" | "rate_limited"
CLI:
    python -m bench.s1_outcome <run_dir> <log_path>   # prints the outcome
"""

import glob
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Optional

OUTCOME_OK = "ok"
OUTCOME_ZERO_PROPOSAL = "zero_proposal"
OUTCOME_RATE_LIMITED = "rate_limited"

RATE_LIMIT_PATTERNS = (
    r"HTTP\s*429",
    r"RateLimitError",
    r"rate[ _-]?limit",
    r"too many requests",
    r"\bquota\b",
    r"usage limit",
    r"pass limit",
    r"\bbilling\b",
    r"insufficient[_ ]quota",
    r"account is paused",
)
RATE_LIMIT_REGEXES = tuple(re.compile(pattern, re.IGNORECASE) for pattern in RATE_LIMIT_PATTERNS)
# Fireworks usage dicts log completion_tokens before prompt_tokens.
USAGE_PAIR_PATTERN = re.compile(
    r"'completion_tokens':\s*(\d+),\s*'prompt_tokens':\s*(\d+)"
)


def metadata_has_proposals(metadata: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(metadata, dict):
        return False
    for task_value in metadata.values():
        if not isinstance(task_value, dict):
            continue
        for info in task_value.values():
            if isinstance(info, dict) and info.get("proposal_edits_paths"):
                return True
    return False


def detect_rate_limit(log_text: str) -> bool:
    """True when the log shows a 429/pause or a zero-token billing anomaly."""
    if not log_text:
        return False
    for regex in RATE_LIMIT_REGEXES:
        if regex.search(log_text):
            return True
    pairs = [(int(completion), int(prompt)) for completion, prompt in USAGE_PAIR_PATTERN.findall(log_text)]
    if pairs and all(completion == 0 and prompt == 0 for completion, prompt in pairs):
        return True
    return False


def classify_s1_run(log_text: str, metadata: Optional[Dict[str, Any]] = None) -> str:
    if metadata_has_proposals(metadata):
        return OUTCOME_OK
    if detect_rate_limit(log_text):
        return OUTCOME_RATE_LIMITED
    return OUTCOME_ZERO_PROPOSAL


def classify_run_dir(run_dir: Any, log_path: Any) -> str:
    metadata: Optional[Dict[str, Any]] = None
    files = sorted(glob.glob(str(Path(run_dir) / "intermediate_metadata_*.json")))
    if files:
        try:
            metadata = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            metadata = None
    try:
        log_text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        log_text = ""
    return classify_s1_run(log_text, metadata)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m bench.s1_outcome <run_dir> <log_path>", file=sys.stderr)
        return 2
    print(classify_run_dir(args[0], args[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
